"""D02-B02 ETF foundation: versioned ETF->index mapping, append-only ETF
daily-bar versions, and the premium/discount base service.

Frozen A02 rules (same style as B01 index_foundation_service):
- ETF identity is the security identity MARKET:CODE; a bare code is not
  an identity and cross-market collisions stay distinct. UNKNOWN market
  is rejected for formal rows, never guessed from a name.
- Mapping relation UNKNOWN <=> index_id NULL. An unverified relation is
  never inferred from the ETF name or from legacy free-text
  tracking_index; a known relation must reference an existing B01 index
  profile. Current relations are never backfilled into history:
  valid_from may not precede the evidence date.
- Append-only versions everywhere; identical re-collection is idempotent
  against the latest version of the same source identity only (A->B->A
  retained); revisions carry their own available_at and never inherit.
- PIT selection is strict available_at < cutoff, A/B basis and
  PASS/WARNING quality only; D level stays NULL and is never selected;
  missing stays MISSING (no fallback to a future version, no zero fill).
- Adjustment bases NONE/FORWARD/BACKWARD/UNKNOWN are separate logical
  series and never mix; UNKNOWN is never passed off as NONE.
- Same-period conflicting mapping claims / disagreeing daily bars from
  different sources isolate as DATA_SOURCE_CONFLICT; no priority is
  registered for the ETF domain, so no winner is auto-decided and
  fetched_at never decides.
- Premium = price / comparable_nav - 1 only when price and NAV are the
  same basis (unadjusted close vs unit NAV, or intraday price vs IOPV),
  same currency, same date/session, and both available strictly before
  the cutoff. Accumulated NAV is never a comparable NAV; IOPV premium
  and historical-NAV premium are recorded as separate premium kinds.
- Legacy quant2_etfs / quant2_etf_daily are current materialisations
  without PIT governance and are never upgraded into these tables.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (Quant2EtfCollectionRun, Quant2EtfDailyVersion,
                        Quant2EtfIndexMapping, Quant2EtfNavIdentityLink,
                        Quant2Fund, Quant2FundNavVersion,
                        Quant2FundProfileVersion, Quant2IndexProfile)
from app.quant2.security_identity import normalize_security
from app.quant2.services.calendar_service import (encode_source_record_id,
                                                 pit_query)
from app.quant2.services.fund_foundation_service import (
    _canon, _hash, canonicalize_fund_type, nav_pit_detailed)
from app.quant2.services.index_foundation_service import (
    bars_agreement_detail, current_profile, market_close_available,
    upstream_of)

SHANGHAI = ZoneInfo("Asia/Shanghai")


def business_date(instant: datetime) -> date:
    """Asia/Shanghai business date of an aware instant.

    PIT valid_from / query_date semantics are business dates, never
    UTC dates: 2026-12-18T16:30Z is already 2026-12-19 in Shanghai,
    so deriving "today" from UTC makes a just-registered mapping
    invisible (MISSING instead of UNKNOWN) for the 00:00-08:00 CST
    window. Naive instants are refused instead of guessed."""
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("business_date requires an aware datetime")
    return instant.astimezone(SHANGHAI).date()


VALID_QUALITY = ("PASS", "WARNING")
RELATION_TYPES = ("FULL_REPLICATION", "SAMPLING", "ENHANCED",
                  "CROSS_BORDER", "COMMODITY", "OTHER", "UNKNOWN")
ADJUSTMENTS = ("NONE", "FORWARD", "BACKWARD", "UNKNOWN")
MAINLAND_MARKETS = ("CN_SH", "CN_SZ", "CN_BJ")
# Timely observation window (mirrors B01): fetched after the 16:00 rule
# moment and before trade_date+2 00:00 Shanghai still evidences the
# original mainland bar.
TIMELY_WINDOW_DAYS = 2
# Calendar market per ETF market for authoritative reconciliation.
ETF_CALENDAR_MARKETS = {"CN_SH": "SSE", "CN_SZ": "SZSE", "CN_BJ": "BSE",
                        "HK": "HKEX"}
# Premium blocker enumeration (stable strings; premium is NULL whenever
# any blocker is present).
PREMIUM_BLOCKERS = (
    "PRICE_MISSING", "PRICE_INVALID", "PRICE_AVAILABILITY_UNKNOWN",
    "FUTURE_PRICE_LEAKAGE", "ADJUSTED_PRICE_NOT_COMPARABLE",
    "ADJUSTMENT_UNKNOWN", "NAV_MISSING", "NAV_INVALID",
    "NAV_AVAILABILITY_UNKNOWN", "FUTURE_NAV_LEAKAGE",
    "NAV_DATE_MISMATCH", "CURRENCY_MISMATCH",
    "ACCUMULATED_NAV_NOT_COMPARABLE", "IOPV_NOT_HISTORICAL_NAV",
    "NAV_NOT_IOPV", "IOPV_TIME_UNKNOWN", "IOPV_TIME_MISMATCH",
    "IOPV_SOURCE_MISSING", "PRICE_CONFLICT", "NAV_CONFLICT",
    # R1 hardening: identity / currency / date / session evidence.
    "IDENTITY_UNVERIFIED", "IDENTITY_CONFLICT", "CURRENCY_UNKNOWN",
    "PRICE_DATE_MISSING", "NAV_DATE_MISSING", "NAV_KIND_UNKNOWN",
    "IOPV_SESSION_UNKNOWN", "IOPV_SESSION_MISMATCH",
    "IOPV_FUTURE_OBSERVATION", "IOPV_NOT_GOVERNED",
    "PRICE_TIME_IMPOSSIBLE", "NAV_TIME_IMPOSSIBLE",
)

SOURCE_INTERFACES = {
    "akshare_em": {"interface": "fund_etf_hist_em", "provider": "em",
                   "fields": "日期/开盘/收盘/最高/最低/成交量/成交额/涨跌幅",
                   "volume_unit": "UNKNOWN", "amount_unit": "UNKNOWN",
                   "adjustment": "NONE",
                   "markets": ("CN_SH", "CN_SZ"), "currency": "CNY",
                   "upstream_authorisation": "UNVERIFIED"},
    "akshare_sina": {"interface": "fund_etf_hist_sina", "provider": "sina",
                     "fields": "date/open/high/low/close/volume",
                     "volume_unit": "UNKNOWN", "amount_unit": "UNKNOWN",
                     # sina klc adjustment basis is unverified: UNKNOWN,
                     # never labelled NONE.
                     "adjustment": "UNKNOWN",
                     "markets": ("CN_SH", "CN_SZ"), "currency": "CNY",
                     "upstream_authorisation": "UNVERIFIED"},
    # C19: lineage provider_id aliases for the same interfaces in
    # the ETF_DAILY domain (cross_source_service.SOURCE_LINEAGE).
    # Identical interface/unit/adjustment claims; the alias exists
    # so collection can bind the lineage identity directly.
    "akshare_em_etf": {"interface": "fund_etf_hist_em",
                       "provider": "em",
                       "fields": "日期/开盘/收盘/最高/最低/成交量/成交额/涨跌幅",
                       "volume_unit": "UNKNOWN",
                       "amount_unit": "UNKNOWN",
                       "adjustment": "NONE",
                       "markets": ("CN_SH", "CN_SZ"),
                       "currency": "CNY",
                       "upstream_authorisation": "UNVERIFIED"},
    "akshare_sina_etf": {"interface": "fund_etf_hist_sina",
                         "provider": "sina",
                         "fields": "date/open/high/low/close/volume",
                         "volume_unit": "UNKNOWN",
                         "amount_unit": "UNKNOWN",
                         "adjustment": "UNKNOWN",
                         "markets": ("CN_SH", "CN_SZ"),
                         "currency": "CNY",
                         "upstream_authorisation": "UNVERIFIED"},
}


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def parse_etf_identity(etf_security_id: str) -> tuple[str, str]:
    """Validate a qualified MARKET:CODE ETF identity. Bare codes and
    UNKNOWN markets are rejected: identity is never guessed."""
    if not isinstance(etf_security_id, str):
        raise ValueError(
            f"invalid ETF security identity: {etf_security_id!r}")
    raw = etf_security_id.strip().upper()
    if ":" not in raw:
        raise ValueError(
            "ETF identity requires qualified MARKET:CODE, bare code "
            f"rejected: {etf_security_id!r}")
    ident = normalize_security(raw)
    if ident is None or ident.market == "UNKNOWN" \
            or ident.security_id != raw:
        raise ValueError(f"invalid ETF security identity: {etf_security_id!r}")
    return ident.market, ident.code


def mapping_record_id(etf_security_id: str) -> str:
    return encode_source_record_id(["etf_index_mapping", etf_security_id])


def daily_record_id(etf_security_id: str, trade_date: date,
                    adjustment: str) -> str:
    return encode_source_record_id(
        ["etf_daily", etf_security_id, trade_date.isoformat(), adjustment])


def _next_version(existing) -> str:
    seq = [int(m.group(1)) for v in existing
           if (m := re.fullmatch(r"v(\d+)", v or ""))]
    return f"v{max(seq, default=0) + 1}"


# --- 1. versioned ETF -> index mapping --------------------------------------
def register_mapping(db: Session, etf_security_id: str, *,
                     index_id: str | None, relation_type: str,
                     evidence_source: str, source: str,
                     observed_at: datetime | None,
                     valid_from: date | None = None,
                     valid_to: date | None = None,
                     evidence_on: date | None = None,
                     evidence_detail: str | None = None,
                     disclosed_at: datetime | None = None,
                     quality_status: str = "WARNING") -> dict:
    """Append one mapping evidence version.

    UNKNOWN relation requires index_id=None (and vice versa); a known
    relation must reference an existing B01 index profile (no placeholder
    index, no name guessing). valid_from defaults to the observation
    date (Asia/Shanghai) and may never precede the evidence date, so a
    current relation is never backfilled into history. Without an
    observation/disclosure time the row is D level (available_at NULL)
    and never PIT-selected. Identical re-observation by the same source
    is idempotent; a changed claim appends a new version and never
    rewrites earlier rows."""
    market, code = parse_etf_identity(etf_security_id)
    if relation_type not in RELATION_TYPES:
        raise ValueError(f"relation_type must be one of {RELATION_TYPES}")
    if (index_id is None) != (relation_type == "UNKNOWN"):
        raise ValueError(
            "UNKNOWN relation requires index_id=None and a known "
            "relation requires an index_id")
    if index_id is not None and current_profile(db, index_id) is None:
        raise ValueError(
            f"no B01 index profile for {index_id}; mapping to an "
            "unregistered index identity refused (no placeholder)")
    if quality_status not in VALID_QUALITY + ("QUARANTINED", "INVALID"):
        raise ValueError(f"quality_status invalid: {quality_status}")
    observed = _aware(observed_at) if observed_at else None
    disclosed = _aware(disclosed_at) if disclosed_at else None
    valid_from_explicit = valid_from is not None
    if valid_from is None:
        anchor = disclosed or observed
        if anchor is None:
            raise ValueError(
                "valid_from required when no evidence time is supplied")
        valid_from = business_date(anchor)
    if valid_to is not None and valid_to <= valid_from:
        raise ValueError("valid_to must be after valid_from")
    # Evidence date: explicit evidence_on, else the disclosure /
    # observation date. valid_from before the evidence would backfill a
    # current relation into history.
    ev_on = evidence_on
    if ev_on is None and (disclosed or observed) is not None:
        ev_on = (disclosed or observed).astimezone(SHANGHAI).date()
    if ev_on is not None and valid_from < ev_on:
        raise ValueError(
            "valid_from precedes evidence date; current relation must "
            "not be backfilled into history")
    if disclosed is not None:
        available, basis, level = disclosed, "DISCLOSED_AT", "A"
    elif observed is not None:
        # Historical evidence observed late is B, never A-backdated.
        late = evidence_on is not None and (
            observed.astimezone(SHANGHAI).date() - evidence_on).days > 7
        if late:
            available, basis, level = observed, "BACKFILL_FIRST_OBSERVED", "B"
        else:
            available, basis, level = observed, "FIRST_OBSERVED", "A"
    else:
        available, basis, level = None, "UNKNOWN", "D"
        quality_status = "QUARANTINED" if quality_status in VALID_QUALITY \
            else quality_status
    payload = {"etf_security_id": etf_security_id, "index_id": index_id,
               "relation_type": relation_type,
               "evidence_source": evidence_source,
               "valid_from": valid_from, "valid_to": valid_to}
    ph = _hash(payload)
    srid = mapping_record_id(etf_security_id)
    existing = db.scalars(select(Quant2EtfIndexMapping).where(
        Quant2EtfIndexMapping.source == source,
        Quant2EtfIndexMapping.source_record_id == srid)
        .order_by(Quant2EtfIndexMapping.created_at,
                  Quant2EtfIndexMapping.id)).all()
    latest = existing[-1] if existing else None
    # Idempotent re-observation: same claim from the same source. A
    # defaulted valid_from (observation date) must not turn a repeat
    # observation into a spurious new version.
    if latest is not None and (
            latest.raw_payload_hash == ph or (
                not valid_from_explicit
                and latest.index_id == index_id
                and latest.relation_type == relation_type
                and latest.evidence_source == evidence_source
                and latest.valid_to == valid_to)):
        return {"outcome": "UNCHANGED", "etf_security_id": etf_security_id,
                "version": latest.version}
    # R1: a same-source revision of the same claim (same index/relation/
    # evidence) whose interval overlaps an earlier version with a
    # different valid_from explicitly supersedes that logical claim slot,
    # so the terminated/corrected old interval can never resurrect in a
    # later PIT slice. Different-period claims (no overlap, or a new
    # relation effective later) are not superseded.
    supersedes = sorted({str(e.valid_from) for e in existing
                         if e.valid_from != valid_from
                         and e.index_id == index_id
                         and e.relation_type == relation_type
                         and e.evidence_source == evidence_source
                         and e.valid_from < (valid_to or date.max)
                         and valid_from < (e.valid_to or date.max)})
    row = Quant2EtfIndexMapping(
        etf_security_id=etf_security_id, market=market, etf_code=code,
        index_id=index_id, relation_type=relation_type,
        evidence_source=evidence_source, evidence_detail=evidence_detail,
        evidence_on=ev_on, valid_from=valid_from, valid_to=valid_to,
        source=source, source_record_id=srid,
        version=_next_version([e.version for e in existing]),
        raw_payload_hash=ph, fetched_at=observed,
        available_at=available, available_at_basis=basis,
        basis_level=level, quality_status=quality_status,
        detail={"is_revision": latest is not None,
                "supersedes_valid_from": supersedes})
    db.add(row)
    db.commit()
    return {"outcome": "NEW_VERSION", "etf_security_id": etf_security_id,
            "version": row.version, "basis_level": level,
            "relation_type": relation_type, "index_id": index_id}


def _versioned_covering_winners(rows, query_date):
    """Per-source covering winners from PIT-knowable versioned rows.

    Logical claim slot = (source, valid_from): within a slot only the
    latest available version counts, so a same-source interval revision
    (e.g. valid_to shortened / termination) replaces the earlier version
    of that slot and the old interval never resurrects for dates the
    revision no longer covers. A winner may also explicitly supersede
    other slots (valid_from correction of the same claim). Legitimate
    different-period slots survive: among covering slot winners the
    latest available per source wins. Same-time differing payloads in a
    covering slot (or tied covering winners) are conflicts.
    Returns (winners, conflict_sources)."""
    by_source: dict[str, list] = {}
    for r in rows:
        by_source.setdefault(r.source, []).append(r)
    winners, conflict_sources = [], []
    for source in sorted(by_source):
        groups: dict[date, list] = {}
        for r in by_source[source]:
            groups.setdefault(r.valid_from, []).append(r)
        slot_winners = []
        conflict = False
        for vf in sorted(groups):
            items = groups[vf]
            top_avail = max(_aware(r.available_at) for r in items)
            top = [r for r in items if _aware(r.available_at) == top_avail]
            if len({r.raw_payload_hash for r in top}) > 1 and any(
                    r.valid_from <= query_date
                    and (r.valid_to is None or query_date < r.valid_to)
                    for r in top):
                conflict = True
            slot_winners.append(sorted(top, key=lambda r: r.id)[0])
        # R1.1: supersession is directional. A slot is superseded only
        # by a strictly newer winner; an older correction must not kill
        # a later re-correction back to the original valid_from
        # (A->B->A / A->B->C->A would otherwise cancel both slots and
        # leave no usable version). Same-time supersession does not
        # decide: tied differing payloads stay conflicts below.
        slot_by_vf = {str(w.valid_from): w for w in slot_winners}
        superseded = set()
        for w in slot_winners:
            for vf in (w.detail or {}).get("supersedes_valid_from") or []:
                target = slot_by_vf.get(vf)
                if target is not None and target is not w and \
                        _aware(w.available_at) > _aware(target.available_at):
                    superseded.add(vf)
        covering = [w for w in slot_winners
                     if str(w.valid_from) not in superseded
                     and w.valid_from <= query_date
                     and (w.valid_to is None or query_date < w.valid_to)]
        if conflict:
            conflict_sources.append(source)
            continue
        if not covering:
            continue
        top_avail = max(_aware(r.available_at) for r in covering)
        top = [r for r in covering if _aware(r.available_at) == top_avail]
        if len({r.raw_payload_hash for r in top}) > 1:
            conflict_sources.append(source)
            continue
        winners.append(sorted(top, key=lambda r: r.id)[0])
    return winners, conflict_sources


def mapping_pit(db: Session, etf_security_id: str, query_date: date,
                cutoff: datetime) -> dict:
    """Historical mapping as knowable at cutoff for query_date.

    Candidates: valid interval covers query_date, quality PASS/WARNING,
    basis A/B, available_at strictly before cutoff. Per source the
    latest available version wins (same-time differing payload =
    conflict). UNKNOWN claims are non-claims: they never override or
    conflict with an evidenced relation, and alone they return an
    explicit UNKNOWN. Disagreeing evidenced relations across sources
    isolate as DATA_SOURCE_CONFLICT with no winner."""
    parse_etf_identity(etf_security_id)
    cutoff = _aware(cutoff)
    rows = db.scalars(select(Quant2EtfIndexMapping).where(
        Quant2EtfIndexMapping.etf_security_id == etf_security_id)).all()
    knowable = [r for r in rows
                if r.quality_status in VALID_QUALITY
                and r.basis_level in ("A", "B")
                and r.available_at is not None
                and _aware(r.available_at) < cutoff]
    base = {"etf_security_id": etf_security_id,
            "query_date": str(query_date), "cutoff": cutoff.isoformat()}
    winners, conflict_sources = _versioned_covering_winners(
        knowable, query_date)
    if conflict_sources:
        return {**base, "status": "DATA_SOURCE_CONFLICT",
                "index_id": None, "relation_type": None,
                "detail": "same-time differing mapping versions",
                "sources": sorted({r.source for r in knowable})}
    if not winners:
        return {**base, "status": "MISSING", "index_id": None,
                "relation_type": None, "sources": []}
    known = [w for w in winners if w.relation_type != "UNKNOWN"]
    if not known:
        return {**base, "status": "UNKNOWN", "index_id": None,
                "relation_type": "UNKNOWN",
                "sources": sorted(w.source for w in winners)}
    claims = {(w.index_id, w.relation_type) for w in known}
    if len(claims) > 1:
        return {**base, "status": "DATA_SOURCE_CONFLICT",
                "index_id": None, "relation_type": None,
                "detail": "conflicting evidenced relations isolated; "
                          "no winner auto-decided",
                "claims": [{"index_id": w.index_id,
                            "relation_type": w.relation_type,
                            "source": w.source,
                            "evidence_source": w.evidence_source}
                           for w in sorted(known, key=lambda w: w.source)],
                "sources": sorted(w.source for w in known)}
    w = sorted(known, key=lambda r: (r.source, r.id))[0]
    return {**base, "status": "KNOWN", "index_id": w.index_id,
            "relation_type": w.relation_type,
            "evidence_source": w.evidence_source,
            "valid_from": str(w.valid_from),
            "valid_to": str(w.valid_to) if w.valid_to else None,
            "available_at": _aware(w.available_at).isoformat(),
            "available_at_basis": w.available_at_basis,
            "basis_level": w.basis_level, "version": w.version,
            "sources": sorted(x.source for x in known)}


# --- 1b. ETF security -> fund NAV identity links (R1) ------------------------
NAV_LINK_RELATIONS = ("SAME_LISTED_FUND", "UNKNOWN")


def nav_link_record_id(etf_security_id: str) -> str:
    return encode_source_record_id(["etf_nav_identity", etf_security_id])


def register_nav_identity_link(db: Session, etf_security_id: str, *,
                               fund_code: str | None,
                               relation_type: str = "SAME_LISTED_FUND",
                               nav_currency: str | None = None,
                               nav_currency_source: str | None = None,
                               evidence_source: str, source: str,
                               observed_at: datetime | None,
                               valid_from: date | None = None,
                               valid_to: date | None = None,
                               evidence_on: date | None = None,
                               evidence_detail: str | None = None,
                               disclosed_at: datetime | None = None,
                               quality_status: str = "WARNING") -> dict:
    """Append one evidenced ETF->NAV identity link version.

    The link, never the bare code or a name resemblance, binds the
    qualified security identity to the fund whose NAV versions may be
    consumed. The fund must exist; a feeder (ETF_LINK) fund is refused
    (a listed ETF is not its feeder), as is a fund whose evidenced
    profile category is a non-ETF category. NAV currency is independent
    evidence: when present it needs its own source. valid_from may not
    precede the evidence date (no history backfill)."""
    market, code = parse_etf_identity(etf_security_id)
    if relation_type not in NAV_LINK_RELATIONS:
        raise ValueError(f"relation_type must be one of {NAV_LINK_RELATIONS}")
    if (fund_code is None) != (relation_type == "UNKNOWN"):
        raise ValueError("UNKNOWN link requires fund_code=None and a known "
                         "link requires a fund_code")
    # Blank evidence is no evidence (R1.1): whitespace-only source or
    # currency evidence must not register as a verified link.
    if not (evidence_source or "").strip():
        raise ValueError("evidence_source must be non-blank")
    if not (source or "").strip():
        raise ValueError("source must be non-blank")
    evidence_source = evidence_source.strip()
    if nav_currency is not None:
        nav_currency = nav_currency.strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", nav_currency) \
                or nav_currency == "UNKNOWN":
            raise ValueError("nav_currency must be a verified 3-letter code")
        if not (nav_currency_source or "").strip():
            raise ValueError("nav_currency requires nav_currency_source "
                             "(independent currency evidence)")
        nav_currency_source = nav_currency_source.strip()
    if quality_status not in VALID_QUALITY + ("QUARANTINED", "INVALID"):
        raise ValueError(f"quality_status invalid: {quality_status}")
    if fund_code is not None:
        fund = db.get(Quant2Fund, fund_code)
        if fund is None:
            raise ValueError(f"no fund archive for {fund_code}; NAV "
                             "identity link to an unregistered fund refused")
        profile = db.scalar(select(Quant2FundProfileVersion).where(
            Quant2FundProfileVersion.fund_code == fund_code,
            Quant2FundProfileVersion.valid_to.is_(None)))
        category = profile.canonical_category if profile else \
            canonicalize_fund_type(fund.fund_type, fund.name)[
                "canonical_category"]
        if category == "ETF_LINK":
            raise ValueError(
                "feeder (ETF_LINK) fund must not be linked as the listed "
                "ETF NAV identity")
        # R1.1: known non-ETF category is refused with or without a
        # versioned profile; UNKNOWN category is not verified ETF
        # identity and must stay UNKNOWN/BLOCKED, never auto-verified.
        if category == "UNKNOWN":
            raise ValueError(
                "fund category UNKNOWN; NAV identity cannot be verified "
                "without category evidence (stays UNKNOWN/BLOCKED)")
        if category not in ("ETF", "QDII", "COMMODITY"):
            raise ValueError(
                f"fund category {category} is not a listed-ETF category; "
                "NAV identity link refused")
    observed = _aware(observed_at) if observed_at else None
    disclosed = _aware(disclosed_at) if disclosed_at else None
    valid_from_explicit = valid_from is not None
    if valid_from is None:
        anchor = disclosed or observed
        if anchor is None:
            raise ValueError(
                "valid_from required when no evidence time is supplied")
        valid_from = business_date(anchor)
    if valid_to is not None and valid_to <= valid_from:
        raise ValueError("valid_to must be after valid_from")
    ev_on = evidence_on
    if ev_on is None and (disclosed or observed) is not None:
        ev_on = (disclosed or observed).astimezone(SHANGHAI).date()
    if ev_on is not None and valid_from < ev_on:
        raise ValueError("valid_from precedes evidence date; current "
                         "identity link must not be backfilled into history")
    if disclosed is not None:
        available, basis, level = disclosed, "DISCLOSED_AT", "A"
    elif observed is not None:
        late = evidence_on is not None and (
            observed.astimezone(SHANGHAI).date() - evidence_on).days > 7
        if late:
            available, basis, level = observed, "BACKFILL_FIRST_OBSERVED", "B"
        else:
            available, basis, level = observed, "FIRST_OBSERVED", "A"
    else:
        available, basis, level = None, "UNKNOWN", "D"
        quality_status = "QUARANTINED" if quality_status in VALID_QUALITY \
            else quality_status
    payload = {"etf_security_id": etf_security_id, "fund_code": fund_code,
               "relation_type": relation_type,
               "nav_currency": nav_currency,
               "nav_currency_source": nav_currency_source,
               "evidence_source": evidence_source,
               "valid_from": valid_from, "valid_to": valid_to}
    ph = _hash(payload)
    srid = nav_link_record_id(etf_security_id)
    existing = db.scalars(select(Quant2EtfNavIdentityLink).where(
        Quant2EtfNavIdentityLink.source == source,
        Quant2EtfNavIdentityLink.source_record_id == srid)
        .order_by(Quant2EtfNavIdentityLink.created_at,
                  Quant2EtfNavIdentityLink.id)).all()
    latest = existing[-1] if existing else None
    if latest is not None and (
            latest.raw_payload_hash == ph or (
                not valid_from_explicit
                and latest.fund_code == fund_code
                and latest.relation_type == relation_type
                and latest.nav_currency == nav_currency
                and latest.evidence_source == evidence_source
                and latest.valid_to == valid_to)):
        return {"outcome": "UNCHANGED", "etf_security_id": etf_security_id,
                "version": latest.version}
    supersedes = sorted({str(e.valid_from) for e in existing
                         if e.valid_from != valid_from
                         and e.fund_code == fund_code
                         and e.relation_type == relation_type
                         and e.evidence_source == evidence_source
                         and e.valid_from < (valid_to or date.max)
                         and valid_from < (e.valid_to or date.max)})
    row = Quant2EtfNavIdentityLink(
        etf_security_id=etf_security_id, market=market, etf_code=code,
        fund_code=fund_code, relation_type=relation_type,
        nav_currency=nav_currency, nav_currency_source=nav_currency_source,
        evidence_source=evidence_source, evidence_detail=evidence_detail,
        evidence_on=ev_on, valid_from=valid_from, valid_to=valid_to,
        source=source, source_record_id=srid,
        version=_next_version([e.version for e in existing]),
        raw_payload_hash=ph, fetched_at=observed,
        available_at=available, available_at_basis=basis,
        basis_level=level, quality_status=quality_status,
        detail={"is_revision": latest is not None,
                "supersedes_valid_from": supersedes,
                # Manual registration is evidenced assertion, not
                # independently verified data; keep them distinct.
                "evidence_class": "MANUAL_REGISTRATION",
                "independently_verified": False,
                "category_evidence": (
                    "versioned_profile" if fund_code is not None
                    and db.scalar(select(Quant2FundProfileVersion).where(
                        Quant2FundProfileVersion.fund_code == fund_code,
                        Quant2FundProfileVersion.valid_to.is_(None)))
                    is not None else "archive_raw_type")})
    db.add(row)
    db.commit()
    return {"outcome": "NEW_VERSION", "etf_security_id": etf_security_id,
            "version": row.version, "basis_level": level,
            "relation_type": relation_type, "fund_code": fund_code,
            "nav_currency": nav_currency,
            "evidence_class": "MANUAL_REGISTRATION",
            "independently_verified": False}


def nav_identity_pit(db: Session, etf_security_id: str, query_date: date,
                     cutoff: datetime) -> dict:
    """Evidenced NAV identity as knowable at cutoff for query_date.

    No evidenced link -> UNKNOWN (premium must BLOCK, never infer from
    the bare code); disagreeing evidenced links across sources isolate
    as DATA_SOURCE_CONFLICT with no winner."""
    parse_etf_identity(etf_security_id)
    cutoff = _aware(cutoff)
    rows = db.scalars(select(Quant2EtfNavIdentityLink).where(
        Quant2EtfNavIdentityLink.etf_security_id == etf_security_id)).all()
    knowable = [r for r in rows
                if r.quality_status in VALID_QUALITY
                and r.basis_level in ("A", "B")
                and r.available_at is not None
                and _aware(r.available_at) < cutoff]
    base = {"etf_security_id": etf_security_id,
            "query_date": str(query_date), "cutoff": cutoff.isoformat()}
    winners, conflict_sources = _versioned_covering_winners(
        knowable, query_date)
    if conflict_sources:
        return {**base, "status": "DATA_SOURCE_CONFLICT",
                "fund_code": None, "nav_currency": None,
                "sources": sorted({r.source for r in knowable})}
    known = [w for w in winners if w.relation_type != "UNKNOWN"]
    if not known:
        return {**base, "status": "UNKNOWN", "fund_code": None,
                "nav_currency": None,
                "sources": sorted(w.source for w in winners)}
    claims = {(w.fund_code, w.nav_currency) for w in known}
    if len(claims) > 1:
        return {**base, "status": "DATA_SOURCE_CONFLICT",
                "fund_code": None, "nav_currency": None,
                "detail": "conflicting evidenced NAV identities isolated",
                "sources": sorted(w.source for w in known)}
    w = sorted(known, key=lambda r: (r.source, r.id))[0]
    return {**base, "status": "KNOWN", "fund_code": w.fund_code,
            "relation_type": w.relation_type,
            "nav_currency": w.nav_currency,
            "nav_currency_source": w.nav_currency_source,
            "evidence_source": w.evidence_source,
            "valid_from": str(w.valid_from),
            "valid_to": str(w.valid_to) if w.valid_to else None,
            "available_at": _aware(w.available_at).isoformat(),
            "available_at_basis": w.available_at_basis,
            "basis_level": w.basis_level, "version": w.version,
            "sources": sorted(x.source for x in known)}


# --- 2. append-only ETF daily versions ---------------------------------------
def _bar_payload(etf_security_id, r, adjustment, currency):
    return {"etf_security_id": etf_security_id,
            "trade_date": r["trade_date"], "open": r.get("open"),
            "high": r.get("high"), "low": r.get("low"),
            "close": r.get("close"), "volume": r.get("volume"),
            "amount": r.get("amount"), "change_pct": r.get("change_pct"),
            "currency": currency, "adjustment": adjustment}


def _ohlc_valid(r) -> str | None:
    vals = [r.get(k) for k in ("open", "high", "low", "close")]
    if any(v is None for v in vals):
        return "missing OHLC field"
    o, h, lo, c = (Decimal(v) for v in vals)
    if min(o, h, lo, c) <= 0:
        return "non-positive price"
    if h < max(o, c, lo) or lo > min(o, c, h):
        return "OHLC ordering violated"
    if r.get("volume") is not None and Decimal(r["volume"]) < 0:
        return "negative volume"
    if r.get("amount") is not None and Decimal(r["amount"]) < 0:
        return "negative amount"
    return None


def ingest_etf_daily(db: Session, etf_security_id: str, rows: list[dict], *,
                     source: str, fetched_at: datetime | None,
                     adjustment: str = "UNKNOWN", currency: str = "CNY",
                     volume_unit: str = "UNKNOWN",
                     amount_unit: str = "UNKNOWN",
                     collection_run_id: str | None = None) -> dict:
    """Append-only ingest with B01-style evidence classification.

    Mainland timely observation -> ORIGINAL_RULE / MARKET_CLOSE A;
    historical backfill -> BACKFILL_UNVERIFIED B at first observation
    (never backfilled to 16:00); changed payload -> REVISION with its
    own available_at; no source/observation evidence -> D_UNKNOWN with
    available_at NULL. Overseas markets never reuse the mainland 16:00
    rule: their bars are first-observed B (or D without evidence).
    A final mainland bar fetched before its market close is time
    leakage and rejects the whole batch before any write."""
    market, code = parse_etf_identity(etf_security_id)
    if adjustment not in ADJUSTMENTS:
        raise ValueError(f"adjustment must be one of {ADJUSTMENTS}")
    currency = (currency or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", currency) or currency == "UNKNOWN":
        raise ValueError("currency must be a verified 3-letter code")
    # R1 collection-market isolation: a registered provider may only
    # write identities in its verified markets/currency. Mainland
    # interface data must never be written under an overseas identity,
    # and unverified overseas collection paths are refused here.
    meta = SOURCE_INTERFACES.get(source)
    if meta is not None:
        if market not in meta["markets"]:
            raise ValueError(
                f"provider {source} verified markets {meta['markets']} "
                f"do not include {market}; collection refused/isolated")
        if currency != meta["currency"]:
            raise ValueError(
                f"provider {source} verified currency "
                f"{meta['currency']} != {currency}; refused")
    fetched = _aware(fetched_at) if fetched_at else None
    if fetched is not None:
        for r in rows:
            if r["trade_date"] > fetched.astimezone(timezone.utc).date() \
                    and market not in MAINLAND_MARKETS:
                raise ValueError(
                    "time leakage: future trade_date bar fetched before "
                    f"the session for {r['trade_date']}; batch rejected")
    if fetched is not None and market in MAINLAND_MARKETS:
        for r in rows:
            if fetched < market_close_available(r["trade_date"]):
                raise ValueError(
                    "time leakage: final daily bar fetched before market "
                    f"close for {r['trade_date']}; whole batch rejected")
    stats = {"inserted": 0, "duplicates": 0, "revisions": 0,
             "quarantined": 0, "invalid": 0, "by_evidence": {}}
    for r in rows:
        td = r["trade_date"]
        ph = _hash(_bar_payload(etf_security_id, r, adjustment, currency))
        srid = daily_record_id(etf_security_id, td, adjustment)
        existing = db.scalars(select(Quant2EtfDailyVersion).where(
            Quant2EtfDailyVersion.source == source,
            Quant2EtfDailyVersion.source_record_id == srid)
            .order_by(Quant2EtfDailyVersion.created_at,
                      Quant2EtfDailyVersion.id)).all()
        latest = existing[-1] if existing else None
        if latest is not None and latest.raw_payload_hash == ph:
            stats["duplicates"] += 1
            continue
        is_revision = latest is not None
        problem = _ohlc_valid(r)
        if fetched is None or source in ("", "unknown"):
            evidence, basis, level, avail, quality = (
                "D_UNKNOWN", "UNKNOWN", "D", None, "QUARANTINED")
            detail = {"reason": "no source/observation-time evidence"}
        elif is_revision:
            evidence, basis, level, avail, quality = (
                "REVISION", "FIRST_OBSERVED", "A", fetched, "WARNING")
            detail = {"reason": "changed payload after first observation"}
        elif market in MAINLAND_MARKETS and fetched < datetime.combine(
                td + timedelta(days=TIMELY_WINDOW_DAYS), time(0, 0),
                tzinfo=SHANGHAI).astimezone(timezone.utc):
            evidence, basis, level, avail, quality = (
                "ORIGINAL_RULE", "MARKET_CLOSE", "A",
                market_close_available(td), "PASS")
            detail = {"stability_evidence": "timely_observation"}
        elif market not in MAINLAND_MARKETS:
            evidence, basis, level, avail, quality = (
                "BACKFILL_UNVERIFIED", "FIRST_OBSERVED", "B",
                fetched, "WARNING")
            detail = {"reason": "overseas market: mainland 16:00 rule "
                                "never reused; first-observed only"}
        else:
            evidence, basis, level, avail, quality = (
                "BACKFILL_UNVERIFIED", "BACKFILL_FIRST_OBSERVED", "B",
                fetched, "WARNING")
            detail = {"reason": "backfill; original vs pre-observation "
                                "revision indistinguishable"}
        if problem:
            quality = "INVALID"
            detail = {**detail, "ohlc_problem": problem}
            stats["invalid"] += 1
        elif fetched is not None and market not in MAINLAND_MARKETS \
                and fetched < datetime.combine(
                    td + timedelta(days=1), time(0, 0),
                    tzinfo=timezone.utc):
            # Session finality unconfirmed (no governed overseas close
            # rule): retained for diagnosis, never formal PIT.
            quality = "QUARANTINED"
            detail = {**detail, "reason": "unfinalised overseas bar; "
                                          "session close unconfirmed"}
        if quality == "QUARANTINED":
            stats["quarantined"] += 1
        if is_revision:
            stats["revisions"] += 1
        stats["by_evidence"][evidence] = \
            stats["by_evidence"].get(evidence, 0) + 1
        db.add(Quant2EtfDailyVersion(
            etf_security_id=etf_security_id, market=market, etf_code=code,
            trade_date=td, open=r.get("open"), high=r.get("high"),
            low=r.get("low"), close=r.get("close"),
            volume=r.get("volume"), volume_unit=volume_unit,
            amount=r.get("amount"), amount_unit=amount_unit,
            change_pct=r.get("change_pct"), currency=currency,
            adjustment=adjustment, source=source, source_record_id=srid,
            version=_next_version([e.version for e in existing]),
            raw_payload_hash=ph, fetched_at=fetched, available_at=avail,
            available_at_basis=basis, basis_level=level,
            evidence_class=evidence, is_revision=is_revision,
            quality_status=quality, quality_detail=problem,
            collection_run_id=collection_run_id, detail=detail))
        stats["inserted"] += 1
        db.flush()
    db.commit()
    return stats


def _select_etf_date(td: date, rows: list) -> dict:
    """Select one trade_date from PIT-filtered rows of one adjustment
    basis. Cross-source disagreement isolates; no ETF priority is
    registered, so fetched_at/available_at never auto-decides."""
    by_source: dict[str, list] = {}
    for r in rows:
        by_source.setdefault(r.source, []).append(r)
    winners = []
    for source in sorted(by_source):
        items = by_source[source]
        top_avail = max(_aware(r.available_at) for r in items)
        top = [r for r in items if _aware(r.available_at) == top_avail]
        if len({r.raw_payload_hash for r in top}) > 1:
            return {"conflict": {"trade_date": str(td),
                                 "reason": "DATA_SOURCE_CONFLICT",
                                 "detail": "same-time differing versions",
                                 "sources": sorted(by_source)}}
        winners.append(sorted(top, key=lambda r: r.id)[0])
    if len({w.currency for w in winners}) > 1 or \
            len({w.adjustment for w in winners}) > 1:
        return {"conflict": {"trade_date": str(td),
                             "reason": "DATA_SOURCE_CONFLICT",
                             "detail": "currency/adjustment mismatch",
                             "sources": sorted(w.source for w in winners)}}
    detail = bars_agreement_detail(winners) if len(winners) > 1 else {
        "status": "SINGLE_SOURCE", "compared_fields": [],
        "incomparable_fields": [], "conflict_fields": []}
    upstreams = [upstream_of(w.source) for w in winners]
    independent = len({u for u in upstreams if u}) >= 2 and \
        all(u is not None for u in upstreams)
    if len(winners) > 1 and detail["status"] == "CONFLICT":
        return {"conflict": {"trade_date": str(td),
                             "reason": "DATA_SOURCE_CONFLICT",
                             "sources": sorted(w.source for w in winners),
                             "conflict_fields": detail["conflict_fields"]}}
    if len(winners) == 1:
        status = "SINGLE_SOURCE"
    elif not independent:
        status = ("SINGLE_UPSTREAM_MULTIPLE_PROVIDERS"
                  if len({u for u in upstreams if u}) == 1
                  and all(u is not None for u in upstreams)
                  else "INDEPENDENCE_UNVERIFIED")
    else:
        status = detail["status"]
    winners.sort(key=lambda w: (w.source, w.id))
    return {"item": {"row": winners[0],
                     "sources": sorted(w.source for w in winners),
                     "upstreams": sorted({u for u in upstreams if u}),
                     "cross_source_status": status,
                     "cross_source_agreed": status == "FULL_FIELDS_AGREED",
                     "cross_source_partial_agreed":
                         status == "PARTIAL_FIELDS_AGREED",
                     "compared_fields": detail["compared_fields"],
                     "incomparable_fields": detail["incomparable_fields"],
                     "conflict_fields": detail["conflict_fields"]}}


def etf_pit(db: Session, etf_security_id: str, cutoff: datetime, *,
            adjustment: str = "NONE",
            start: date | None = None, end: date | None = None) -> dict:
    """Production PIT selection for one adjustment basis: A/B, valid
    quality, strict available_at < cutoff. Other adjustment bases are
    never substituted; dates in [start, end] with no selected row are
    reported MISSING (with ADJUSTMENT_ONLY when only another basis was
    knowable), never filled from a future version."""
    parse_etf_identity(etf_security_id)
    if adjustment not in ADJUSTMENTS:
        raise ValueError(f"adjustment must be one of {ADJUSTMENTS}")
    cutoff = _aware(cutoff)
    q = select(Quant2EtfDailyVersion).where(
        Quant2EtfDailyVersion.etf_security_id == etf_security_id)
    if start:
        q = q.where(Quant2EtfDailyVersion.trade_date >= start)
    if end:
        q = q.where(Quant2EtfDailyVersion.trade_date <= end)
    by_date: dict[date, list] = {}
    other_basis_dates: set[date] = set()
    for r in db.scalars(q).all():
        if r.quality_status not in VALID_QUALITY \
                or r.basis_level not in ("A", "B"):
            continue
        if r.available_at is None or not _aware(r.available_at) < cutoff:
            continue
        if r.adjustment != adjustment:
            other_basis_dates.add(r.trade_date)
            continue
        by_date.setdefault(r.trade_date, []).append(r)
    items, conflicts = [], []
    for td in sorted(by_date):
        out = _select_etf_date(td, by_date[td])
        if "item" in out:
            items.append(out["item"])
        else:
            conflicts.append(out["conflict"])
    missing = []
    if start is not None and end is not None and end >= start:
        selected = {i["row"].trade_date for i in items}
        conflicted = {date.fromisoformat(c["trade_date"])
                      for c in conflicts}
        cur = start
        while cur <= end:
            if cur not in selected and cur not in conflicted:
                missing.append({
                    "trade_date": str(cur), "status": "MISSING",
                    "reason": "ADJUSTMENT_ONLY" if cur in other_basis_dates
                    else "NO_VERSION_AVAILABLE_BEFORE_CUTOFF"})
            cur += timedelta(days=1)
    return {"etf_security_id": etf_security_id, "adjustment": adjustment,
            "cutoff": cutoff.isoformat(), "items": items,
            "conflicts": conflicts, "missing": missing,
            # UNKNOWN adjustment is diagnostic/raw coverage only, never
            # formal research eligible.
            "research_eligible": bool(items) and not conflicts
            and adjustment != "UNKNOWN",
            "research_blocker": ("ADJUSTMENT_UNKNOWN"
                                 if adjustment == "UNKNOWN" else None)}


# --- 3. premium / discount base ----------------------------------------------
def _finite_decimal(v) -> Decimal | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v))
    except Exception:
        return None
    return d if d.is_finite() else None


def _valid_currency(c) -> str | None:
    if not c or not isinstance(c, str):
        return None
    c = c.strip().upper()
    return c if re.fullmatch(r"[A-Z]{3}", c) and c != "UNKNOWN" else None


def compute_premium(*, premium_kind: str, cutoff: datetime,
                    price: Decimal | None, price_currency: str | None,
                    price_date: date | None,
                    price_available_at: datetime | None,
                    price_adjustment: str = "NONE",
                    price_at: datetime | None = None,
                    nav: Decimal | None, nav_kind: str,
                    nav_currency: str | None, nav_date: date | None,
                    nav_available_at: datetime | None,
                    nav_at: datetime | None = None,
                    price_session: str | None = None,
                    nav_session: str | None = None,
                    iopv_tolerance_seconds: int = 900) -> dict:
    """Pure premium calculation with explicit blockers (R1 hardened).

    Values not knowable strictly before the cutoff (available_at >=
    cutoff, or availability unknown) are CLEARED from the result, not
    merely blocked from the calculation: a future NAV/price never
    appears in any numeric output field. Currencies must be
    independently evidenced on both sides; unknown/missing/mismatched
    currency, missing dates, unknown NAV kind, accumulated NAV,
    adjusted/UNKNOWN price basis and non-finite values all block.
    IOPV additionally requires observation timestamps and a shared
    session, both observations strictly before the cutoff and never
    available before they were observed."""
    if premium_kind not in ("HISTORICAL_NAV", "IOPV"):
        raise ValueError("premium_kind must be HISTORICAL_NAV or IOPV")
    cutoff = _aware(cutoff)
    blockers: list[str] = []

    def _add(b):
        if b not in blockers:
            blockers.append(b)

    price_d, nav_d = _finite_decimal(price), _finite_decimal(nav)
    # R1.1: visibility requires the observation itself to be knowable:
    # observed strictly before cutoff, not available before observed,
    # observation time known (IOPV), and no impossible date/available
    # combination. Otherwise the numeric value is cleared entirely.
    price_time_ok = nav_time_ok = True
    cutoff_date_sh = cutoff.astimezone(SHANGHAI).date()
    for side, obs, avail, obs_date in (
            ("price", price_at, price_available_at, price_date),
            ("nav", nav_at, nav_available_at, nav_date)):
        ok = True
        if premium_kind == "IOPV" and obs is None:
            ok = False
        if obs is not None:
            if not _aware(obs) < cutoff:
                ok = False
                _add("IOPV_FUTURE_OBSERVATION" if premium_kind == "IOPV"
                     else ("FUTURE_PRICE_LEAKAGE" if side == "price"
                           else "FUTURE_NAV_LEAKAGE"))
            if avail is not None and _aware(avail) < _aware(obs):
                ok = False
                _add("IOPV_TIME_MISMATCH" if premium_kind == "IOPV"
                     else f"{side.upper()}_TIME_IMPOSSIBLE")
            if obs_date is not None and _aware(obs).astimezone(
                    SHANGHAI).date() != obs_date:
                ok = False
                _add("IOPV_TIME_MISMATCH" if premium_kind == "IOPV"
                     else f"{side.upper()}_TIME_IMPOSSIBLE")
        if premium_kind == "HISTORICAL_NAV":
            if obs_date is not None and obs_date > cutoff_date_sh:
                ok = False
                _add("FUTURE_PRICE_LEAKAGE" if side == "price"
                     else "FUTURE_NAV_LEAKAGE")
            if obs_date is not None and avail is not None and \
                    _aware(avail) < datetime.combine(
                        obs_date, time(0, 0), tzinfo=SHANGHAI):
                ok = False
                _add(f"{side.upper()}_TIME_IMPOSSIBLE")
        if side == "price":
            price_time_ok = ok
        else:
            nav_time_ok = ok
    price_visible = price_d is not None and price_d > 0 \
        and price_available_at is not None \
        and _aware(price_available_at) < cutoff and price_time_ok
    nav_visible = nav_d is not None and nav_d > 0 \
        and nav_available_at is not None \
        and _aware(nav_available_at) < cutoff and nav_time_ok
    if price is None:
        _add("PRICE_MISSING")
    elif price_d is None or price_d <= 0:
        _add("PRICE_INVALID")
    if price_adjustment == "UNKNOWN":
        _add("ADJUSTMENT_UNKNOWN")
    elif price_adjustment != "NONE":
        _add("ADJUSTED_PRICE_NOT_COMPARABLE")
    if price_available_at is None:
        _add("PRICE_AVAILABILITY_UNKNOWN")
    elif not _aware(price_available_at) < cutoff:
        _add("FUTURE_PRICE_LEAKAGE")
    if price_date is None:
        _add("PRICE_DATE_MISSING")
    if nav is None:
        _add("NAV_MISSING")
    elif nav_d is None or nav_d <= 0:
        _add("NAV_INVALID")
    if nav_kind == "ACCUMULATED_NAV":
        _add("ACCUMULATED_NAV_NOT_COMPARABLE")
    elif premium_kind == "HISTORICAL_NAV" and nav_kind == "IOPV":
        _add("IOPV_NOT_HISTORICAL_NAV")
    elif premium_kind == "IOPV" and nav_kind == "UNIT_NAV":
        _add("NAV_NOT_IOPV")
    elif nav_kind not in ("UNIT_NAV", "IOPV"):
        _add("NAV_KIND_UNKNOWN")
    if nav_available_at is None:
        _add("NAV_AVAILABILITY_UNKNOWN")
    elif not _aware(nav_available_at) < cutoff:
        _add("FUTURE_NAV_LEAKAGE")
    if nav_date is None:
        _add("NAV_DATE_MISSING")
    elif price_date is not None and nav_date != price_date:
        _add("NAV_DATE_MISMATCH")
    p_cur, n_cur = _valid_currency(price_currency), _valid_currency(nav_currency)
    if p_cur is None or n_cur is None:
        _add("CURRENCY_UNKNOWN")
    elif p_cur != n_cur:
        # No FX rate is guessed and no default CNY is assumed.
        _add("CURRENCY_MISMATCH")
    if premium_kind == "IOPV":
        if price_at is None or nav_at is None:
            _add("IOPV_TIME_UNKNOWN")
        else:
            p_at, n_at = _aware(price_at), _aware(nav_at)
            if not p_at < cutoff or not n_at < cutoff:
                _add("IOPV_FUTURE_OBSERVATION")
            if price_available_at is not None \
                    and _aware(price_available_at) < p_at:
                _add("IOPV_TIME_MISMATCH")
            if nav_available_at is not None \
                    and _aware(nav_available_at) < n_at:
                _add("IOPV_TIME_MISMATCH")
            if abs((p_at - n_at).total_seconds()) > iopv_tolerance_seconds:
                _add("IOPV_TIME_MISMATCH")
                price_visible = nav_visible = False
            if p_at.date() != n_at.date() and not (
                    price_session and price_session == nav_session):
                _add("IOPV_TIME_MISMATCH")
                price_visible = nav_visible = False
        if not price_session or not nav_session:
            _add("IOPV_SESSION_UNKNOWN")
            price_visible = nav_visible = False
        elif price_session != nav_session:
            _add("IOPV_SESSION_MISMATCH")
            price_visible = nav_visible = False
    # Final gate (R1.1-P1, inviolable): premium/OK only when BOTH
    # values are visible AND no blocker exists. Any invisible side
    # yields premium=None, status=BLOCKED, that value cleared, with
    # an accurate blocker even if a path above only flipped *_time_ok.
    _need_price_reason = not price_visible and not blockers
    _need_nav_reason = not nav_visible and not blockers
    if _need_price_reason:
        _add("PRICE_TIME_IMPOSSIBLE")
    if _need_nav_reason:
        _add("NAV_TIME_IMPOSSIBLE")
    premium = None
    if price_visible and nav_visible and not blockers:
        premium = price_d / nav_d - Decimal(1)
        if not premium.is_finite():
            premium = None
            _add("NAV_INVALID")
    return {"premium_kind": premium_kind, "premium": premium,
            "status": "OK" if premium is not None else "BLOCKED",
            "blockers": blockers,
            # Invisible/invalid values are cleared, never exposed.
            "price": price_d if price_visible else None,
            "comparable_nav": nav_d if nav_visible else None,
            "nav_kind": nav_kind,
            "price_date": str(price_date) if price_date else None,
            "nav_date": str(nav_date) if nav_date else None,
            "currency": p_cur if p_cur == n_cur else None,
            "price_currency": p_cur, "nav_currency": n_cur,
            "cutoff": cutoff.isoformat()}


def premium_for(db: Session, etf_security_id: str, trade_date: date,
                cutoff: datetime, *,
                premium_kind: str = "HISTORICAL_NAV",
                iopv: dict | None = None) -> dict:
    """Query-service premium for one ETF/date/cutoff (R1 hardened).

    Price: PIT-selected unadjusted close (adjustment NONE only); a bar
    that exists only at/after the cutoff reports FUTURE_PRICE_LEAKAGE
    without exposing its value. NAV identity comes only from an
    evidenced nav_identity_pit link (never the bare code): without it
    the result is BLOCKED/IDENTITY_UNVERIFIED and no NAV value is
    queried or exposed. NAV currency is the link's independently
    evidenced currency, never copied from the price. IOPV has no
    governed intraday source: formal IOPV is always BLOCKED here and an
    external dict can never attach a fake intraday timestamp to a daily
    close."""
    market, code = parse_etf_identity(etf_security_id)
    cutoff = _aware(cutoff)
    pit = etf_pit(db, etf_security_id, cutoff, adjustment="NONE",
                  start=trade_date, end=trade_date)
    price = price_avail = price_currency = None
    price_basis_level = nav_basis_level = None
    extra_blockers: list[str] = []
    if pit["conflicts"]:
        extra_blockers.append("PRICE_CONFLICT")
    elif pit["items"]:
        row = pit["items"][0]["row"]
        price, price_currency = row.close, row.currency
        price_avail = _aware(row.available_at)
        price_basis_level = row.basis_level
    else:
        # Existence only (boolean): the future value is never read out.
        future_price = db.scalar(select(Quant2EtfDailyVersion.id).where(
            Quant2EtfDailyVersion.etf_security_id == etf_security_id,
            Quant2EtfDailyVersion.trade_date == trade_date,
            Quant2EtfDailyVersion.adjustment == "NONE",
            Quant2EtfDailyVersion.quality_status.in_(VALID_QUALITY),
            Quant2EtfDailyVersion.basis_level.in_(("A", "B")),
            Quant2EtfDailyVersion.available_at.is_not(None),
            Quant2EtfDailyVersion.available_at >= cutoff).limit(1))
        if future_price is not None:
            extra_blockers.append("FUTURE_PRICE_LEAKAGE")
    if premium_kind == "IOPV":
        # No governed intraday price/IOPV source exists yet: formal IOPV
        # stays BLOCKED. The iopv argument is deliberately not honoured
        # (a daily close must not masquerade as an intraday price).
        return {"etf_security_id": etf_security_id,
                "trade_date": str(trade_date), "market": market,
                "premium_kind": "IOPV", "premium": None,
                "status": "BLOCKED", "iopv_status": "BLOCKED",
                "blockers": extra_blockers + ["IOPV_NOT_GOVERNED",
                                              "IOPV_SOURCE_MISSING"],
                "price": price if price_avail is not None
                and price_avail < cutoff else None,
                "comparable_nav": None, "nav_kind": "IOPV",
                "price_date": str(trade_date), "nav_date": None,
                "currency": None, "price_currency": price_currency,
                "nav_currency": None, "cutoff": cutoff.isoformat()}
    identity = nav_identity_pit(db, etf_security_id, trade_date, cutoff)
    nav_value = nav_avail = nav_currency = None
    if identity["status"] == "DATA_SOURCE_CONFLICT":
        extra_blockers.append("IDENTITY_CONFLICT")
    elif identity["status"] != "KNOWN":
        extra_blockers.append("IDENTITY_UNVERIFIED")
    else:
        nav_currency = identity.get("nav_currency")
        fund_code = identity["fund_code"]
        nav_detail = nav_pit_detailed(db, fund_code, cutoff,
                                      mode="production")
        if any(c["nav_date"] == str(trade_date)
               for c in nav_detail["conflicts"]):
            extra_blockers.append("NAV_CONFLICT")
        for item in nav_detail["items"]:
            if item["row"].nav_date == trade_date:
                nav_value = item["row"].unit_nav
                nav_avail = _aware(item["row"].available_at)
                nav_basis_level = item["row"].basis_level
                break
        if nav_value is None and "NAV_CONFLICT" not in extra_blockers:
            # Existence only: a NAV disclosed at/after the cutoff is
            # leakage if used; its value is never read into the result.
            future_nav = db.scalar(select(Quant2FundNavVersion.id).where(
                Quant2FundNavVersion.fund_code == fund_code,
                Quant2FundNavVersion.nav_date == trade_date,
                Quant2FundNavVersion.quality_status.in_(VALID_QUALITY),
                Quant2FundNavVersion.basis_level.in_(("A", "B")),
                Quant2FundNavVersion.available_at.is_not(None),
                Quant2FundNavVersion.available_at >= cutoff).limit(1))
            if future_nav is not None:
                extra_blockers.append("FUTURE_NAV_LEAKAGE")
                nav_avail = cutoff  # sentinel: not visible before cutoff
    out = compute_premium(
        premium_kind="HISTORICAL_NAV", cutoff=cutoff, price=price,
        price_currency=price_currency, price_date=trade_date,
        price_available_at=price_avail, price_adjustment="NONE",
        nav=nav_value, nav_kind="UNIT_NAV",
        nav_currency=nav_currency,
        nav_date=trade_date if nav_value is not None else None,
        nav_available_at=nav_avail)
    # When identity is unverified/conflicted no NAV was queried: report
    # NAV_MISSING alongside the identity blocker, and drop the synthetic
    # date/currency blockers that would imply a NAV was examined.
    blockers = list(extra_blockers)
    for b in out["blockers"]:
        if b in blockers:
            continue
        if ("IDENTITY_UNVERIFIED" in extra_blockers
                or "IDENTITY_CONFLICT" in extra_blockers) and b in (
                "NAV_DATE_MISSING", "NAV_AVAILABILITY_UNKNOWN",
                "CURRENCY_UNKNOWN"):
            continue
        blockers.append(b)
    out["blockers"] = blockers
    if extra_blockers:
        out["premium"], out["status"] = None, "BLOCKED"
    if "IDENTITY_UNVERIFIED" in extra_blockers \
            or "IDENTITY_CONFLICT" in extra_blockers:
        out["comparable_nav"] = None
        out["nav_currency"] = None
    out.update(etf_security_id=etf_security_id,
               trade_date=str(trade_date), market=market,
               identity_status=identity["status"],
               fund_code=identity.get("fund_code"),
               price_basis_level=price_basis_level,
               nav_basis_level=nav_basis_level,
               iopv_status=IOPV_GOVERNANCE_STATUS)
    return out


# --- 4. collection probe / coverage ------------------------------------------
def collect_etf(db: Session, provider, etf_security_id: str, *,
                source_kind: str = "akshare_sina",
                start: date | None = None, end: date | None = None,
                limit_recent: int | None = None) -> dict:
    """One low-frequency collection attempt with a recorded run.

    Failure (including upstream rate limiting) is recorded as
    FETCH_FAILED and returned, never retried violently here and never
    faked. limit_recent keeps only the most recent N bars of a
    full-history interface (small-sample probe)."""
    market, code = parse_etf_identity(etf_security_id)
    if source_kind not in SOURCE_INTERFACES:
        raise ValueError(f"unknown source_kind {source_kind}")
    meta = SOURCE_INTERFACES[source_kind]
    # Verified provider markets only: unverified overseas paths are
    # refused before any fetch, and mainland interface data can never
    # be written under an overseas identity.
    if market not in meta["markets"]:
        raise ValueError(
            f"{source_kind} verified markets {meta['markets']} do not "
            f"include {market}; overseas collection refused/isolated")
    if meta["provider"] == "sina":
        provider_code = {"CN_SH": "sh", "CN_SZ": "sz"}[market] + code
    else:
        provider_code = code
    started = datetime.now(timezone.utc)
    run = Quant2EtfCollectionRun(
        etf_security_id=etf_security_id, source=source_kind,
        interface=meta["interface"], provider_code=provider_code,
        adjustment=meta["adjustment"], status="FETCH_FAILED",
        started_at=started, completed_at=started,
        detail={"akshare_library_licence": "personal_research_authorised",
                "upstream_authorisation": meta["upstream_authorisation"],
                "fields": meta["fields"],
                "params": {"symbol": provider_code,
                           "start": str(start) if start else None,
                           "end": str(end) if end else None,
                           "limit_recent": limit_recent}})
    db.add(run)
    db.flush()
    try:
        if meta["provider"] == "sina":
            rows = provider.get_etf_daily_sina(provider_code)
        else:
            bars = provider.get_etf_daily(
                code, start or date(1990, 1, 1), end or date.today())
            rows = [{"trade_date": b.trade_date, "open": b.open,
                     "high": b.high, "low": b.low, "close": b.close,
                     "volume": b.volume, "amount": b.amount_cny,
                     "change_pct": b.change_pct} for b in bars]
    except Exception as e:  # recorded, never faked, no violent retry
        run.error = f"{type(e).__name__}: {e}"[:500]
        run.completed_at = datetime.now(timezone.utc)
        db.commit()
        return {"status": "FETCH_FAILED", "run_id": run.id,
                "error": run.error}
    fetched = datetime.now(timezone.utc)
    raw_count = len(rows)
    raw_hash = hashlib.sha256(json.dumps(
        _canon(rows), sort_keys=True, ensure_ascii=False,
        separators=(",", ":")).encode("utf-8")).hexdigest()
    if start:
        rows = [r for r in rows if r["trade_date"] >= start]
    if end:
        rows = [r for r in rows if r["trade_date"] <= end]
    if limit_recent:
        rows = rows[-limit_recent:]
    # Upstream daily interfaces return today's still-forming bar during
    # the session (probed 2026-12-18 eastmoney). An incomplete bar is
    # never ingested as a final daily bar: mainland rows whose market
    # close has not passed at fetch time are excluded and counted.
    excluded_incomplete = 0
    future_rows = [r for r in rows
                   if r["trade_date"] > fetched.astimezone(
                       timezone.utc).date()]
    if future_rows:
        excluded_incomplete += len(future_rows)
        rows = [r for r in rows if r not in future_rows]
    if market in MAINLAND_MARKETS:
        complete = [r for r in rows
                    if fetched >= market_close_available(r["trade_date"])]
        excluded_incomplete += len(rows) - len(complete)
        rows = complete
    stats = ingest_etf_daily(
        db, etf_security_id, rows, source=source_kind, fetched_at=fetched,
        adjustment=meta["adjustment"], currency=meta["currency"],
        volume_unit=meta["volume_unit"], amount_unit=meta["amount_unit"],
        collection_run_id=run.id)
    run.status = "SUCCESS"
    run.raw_result_count = raw_count
    run.raw_result_hash = raw_hash
    if rows:
        run.range_from = min(r["trade_date"] for r in rows)
        run.range_to = max(r["trade_date"] for r in rows)
    run.completed_at = datetime.now(timezone.utc)
    run.detail = {**run.detail, "ingest": stats,
                  "ingested_rows": len(rows),
                  "excluded_incomplete_rows": excluded_incomplete}
    db.commit()
    return {"status": "SUCCESS", "run_id": run.id, "raw_rows": raw_count,
            "rows": len(rows), "ingest": stats}


def _calendar_reconciliation(db: Session, market: str,
                             collected_dates: set, start: date, end: date,
                             cutoff: datetime) -> dict:
    """Authoritative-calendar reconciliation (D01.2 formal evidence
    only). Missing/conflicted/third-party-only evidence is UNKNOWN,
    never filled from weekdays."""
    cal_market = ETF_CALENDAR_MARKETS.get(market)
    total = (end - start).days + 1 if end >= start else 0
    if cal_market is None or total == 0:
        return {"status": "UNKNOWN", "markets": [],
                "total_calendar_days": total, "evidenced_days": 0,
                "expected_trading_days": 0, "closed_days": 0,
                "unknown_days": total, "missing_count": 0,
                "expected_trading_dates": [],
                "basis": "authoritative_calendar_unavailable"}
    days = {d.trade_date: d for d in pit_query(
        db, market=cal_market, start=start, end=end,
        as_of_cutoff=cutoff, authoritative_only=True)}
    expected, closed, unknown = set(), set(), set()
    cur = start
    while cur <= end:
        d = days.get(cur)
        if d is not None and d.formal_use_allowed:
            (expected if d.is_open else closed).add(cur)
        else:
            unknown.add(cur)
        cur += timedelta(days=1)
    return {"status": "AUTHORITATIVE" if not unknown else "PARTIAL_UNKNOWN",
            "markets": [cal_market], "total_calendar_days": total,
            "evidenced_days": len(expected) + len(closed),
            "expected_trading_days": len(expected),
            "expected_trading_dates": [str(d) for d in sorted(expected)],
            "closed_days": len(closed), "unknown_days": len(unknown),
            "missing_dates": [str(d) for d in sorted(expected
                                                     - collected_dates)][:1000],
            "missing_count": len(expected - collected_dates),
            "collected_on_closed_count": len(collected_dates & closed),
            "collected_on_unknown_count": len(collected_dates & unknown),
            "basis": "d01_2_authoritative_pit_calendar_strict_before_cutoff"}


def coverage_report(db: Session, *, cutoff: datetime | None = None) -> dict:
    """Five coverage bases kept strictly separate per ETF (collected /
    current visible / historical PIT / authoritative calendar /
    cross-source verified), plus mapping-relation coverage. Historical
    PIT counts only A-level ORIGINAL_RULE bars selected at their own
    historical cutoff; B-level backfill is current-visible only."""
    cutoff = _aware(cutoff) if cutoff else datetime.now(timezone.utc)
    etf_ids = sorted({r[0] for r in db.execute(
        select(Quant2EtfDailyVersion.etf_security_id).distinct())} |
        {r[0] for r in db.execute(
            select(Quant2EtfIndexMapping.etf_security_id).distinct())})
    out = []
    for etf_id in etf_ids:
        market, _code = parse_etf_identity(etf_id)
        rows = db.scalars(select(Quant2EtfDailyVersion).where(
            Quant2EtfDailyVersion.etf_security_id == etf_id)).all()
        collected_dates = {r.trade_date for r in rows}
        # Current-visible / cross-source use the NONE basis (the only
        # premium-comparable series); UNKNOWN-adjustment collection is
        # reported separately and never counted as NONE coverage.
        pit = etf_pit(db, etf_id, cutoff, adjustment="NONE")
        qualified_dates = {i["row"].trade_date for i in pit["items"]}
        by_evidence, by_basis, by_quality, by_adjustment = {}, {}, {}, {}
        for r in rows:
            by_evidence[r.evidence_class] = \
                by_evidence.get(r.evidence_class, 0) + 1
            by_basis[r.basis_level] = by_basis.get(r.basis_level, 0) + 1
            by_quality[r.quality_status] = \
                by_quality.get(r.quality_status, 0) + 1
            by_adjustment[r.adjustment] = \
                by_adjustment.get(r.adjustment, 0) + 1
        rows_by_date: dict[date, list] = {}
        for r in rows:
            if r.adjustment == "NONE":
                rows_by_date.setdefault(r.trade_date, []).append(r)
        historical_dates = set()
        for td, day_rows in rows_by_date.items():
            hist_cutoff = market_close_available(td) \
                + timedelta(microseconds=1)
            if hist_cutoff > cutoff:
                continue
            eligible = [r for r in day_rows
                        if r.quality_status in VALID_QUALITY
                        and r.basis_level in ("A", "B")
                        and r.available_at is not None
                        and _aware(r.available_at) < hist_cutoff]
            if not eligible:
                continue
            sel = _select_etf_date(td, eligible)
            if "item" not in sel:
                continue
            w = sel["item"]["row"]
            if w.basis_level == "A" and w.evidence_class == "ORIGINAL_RULE" \
                    and _aware(w.available_at) <= market_close_available(td):
                historical_dates.add(td)
        cross_dates = {i["row"].trade_date for i in pit["items"]
                       if i.get("cross_source_agreed")}
        cross_partial = {i["row"].trade_date for i in pit["items"]
                         if i.get("cross_source_partial_agreed")}
        cal_start = min(collected_dates) if collected_dates else None
        cal_end = max(collected_dates) if collected_dates else None
        calendar = (_calendar_reconciliation(
            db, market, collected_dates, cal_start, cal_end, cutoff)
            if cal_start is not None else {
                "status": "UNKNOWN", "markets": [],
                "total_calendar_days": 0, "evidenced_days": 0,
                "expected_trading_days": 0, "closed_days": 0,
                "unknown_days": 0, "missing_count": 0,
                "expected_trading_dates": [], "basis": "no_collected_range"})

        def _metric(dates, denominator, basis):
            return {"dates": dates, "denominator": denominator,
                    "ratio": (dates / denominator) if denominator else None,
                    "basis": basis}

        expected_set = {date.fromisoformat(d) for d in
                        calendar.get("expected_trading_dates", [])}
        bases = {
            "COLLECTED_COVERAGE": {
                **_metric(len(collected_dates), len(collected_dates),
                          "distinct_collected_trade_dates_all_versions"),
                "rows": len(rows), "by_adjustment": by_adjustment},
            "CURRENT_VISIBLE_COVERAGE": _metric(
                len(qualified_dates), len(collected_dates),
                "production_pit_none_adjustment_at_cutoff_incl_b_backfill"),
            "HISTORICAL_PIT_COVERAGE": {
                **_metric(len(historical_dates), len(qualified_dates),
                          "a_original_rule_selected_at_historical_cutoff"),
                "collected_denominator": len(collected_dates),
                "collected_ratio": (len(historical_dates)
                                    / len(collected_dates)
                                    if collected_dates else None),
                "authoritative_expected_trading_days":
                    calendar["expected_trading_days"],
                "authoritative_numerator":
                    len(historical_dates & expected_set),
                "authoritative_ratio": (
                    len(historical_dates & expected_set)
                    / calendar["expected_trading_days"]
                    if calendar["expected_trading_days"] else None),
                "authoritative_coverage_status": (
                    "UNKNOWN" if not calendar["expected_trading_days"]
                    else "PARTIAL" if calendar["unknown_days"]
                    else "AUTHORITATIVE"),
                "calendar_status": calendar["status"]},
            "AUTHORITATIVE_CALENDAR_COVERAGE": _metric(
                calendar["evidenced_days"], calendar["total_calendar_days"],
                calendar["basis"]),
            "CROSS_SOURCE_VERIFIED_COVERAGE": {
                **_metric(len(cross_dates), len(qualified_dates),
                          "pit_dates_full_field_agreement_independent_upstreams"),
                "partial_field_dates": len(cross_partial),
                "partial_basis": "partial_fields_agreed_not_complete_bar"},
        }
        if qualified_dates and len(cross_dates) == len(qualified_dates):
            cross_validation = "DUAL_SOURCE_VERIFIED"
        elif cross_dates or cross_partial:
            cross_validation = "PARTIAL_DUAL_SOURCE"
        else:
            cross_validation = "INSUFFICIENT_SINGLE_SOURCE"
        mapping = mapping_pit(db, etf_id, cutoff.date(), cutoff)
        out.append({
            "etf_security_id": etf_id, "market": market,
            "collected_rows": len(rows),
            "collected_dates": len(collected_dates),
            "qualified_pit_dates": len(qualified_dates),
            "qualified_from": str(min(qualified_dates))
            if qualified_dates else None,
            "qualified_to": str(max(qualified_dates))
            if qualified_dates else None,
            "sources": sorted({r.source for r in rows}),
            "coverage_bases": bases,
            "historical_pit_dates": len(historical_dates),
            "cross_source_verified_dates": len(cross_dates),
            "cross_validation": cross_validation,
            "calendar_reconciliation": calendar,
            "conflict_dates": len(pit["conflicts"]),
            "by_evidence": by_evidence, "by_basis": by_basis,
            "by_quality": by_quality,
            "mapping_status": mapping["status"],
            "mapping_index_id": mapping.get("index_id"),
            "mapping_relation_type": mapping.get("relation_type"),
        })
    mapping_counts = {}
    for e in out:
        mapping_counts[e["mapping_status"]] = \
            mapping_counts.get(e["mapping_status"], 0) + 1
    return {"cutoff": cutoff.isoformat(), "etfs": out,
            "mapping_status_counts": mapping_counts,
            "gate": "PARTIAL" if out else "BLOCKED"}


# --- 5. C05 tracking census / premium scan / IOPV status ---------------------
# C05 engineering layer over the B02 evidence tables. It adds no new
# evidence and guesses nothing: the census denominator is exactly the
# caller-supplied universe, UNKNOWN/MISSING stay explicit, conflicts
# stay isolated, and IOPV remains BLOCKED until a governed intraday
# source exists (switch state never changes that).
IOPV_GOVERNANCE_STATUS = "BLOCKED"
IOPV_BLOCKERS = ("IOPV_NOT_GOVERNED", "IOPV_SOURCE_MISSING")


def iopv_status() -> dict:
    """Explicit IOPV governance state (C05): no governed intraday
    price/IOPV source is registered, so formal IOPV premium is
    BLOCKED. A daily close must never masquerade as IOPV."""
    return {"iopv_status": IOPV_GOVERNANCE_STATUS,
            "blockers": list(IOPV_BLOCKERS),
            "governed_source": None,
            "note": "no governed intraday IOPV source registered; "
                    "formal IOPV premium stays BLOCKED"}


def _c05_enabled(enabled: bool | None) -> bool:
    if enabled is not None:
        return bool(enabled)
    from app.config import settings
    return bool(settings.quant2_etf_tracking_enabled)


def _c05_universe(etf_security_ids) -> tuple[list[str], list]:
    """Canonical MARKET:CODE identities, deduplicated; case/space
    variants of one ETF are one denominator entry. Invalid entries
    (including non-strings) are listed once, never in denominator."""
    seen: list[str] = []
    invalid: list = []
    invalid_keys: set[str] = set()
    for raw in etf_security_ids or []:
        try:
            market, code = parse_etf_identity(raw)
        except (ValueError, TypeError):
            key = repr(raw)
            if key not in invalid_keys:
                invalid_keys.add(key)
                invalid.append(raw)
        else:
            canonical = f"{market}:{code}"
            if canonical not in seen:
                seen.append(canonical)
    return seen, invalid


def mapping_census(db: Session, etf_security_ids: list[str],
                   query_date: date, cutoff: datetime, *,
                   enabled: bool | None = None) -> dict:
    """PIT mapping census over an explicit universe (C05).

    Denominator = deduplicated caller-supplied identities; invalid
    identities are counted separately and never enter the denominator.
    Each ETF resolves via mapping_pit (evidence only, never name
    inference): KNOWN / UNKNOWN / MISSING / DATA_SOURCE_CONFLICT.
    Switch off -> BLOCKED with no counts fabricated."""
    if not _c05_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_etf_tracking_enabled_is_off"],
                **iopv_status()}
    cutoff = _aware(cutoff)
    seen, invalid = _c05_universe(etf_security_ids)
    items = []
    counts = {"KNOWN": 0, "UNKNOWN": 0, "MISSING": 0,
              "DATA_SOURCE_CONFLICT": 0}
    for etf_id in seen:
        m = mapping_pit(db, etf_id, query_date, cutoff)
        counts[m["status"]] = counts.get(m["status"], 0) + 1
        items.append({"etf_security_id": etf_id, "status": m["status"],
                      "index_id": m.get("index_id"),
                      "relation_type": m.get("relation_type"),
                      "evidence_source": m.get("evidence_source"),
                      "basis_level": m.get("basis_level"),
                      "available_at": m.get("available_at"),
                      "sources": m.get("sources", []),
                      "claims": m.get("claims", [])})
    return {"status": "OK" if seen else "UNKNOWN",
            "denominator_unknown": not seen,
            "query_date": str(query_date),
            "cutoff": cutoff.isoformat(),
            "denominator": len(seen), "invalid_count": len(invalid),
            "invalid": invalid, "counts": counts, "items": items,
            **iopv_status()}


def premium_scan(db: Session, etf_security_ids: list[str],
                 trade_date: date, cutoff: datetime, *,
                 enabled: bool | None = None) -> dict:
    """Historical-NAV premium scan over an explicit universe (C05).

    Every row goes through premium_for (identity evidence, A/B basis
    PIT price+NAV, same currency/date, strict cutoff); blocked rows
    keep premium NULL with blockers. IOPV kind is not offered here:
    it stays BLOCKED via iopv_status. Switch off -> BLOCKED."""
    if not _c05_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_etf_tracking_enabled_is_off"],
                **iopv_status()}
    cutoff = _aware(cutoff)
    seen, invalid = _c05_universe(etf_security_ids)
    items = []
    ok = blocked = 0
    for etf_id in seen:
        out = premium_for(db, etf_id, trade_date, cutoff,
                          premium_kind="HISTORICAL_NAV")
        if out.get("premium") is not None and not out.get("blockers"):
            ok += 1
        else:
            blocked += 1
        items.append({
            "etf_security_id": etf_id, "status": out.get("status"),
            "premium": str(out["premium"])
            if out.get("premium") is not None
            and not out.get("blockers") else None,
            "blockers": out.get("blockers", []),
            "price_basis_level": out.get("price_basis_level"),
            "nav_basis_level": out.get("nav_basis_level"),
            "identity_status": out.get("identity_status"),
            "fund_code": out.get("fund_code")})
    return {"status": "OK" if seen else "UNKNOWN",
            "denominator_unknown": not seen,
            "trade_date": str(trade_date),
            "cutoff": cutoff.isoformat(), "denominator": len(seen),
            "invalid_count": len(invalid), "invalid": invalid,
            "premium_ok": ok, "premium_blocked": blocked,
            "items": items, **iopv_status()}
