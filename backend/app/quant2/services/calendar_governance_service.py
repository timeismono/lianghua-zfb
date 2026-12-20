"""D02-B-C02 authoritative-calendar governance (no new tables).

Layers on D01 calendar_service PIT rows; never redefines R1-R6 owner
decisions (still unruled -> safe defaults), never infers trading status
from weekday/holiday, never upgrades B-level backfill to A, and never
lets a local calendar PASS widen to other markets/years/funds.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (Quant2CalendarAnnouncement,
                        Quant2CalendarSnapshot, Quant2TradingCalendar)
from app.quant2.services import calendar_service as cal

# US venues are distinct markets, never merged into a generic "US".
US_VENUES = {
    "NYSE": {"name": "New York Stock Exchange", "tz": "America/New_York",
             "domains": {"nyse.com", "www.nyse.com"}, "status": "BLOCKED"},
    "NASDAQ": {"name": "Nasdaq Stock Market", "tz": "America/New_York",
               "domains": {"nasdaq.com", "www.nasdaq.com"},
               "status": "BLOCKED"},
}
ALL_VENUES = {**{m: {**v, "status": "REGISTERED"}
                 for m, v in cal.MARKETS.items()}, **US_VENUES}
OFFICIAL_DOMAINS_C02 = {**cal.OFFICIAL_DOMAINS,
                        **{m: v["domains"] for m, v in US_VENUES.items()}}
PARSER_VERSION = "c02-calendar-evidence-v1"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class SourceEvidence:
    market: str
    institution: str
    source_url: str
    notice_no: str | None
    coverage_start: date
    coverage_end: date
    published_at: datetime | None
    published_evidence: str | None
    fetched_at: datetime
    original_sha256: str
    timezone_name: str
    license_note: str
    parser_version: str = PARSER_VERSION
    upstream: str = ""          # declared upstream identity for independence
    revision_of: str | None = None
    budget_reason: str | None = None
    # R1: evidence typing. fetched_at is OUR first observation time;
    # for a dynamic page it is never the original publication time.
    evidence_type: str = "STRUCTURED_TRANSCRIPTION"
    dynamic_page: bool = False
    announcement_id: str | None = None


def validate_source_evidence(ev: SourceEvidence, *,
                             original_bytes: bytes | None = None) -> list[str]:
    """METADATA format validation only (R1): a well-formed hash string
    proves nothing about the original. Authenticity is decided by
    evidence_verdict(), which requires the actual bytes."""
    problems: list[str] = []
    if ev.market not in ALL_VENUES:
        problems.append("unknown_market")
        return problems
    parsed = urlparse(ev.source_url or "")
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or parsed.username or parsed.password \
            or host not in OFFICIAL_DOMAINS_C02[ev.market]:
        problems.append("url_not_exact_official_domain")
    if not ev.institution.strip():
        problems.append("institution_missing")
    if ev.coverage_end < ev.coverage_start:
        problems.append("coverage_range_invalid")
    if not _SHA256.match(ev.original_sha256 or ""):
        problems.append("original_sha256_invalid")
    elif original_bytes is not None and \
            hashlib.sha256(original_bytes).hexdigest() != ev.original_sha256:
        problems.append("original_sha256_mismatch_tampered")
    if ev.published_at is not None and not ev.published_evidence:
        problems.append("published_at_without_evidence")
    if ev.published_at is not None and ev.fetched_at < ev.published_at:
        problems.append("fetched_before_published")
    try:
        ZoneInfo(ev.timezone_name)
    except Exception:
        problems.append("timezone_invalid")
    if not ev.license_note.strip():
        problems.append("license_note_missing")
    if ev.parser_version != PARSER_VERSION:
        problems.append("parser_version_unregistered")
    if ev.evidence_type not in ("ORIGINAL_DOCUMENT",
                                 "STRUCTURED_TRANSCRIPTION"):
        problems.append("evidence_type_unregistered")
    if ev.dynamic_page and ev.published_at is not None and \
            ev.published_evidence and "first_observed" in \
            ev.published_evidence:
        problems.append("dynamic_first_observed_is_not_publication")
    return problems


def evidence_verdict(ev: SourceEvidence, *,
                     original_bytes: bytes | None = None,
                     transcription_bytes: bytes | None = None) -> dict:
    """Separate metadata validation from original authenticity (R1).

    VERIFIED requires metadata-clean evidence AND the actual original
    bytes hashing to original_sha256. A hash string alone, or a
    structured transcription of an official page, never verifies the
    original and never grants formal admission by itself; formal use
    still goes through D01 authority_admission with a registered
    verified source and a reviewed announcement record."""
    problems = validate_source_evidence(ev)
    if original_bytes is not None:
        authenticity = ("ORIGINAL_BYTES_MATCH" if
                        hashlib.sha256(original_bytes).hexdigest()
                        == ev.original_sha256 else
                        "ORIGINAL_BYTES_MISMATCH_TAMPERED")
    elif transcription_bytes is not None:
        authenticity = ("TRANSCRIPTION_HASH_MATCH" if
                        hashlib.sha256(transcription_bytes).hexdigest()
                        == ev.original_sha256 else
                        "TRANSCRIPTION_HASH_MISMATCH")
    else:
        authenticity = "UNVERIFIED_HASH_STRING_ONLY"
    verified = (not problems
                and authenticity == "ORIGINAL_BYTES_MATCH"
                and ev.evidence_type == "ORIGINAL_DOCUMENT")
    admitted, reasons = cal.authority_admission(
        market=ev.market, source_id=None,
        authority_level=cal.AUTHORITY_OFFICIAL_VERIFIED
        if verified else cal.AUTHORITY_UNKNOWN,
        verification_status="VERIFIED" if verified else "PENDING",
        announcement=None, available_at=ev.fetched_at)
    return {"market": ev.market,
            "metadata_problems": problems,
            "metadata_ok": not problems,
            "authenticity": authenticity,
            "evidence_type": ev.evidence_type,
            "verified": verified,
            "formal_admission": admitted,
            "formal_admission_reasons": reasons,
            "first_observed_at": ev.fetched_at.isoformat(),
            "published_at": ev.published_at.isoformat()
            if ev.published_at else None,
            "notice_no": ev.notice_no,
            "announcement_id": ev.announcement_id}


class CollectionBudget:
    """One official notice per exchange per year by default."""

    def __init__(self, per_year: int = 1):
        self.per_year = per_year
        self._used: dict[tuple[str, int], int] = {}

    def claim(self, ev: SourceEvidence) -> None:
        years = range(ev.coverage_start.year, ev.coverage_end.year + 1)
        for y in years:
            used = self._used.get((ev.market, y), 0)
            if used >= self.per_year and not (ev.revision_of
                                              and ev.budget_reason):
                raise ValueError(
                    f"collection budget exceeded {ev.market} {y}: "
                    "revision notice needs revision_of + budget_reason")
        for y in years:
            self._used[(ev.market, y)] = self._used.get((ev.market, y), 0) + 1


def classify_day(pit_day) -> str:
    """Evidence-only classification; missing is UNKNOWN even on weekends
    and makeup-work Saturdays are never assumed trading days."""
    if pit_day is None or pit_day.status != "OK" or pit_day.is_open is None:
        return "UNKNOWN"
    if pit_day.session_type == "HALF_DAY":
        return "HALF_DAY"
    if pit_day.is_open:
        return "SPECIAL_TRADING" if pit_day.trade_date.weekday() >= 5 \
            else "NORMAL_TRADING"
    if pit_day.day_type == "TEMPORARY_CLOSURE":
        return "TEMPORARY_CLOSURE"
    if pit_day.day_type == "WEEKEND":
        return "WEEKEND_CLOSED"
    return "HOLIDAY_CLOSED"


def venue_local_cutoff(market: str, day: date, hour: int = 15) -> datetime:
    """Market-local cutoff with real DST (America/New_York spring/fall)."""
    if market not in ALL_VENUES:
        raise ValueError(f"unknown market {market!r}")
    tz = ZoneInfo(ALL_VENUES[market]["tz"])
    return datetime(day.year, day.month, day.day, hour, tzinfo=tz)


def _source_rows(db: Session, market: str, year: int, source: str,
                 cutoff: datetime) -> dict[date, Quant2TradingCalendar]:
    rows = db.scalars(select(Quant2TradingCalendar).where(
        Quant2TradingCalendar.market == market,
        Quant2TradingCalendar.source == source,
        Quant2TradingCalendar.trade_date >= date(year, 1, 1),
        Quant2TradingCalendar.trade_date <= date(year, 12, 31),
        Quant2TradingCalendar.available_at.is_not(None),
        Quant2TradingCalendar.available_at < cutoff,
        Quant2TradingCalendar.quality_status.in_(cal.VALID_QUALITY),
        Quant2TradingCalendar.verification_status != "REJECTED")).all()
    out: dict[date, Quant2TradingCalendar] = {}
    for r in rows:  # latest visible version per date within the source
        cur = out.get(r.trade_date)
        if cur is None or (cal._as_utc(r.available_at), r.version, r.id) > \
                (cal._as_utc(cur.available_at), cur.version, cur.id):
            out[r.trade_date] = r
    return out


def _source_version_conflicts(db, market, year, source, cutoff):
    """Same source, same available_at instant, differing payload for a
    date: unorderable conflict, never silently picked (R1)."""
    rows = db.scalars(select(Quant2TradingCalendar).where(
        Quant2TradingCalendar.market == market,
        Quant2TradingCalendar.source == source,
        Quant2TradingCalendar.trade_date >= date(year, 1, 1),
        Quant2TradingCalendar.trade_date <= date(year, 12, 31),
        Quant2TradingCalendar.available_at.is_not(None),
        Quant2TradingCalendar.available_at < cutoff,
        Quant2TradingCalendar.quality_status.in_(cal.VALID_QUALITY),
        Quant2TradingCalendar.verification_status != "REJECTED")).all()
    by_date: dict[date, list] = {}
    for r in rows:
        by_date.setdefault(r.trade_date, []).append(r)
    conflicts = set()
    for d, rs in by_date.items():
        latest = max(cal._as_utc(r.available_at) for r in rs)
        top = [r for r in rs if cal._as_utc(r.available_at) == latest]
        payloads = {(r.is_open, r.session_type, r.raw_payload_hash)
                    for r in top}
        if len(top) > 1 and len(payloads) > 1:
            conflicts.add(d)
    return conflicts


def _qualified_official_dates(db, market, rows_by_date):
    """Only dates whose row passes D01 authority_admission with its
    linked announcement count as confirmed official dates (R1).
    Unreviewed official-named rows and third-party rows never count."""
    qualified = {}
    for d, r in rows_by_date.items():
        ann = None
        if r.snapshot_id:
            snap = db.get(Quant2CalendarSnapshot, r.snapshot_id)
            if snap is not None and snap.announcement_id:
                ann = db.get(Quant2CalendarAnnouncement,
                             snap.announcement_id)
        admitted, _reasons = cal.authority_admission(
            market=market, source_id=r.source,
            authority_level=r.authority_level,
            verification_status=r.verification_status,
            announcement=ann, available_at=r.available_at,
            basis_level=r.basis_level)
        if admitted:
            qualified[d] = r
    return qualified


def _calendar_lineage_marked(db, assessment) -> bool:
    from app.models import Quant2SourceLineageVersion
    detail = assessment.get("detail") or {}
    for side in ("left_lineage", "right_lineage"):
        bound = detail.get(side) or {}
        row = db.get(Quant2SourceLineageVersion, bound.get("id")) \
            if bound.get("id") else None
        if row is None or (row.detail or {}).get(
                "calendar_domain") != "TRADING_CALENDAR":
            return False
    return True


def register_calendar_lineage(db, *, provider_id, upstream_source_id,
                              evidenced=False, evidence_ref=None,
                              observed_at=None):
    """Register calendar source lineage through B05 (see domain note
    in dual_source_reconciliation)."""
    from app.quant2.services import cross_source_service as xs
    return xs.register_source_lineage(db, dict(
        provider_id=provider_id, upstream_source_id=upstream_source_id,
        source_family=upstream_source_id, data_domain="UNKNOWN",
        interface=f"{provider_id}_calendar", source_role="OFFICIAL",
        authorization_status="UNVERIFIED", supported_markets=[],
        supported_security_types=[], supported_fields=["is_open"],
        time_precision="DATE", semantic_basis="EXCHANGE_CALENDAR",
        units={},
        independence_status="INDEPENDENT_EVIDENCED" if evidenced
        else "UNKNOWN",
        independence_evidence_ref=evidence_ref if evidenced else None,
        detail={"calendar_domain": "TRADING_CALENDAR"}),
        observed_at=observed_at)


def dual_source_reconciliation(db: Session, *, market: str, year: int,
                               official_source: str, second_source: str,
                               official_upstream: str = "",
                               second_upstream: str = "",
                               as_of_cutoff: datetime) -> dict:
    """Per market-year reconciliation (R1).

    Independence comes ONLY from B05 lineage evidence visible at the
    cutoff (cross_source.independence_assessment, domain
    TRADING_CALENDAR-marked lineage); caller strings are ignored
    and can never manufacture independence. Only authority-admitted
    official dates count as confirmed; unreviewed official-named,
    same-source-alias and same-instant conflicting versions are
    counted separately as unknown, never as confirmed. Confirmed /
    agree / conflict / unknown / missing are distinct buckets."""
    from app.quant2.services import cross_source_service as xs
    cutoff = cal._aware(as_of_cutoff)
    total = (date(year, 12, 31) - date(year, 1, 1)).days + 1
    # B05 lineage domain enum has no TRADING_CALENDAR value and this
    # stage adds no migration: calendar lineage is registered under
    # UNKNOWN with an explicit detail marker, and independence is
    # honoured only when BOTH bound lineage versions carry it.
    assessment = xs.independence_assessment(
        db, official_source, second_source, "UNKNOWN", cutoff)
    independent = assessment.get("status") == "INDEPENDENT_EVIDENCED" \
        and _calendar_lineage_marked(db, assessment)
    official_all = _source_rows(db, market, year, official_source, cutoff)
    second_all = _source_rows(db, market, year, second_source, cutoff) \
        if independent else {}
    off_vconf = _source_version_conflicts(
        db, market, year, official_source, cutoff)
    sec_vconf = _source_version_conflicts(
        db, market, year, second_source, cutoff) if independent else set()
    official = _qualified_official_dates(db, market, official_all)
    for d in off_vconf:
        official.pop(d, None)
    second = {d: r for d, r in second_all.items()
              if d not in sec_vconf}
    agree = conflict = 0
    conflicts = []
    for d in sorted(set(official) & set(second)):
        if (official[d].is_open, official[d].session_type) == \
                (second[d].is_open, second[d].session_type):
            agree += 1
        else:
            conflict += 1
            conflicts.append({"date": d.isoformat(),
                              "official_is_open": official[d].is_open,
                              "second_is_open": second[d].is_open,
                              "official_version": official[d].version,
                              "second_version": second[d].version})
    confirmed_dates = set(official)
    evidenced_dates = set(official_all) | set(second_all)
    unknown_dates = evidenced_dates - confirmed_dates
    missing = total - len(evidenced_dates)
    pit = cal.pit_query(db, market=market, start=date(year, 1, 1),
                        end=date(year, 12, 31), as_of_cutoff=cutoff) \
        if market in cal.MARKETS else []
    return {
        "market": market, "year": year, "natural_days": total,
        "official_confirmed": len(official),
        "second_confirmed": len(second),
        "confirmed": len(confirmed_dates),
        "agree": agree, "conflict": conflict, "conflicts": conflicts,
        "unknown": len(unknown_dates),
        "missing": missing,
        "unqualified_official_dates":
            len(set(official_all) - set(official)),
        "version_conflict_dates":
            sorted(d.isoformat() for d in off_vconf | sec_vconf),
        "evidence_coverage": round(len(confirmed_dates) / total, 6),
        "historical_pit_qualified": sum(1 for d in pit if d.formal_use_allowed),
        "independent_second_source": independent,
        "independence_status": assessment.get("status"),
        "independence_reason": (assessment.get("detail") or {}).get("reason"),
        "caller_upstream_ignored": True,
        "second_source_rejected_reason": None if independent else
        "independence_not_proven_by_lineage_evidence",
        "adjudication_required": conflict > 0,
    }


# --- R1-R6: owner decisions, still unruled; safe defaults only. ---
RULES = {
    "R1": {"product": "otc_fund_cn_a", "default": "BLOCKED",
           "basis": "SSE+SZSE+BSE intersection unproven; BSE unverified"},
    "R2": {"product": "qdii_hk", "default": "BLOCKED",
           "basis": "four-market intersection unproven; manager pauses unknown"},
    "R3": {"product": "hk_fund", "default": "CONDITIONAL",
           "basis": "HKEX open is necessary, not sufficient"},
    "R4": {"product": "bse_stock", "default": "BLOCKED",
           "basis": "BSE official source unverified; third-party not authority"},
    "R5": {"product": "fund_calendar_policy", "default": "DESIGN_ONLY",
           "basis": "policy table needs migration approval"},
    "R6": {"product": "contract_sampling", "default": "NOT_APPROVED",
           "basis": "sampling scope not owner-approved"},
}


def rule_decision(rule: str, *, owner_ruling: str | None = None) -> dict:
    """No ruling on record -> safe default. A ruling string alone never
    upgrades data evidence; it only records the owner's choice."""
    if rule not in RULES:
        raise ValueError(f"unknown rule {rule!r}")
    r = RULES[rule]
    return {"rule": rule, "product": r["product"], "basis": r["basis"],
            "owner_ruling": owner_ruling,
            "status": r["default"] if not owner_ruling else "RULED_PENDING_EVIDENCE",
            "formal_use_allowed": False}


