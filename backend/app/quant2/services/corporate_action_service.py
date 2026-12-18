"""D02-B04 corporate actions + adjustment-factor verification.

Frozen A02 rules (same style as B01-B03):
- Identity MARKET:CODE; bare code / UNKNOWN market rejected.
- Announcement != implementation != vendor publication != available.
  Ex-date is an effective date, never an availability time.
  available_at is this version's first-observed time (or an evidenced
  source publication time for a registered official source); a
  historical backfill is B-level first-observed, never backdated to
  the announcement or ex-date. Unknown availability = D, NULL,
  never selected. Strict available_at < cutoff everywhere.
- Append-only versions; identical re-collection idempotent against
  the latest same-source version only (A->B->A retained); revisions
  carry their own available_at, never inherit. Cross-source
  disagreement on the same logical event isolates as
  DATA_SOURCE_CONFLICT with values cleared.
- Unknown components stay NULL, never zero-filled; a numeric check
  with any required component unknown is UNVERIFIED, not assumed.
- Factor verification is seven independent dimensions across three
  scopes (current semantics / current visible / historical PIT).
  Current matching never upgrades historical eligibility. Formal
  research requires every dimension PASS incl. historical
  availability and revision completeness; anything else is BLOCKED
  and Qlib/Chronos must not consume it. A price-ratio reverse
  derivation is a check, never a raw factor.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (Quant2CorporateActionVersion,
                        Quant2FactorVerificationEvidence,
                        Quant2StockAdjustFactor, Quant2StockCollectionRun)
from app.quant2.services.calendar_service import encode_source_record_id
from app.quant2.services.fund_foundation_service import _hash
from app.quant2.services.stock_adjustment_service import (
    MAINLAND_MARKETS, VALID_QUALITY, _aware, _finite, _next_version,
    parse_stock_identity)

SHANGHAI = ZoneInfo("Asia/Shanghai")
EVENT_TYPES = ("CASH_DIVIDEND", "STOCK_DIVIDEND", "CAPITALIZATION",
               "STOCK_SPLIT", "REVERSE_SPLIT", "RIGHTS_ISSUE",
               "COMBINED", "UNKNOWN")
EVENT_STATUSES = ("PLANNED", "ANNOUNCED", "IMPLEMENTED", "CANCELLED",
                  "UNKNOWN")
CASH_UNITS = ("CNY_PER_10_SHARES", "CNY_PER_SHARE", "UNKNOWN")
RATIO_UNITS = ("PER_10_SHARES", "PER_SHARE", "UNKNOWN")
TIME_PRECISIONS = ("DATETIME", "DATE", "UNKNOWN")
EVIDENCE_GRADES = ("OFFICIAL_ANNOUNCEMENT", "EXCHANGE_OFFICIAL",
                   "SECONDARY_AGGREGATOR", "UNKNOWN")
TIMELY_WINDOW_DAYS = 2
SAMPLE_ALLOWLIST = ("CN_SH:600519", "CN_SZ:000001", "CN_SZ:300750")
DEFAULT_TOLERANCE = Decimal("0.000001")

# Probe 2026-12-18 (akshare 1.20.81): see D02-B04-DATA-SOURCE-EVIDENCE.
# cninfo via akshare is a secondary aggregator view of cninfo data,
# NOT the official announcement original; grade stays secondary and
# source-authenticity dimension cannot PASS from it alone.
SOURCE_INTERFACES = {
    "akshare_cninfo_dividend": {
        "interface": "stock_dividend_cninfo", "provider": "cninfo",
        "markets": ("CN_SH", "CN_SZ"), "cash_unit": "CNY_PER_10_SHARES",
        "ratio_unit": "PER_10_SHARES", "evidence_grade":
        "SECONDARY_AGGREGATOR", "announcement_semantics":
        "IMPLEMENTATION_ANNOUNCEMENT_DATE", "time_precision": "DATE",
        "upstream_authorisation": "UNVERIFIED"},
    "akshare_sina_dividend": {
        "interface": "stock_history_dividend_detail:indicator=分红",
        "provider": "sina", "markets": ("CN_SH", "CN_SZ"),
        "cash_unit": "CNY_PER_10_SHARES", "ratio_unit": "PER_10_SHARES",
        "evidence_grade": "SECONDARY_AGGREGATOR",
        "announcement_semantics": "ANNOUNCEMENT_DATE_UNSPECIFIED_STAGE",
        "time_precision": "DATE", "upstream_authorisation": "UNVERIFIED"},
    "akshare_em_fhps": {
        "interface": "stock_fhps_detail_em", "provider": "em",
        "markets": ("CN_SH", "CN_SZ"), "cash_unit": "CNY_PER_10_SHARES",
        "ratio_unit": "PER_10_SHARES", "evidence_grade":
        "SECONDARY_AGGREGATOR", "announcement_semantics":
        "PLAN_AND_LATEST_ANNOUNCEMENT_DATES", "time_precision": "DATE",
        "upstream_authorisation": "UNVERIFIED"},
}


def classify_event(row: dict) -> str:
    """Eight-type classification from KNOWN components only. A known
    positive component counts; unknown (None) never counts as zero
    and never as present. Explicit event_type wins if registered."""
    explicit = row.get("event_type")
    if explicit:
        if explicit not in EVENT_TYPES:
            raise ValueError(f"event_type must be one of {EVENT_TYPES}")
        return explicit
    cash = _finite(row.get("cash_amount"))
    bonus = _finite(row.get("bonus_ratio"))
    cap = _finite(row.get("capitalization_ratio"))
    split = _finite(row.get("split_ratio"))
    rights = _finite(row.get("rights_ratio"))
    present = []
    if cash is not None and cash > 0:
        present.append("CASH_DIVIDEND")
    if bonus is not None and bonus > 0:
        present.append("STOCK_DIVIDEND")
    if cap is not None and cap > 0:
        present.append("CAPITALIZATION")
    if split is not None and split > 0:
        present.append("STOCK_SPLIT")
    if split is not None and split < 0:
        present.append("REVERSE_SPLIT")
    if rights is not None and rights > 0:
        present.append("RIGHTS_ISSUE")
    if not present:
        return "UNKNOWN"
    if len(present) > 1:
        return "COMBINED"
    return present[0]


def event_record_id(security_id, row: dict) -> str:
    """Logical identity: security + ex-date (else announcement date)
    + subtype. Payload never enters the identity, so a revision
    cannot masquerade as a new event; two same-ex-date events with
    distinct subtypes (annual + special) stay distinct."""
    anchor = row.get("ex_date") or row.get("announcement_date")
    if anchor is None:
        raise ValueError("corporate action needs ex_date or "
                         "announcement_date for logical identity")
    return encode_source_record_id(
        ["corp_action", security_id, anchor.isoformat(),
         row.get("event_subtype") or ""])


def _payload(security_id, row, event_type):
    keys = ("event_subtype", "event_status", "announcement_date",
            "record_date", "ex_date", "implementation_date",
            "payment_date", "cash_amount", "cash_unit",
            "cash_currency", "bonus_ratio", "capitalization_ratio",
            "split_ratio", "rights_ratio", "rights_price",
            "ratio_unit", "announcement_evidence_ref")
    payload = {"security_id": security_id, "event_type": event_type,
               **{k: row.get(k) for k in keys}}
    precision = (row.get("detail") or {}).get("reported_precision") \
        if isinstance(row.get("detail"), dict) else None
    if precision:
        # Precision evidence is part of the versioned claim.
        payload["reported_precision"] = precision
    return payload


def ingest_corporate_actions(db: Session, security_id: str,
                             rows: list[dict], *, source: str,
                             fetched_at: datetime | None,
                             collection_run_id: str | None = None) -> dict:
    """Append-only ingest. available_at = first observed (fetched);
    announcement/ex dates never backdate it. Timely observation
    (fetched within window after announcement and by ex+window,
    mainland) is A/ORIGINAL_RULE; historical backfill B; revision
    own time; no observation evidence D/NULL quarantined."""
    market, code = parse_stock_identity(security_id)
    meta = SOURCE_INTERFACES.get(source)
    if meta is not None and market not in meta["markets"]:
        raise ValueError(
            f"provider {source} verified markets {meta['markets']} "
            f"do not include {market}; refused")
    fetched = _aware(fetched_at) if fetched_at else None
    stats = {"inserted": 0, "duplicates": 0, "revisions": 0,
             "quarantined": 0, "invalid": 0, "by_evidence": {}}
    for r in rows:
        event_type = classify_event(r)
        status = r.get("event_status") or "UNKNOWN"
        if status not in EVENT_STATUSES:
            raise ValueError(f"event_status must be one of "
                             f"{EVENT_STATUSES}")
        cash_unit = r.get("cash_unit") or (
            meta["cash_unit"] if meta else "UNKNOWN")
        ratio_unit = r.get("ratio_unit") or (
            meta["ratio_unit"] if meta else "UNKNOWN")
        if cash_unit not in CASH_UNITS or ratio_unit not in RATIO_UNITS:
            raise ValueError("cash_unit/ratio_unit not registered")
        row = {**r, "cash_unit": cash_unit, "ratio_unit": ratio_unit,
               "cash_currency": r.get("cash_currency") or (
                   "CNY" if cash_unit.startswith("CNY") else "UNKNOWN"),
               "event_status": status}
        problem = None
        for k in ("cash_amount", "bonus_ratio", "capitalization_ratio",
                  "rights_ratio", "rights_price"):
            if row.get(k) is not None and _finite(row[k]) is None:
                problem = f"non-finite {k}"
        cash = _finite(row.get("cash_amount"))
        if cash is not None and cash < 0:
            problem = "negative cash_amount"
            row["cash_amount"] = None
        if (row.get("record_date") and row.get("ex_date")
                and row["record_date"] > row["ex_date"]):
            problem = "record_date after ex_date"
        ph = _hash(_payload(security_id, row, event_type))
        srid = event_record_id(security_id, row)
        # Logical identity for revision/duplicate detection (R3,
        # same policy as cross-source _events_visible): a trusted
        # explicit detail.logical_event_id takes precedence and
        # different explicit ids are different events, never
        # matched against each other. Without an explicit id the
        # B04 source_record_id is the identity. announcement_date
        # + event_subtype is a weak similarity only: same
        # announcement date, event type and subtype never prove a
        # revision relation, so they no longer match versions (an
        # ex-date revision A->B->A must carry an explicit
        # logical_event_id or other auditable revision basis, or
        # it stays an independent, identity-uncertain record).
        # Unidentified rows join an explicit identity only when
        # exactly one explicit id carries their source_record_id;
        # with two or more they must not bridge distinct events.
        detail_in = r.get("detail") if isinstance(
            r.get("detail"), dict) else {}
        logical_id = detail_in.get("logical_event_id")
        if "logical_event_id" in detail_in and not (
                isinstance(logical_id, str)
                and logical_id.strip()):
            raise ValueError(
                "logical_event_id must be a non-empty string")
        ann_key = row.get("announcement_date")
        subtype_key = row.get("event_subtype")
        all_existing = db.scalars(
            select(Quant2CorporateActionVersion).where(
                Quant2CorporateActionVersion.security_id
                == security_id,
                Quant2CorporateActionVersion.source
                == source)).all()

        def _explicit(e):
            e_detail = e.detail if isinstance(e.detail, dict) \
                else {}
            value = e_detail.get("logical_event_id")
            return value if isinstance(value, str) \
                and value.strip() else None

        srid_explicit_ids = {_explicit(e) for e in all_existing
                             if e.source_record_id == srid
                             and _explicit(e)}
        identity_uncertainty = None
        if logical_id:
            existing = [e for e in all_existing
                        if _explicit(e) == logical_id]
            if srid_explicit_ids <= {logical_id}:
                # Earlier unidentified versions of this event.
                existing += [e for e in all_existing
                             if e.source_record_id == srid
                             and not _explicit(e)]
        elif len(srid_explicit_ids) == 1:
            only_id = next(iter(srid_explicit_ids))
            existing = [e for e in all_existing
                        if _explicit(e) == only_id
                        or (e.source_record_id == srid
                            and not _explicit(e))]
        else:
            existing = [e for e in all_existing
                        if e.source_record_id == srid
                        and not _explicit(e)]
            if len(srid_explicit_ids) > 1:
                identity_uncertainty = (
                    "UNIDENTIFIED_BRIDGE_BETWEEN_EXPLICIT_IDS")
        if identity_uncertainty is None and not logical_id \
                and ann_key is not None and subtype_key:
            # Weak-key collision with a record this row cannot be
            # proven identical to or distinct from: keep it
            # independent and mark the identity uncertain.
            matched_ids = {e.id for e in existing}
            if any(e.id not in matched_ids
                   and e.announcement_date == ann_key
                   and e.event_subtype == subtype_key
                   for e in all_existing):
                identity_uncertainty = "WEAK_IDENTITY_AMBIGUITY"
        existing.sort(key=lambda e: (
            _aware(e.available_at) if e.available_at else
            _aware(e.observed_at) if e.observed_at else
            datetime.min.replace(tzinfo=timezone.utc),
            str(e.created_at or ""), e.id))
        latest = existing[-1] if existing else None
        if latest is not None and latest.raw_payload_hash == ph:
            stats["duplicates"] += 1
            continue
        is_revision = latest is not None
        published = (_aware(r["source_published_at"])
                     if r.get("source_published_at") else None)
        precision = r.get("time_precision") or (
            meta["time_precision"] if meta else "UNKNOWN")
        if precision not in TIME_PRECISIONS:
            raise ValueError("time_precision not registered")
        grade = r.get("evidence_grade") or (
            meta["evidence_grade"] if meta else "UNKNOWN")
        if grade not in EVIDENCE_GRADES:
            raise ValueError("evidence_grade not registered")
        ann = row.get("announcement_date")
        ex = row.get("ex_date")
        fetched_date = (fetched.astimezone(SHANGHAI).date()
                        if fetched else None)
        if fetched is None or source in ("", "unknown"):
            evidence, basis, level, avail, quality = (
                "D_UNKNOWN", "UNKNOWN", "D", None, "QUARANTINED")
            detail = {"reason": "no source/observation-time evidence"}
        elif is_revision:
            evidence, basis, level, avail, quality = (
                "REVISION", "REVISION_FIRST_OBSERVED", "A", fetched,
                "WARNING")
            detail = {"reason": "changed event payload; own available_at"}
        elif (market in MAINLAND_MARKETS and ann is not None
                and ann <= fetched_date
                <= ann + timedelta(days=TIMELY_WINDOW_DAYS)):
            evidence, basis, level, avail, quality = (
                "ORIGINAL_RULE", "FIRST_OBSERVED", "A", fetched, "PASS")
            detail = {"stability_evidence": "timely_observation",
                      "announcement_is_not_available_at": True}
        else:
            evidence, basis, level, avail, quality = (
                "BACKFILL_UNVERIFIED", "BACKFILL_FIRST_OBSERVED", "B",
                fetched, "WARNING")
            detail = {"reason": "historical event backfill; original "
                                "vs pre-observation revision "
                                "indistinguishable; announcement/ex "
                                "dates never backdate availability"}
        if problem:
            quality = "INVALID"
            stats["invalid"] += 1
        if quality == "QUARANTINED":
            stats["quarantined"] += 1
        if is_revision:
            stats["revisions"] += 1
        stats["by_evidence"][evidence] = \
            stats["by_evidence"].get(evidence, 0) + 1
        db.add(Quant2CorporateActionVersion(
            security_id=security_id, market=market, code=code,
            event_type=event_type,
            event_subtype=row.get("event_subtype"),
            event_status=status, announcement_date=ann,
            announcement_at=(_aware(r["announcement_at"])
                             if r.get("announcement_at") else None),
            record_date=row.get("record_date"), ex_date=ex,
            implementation_date=row.get("implementation_date"),
            payment_date=row.get("payment_date"),
            cash_amount=_finite(row.get("cash_amount")),
            cash_unit=cash_unit, cash_currency=row["cash_currency"],
            bonus_ratio=_finite(row.get("bonus_ratio")),
            capitalization_ratio=_finite(
                row.get("capitalization_ratio")),
            split_ratio=_finite(row.get("split_ratio")),
            rights_ratio=_finite(row.get("rights_ratio")),
            rights_price=_finite(row.get("rights_price")),
            ratio_unit=ratio_unit, source=source,
            source_record_id=srid,
            announcement_evidence_ref=row.get(
                "announcement_evidence_ref"),
            evidence_grade=grade, source_published_at=published,
            observed_at=fetched, available_at=avail,
            available_at_basis=basis, basis_level=level,
            time_precision=precision, evidence_class=evidence,
            is_revision=is_revision,
            verification_status=("QUARANTINED" if problem
                                 else "UNVERIFIED"),
            quality_status=quality, quality_detail=problem,
            version=_next_version([e.version for e in existing]),
            raw_payload_hash=ph, collection_run_id=collection_run_id,
            detail={**detail, **(r.get("detail") or {}),
                    **({"identity_uncertainty":
                        identity_uncertainty}
                       if identity_uncertainty else {})}))
        stats["inserted"] += 1
        db.flush()
    db.commit()
    return stats


def _visible(r, cutoff) -> bool:
    return (r.available_at is not None
            and _aware(r.available_at) < cutoff
            and r.quality_status in VALID_QUALITY
            and r.basis_level in ("A", "B"))


def _components(r) -> dict:
    return {"event_type": r.event_type,
            "cash_amount": r.cash_amount, "cash_unit": r.cash_unit,
            "bonus_ratio": r.bonus_ratio,
            "capitalization_ratio": r.capitalization_ratio,
            "split_ratio": r.split_ratio,
            "rights_ratio": r.rights_ratio,
            "rights_price": r.rights_price,
            "ratio_unit": r.ratio_unit, "ex_date": r.ex_date,
            "record_date": r.record_date,
            "announcement_date": r.announcement_date}


def events_pit(db: Session, security_id: str, cutoff: datetime, *,
               ex_from: date | None = None,
               ex_to: date | None = None) -> dict:
    """Events knowable strictly before cutoff. Per logical event and
    source the latest available version wins; cross-source component
    disagreement isolates the event (values cleared). D/unknown
    availability never selected; future announcements/revisions
    never change an old cutoff."""
    parse_stock_identity(security_id)
    cutoff = _aware(cutoff)
    rows = db.scalars(select(Quant2CorporateActionVersion).where(
        Quant2CorporateActionVersion.security_id == security_id)).all()
    by_key: dict[str, list] = {}
    for r in rows:
        if not _visible(r, cutoff):
            continue
        if ex_from and (r.ex_date is None or r.ex_date < ex_from):
            continue
        if ex_to and (r.ex_date is None or r.ex_date > ex_to):
            continue
        # logical key without source: anchor+subtype portion
        key = r.source_record_id
        by_key.setdefault(key, []).append(r)
    items, conflicts = [], []
    for key in sorted(by_key):
        by_source: dict[str, list] = {}
        for r in by_key[key]:
            by_source.setdefault(r.source, []).append(r)
        winners = []
        conflict = None
        for source in sorted(by_source):
            items_s = by_source[source]
            top_avail = max(_aware(x.available_at) for x in items_s)
            top = [x for x in items_s
                   if _aware(x.available_at) == top_avail]
            if len({x.raw_payload_hash for x in top}) > 1:
                conflict = "same-time differing versions"
                break
            winners.append(sorted(top, key=lambda x: x.id)[0])
        if conflict is None and len(winners) > 1:
            comps = [_components(w) for w in winners]
            if any(c != comps[0] for c in comps[1:]):
                conflict = "cross-source component disagreement"
        if conflict:
            conflicts.append({
                "source_record_id": key,
                "reason": "DATA_SOURCE_CONFLICT", "detail": conflict,
                "sources": sorted(by_source),
                "ex_date": str(winners[0].ex_date)
                if winners and winners[0].ex_date else None})
            continue
        w = sorted(winners, key=lambda x: (x.source, x.id))[0]
        items.append({"row": w,
                      "sources": sorted(x.source for x in winners),
                      "cross_source_status":
                      "AGREED" if len(winners) > 1 else "SINGLE_SOURCE"})
    items.sort(key=lambda i: (i["row"].ex_date or date.min,
                              i["row"].source_record_id))
    return {"security_id": security_id, "cutoff": cutoff.isoformat(),
            "items": items, "conflicts": conflicts,
            "formal_research_eligible": False,
            "formal_blocker": "CORPORATE_ACTION_UNVERIFIED"}


def event_versions(db: Session, security_id: str) -> list:
    parse_stock_identity(security_id)
    return db.scalars(select(Quant2CorporateActionVersion).where(
        Quant2CorporateActionVersion.security_id == security_id)
        .order_by(Quant2CorporateActionVersion.created_at,
                  Quant2CorporateActionVersion.id)).all()


# --- numeric reference-price check -------------------------------------------
def theoretical_ref_price(prev_close, *, cash_per_share=None,
                          share_ratio=None, rights_ratio=None,
                          rights_price=None) -> dict:
    """Exchange ex-rights reference price (auxiliary check only):
    P_ref = (P_prev - D + K*Q) / (1 + R + Q), where D cash/share,
    R bonus+capitalization+split shares per share, Q rights shares
    per share at price K. Any required component unknown -> BLOCKED
    (never zero-filled); result never overwrites a vendor factor."""
    p = _finite(prev_close)
    if p is None or p <= 0:
        return {"status": "BLOCKED", "blocker": "PREV_CLOSE_INVALID",
                "ref_price": None, "factor_ratio": None}
    vals = {}
    for name, v in (("cash_per_share", cash_per_share),
                    ("share_ratio", share_ratio),
                    ("rights_ratio", rights_ratio),
                    ("rights_price", rights_price)):
        vals[name] = _finite(v) if v is not None else None
        if v is not None and vals[name] is None:
            return {"status": "BLOCKED",
                    "blocker": f"{name.upper()}_NON_FINITE",
                    "ref_price": None, "factor_ratio": None}
    if vals["cash_per_share"] is None or vals["share_ratio"] is None:
        return {"status": "BLOCKED",
                "blocker": "COMPONENT_UNKNOWN_NOT_ZERO_FILLED",
                "ref_price": None, "factor_ratio": None}
    q = vals["rights_ratio"]
    k = vals["rights_price"]
    if (q is None) != (k is None):
        return {"status": "BLOCKED",
                "blocker": "RIGHTS_RATIO_PRICE_PAIR_INCOMPLETE",
                "ref_price": None, "factor_ratio": None}
    if q is not None and (q < 0 or k <= 0):
        return {"status": "BLOCKED", "blocker": "RIGHTS_TERMS_INVALID",
                "ref_price": None, "factor_ratio": None}
    numerator = p - vals["cash_per_share"] + (k * q if q else Decimal(0))
    denominator = 1 + vals["share_ratio"] + (q or Decimal(0))
    if numerator <= 0 or denominator <= 0:
        return {"status": "BLOCKED",
                "blocker": "NON_POSITIVE_REFERENCE_PRICE",
                "ref_price": None, "factor_ratio": None}
    ref = numerator / denominator
    return {"status": "OK", "blocker": None, "ref_price": ref,
            "factor_ratio": p / ref}


def _per_share(amount, unit):
    """Normalize per-10-shares to per-share; unknown unit -> None."""
    v = _finite(amount)
    if v is None:
        return None
    if unit in ("CNY_PER_10_SHARES", "PER_10_SHARES"):
        return v / Decimal(10)
    if unit in ("CNY_PER_SHARE", "PER_SHARE"):
        return v
    return None


def _aggregate_events(rows: list) -> dict:
    """Aggregate same-ex-date events (e.g. annual + special). Any
    unknown required component poisons the aggregate (no zero-fill),
    except a component explicitly known-zero in every event."""
    cash = Decimal(0)
    share = Decimal(0)
    rights_q = Decimal(0)
    rights_kq = Decimal(0)
    unknown = []
    for r in rows:
        c = _per_share(r.cash_amount, r.cash_unit) \
            if r.cash_amount is not None else None
        if c is None:
            unknown.append("cash")
        else:
            cash += c
        parts = []
        for v in (r.bonus_ratio, r.capitalization_ratio, r.split_ratio):
            parts.append(_per_share(v, r.ratio_unit)
                         if v is not None else None)
        if any(p is None for p in parts):
            unknown.append("share_ratio")
        else:
            share += sum(parts, Decimal(0))
        if r.rights_ratio is None and r.rights_price is None:
            pass  # rights absence must be explicit via type/status
            if r.event_type in ("RIGHTS_ISSUE", "COMBINED", "UNKNOWN"):
                unknown.append("rights")
        else:
            q = _per_share(r.rights_ratio, r.ratio_unit) \
                if r.rights_ratio is not None else None
            k = _finite(r.rights_price)
            if q is None or k is None:
                unknown.append("rights")
            else:
                rights_q += q
                rights_kq += k * q
    return {"cash_per_share": None if "cash" in unknown else cash,
            "share_ratio": None if "share_ratio" in unknown else share,
            "rights_ratio": (None if "rights" in unknown
                             else rights_q),
            "rights_price": (rights_kq / rights_q
                             if rights_q > 0 and "rights" not in unknown
                             else None),
            "unknown": sorted(set(unknown))}


def verify_factor_step(db: Session, security_id: str,
                       effective_date: date, cutoff: datetime, *,
                       prev_close=None, prev_close_date: date | None = None,
                       tolerance: Decimal = DEFAULT_TOLERANCE,
                       persist: bool = True) -> dict:
    """Seven-dimension verification of one factor step as visible at
    cutoff. Binds factor/event versions + hashes; appends evidence.
    Historical-PIT scope additionally requires A-level timely
    availability of factor AND events AND official-source
    authenticity AND revision completeness -- backfill evidence can
    pass current semantics yet stays BLOCKED historically."""
    market, code = parse_stock_identity(security_id)
    cutoff = _aware(cutoff)
    tol = _finite(tolerance)
    if tol is None or tol < 0:
        raise ValueError("tolerance must be a non-negative number")
    factors = [r for r in db.scalars(select(Quant2StockAdjustFactor)
               .where(Quant2StockAdjustFactor.security_id
                      == security_id)).all()
               if _visible(r, cutoff)
               and r.effective_date <= effective_date]
    at = [r for r in factors if r.effective_date == effective_date]
    before = [r for r in factors if r.effective_date < effective_date]
    factor = None
    prev_factor = None
    conflict = False
    for cand in (at, before):
        if not cand:
            continue
        latest_eff = max(r.effective_date for r in cand)
        top = [r for r in cand if r.effective_date == latest_eff]
        by_source: dict[str, list] = {}
        for r in top:
            by_source.setdefault(r.source, []).append(r)
        winners = []
        for source in sorted(by_source):
            items_s = by_source[source]
            top_avail = max(_aware(x.available_at) for x in items_s)
            tt = [x for x in items_s
                  if _aware(x.available_at) == top_avail]
            if len({x.raw_payload_hash for x in tt}) > 1:
                conflict = True
            winners.append(sorted(tt, key=lambda x: x.id)[0])
        vals = {_finite(w.factor) for w in winners}
        if len(vals) > 1 and max(vals) - min(vals) > Decimal("0.0000001"):
            conflict = True
        chosen = sorted(winners, key=lambda x: (x.source, x.id))[0]
        if cand is at:
            factor = chosen
        else:
            prev_factor = chosen
    pit = events_pit(db, security_id, cutoff)
    events = [i["row"] for i in pit["items"]
              if i["row"].ex_date == effective_date]
    event_conflict = any(c["ex_date"] == str(effective_date)
                         for c in pit["conflicts"])
    dims = {}
    detail = {"factor_source": factor.source if factor else None,
              "event_sources": sorted({e.source for e in events}),
              "event_types": [e.event_type for e in events]}
    # 1 convention
    if factor is None:
        dims["convention"] = "UNKNOWN"
        detail["convention_reason"] = "no factor version visible"
    elif factor.factor_convention == "CUMULATIVE":
        dims["convention"] = "PASS"
    else:
        dims["convention"] = "FAIL"
        detail["convention_reason"] = "convention not CUMULATIVE"
    # 2 effective date
    if factor is None or not events:
        dims["effective_date"] = "UNKNOWN"
    elif all(e.ex_date == factor.effective_date for e in events):
        dims["effective_date"] = "PASS"
    else:
        dims["effective_date"] = "FAIL"
    # 3 event mapping
    if conflict or event_conflict:
        dims["event_mapping"] = "FAIL"
        detail["mapping_reason"] = "DATA_SOURCE_CONFLICT"
    elif factor is not None and events and all(
            e.event_status == "IMPLEMENTED" for e in events):
        dims["event_mapping"] = "PASS"
    elif events:
        dims["event_mapping"] = "UNKNOWN"
        detail["mapping_reason"] = "event status not IMPLEMENTED"
    else:
        dims["event_mapping"] = "UNKNOWN"
        detail["mapping_reason"] = "no event on factor effective date"
    # 4 numeric
    agg = _aggregate_events(events) if events else {
        "cash_per_share": None, "share_ratio": None,
        "rights_ratio": None, "rights_price": None,
        "unknown": ["no_events"]}
    detail["aggregate"] = {k: (str(v) if isinstance(v, Decimal) else v)
                           for k, v in agg.items()}
    theo = theoretical_ref_price(
        prev_close, cash_per_share=agg["cash_per_share"],
        share_ratio=agg["share_ratio"],
        rights_ratio=(agg["rights_ratio"]
                      if agg["rights_ratio"] else None),
        rights_price=agg["rights_price"])
    observed_ratio = None
    if (factor is not None and prev_factor is not None
            and _finite(factor.factor) and _finite(prev_factor.factor)):
        observed_ratio = _finite(factor.factor) / \
            _finite(prev_factor.factor)
    rel_diff = None
    if theo["status"] != "OK" or observed_ratio is None:
        dims["numeric"] = "UNKNOWN"
        detail["numeric_reason"] = theo.get("blocker") or \
            "factor step not observable (missing prev factor)"
    else:
        rel_diff = abs(observed_ratio - theo["factor_ratio"]) / \
            theo["factor_ratio"]
        # direction: cash/share issue must raise cumulative factor
        expected_up = theo["factor_ratio"] > 1
        if expected_up and observed_ratio <= 1:
            dims["numeric"] = "FAIL"
            detail["numeric_reason"] = "direction wrong"
        elif rel_diff <= tol:
            dims["numeric"] = "PASS"
        else:
            dims["numeric"] = "FAIL"
            detail["numeric_reason"] = "ratio mismatch beyond tolerance"
    # 5 source authenticity: official original required for PASS
    if events and all(e.evidence_grade in
                      ("OFFICIAL_ANNOUNCEMENT", "EXCHANGE_OFFICIAL")
                      and e.announcement_evidence_ref for e in events):
        dims["source_authenticity"] = "PASS"
    elif events:
        dims["source_authenticity"] = "UNKNOWN"
        detail["authenticity_reason"] = (
            "secondary aggregator only; official announcement "
            "original not bound")
    else:
        dims["source_authenticity"] = "UNKNOWN"
    # 6 historical availability: A-level timely for factor+events,
    #    available strictly before the ex-date decision point
    ex_open = datetime(effective_date.year, effective_date.month,
                       effective_date.day, tzinfo=SHANGHAI)
    hist_ok = (
        factor is not None and events
        and factor.basis_level == "A"
        and all(e.basis_level == "A" for e in events)
        and _aware(factor.available_at) < ex_open
        and all(_aware(e.available_at) < ex_open for e in events))
    dims["historical_availability"] = "PASS" if hist_ok else "UNKNOWN"
    if not hist_ok:
        detail["historical_reason"] = (
            "backfill/first-observed availability cannot prove "
            "historical knowability before ex-date")
    # 7 revision completeness: cannot be proven from backfill snapshots
    dims["revision_completeness"] = "UNKNOWN"
    detail["revision_reason"] = (
        "no completeness proof over announcement/factor revision "
        "history; future revisions remain possible")
    semantics_dims = ("convention", "effective_date", "event_mapping",
                      "numeric")
    def _scope(names):
        vals = [dims[n] for n in names]
        if all(v == "PASS" for v in vals):
            return "PASS"
        if any(v == "FAIL" for v in vals):
            return "FAIL"
        return "BLOCKED"
    scope_semantics = _scope(semantics_dims)
    scope_visible = _scope(semantics_dims + ("source_authenticity",))
    scope_historical = _scope(tuple(dims))
    formal = scope_historical == "PASS"
    out = {"security_id": security_id,
           "effective_date": str(effective_date),
           "cutoff": cutoff.isoformat(), "dimensions": dims,
           "scope_current_semantics": scope_semantics,
           "scope_current_visible": scope_visible,
           "scope_historical_pit": scope_historical,
           "formal_research_eligible": formal,
           "formal_blocker": None if formal else
           "FACTOR_VERIFICATION_INCOMPLETE",
           "factor_version_id": factor.id if factor else None,
           "prev_factor_version_id":
           prev_factor.id if prev_factor else None,
           "event_version_ids": [e.id for e in events],
           "theoretical_ref_price": theo["ref_price"],
           "theoretical_factor_ratio": theo["factor_ratio"],
           "observed_factor_ratio": observed_ratio,
           "numeric_rel_diff": rel_diff, "tolerance": tol,
           "detail": detail}
    if persist:
        ev_hash = _hash({
            "security_id": security_id,
            "effective_date": effective_date,
            "cutoff": cutoff.isoformat(),
            "factor": factor.raw_payload_hash if factor else None,
            "prev_factor": prev_factor.raw_payload_hash
            if prev_factor else None,
            "events": sorted(e.raw_payload_hash for e in events),
            "dimensions": dims, "prev_close": prev_close})
        row = Quant2FactorVerificationEvidence(
            security_id=security_id, market=market, code=code,
            factor_version_id=out["factor_version_id"],
            prev_factor_version_id=out["prev_factor_version_id"],
            factor_effective_date=effective_date,
            event_version_ids=out["event_version_ids"],
            verification_cutoff=cutoff,
            verified_at=datetime.now(timezone.utc),
            scope_current_semantics=scope_semantics,
            scope_current_visible=scope_visible,
            scope_historical_pit=scope_historical,
            dim_convention=dims["convention"],
            dim_effective_date=dims["effective_date"],
            dim_event_mapping=dims["event_mapping"],
            dim_numeric=dims["numeric"],
            dim_source_authenticity=dims["source_authenticity"],
            dim_historical_availability=dims["historical_availability"],
            dim_revision_completeness=dims["revision_completeness"],
            formal_research_eligible=formal,
            prev_close=_finite(prev_close),
            prev_close_date=prev_close_date,
            theoretical_ref_price=theo["ref_price"],
            theoretical_factor_ratio=theo["factor_ratio"],
            observed_factor_ratio=observed_ratio,
            numeric_rel_diff=rel_diff, tolerance=tol,
            evidence_hash=ev_hash, detail=detail)
        db.add(row)
        db.commit()
        out["evidence_id"] = row.id
        out["evidence_hash"] = ev_hash
    return out


def verification_evidence(db: Session, security_id: str,
                          cutoff: datetime | None = None) -> list:
    parse_stock_identity(security_id)
    rows = db.scalars(select(Quant2FactorVerificationEvidence).where(
        Quant2FactorVerificationEvidence.security_id == security_id)
        .order_by(Quant2FactorVerificationEvidence.created_at,
                  Quant2FactorVerificationEvidence.id)).all()
    if cutoff is not None:
        cutoff = _aware(cutoff)
        rows = [r for r in rows
                if _aware(r.verification_cutoff) < cutoff
                or _aware(r.verification_cutoff) == cutoff]
    return rows


def coverage_report(db: Session, cutoff: datetime | None = None) -> dict:
    cutoff = _aware(cutoff) if cutoff else datetime.now(timezone.utc)
    events = db.scalars(select(Quant2CorporateActionVersion)).all()
    evidence = db.scalars(
        select(Quant2FactorVerificationEvidence)).all()
    visible = [e for e in events if _visible(e, cutoff)]
    return {
        "cutoff": cutoff.isoformat(),
        "collected_event_versions": len(events),
        "collected_securities": len({e.security_id for e in events}),
        "current_visible_events": len(visible),
        "historical_pit_events": len(
            [e for e in visible if e.basis_level == "A"]),
        "by_event_type": {t: len([e for e in visible
                                  if e.event_type == t])
                          for t in EVENT_TYPES},
        "verification_evidence_rows": len(evidence),
        "formal_eligible_evidence": len(
            [e for e in evidence if e.formal_research_eligible]),
        "cross_source_verified_coverage": "BLOCKED",
        "authoritative_calendar_coverage": "UNKNOWN",
        "data_coverage_gate": "PARTIAL",
        "formal_research_gate": "BLOCKED",
    }


# --- controlled small-sample collection --------------------------------------
def collect_corporate_actions(db: Session, provider, security_id: str, *,
                              source_kind: str = "akshare_cninfo_dividend",
                              limit_recent: int | None = 40) -> dict:
    """Controlled sample collection only: allowlisted securities,
    registered interface, capped rows. No bulk collection, no
    retry storms; provider failure is recorded, never fabricated."""
    market, code = parse_stock_identity(security_id)
    if security_id not in SAMPLE_ALLOWLIST:
        raise ValueError(
            f"controlled sample allowlist {SAMPLE_ALLOWLIST}; "
            f"{security_id} refused (no bulk collection in B04)")
    meta = SOURCE_INTERFACES.get(source_kind)
    if meta is None:
        raise ValueError(f"unknown source_kind {source_kind!r}")
    if market not in meta["markets"]:
        raise ValueError(f"provider {source_kind} markets "
                         f"{meta['markets']} exclude {market}")
    started = datetime.now(timezone.utc)
    run = Quant2StockCollectionRun(
        security_id=security_id, source=source_kind,
        interface=meta["interface"], provider_code=code,
        adjustment="UNKNOWN", status="FETCH_FAILED",
        started_at=started, completed_at=started,
        detail={"kind": "corporate_action",
                "upstream_authorisation":
                meta["upstream_authorisation"],
                "evidence_grade": meta["evidence_grade"],
                "formal_research": "BLOCKED_UNVERIFIED"})
    db.add(run)
    db.flush()
    try:
        if source_kind == "akshare_cninfo_dividend":
            rows = provider.get_stock_dividend_cninfo(code)
        elif source_kind == "akshare_sina_dividend":
            rows = provider.get_stock_dividend_sina(code)
        else:
            raise ValueError(f"collection not wired for {source_kind}")
    except Exception as e:
        run.error = f"{type(e).__name__}: {e}"[:500]
        run.completed_at = datetime.now(timezone.utc)
        db.commit()
        return {"run_id": run.id, "status": "FETCH_FAILED",
                "error": run.error, "security_id": security_id}
    rows = sorted(rows, key=lambda r: (r.get("ex_date") or date.min,
                                       r.get("announcement_date")
                                       or date.min))
    if limit_recent:
        rows = rows[-limit_recent:]
    fetched = datetime.now(timezone.utc)
    stats = ingest_corporate_actions(
        db, security_id, rows, source=source_kind, fetched_at=fetched,
        collection_run_id=run.id)
    run.status = "SUCCESS"
    run.raw_result_count = len(rows)
    run.raw_result_hash = _hash(
        [{"ex": str(r.get("ex_date")), "cash": r.get("cash_amount")}
         for r in rows])
    run.range_from = rows[0].get("ex_date") if rows else None
    run.range_to = rows[-1].get("ex_date") if rows else None
    run.completed_at = fetched
    db.commit()
    return {"run_id": run.id, "status": "SUCCESS",
            "security_id": security_id, "rows": len(rows), **stats,
            "formal_research": "BLOCKED_UNVERIFIED"}