# --- Per-fund calendar & disclosure policy (versioned records). ---
@dataclass(frozen=True)
class FundCalendarPolicy:
    fund_code: str
    version: int
    category: str               # OTC / ETF / QDII / MULTI_MARKET / SPECIAL
    exchanges_required: tuple[str, ...]
    effective_from: date
    effective_to: date | None
    published_at: datetime | None
    available_at: datetime | None   # None = D-level, never PIT-visible
    contract_clause_ref: str | None
    disclosure_cycle: str | None    # never inferred from category
    source: str = ""
    pause_events: tuple = ()        # (start, end, announced_available_at)


POLICY_EVIDENCED_SOURCES = {"fund_contract", "manager_announcement",
                            "custodian_notice"}


def policy_problems(policy: FundCalendarPolicy, *, on: date,
                    as_of_cutoff: datetime) -> list[str]:
    """Every disqualifier, checked at decision time (R1): not yet
    effective, expired, invisible at cutoff, missing formal evidence,
    empty required-market set, or a merely third-party calendar
    source. Callers cannot pre-filter their way around this."""
    cutoff = cal._aware(as_of_cutoff)
    problems = []
    if on < policy.effective_from:
        problems.append("policy_not_yet_effective")
    if policy.effective_to is not None and on > policy.effective_to:
        problems.append("policy_expired")
    if policy.available_at is None:
        problems.append("policy_available_at_unknown")
    elif cal._as_utc(policy.available_at) >= cutoff:
        problems.append("policy_not_visible_at_cutoff")
    if not policy.contract_clause_ref:
        problems.append("policy_formal_evidence_missing")
    if not policy.exchanges_required:
        problems.append("policy_required_markets_empty")
    if any(m not in ALL_VENUES for m in policy.exchanges_required):
        problems.append("policy_required_market_unknown")
    if policy.source not in POLICY_EVIDENCED_SOURCES:
        problems.append("policy_source_not_evidenced")
    return problems


def select_fund_policy(policies, *, fund_code: str, on: date,
                       as_of_cutoff: datetime) -> FundCalendarPolicy | None:
    """PIT version selection with full policy validation (R1):
    strict available_at < cutoff, effective window, formal evidence,
    non-empty evidenced required markets; category alone UNKNOWN."""
    cands = [p for p in policies if p.fund_code == fund_code
             and not policy_problems(p, on=on, as_of_cutoff=as_of_cutoff)]
    if not cands:
        return None
    return max(cands, key=lambda p: (cal._as_utc(p.available_at), p.version))


def fund_open_decision(db: Session, *, policy: FundCalendarPolicy | None,
                       day: date, as_of_cutoff: datetime) -> dict:
    """Fund open day != underlying market day != NAV date != disclosure.
    Without an evidenced policy the answer stays UNKNOWN/BLOCKED."""
    if policy is None:
        return {"status": "UNKNOWN", "is_open": None,
                "reason": "no_evidenced_fund_policy",
                "disclosure_cycle": None}
    problems = policy_problems(policy, on=day, as_of_cutoff=as_of_cutoff)
    if problems:
        # A directly-passed policy is revalidated here; pre-filtering
        # by the caller never substitutes for PIT/evidence checks.
        return {"status": "UNKNOWN", "is_open": None,
                "reason": "policy_not_qualified",
                "policy_problems": problems,
                "disclosure_cycle": None}
    for start, end, avail in policy.pause_events:
        if start <= day <= end and avail is not None \
                and cal._as_utc(avail) < cal._aware(as_of_cutoff):
            return {"status": "PAUSED", "is_open": False,
                    "reason": "manager_pause_evidenced",
                    "disclosure_cycle": policy.disclosure_cycle}
    states = {}
    for m in policy.exchanges_required:
        if m not in cal.MARKETS:
            states[m] = None
            continue
        d = cal.pit_query(db, market=m, start=day, end=day,
                          as_of_cutoff=as_of_cutoff)[0]
        states[m] = d.is_open if d.status == "OK" else None
    if any(v is None for v in states.values()):
        return {"status": "UNKNOWN", "is_open": None,
                "reason": "underlying_calendar_unknown", "markets": states,
                "disclosure_cycle": policy.disclosure_cycle}
    return {"status": "OK", "is_open": all(states.values()),
            "markets": states,
            "disclosure_cycle": policy.disclosure_cycle,
            "policy_version": policy.version}


def coverage_denominator(db: Session, *, market: str, start: date,
                         end: date, as_of_cutoff: datetime) -> dict:
    """B06 denominator: only authoritative PIT days prove the expected
    set. Any UNKNOWN day -> denominator UNKNOWN, no fake PASS."""
    if market not in cal.MARKETS:
        return {"market": market, "denominator_status": "UNKNOWN",
                "expected_open_days": None,
                "reason": "venue_not_registered_or_blocked",
                "global_quality_pass": False,
                "formal_research_gate": "BLOCKED"}
    days = cal.pit_query(db, market=market, start=start, end=end,
                         as_of_cutoff=as_of_cutoff, authoritative_only=True)
    unknown = [d.trade_date.isoformat() for d in days if d.status != "OK"]
    scope = {"market": market, "start": start.isoformat(),
             "end": end.isoformat(),
             "as_of_cutoff": cal._aware(as_of_cutoff).isoformat(),
             "evidence_source": "D01 authority_admission PIT rows "
                                "(authoritative_only)"}
    if unknown:
        return {"market": market, "denominator_status": "UNKNOWN",
                "expected_open_days": None, "unknown_days": unknown,
                "reason": "authoritative_calendar_incomplete",
                "scope": scope, "global_quality_pass": False,
                "formal_research_gate": "BLOCKED"}
    return {"market": market, "denominator_status": "PROVEN",
            "expected_open_days": sum(1 for d in days if d.is_open),
            "expected_keys": [d.trade_date.isoformat()
                              for d in days if d.is_open],
            "scope": scope,
            "partial_denominator_only": True,
            "global_quality_pass": False,
            "formal_research_gate": "BLOCKED"}
