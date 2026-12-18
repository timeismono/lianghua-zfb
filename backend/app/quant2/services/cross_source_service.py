"""D02-B05 multi-source cross-validation & conflict governance.

Governance layer over the B01-B04 append-only versioned tables. It
answers: do two sources describe the same security / instant / basis /
event, are they actually independent, is a difference unit / precision /
rounding / timing / basis or a real conflict, what is blocked, and what
was knowable at a historical decision cutoff.

Hard rules (owner boundaries + frozen A02):
- Source count != independent-source count. The same upstream reached
  via different libraries / APIs / aggregators / interfaces is
  SAME_UPSTREAM, never independent. Unprovable independence is UNKNOWN.
  No majority vote, no latest-wins, no max-wins, no default primary
  source, no absolute credibility ranking.
- Numeric comparison only after comparability pre-checks pass:
  identity (MARKET:CODE), market, date/event date, currency, units,
  adjustment basis, event granularity (or a verified aggregation
  rule), and one shared PIT cutoff. Unknown/inconsistent key condition
  => no numeric verdict. Unadjusted/forward/backward never mix;
  cumulative factors on different bases are never compared absolutely
  (only a verified step ratio may be compared).
- Difference classes are multi-cause. Unresolved conflicts stay
  isolated and traceable to the original record versions; originals
  are never overwritten and conflict records are never deleted.
- PIT: source records AND the verification evidence itself must be
  available strictly before the query cutoff. Future sources,
  revisions or handling never change an old cutoff's judgement.
  Current agreement never upgrades historical-PIT trust.
- Cross-source agreement is a necessary condition for formal research,
  never sufficient: formal_research_eligible is always False here and
  no path bypasses the B04 seven-dimension factor gate. The 300750
  factor anomaly stays FAIL without new evidence; tolerances are
  versioned profiles with stated sources, never widened ad hoc.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (Quant2ConflictGovernanceVersion,
                        Quant2CorporateActionVersion,
                        Quant2CrossSourceEvidence,
                        Quant2FactorVerificationEvidence,
                        Quant2SourceLineageVersion,
                        Quant2StockAdjustFactor, Quant2StockDailyVersion)
from app.quant2.services.calendar_service import encode_source_record_id
from app.quant2.services.corporate_action_service import (
    SAMPLE_ALLOWLIST, _aggregate_events, collect_corporate_actions)
from app.quant2.services.fund_foundation_service import _hash
from app.quant2.services.stock_adjustment_service import (
    VALID_QUALITY, _aware, _finite, _next_version, collect_adjust_factors,
    collect_stock, parse_stock_identity)

RULE_VERSION = "cross-source-v2"
DATA_DOMAINS = ("STOCK_DAILY", "ADJUST_FACTOR", "CORPORATE_ACTION",
                "FUND_NAV", "FUND_PROFILE", "ETF_DAILY", "INDEX_DAILY",
                "COMMODITY", "UNKNOWN")
DIFFERENCE_CLASSES = (
    "EXACT_MATCH", "ROUNDING_DIFFERENCE",
    "WITHIN_TOLERANCE_DIFFERENCE", "UNIT_MISMATCH",
    "SEMANTIC_MISMATCH", "TEMPORAL_MISMATCH", "SOURCE_LAG",
    "MISSING_DATA", "EVENT_GRANULARITY_MISMATCH", "VERSION_CONFLICT",
    "NUMERIC_CONFLICT", "SOURCE_INDEPENDENCE_UNKNOWN", "UNRESOLVED")
RESULT_STATUSES = ("PENDING_VERIFICATION", "VERIFIED_CURRENT",
                   "VERIFIED_HISTORICAL_PIT", "CONFLICTED", "UNRESOLVED",
                   "SUPERSEDED")
GOVERNANCE_ACTIONS = ("OPEN", "ACKNOWLEDGED", "SELECTED_CANDIDATE",
                      "RESOLVED_WITH_BASIS", "UNRESOLVED_CONFIRMED",
                      "SUPERSEDED", "REOPENED")

# Versioned, explainable tolerance profiles. Each states its source and
# applicability; changing one requires a new profile version + audit.
# R1: profiles are versioned v2. A rounding explanation additionally
# requires per-record reported-precision evidence (see
# _precision_evidence) and its bound may never exceed the profile's
# max_rounding_bound: precision claims cannot be used to widen
# tolerance beyond the profile, however coarse they claim to be.
TOLERANCE_PROFILES = {
    "stock-daily-cny-v2": {
        "domain": "STOCK_DAILY", "version": "v2",
        "price_abs": "0.01", "volume_abs_shares": "1",
        "amount_abs_cny": "1", "amount_rel": "0.000001",
        "price_max_rounding_bound": "0.01",
        "volume_max_rounding_bound_shares": "1",
        "amount_max_rounding_bound_cny": "1",
        "source": "A-share minimum price tick 0.01 CNY; volume/amount "
                  "reported as integers (shares / CNY)",
        "conditions": "CNY unadjusted (NONE) bars, known units only; "
                      "rounding requires precision evidence"},
    "dividend-cash-per-share-v2": {
        "domain": "CORPORATE_ACTION", "version": "v2",
        "cash_abs_per_share": "0.00005",
        "cash_max_rounding_bound_per_share": "0.0001",
        "share_ratio_abs": "0.00000001",
        "share_ratio_max_rounding_bound": "0.0001",
        "source": "evidenced reported precisions 2026-12-18 (sina "
                  "3dp per-10-shares vs cninfo 4dp): rounding bound "
                  "is the sum of both half-units converted from each "
                  "side's original unit, capped at 0.001 per 10 "
                  "shares = 0.0001 per share",
        "conditions": "cash normalized to CNY/share; rounding class "
                      "requires precision evidence on both sides"},
    "factor-ratio-v2": {
        "domain": "ADJUST_FACTOR", "version": "v2",
        "ratio_rel": "0.000001",
        "source": "B04 DEFAULT_TOLERANCE retained unchanged; 300750 "
                  "rel diff 2.34e-5 stays FAIL (no widening)",
        "conditions": "same CUMULATIVE convention; step ratio only "
                      "when bases differ; four-record binding"},
}

# Registered source lineage catalog (code-defined claims; seeded into
# append-only DB versions with first-observed availability before use
# as PIT evidence). authorization UNVERIFIED = upstream licence not
# evidenced; AKShare use stays inside the owner's personal-research
# scope. independence_status here is per-source claim state; pairwise
# independence is derived, and stays UNKNOWN without evidence refs.
SOURCE_LINEAGE = [
    dict(provider_id="akshare_sina", upstream_source_id="sina",
         source_family="sina", data_domain="STOCK_DAILY",
         interface="stock_zh_a_hist_sina", source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> sina finance",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["open", "high", "low", "close", "volume",
                           "amount"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN", semantic_basis="UNADJUSTED",
         units={"price": "CNY", "volume": "SHARES", "amount": "CNY"},
         independence_status="UNKNOWN",
         detail={"probe": "2026-12-18 OK 600519/000001/300750"}),
    dict(provider_id="akshare_tx", upstream_source_id="tencent",
         source_family="tencent", data_domain="STOCK_DAILY",
         interface="stock_zh_a_hist_tx", source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> proxy.finance.qq.com",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["open", "high", "low", "close", "volume",
                           "amount"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN", semantic_basis="UNADJUSTED",
         units={"price": "CNY", "volume": "UNKNOWN",
                "amount": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"probe": "2026-12-18 read timeout x3; units "
                          "unverified, availability BLOCKED"}),
    dict(provider_id="akshare_em", upstream_source_id="eastmoney",
         source_family="eastmoney", data_domain="STOCK_DAILY",
         interface="stock_zh_a_hist_em", source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> eastmoney push2",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["open", "high", "low", "close", "volume",
                           "amount", "change_pct"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN", semantic_basis="UNADJUSTED",
         units={"price": "CNY", "volume": "UNKNOWN",
                "amount": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"probe": "2026-12-18 push2 rate-limited (explicit "
                          "upstream notice); not retried"}),
    dict(provider_id="baostock", upstream_source_id="baostock",
         source_family="baostock", data_domain="STOCK_DAILY",
         interface="query_history_k_data_plus",
         source_role="AGGREGATOR",
         source_ref="baostock 0.9.4 anonymous login protocol",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK", "INDEX"],
         supported_fields=["open", "high", "low", "close", "volume",
                           "amount"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN", semantic_basis="UNADJUSTED",
         units={"price": "CNY", "volume": "UNKNOWN",
                "amount": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"probe": "2026-12-18 login error 10002007 "
                          "connection reset; BLOCKED, low-frequency "
                          "probe only"}),
    dict(provider_id="akshare_sina_factor", upstream_source_id="sina",
         source_family="sina", data_domain="ADJUST_FACTOR",
         interface="stock_zh_a_hist_sina:adjust=hfq-factor",
         source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> sina hfq.js change points",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["effective_date", "factor"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="CUMULATIVE_BACKWARD",
         units={"factor": "RATIO"},
         independence_status="UNKNOWN",
         detail={"note": "same upstream as akshare_sina: agreement "
                         "between them is never independent"}),
    dict(provider_id="akshare_cninfo_dividend",
         upstream_source_id="cninfo", source_family="cninfo",
         data_domain="CORPORATE_ACTION",
         interface="stock_dividend_cninfo", source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> cninfo secondary view "
                    "(not official announcement original)",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["announcement_date", "record_date",
                           "ex_date", "payment_date", "cash_amount",
                           "bonus_ratio", "capitalization_ratio"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="IMPLEMENTATION_ANNOUNCEMENT_DATE",
         units={"cash": "CNY_PER_10_SHARES",
                "ratio": "PER_10_SHARES"},
         independence_status="UNKNOWN",
         detail={"probe": "2026-12-18 lag: 600519 latest ex "
                          "2026-06-26 vs sina 2026-12-18"}),
    dict(provider_id="akshare_sina_dividend",
         upstream_source_id="sina", source_family="sina",
         data_domain="CORPORATE_ACTION",
         interface="stock_history_dividend_detail:indicator=dividend",
         source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> sina finance",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["announcement_date", "record_date",
                           "ex_date", "cash_amount", "bonus_ratio",
                           "capitalization_ratio"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="ANNOUNCEMENT_DATE_UNSPECIFIED_STAGE",
         units={"cash": "CNY_PER_10_SHARES",
                "ratio": "PER_10_SHARES"},
         independence_status="UNKNOWN",
         detail={"probe": "2026-12-18 300750 special dividend not "
                          "separately listed (granularity)"}),
    dict(provider_id="akshare_em_fhps", upstream_source_id="eastmoney",
         source_family="eastmoney", data_domain="CORPORATE_ACTION",
         interface="stock_fhps_detail_em", source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> eastmoney",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["report_period", "cash_amount",
                           "record_date", "ex_date"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="PLAN_AND_LATEST_ANNOUNCEMENT_DATES",
         units={"cash": "CNY_PER_10_SHARES",
                "ratio": "PER_10_SHARES"},
         independence_status="UNKNOWN",
         detail={"probe": "B04 probe only; collection not wired; "
                          "eastmoney rate-limit history"}),
    dict(provider_id="tushare", upstream_source_id="tushare",
         source_family="tushare", data_domain="STOCK_DAILY",
         interface="daily", source_role="AGGREGATOR",
         source_ref="candidate only; no token/points purchased",
         authorization_status="BLOCKED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["open", "high", "low", "close", "volume",
                           "amount"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN", semantic_basis="UNADJUSTED",
         units={"price": "CNY", "volume": "UNKNOWN",
                "amount": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"candidate": "not collected; availability and "
                              "independence unverified"}),
]


def _now():
    return datetime.now(timezone.utc)


def _s(v):
    return None if v is None else str(v)


def _canon_dec(v):
    d = _finite(v)
    return None if d is None else format(d.normalize(), "f")


# --- 1. source lineage / independence ---------------------------------------

def _lineage_payload(rec):
    keys = ("provider_id", "upstream_source_id", "source_family",
            "data_domain", "interface", "source_role", "source_ref",
            "authorization_status", "supported_markets",
            "supported_security_types", "supported_fields",
            "time_precision", "update_frequency", "revision_policy",
            "semantic_basis", "units", "independence_status",
            "independence_evidence_ref")
    return {k: rec.get(k) for k in keys}


def register_source_lineage(db: Session, rec: dict, *,
                            observed_at: datetime | None = None) -> dict:
    """Append one lineage version (A->B->A retained; identical to the
    latest version is idempotent). observed_at None => D-level unknown
    availability, never usable as PIT evidence."""
    if rec.get("data_domain") not in DATA_DOMAINS:
        raise ValueError(f"data_domain must be one of {DATA_DOMAINS}")
    if not rec.get("provider_id") or not rec.get("interface"):
        raise ValueError("provider_id and interface are required")
    if rec.get("independence_status") == "INDEPENDENT_EVIDENCED" and \
            (not rec.get("independence_evidence_ref")
             or not rec.get("upstream_source_id")):
        raise ValueError("INDEPENDENT_EVIDENCED requires an evidence "
                         "ref and a named upstream identity")
    payload = _lineage_payload(rec)
    # Hash binds the complete lineage claim including detail, so a
    # changed detail is a new version, never a silent duplicate.
    ph = _hash({**payload, "detail": rec.get("detail") or {}})
    existing = db.scalars(select(Quant2SourceLineageVersion).where(
        Quant2SourceLineageVersion.provider_id == rec["provider_id"],
        Quant2SourceLineageVersion.data_domain == rec["data_domain"])
        .order_by(Quant2SourceLineageVersion.created_at,
                  Quant2SourceLineageVersion.id)).all()
    latest = existing[-1] if existing else None
    if latest is not None and latest.raw_payload_hash == ph:
        return {"status": "DUPLICATE", "id": latest.id,
                "version": latest.version}
    observed = _aware(observed_at) if observed_at else None
    if observed is not None:
        # Monotonic availability: a new lineage claim may not be
        # backdated into a window an earlier registration already
        # governed, or it would rewrite historical PIT judgements.
        prior = [e for e in existing if e.available_at is not None]
        if prior and observed <= max(_aware(e.available_at)
                                     for e in prior):
            raise ValueError(
                "lineage observed_at must be strictly after every "
                "existing version's available_at (no backdating)")
    for k in ("supported_markets", "supported_security_types",
              "supported_fields"):
        payload[k] = payload.get(k) or []
    payload["units"] = payload.get("units") or {}
    row = Quant2SourceLineageVersion(
        **payload,
        observed_at=observed, available_at=observed,
        available_at_basis="FIRST_OBSERVED" if observed else "UNKNOWN",
        basis_level="B" if observed else "D",
        version=_next_version([e.version for e in existing]),
        raw_payload_hash=ph, detail=rec.get("detail") or {})
    db.add(row)
    db.commit()
    return {"status": "INSERTED", "id": row.id, "version": row.version}


def seed_source_lineage(db: Session, *,
                        observed_at: datetime | None = None) -> dict:
    observed = _aware(observed_at) if observed_at else _now()
    out = [register_source_lineage(db, rec, observed_at=observed)
           for rec in SOURCE_LINEAGE]
    return {"seeded": len(out),
            "inserted": sum(1 for o in out if o["status"] == "INSERTED"),
            "duplicates": sum(1 for o in out
                              if o["status"] == "DUPLICATE"),
            "observed_at": observed.isoformat()}


def _pit_visible(available_at, cutoff, *, basis_level=None,
                 quality_status=None) -> bool:
    """The single PIT visibility predicate for every governed object
    (source records, lineage, cross-source evidence, supersedes
    relations, governance actions): available strictly before the
    cutoff, never D-level, never invalid/quarantined quality.
    Future evidence can therefore never change a past state."""
    if available_at is None or not _aware(available_at) < cutoff:
        return False
    if basis_level is not None and basis_level not in ("A", "B"):
        return False
    if quality_status is not None and \
            quality_status not in VALID_QUALITY:
        return False
    return True


def _lineage_pick(rows, cutoff):
    """Latest visible lineage version; same-instant differing claims
    are a conflict sentinel (fail-closed), never an arbitrary pick."""
    vis = [r for r in rows if _pit_visible(
        r.available_at, cutoff, basis_level=r.basis_level)]
    if not vis:
        return None, False
    top = max(_aware(r.available_at) for r in vis)
    winners = [r for r in vis if _aware(r.available_at) == top]
    if len({r.raw_payload_hash for r in winners}) > 1:
        return sorted(winners, key=lambda r: r.id)[0], True
    return sorted(winners, key=lambda r: r.id)[0], False


def _lineage_visible(db, provider_id, data_domain, cutoff):
    rows = db.scalars(select(Quant2SourceLineageVersion).where(
        Quant2SourceLineageVersion.provider_id == provider_id,
        Quant2SourceLineageVersion.data_domain == data_domain)).all()
    return _lineage_pick(rows, cutoff)


def _lineage_visible_any(db, provider_id, cutoff):
    """Any-domain lineage: usable ONLY as negative evidence (same
    upstream => pseudo-independence), never to grant independence
    in a domain it does not describe."""
    rows = db.scalars(select(Quant2SourceLineageVersion).where(
        Quant2SourceLineageVersion.provider_id == provider_id)).all()
    return _lineage_pick(rows, cutoff)


def list_source_lineage(db: Session, cutoff: datetime | None = None):
    cutoff = _aware(cutoff) if cutoff else _now()
    keys = {(r.provider_id, r.data_domain) for r in db.scalars(
        select(Quant2SourceLineageVersion)).all()}
    items = []
    for provider_id, domain in sorted(keys):
        row, conflict = _lineage_visible(db, provider_id, domain,
                                         cutoff)
        if row is not None and not conflict:
            items.append(row)
    seeded = {(r.provider_id, r.data_domain) for r in items}
    catalog = [rec for rec in SOURCE_LINEAGE
               if (rec["provider_id"], rec["data_domain"]) not in seeded]
    return {"cutoff": cutoff.isoformat(), "items": items,
            "catalog_not_visible_at_cutoff": [
                {"provider_id": c["provider_id"],
                 "data_domain": c["data_domain"],
                 "upstream_source_id": c["upstream_source_id"]}
                for c in catalog]}


def independence_assessment(db: Session, left_source: str,
                            right_source: str, data_domain: str,
                            cutoff: datetime) -> dict:
    """Pairwise independence from lineage visible strictly before
    cutoff. Positive proof is bound to THIS data domain, the named
    upstream identities and the exact lineage versions (ids + raw
    hashes) visible at the cutoff: cross-domain lineage can only
    prove pseudo-independence (same upstream), never independence.
    Same-instant conflicting lineage claims fail closed to UNKNOWN.
    Otherwise UNKNOWN and independent_source_count stays None."""
    cutoff = _aware(cutoff)
    left, left_conflict = _lineage_visible(db, left_source,
                                           data_domain, cutoff)
    right, right_conflict = _lineage_visible(db, right_source,
                                             data_domain, cutoff)
    # Negative evidence only: any-domain lineage may show both
    # providers reach the same upstream in another domain.
    left_any, left_any_conflict = (left, left_conflict) if left \
        else _lineage_visible_any(db, left_source, cutoff)
    right_any, right_any_conflict = (right, right_conflict) if right \
        else _lineage_visible_any(db, right_source, cutoff)

    def _bind(row):
        if row is None:
            return None
        return {"id": row.id, "version": row.version,
                "data_domain": row.data_domain,
                "upstream_source_id": row.upstream_source_id,
                "independence_status": row.independence_status,
                "independence_evidence_ref":
                row.independence_evidence_ref,
                "authorization_status": row.authorization_status,
                "raw_payload_hash": row.raw_payload_hash,
                "available_at": _aware(row.available_at).isoformat()
                if row.available_at else None}

    detail = {
        "left_source": left_source, "right_source": right_source,
        "data_domain": data_domain,
        "left_upstream": left.upstream_source_id if left else None,
        "right_upstream": right.upstream_source_id if right else None,
        "left_lineage_version": left.version if left else None,
        "right_lineage_version": right.version if right else None,
        "left_lineage": _bind(left), "right_lineage": _bind(right),
        "lineage_conflict": bool(left_conflict or right_conflict
                                 or left_any_conflict
                                 or right_any_conflict),
        "lineage_visible_at_cutoff": bool(left and right)}
    same_upstream = bool(
        left_any is not None and right_any is not None
        and left_any.upstream_source_id
        and left_any.upstream_source_id
        == right_any.upstream_source_id)
    if left_source == right_source:
        status, count = "SAME_UPSTREAM", 1
        detail["reason"] = "identical provider_id"
    elif detail["lineage_conflict"]:
        status, count = "UNKNOWN", None
        detail["reason"] = ("conflicting lineage claims visible at "
                            "the same instant: fail-closed")
    elif same_upstream:
        status, count = "SAME_UPSTREAM", 1
        detail["reason"] = ("same upstream via different interface/"
                            "library/aggregator/domain: "
                            "pseudo-independence")
        detail["same_upstream_evidence"] = {
            "left": _bind(left_any), "right": _bind(right_any)}
    elif left is not None and right is not None \
            and left.data_domain == data_domain \
            and right.data_domain == data_domain \
            and left.upstream_source_id and right.upstream_source_id \
            and left.upstream_source_id != right.upstream_source_id \
            and left.independence_status == "INDEPENDENT_EVIDENCED" \
            and right.independence_status == "INDEPENDENT_EVIDENCED" \
            and left.independence_evidence_ref \
            and right.independence_evidence_ref \
            and left.authorization_status != "BLOCKED" \
            and right.authorization_status != "BLOCKED":
        status, count = "INDEPENDENT_EVIDENCED", 2
        detail["reason"] = ("distinct upstreams with domain-bound "
                            "evidence refs at bound lineage versions")
        detail["evidence_refs"] = [left.independence_evidence_ref,
                                   right.independence_evidence_ref]
    else:
        status, count = "UNKNOWN", None
        detail["reason"] = ("independence not proven for this domain "
                            "(missing domain lineage at cutoff, "
                            "unknown upstream, blocked authorization, "
                            "or no independence evidence)")
    return {"status": status, "source_count": 2,
            "independent_source_count": count, "detail": detail}


# --- 2. unit normalization / rounding evidence -------------------------------

def normalize_volume(value, unit):
    """-> shares Decimal or None (unknown unit never guessed)."""
    v = _finite(value)
    if v is None:
        return None
    if unit == "SHARES":
        return v
    if unit in ("LOTS", "HANDS"):
        return v * Decimal(100)
    return None


def normalize_amount(value, unit):
    """-> CNY Decimal or None."""
    v = _finite(value)
    if v is None:
        return None
    mult = {"CNY": Decimal(1), "CNY_THOUSAND": Decimal(1000),
            "CNY_TEN_THOUSAND": Decimal(10000)}
    return v * mult[unit] if unit in mult else None


def normalize_cash_per_share(amount, unit):
    v = _finite(amount)
    if v is None:
        return None
    if unit in ("CNY_PER_10_SHARES", "PER_10_SHARES"):
        return v / Decimal(10)
    if unit in ("CNY_PER_SHARE", "PER_SHARE"):
        return v
    return None


def _precision_evidence(record, field, expected_unit, raw_value):
    """Reported-precision evidence bound to one source record.

    Precision is NEVER inferred from the stored value (Decimal
    normalize() turns 10.00 into 1E+1 and would fabricate a 0.5
    rounding bound). It must come from explicit supplier/raw-data
    metadata in record.detail["reported_precision"][field]:
    {unit, decimal_places, evidence_ref}. The unit must equal the
    record's actual unit, the value must be representable at the
    claimed precision, and an evidence ref is mandatory. Anything
    else returns None and no rounding explanation is available."""
    detail = getattr(record, "detail", None)
    if not isinstance(detail, dict):
        return None
    entry = (detail.get("reported_precision") or {}).get(field) \
        if isinstance(detail.get("reported_precision"), dict) \
        else None
    if not isinstance(entry, dict):
        return None
    places = entry.get("decimal_places")
    if isinstance(places, bool) or not isinstance(places, int) \
            or not 0 <= places <= 12:
        return None
    if entry.get("unit") != expected_unit:
        return None
    if not entry.get("evidence_ref"):
        return None
    value = _finite(raw_value)
    if value is None:
        return None
    scaled = value * (Decimal(10) ** places)
    if scaled != scaled.to_integral_value():
        return None  # value not representable at claimed precision
    return {"field": field, "unit": expected_unit,
            "decimal_places": places,
            "evidence_ref": entry["evidence_ref"],
            "source": getattr(record, "source", None),
            "record_id": getattr(record, "id", None)}


def rounding_bound(left_evidence, right_evidence, *,
                   left_unit_factor, right_unit_factor,
                   max_bound):
    """Sum of both half-units, each converted from its own original
    unit into normalized units. None without evidence on BOTH
    sides; None (fail-closed) when the claimed bound would exceed
    the profile cap, so coarse precision claims cannot widen
    tolerance. left/right_unit_factor: normalized units per one
    original unit (e.g. CNY_PER_10_SHARES -> 1/10 per share)."""
    if not left_evidence or not right_evidence:
        return None
    bound = (Decimal(1).scaleb(-left_evidence["decimal_places"])
             / Decimal(2) * left_unit_factor
             + Decimal(1).scaleb(-right_evidence["decimal_places"])
             / Decimal(2) * right_unit_factor)
    if bound > max_bound:
        return None
    return bound


def _field_verdict(left, right, *, tolerance_abs, rounding=None):
    """EXACT (diff==0 only) / ROUNDING / WITHIN_TOLERANCE /
    CONFLICT / MISSING. A non-zero difference is never EXACT."""
    if left is None or right is None:
        return "MISSING", None
    diff = abs(left - right)
    if diff == 0:
        return "EXACT", diff
    if rounding is not None and diff <= rounding:
        return "ROUNDING", diff
    if diff <= tolerance_abs:
        return "WITHIN_TOLERANCE", diff
    return "CONFLICT", diff


def _class_for_verdict(verdict):
    return {"ROUNDING": "ROUNDING_DIFFERENCE",
            "WITHIN_TOLERANCE": "WITHIN_TOLERANCE_DIFFERENCE",
            "CONFLICT": "NUMERIC_CONFLICT",
            "MISSING": "MISSING_DATA"}.get(verdict)


# --- 3. evidence persistence --------------------------------------------------

def _supersedes_problems(target, *, security_id, data_domain,
                         logical_key, scope, left_source,
                         right_source, cutoff, observed_at):
    """A supersedes relation is valid only for the same security,
    data domain, logical key, source pair and comparison scope,
    with strict time order (target cutoff and availability both
    strictly before the new evidence). Anything else is rejected
    at write time and ignored at read time."""
    problems = []
    if target.security_id != security_id:
        problems.append("security identity mismatch")
    if target.data_domain != data_domain:
        problems.append("data domain mismatch")
    if target.logical_key != logical_key:
        problems.append("logical key mismatch")
    if target.comparison_scope != scope:
        problems.append("comparison scope mismatch")
    if {target.left_source, target.right_source} != \
            {left_source, right_source}:
        problems.append("source pair mismatch")
    if not _aware(target.verification_cutoff) < cutoff:
        problems.append("target verification_cutoff not strictly "
                        "before new cutoff")
    if not _aware(target.available_at) < observed_at:
        problems.append("target available_at not strictly before "
                        "new observed_at")
    return problems


def _supersedes_valid_at(new_row, old_row, cutoff) -> bool:
    """Read-path validation: the superseding evidence itself must
    be PIT-visible at the query cutoff and the relation must be
    well-formed; a future or mismatched row never supersedes."""
    if new_row.id == old_row.id:
        return False
    if not _evidence_row_visible(new_row, cutoff):
        return False
    return not _supersedes_problems(
        old_row, security_id=new_row.security_id,
        data_domain=new_row.data_domain,
        logical_key=new_row.logical_key,
        scope=new_row.comparison_scope,
        left_source=new_row.left_source,
        right_source=new_row.right_source,
        cutoff=_aware(new_row.verification_cutoff),
        observed_at=_aware(new_row.observed_at))


def _persist_evidence(db, *, security_id, data_domain, logical_key,
                      scope, cutoff, observed_at, left, right,
                      independence, comparability_status, classes,
                      result_status, tolerance_profile, normalized_left,
                      normalized_right, field_differences,
                      comparability_detail, evidence_refs=None,
                      supersedes_evidence_id=None, detail=None):
    market, code = parse_stock_identity(security_id)
    classes = sorted(set(classes))
    bad = [c for c in classes if c not in DIFFERENCE_CLASSES]
    if bad:
        raise ValueError(f"unknown difference classes {bad}")
    if result_status not in RESULT_STATUSES:
        raise ValueError(f"result_status must be one of {RESULT_STATUSES}")
    if tolerance_profile not in TOLERANCE_PROFILES:
        raise ValueError(f"unknown tolerance profile {tolerance_profile}")
    # Bound records must have been knowable at the verification
    # cutoff; a comparison may never bind future evidence.
    for side in (left, right):
        avail = side.get("available_at")
        if avail is not None and not _aware(avail) < cutoff:
            raise ValueError(
                "bound source record available_at must be strictly "
                "before the verification cutoff")
    if supersedes_evidence_id is not None:
        target = db.get(Quant2CrossSourceEvidence,
                        supersedes_evidence_id)
        if target is None:
            raise ValueError("supersedes target evidence not found")
        problems = _supersedes_problems(
            target, security_id=security_id, data_domain=data_domain,
            logical_key=logical_key, scope=scope,
            left_source=left["source"], right_source=right["source"],
            cutoff=cutoff, observed_at=observed_at)
        if problems:
            raise ValueError("invalid supersedes relation: "
                             + "; ".join(problems))
    payload = {
        "security_id": security_id, "data_domain": data_domain,
        "logical_key": logical_key, "scope": scope,
        "cutoff": cutoff.isoformat(),
        "observed_at": observed_at.isoformat(),
        "left": left, "right": right,
        "independence": independence["status"],
        "comparability": comparability_status, "classes": classes,
        "result": result_status, "rule_version": RULE_VERSION,
        "tolerance_profile": tolerance_profile,
        "normalized_left": normalized_left,
        "normalized_right": normalized_right,
        "field_differences": field_differences,
        "comparability_detail": comparability_detail,
        "independence_detail": independence["detail"],
        "tolerance_detail": TOLERANCE_PROFILES[tolerance_profile],
        "evidence_refs": evidence_refs or [],
        "supersedes_evidence_id": supersedes_evidence_id,
        "detail": detail or {}}
    row = Quant2CrossSourceEvidence(
        security_id=security_id, market=market, code=code,
        data_domain=data_domain, logical_key=logical_key,
        comparison_scope=scope, verification_cutoff=cutoff,
        observed_at=observed_at, available_at=observed_at,
        left_source=left["source"], left_record_id=left.get("record_id"),
        left_source_record_id=left.get("source_record_id"),
        left_version=left.get("version"),
        left_raw_payload_hash=left.get("raw_payload_hash"),
        left_available_at=left.get("available_at"),
        right_source=right["source"],
        right_record_id=right.get("record_id"),
        right_source_record_id=right.get("source_record_id"),
        right_version=right.get("version"),
        right_raw_payload_hash=right.get("raw_payload_hash"),
        right_available_at=right.get("available_at"),
        source_count=independence["source_count"],
        independent_source_count=independence["independent_source_count"],
        independence_status=independence["status"],
        comparability_status=comparability_status,
        difference_classes=classes, result_status=result_status,
        rule_version=RULE_VERSION, tolerance_profile=tolerance_profile,
        tolerance_detail=TOLERANCE_PROFILES[tolerance_profile],
        normalized_left=normalized_left,
        normalized_right=normalized_right,
        field_differences=field_differences,
        comparability_detail=comparability_detail,
        independence_detail=independence["detail"],
        evidence_refs=evidence_refs or [],
        formal_research_eligible=False,
        supersedes_evidence_id=supersedes_evidence_id,
        evidence_hash=_hash(payload), detail=detail or {})
    db.add(row)
    db.commit()
    return row


def _result_for(classes, independence_status, scope, *,
                historical_basis_ok=False):
    """Result state from difference classes. VERIFIED_* requires
    evidenced independence; agreement of unknown/same-upstream sources
    stays PENDING_VERIFICATION. Historical PIT additionally requires
    A-level timely availability on both sides."""
    hard = {"NUMERIC_CONFLICT", "VERSION_CONFLICT",
            "EVENT_GRANULARITY_MISMATCH"}
    if hard & set(classes):
        return "CONFLICTED"
    if {"MISSING_DATA", "SOURCE_LAG", "TEMPORAL_MISMATCH",
            "UNIT_MISMATCH", "SEMANTIC_MISMATCH",
            "UNRESOLVED"} & set(classes):
        return "UNRESOLVED"
    if independence_status != "INDEPENDENT_EVIDENCED":
        return "PENDING_VERIFICATION"
    if scope == "HISTORICAL_PIT":
        return ("VERIFIED_HISTORICAL_PIT" if historical_basis_ok
                else "PENDING_VERIFICATION")
    return "VERIFIED_CURRENT"


def _visible_record(rows, cutoff):
    """Latest version per source visible strictly before cutoff.
    Same-instant differing payloads => version conflict sentinel."""
    vis = [r for r in rows if _pit_visible(
        r.available_at, cutoff, basis_level=r.basis_level,
        quality_status=r.quality_status)]
    if not vis:
        return None, False
    top = max(_aware(r.available_at) for r in vis)
    winners = [r for r in vis if _aware(r.available_at) == top]
    if len({r.raw_payload_hash for r in winners}) > 1:
        return sorted(winners, key=lambda r: r.id)[0], True
    return sorted(winners, key=lambda r: r.id)[0], False


def _record_ref(source, row):
    if row is None:
        return {"source": source, "record_id": None,
                "source_record_id": None, "version": None,
                "raw_payload_hash": None, "available_at": None}
    return {"source": source, "record_id": row.id,
            "source_record_id": row.source_record_id,
            "version": row.version,
            "raw_payload_hash": row.raw_payload_hash,
            "basis_level": row.basis_level,
            "quality_status": row.quality_status,
            "available_at": _aware(row.available_at)
            if row.available_at else None}


def _record_ref_json(source, row):
    ref = _record_ref(source, row)
    if ref.get("available_at") is not None:
        ref["available_at"] = ref["available_at"].isoformat()
    return ref


# --- 4. stock daily comparison -------------------------------------------------

def compare_stock_daily(db: Session, security_id: str, trade_date: date,
                        left_source: str, right_source: str,
                        cutoff: datetime, *, scope: str = "CURRENT",
                        observed_at: datetime | None = None,
                        persist: bool = True,
                        supersedes_evidence_id: str | None = None) -> dict:
    parse_stock_identity(security_id)
    cutoff, observed = _aware(cutoff), _aware(observed_at) \
        if observed_at else _now()
    if scope not in ("CURRENT", "HISTORICAL_PIT"):
        raise ValueError("scope must be CURRENT or HISTORICAL_PIT")
    indep = independence_assessment(db, left_source, right_source,
                                    "STOCK_DAILY", cutoff)
    sides, classes, comp = {}, [], {"checks": {}}
    for label, source in (("left", left_source), ("right", right_source)):
        rows = db.scalars(select(Quant2StockDailyVersion).where(
            Quant2StockDailyVersion.security_id == security_id,
            Quant2StockDailyVersion.trade_date == trade_date,
            Quant2StockDailyVersion.source == source)).all()
        row, vconflict = _visible_record(rows, cutoff)
        sides[label] = row
        if vconflict:
            classes.append("VERSION_CONFLICT")
        if row is None:
            classes.append("MISSING_DATA")
            # lag evidence only from records visible by observed_at in
            # CURRENT scope; historical scope never peeks at the future
            if scope == "CURRENT" and any(
                    r.available_at is not None
                    and cutoff <= _aware(r.available_at) < observed
                    for r in rows):
                classes.append("SOURCE_LAG")
    left, right = sides["left"], sides["right"]
    normalized = {"left": {}, "right": {}}
    for label, row in (("left", left), ("right", right)):
        if row is not None:
            for field in ("open", "high", "low", "close"):
                normalized[label][field] = _canon_dec(
                    _finite(getattr(row, field)))
            normalized[label]["volume"] = _canon_dec(normalize_volume(
                row.volume, row.volume_unit))
            normalized[label]["amount"] = _canon_dec(normalize_amount(
                row.amount, row.amount_unit))
    diffs = {}
    comparability = "UNKNOWN"
    if left is not None and right is not None:
        # Unadjusted comparison only: forward/backward-adjusted bars
        # never enter it, even when both sides share that basis.
        checks = {
            "identity": left.security_id == right.security_id
            == security_id,
            "market": left.market == right.market,
            "trade_date": left.trade_date == right.trade_date
            == trade_date,
            "currency": left.currency == right.currency
            and left.currency not in ("UNKNOWN", "UNK", "")
            and len(left.currency or "") == 3,
            "adjustment_basis": left.adjustment == "NONE"
            and right.adjustment == "NONE",
            "shared_cutoff": True}
        comp["checks"] = checks
        comp["adjustment"] = {"left": left.adjustment,
                              "right": right.adjustment}
        comp["currency"] = {"left": left.currency,
                            "right": right.currency}
        # Lineage-declared price unit, when known, must agree with
        # the record currency; an unprovable unit stays UNKNOWN.
        for label, row in (("left", left), ("right", right)):
            lin = indep["detail"].get(f"{label}_lineage")
            if lin:
                lrow, lconflict = _lineage_visible(
                    db, row.source, "STOCK_DAILY", cutoff)
                declared = (lrow.units or {}).get("price") \
                    if lrow and not lconflict else None
                if declared and declared != "UNKNOWN" \
                        and declared != row.currency:
                    checks[f"{label}_lineage_price_unit"] = False
                    classes.append("UNIT_MISMATCH")
        if not checks["adjustment_basis"] or not checks["currency"]:
            classes.append("SEMANTIC_MISMATCH")
        if not all(checks.values()):
            comparability = "NOT_COMPARABLE"
        else:
            comparability = "COMPARABLE"
            profile = TOLERANCE_PROFILES["stock-daily-cny-v2"]
            price_tol = Decimal(profile["price_abs"])
            verdicts = []
            for field in ("open", "high", "low", "close"):
                lv, rv = _finite(getattr(left, field)), \
                    _finite(getattr(right, field))
                normalized["left"][field] = _canon_dec(lv)
                normalized["right"][field] = _canon_dec(rv)
                lev = _precision_evidence(left, field, left.currency,
                                          getattr(left, field))
                rev = _precision_evidence(right, field,
                                          right.currency,
                                          getattr(right, field))
                bound = rounding_bound(
                    lev, rev, left_unit_factor=Decimal(1),
                    right_unit_factor=Decimal(1),
                    max_bound=Decimal(
                        profile["price_max_rounding_bound"]))
                verdict, diff = _field_verdict(
                    lv, rv, tolerance_abs=price_tol, rounding=bound)
                verdicts.append(verdict)
                diffs[field] = {
                    "verdict": verdict, "diff": _s(diff),
                    "rounding_bound": _s(bound),
                    "precision_evidence": {
                        "left": lev, "right": rev}}
                cls = _class_for_verdict(verdict)
                if cls:
                    classes.append(cls)
            unit_factors = {
                "volume": {"SHARES": Decimal(1),
                           "LOTS": Decimal(100),
                           "HANDS": Decimal(100)},
                "amount": {"CNY": Decimal(1),
                           "CNY_THOUSAND": Decimal(1000),
                           "CNY_TEN_THOUSAND": Decimal(10000)}}
            for field, unit_field, normalizer, tol_key, cap_key in (
                    ("volume", "volume_unit", normalize_volume,
                     "volume_abs_shares",
                     "volume_max_rounding_bound_shares"),
                    ("amount", "amount_unit", normalize_amount,
                     "amount_abs_cny",
                     "amount_max_rounding_bound_cny")):
                lunit = getattr(left, unit_field)
                runit = getattr(right, unit_field)
                lv = normalizer(getattr(left, field), lunit)
                rv = normalizer(getattr(right, field), runit)
                normalized["left"][field] = _canon_dec(lv)
                normalized["right"][field] = _canon_dec(rv)
                if getattr(left, field) is None or \
                        getattr(right, field) is None:
                    diffs[field] = {"verdict": "MISSING", "diff": None}
                    verdicts.append("MISSING")
                    classes.append("MISSING_DATA")
                elif lv is None or rv is None:
                    diffs[field] = {"verdict": "UNIT_UNKNOWN",
                                    "diff": None,
                                    "left_unit": lunit,
                                    "right_unit": runit}
                    verdicts.append("UNIT_UNKNOWN")
                    classes.append("UNIT_MISMATCH")
                else:
                    tol = Decimal(profile[tol_key])
                    if field == "amount":
                        # Versioned relative component, applied as
                        # documented in the profile (never ad hoc).
                        tol = max(tol, Decimal(profile["amount_rel"])
                                  * max(abs(lv), abs(rv)))
                    lev = _precision_evidence(
                        left, field, lunit, getattr(left, field))
                    rev = _precision_evidence(
                        right, field, runit, getattr(right, field))
                    bound = rounding_bound(
                        lev, rev,
                        left_unit_factor=unit_factors[field][lunit],
                        right_unit_factor=unit_factors[field][runit],
                        max_bound=Decimal(profile[cap_key]))
                    verdict, diff = _field_verdict(
                        lv, rv, tolerance_abs=tol, rounding=bound)
                    verdicts.append(verdict)
                    diffs[field] = {
                        "verdict": verdict, "diff": _s(diff),
                        "tolerance_abs": _s(tol),
                        "rounding_bound": _s(bound),
                        "precision_evidence": {
                            "left": lev, "right": rev}}
                    cls = _class_for_verdict(verdict)
                    if cls:
                        classes.append(cls)
            # EXACT_MATCH only when every compared field is exactly
            # equal; any non-zero difference keeps its own class.
            if verdicts and all(v == "EXACT" for v in verdicts) \
                    and not classes:
                classes.append("EXACT_MATCH")
    if indep["status"] != "INDEPENDENT_EVIDENCED":
        classes.append("SOURCE_INDEPENDENCE_UNKNOWN")
    hist_ok = bool(left and right and left.basis_level == "A"
                   and right.basis_level == "A")
    result = _result_for(classes, indep["status"], scope,
                         historical_basis_ok=hist_ok)
    if comparability == "NOT_COMPARABLE" and result not in (
            "CONFLICTED",):
        result = "UNRESOLVED"
    out = {"security_id": security_id, "trade_date": str(trade_date),
           "left_source": left_source, "right_source": right_source,
           "independence": indep, "comparability_status": comparability,
           "difference_classes": sorted(set(classes)),
           "result_status": result, "field_differences": diffs,
           "normalized": normalized,
           "formal_research_eligible": False}
    if persist:
        row = _persist_evidence(
            db, security_id=security_id, data_domain="STOCK_DAILY",
            logical_key=encode_source_record_id(
                ["stock_daily", security_id, trade_date.isoformat()]),
            scope=scope, cutoff=cutoff, observed_at=observed,
            left=_record_ref(left_source, left),
            right=_record_ref(right_source, right),
            independence=indep, comparability_status=comparability,
            classes=classes, result_status=result,
            tolerance_profile="stock-daily-cny-v2",
            normalized_left=normalized["left"],
            normalized_right=normalized["right"],
            field_differences=diffs, comparability_detail=comp,
            supersedes_evidence_id=supersedes_evidence_id)
        out["evidence_id"] = row.id
        out["evidence_hash"] = row.evidence_hash
    return out


# --- 5. corporate-action comparison ---------------------------------------------

def _events_visible(db, security_id, source, ex_date, cutoff):
    rows = db.scalars(select(Quant2CorporateActionVersion).where(
        Quant2CorporateActionVersion.security_id == security_id,
        Quant2CorporateActionVersion.source == source)).all()
    vis = [r for r in rows if _pit_visible(
        r.available_at, cutoff, basis_level=r.basis_level,
        quality_status=r.quality_status)]
    at = [r for r in vis if r.ex_date == ex_date]
    # Latest version per logical event (source_record_id); two
    # differing payloads at the same available instant are a
    # version conflict, never an arbitrary pick.
    by_key, conflict = {}, False
    for r in at:
        cur = by_key.get(r.source_record_id)
        if cur is None or _aware(r.available_at) > \
                _aware(cur.available_at):
            by_key[r.source_record_id] = r
        elif _aware(r.available_at) == _aware(cur.available_at) \
                and r.raw_payload_hash != cur.raw_payload_hash:
            conflict = True
    latest_ex = max((r.ex_date for r in vis if r.ex_date), default=None)
    return sorted(by_key.values(), key=lambda r: r.source_record_id), \
        latest_ex, rows, conflict


def _per_share_factor(unit):
    return {"CNY_PER_10_SHARES": Decimal(1) / Decimal(10),
            "PER_10_SHARES": Decimal(1) / Decimal(10),
            "CNY_PER_SHARE": Decimal(1),
            "PER_SHARE": Decimal(1)}.get(unit)


def compare_corporate_actions(db: Session, security_id: str,
                              ex_date: date, left_source: str,
                              right_source: str, cutoff: datetime, *,
                              scope: str = "CURRENT",
                              observed_at: datetime | None = None,
                              persist: bool = True,
                              supersedes_evidence_id: str | None = None
                              ) -> dict:
    """Aggregate same-ex-date events per source (verified aggregation:
    B04 _aggregate_events, unknown components poison, never zero-fill)
    and compare cash/share/rights components. Currency, units, event
    status, component composition and event granularity are checked
    before any numeric verdict; unprovable caliber stays UNRESOLVED,
    never VERIFIED. Rounding requires reported-precision evidence."""
    parse_stock_identity(security_id)
    cutoff, observed = _aware(cutoff), _aware(observed_at) \
        if observed_at else _now()
    if scope not in ("CURRENT", "HISTORICAL_PIT"):
        raise ValueError("scope must be CURRENT or HISTORICAL_PIT")
    indep = independence_assessment(db, left_source, right_source,
                                    "CORPORATE_ACTION", cutoff)
    sides, classes, comp = {}, [], {"checks": {}}
    for label, source in (("left", left_source), ("right", right_source)):
        events, latest_ex, _, vconflict = _events_visible(
            db, security_id, source, ex_date, cutoff)
        sides[label] = (events, latest_ex)
        if vconflict:
            classes.append("VERSION_CONFLICT")
        if not events:
            classes.append("MISSING_DATA")
            if latest_ex is not None and latest_ex < ex_date:
                classes.append("SOURCE_LAG")
    (lev, lex), (rev, rex) = sides["left"], sides["right"]
    normalized = {"left": {}, "right": {}}
    diffs, comparability = {}, "UNKNOWN"
    if lev and rev:
        currencies = {e.cash_currency for e in lev + rev}
        cash_units = {e.cash_unit for e in lev + rev}
        ratio_units = {e.ratio_unit for e in lev + rev}
        statuses = {e.event_status for e in lev + rev}
        checks = {
            "identity": all(e.security_id == security_id
                            for e in lev + rev),
            "ex_date": all(e.ex_date == ex_date for e in lev + rev),
            "cash_currency": len(currencies) == 1
            and currencies != {"UNKNOWN"},
            "cash_unit_known": all(_per_share_factor(u) is not None
                                   for u in cash_units),
            "ratio_unit_known": all(_per_share_factor(u) is not None
                                    for u in ratio_units),
            "event_status_implemented": statuses == {"IMPLEMENTED"},
            "event_count": {"left": len(lev), "right": len(rev)},
            "subtypes": {"left": [e.event_subtype for e in lev],
                         "right": [e.event_subtype for e in rev]},
            "event_types": {
                "left": sorted(e.event_type for e in lev),
                "right": sorted(e.event_type for e in rev)},
            "announcement_semantics": {
                "left": sorted({e.detail.get(
                    "announcement_semantics", "UNKNOWN")
                    if isinstance(e.detail, dict) else "UNKNOWN"
                    for e in lev}),
                "right": sorted({e.detail.get(
                    "announcement_semantics", "UNKNOWN")
                    if isinstance(e.detail, dict) else "UNKNOWN"
                    for e in rev})}}
        comp["checks"] = checks
        comp["cash_currency"] = sorted(currencies)
        comp["event_status"] = sorted(statuses)
        if len(lev) != len(rev):
            classes.append("EVENT_GRANULARITY_MISMATCH")
        for field in ("record_date", "implementation_date",
                      "payment_date"):
            if {getattr(e, field) for e in lev} != \
                    {getattr(e, field) for e in rev}:
                classes.append("TEMPORAL_MISMATCH")
                comp["checks"][field] = {
                    "left": [_s(getattr(e, field)) for e in lev],
                    "right": [_s(getattr(e, field)) for e in rev]}
        hard_checks = ("identity", "ex_date", "cash_currency",
                       "cash_unit_known", "ratio_unit_known",
                       "event_status_implemented")
        if not checks["cash_unit_known"] or \
                not checks["ratio_unit_known"]:
            classes.append("UNIT_MISMATCH")
        if not checks["cash_currency"] or \
                not checks["event_status_implemented"]:
            classes.append("SEMANTIC_MISMATCH")
        la, ra = _aggregate_events(lev), _aggregate_events(rev)
        for label, agg in (("left", la), ("right", ra)):
            normalized[label] = {
                "cash_per_share": _canon_dec(agg["cash_per_share"]),
                "share_ratio": _canon_dec(agg["share_ratio"]),
                "rights_ratio": _canon_dec(agg["rights_ratio"]),
                "rights_price": _canon_dec(agg["rights_price"]),
                "unknown": agg["unknown"]}
        if not all(checks[k] for k in hard_checks):
            comparability = "NOT_COMPARABLE"
        else:
            comparability = "COMPARABLE"
            profile = TOLERANCE_PROFILES["dividend-cash-per-share-v2"]
            verdicts = []
            # Cash rounding bound: every cash-bearing event on both
            # sides must carry precision evidence in its original
            # unit; bound is the sum of converted half-units, capped.
            evidences, bound = [], Decimal(0)
            for e in lev + rev:
                if e.cash_amount is None:
                    continue
                ev = _precision_evidence(e, "cash_amount",
                                         e.cash_unit, e.cash_amount)
                evidences.append(ev)
                if ev is not None:
                    bound += (Decimal(1).scaleb(
                        -ev["decimal_places"]) / Decimal(2)
                        * _per_share_factor(e.cash_unit))
            if not evidences or any(ev is None for ev in evidences) \
                    or bound > Decimal(
                        profile["cash_max_rounding_bound_per_share"]):
                bound = None
            verdict, diff = _field_verdict(
                la["cash_per_share"], ra["cash_per_share"],
                tolerance_abs=Decimal(profile["cash_abs_per_share"]),
                rounding=bound)
            verdicts.append(verdict)
            diffs["cash_per_share"] = {
                "verdict": verdict, "diff": _s(diff),
                "rounding_bound": _s(bound),
                "precision_evidence": evidences}
            cls = _class_for_verdict(verdict)
            if cls:
                classes.append(cls)
            # Component composition: bonus / capitalization / split
            # must agree separately, not only in total.
            for comp_field in ("bonus_ratio", "capitalization_ratio",
                               "split_ratio"):
                sums = []
                for events in (lev, rev):
                    total = Decimal(0)
                    for e in events:
                        v = _finite(getattr(e, comp_field))
                        if v is None:
                            total = None
                            break
                        total += v * _per_share_factor(e.ratio_unit)
                    sums.append(total)
                verdict, diff = _field_verdict(
                    sums[0], sums[1],
                    tolerance_abs=Decimal(profile["share_ratio_abs"]))
                verdicts.append(verdict)
                diffs[comp_field] = {"verdict": verdict,
                                     "diff": _s(diff)}
                if verdict == "CONFLICT":
                    classes.append("SEMANTIC_MISMATCH")
                elif verdict == "MISSING":
                    classes.append("MISSING_DATA")
                elif verdict == "WITHIN_TOLERANCE":
                    classes.append("WITHIN_TOLERANCE_DIFFERENCE")
            verdict, diff = _field_verdict(
                la["share_ratio"], ra["share_ratio"],
                tolerance_abs=Decimal(profile["share_ratio_abs"]))
            verdicts.append(verdict)
            diffs["share_ratio"] = {"verdict": verdict,
                                    "diff": _s(diff)}
            cls = _class_for_verdict(verdict)
            if cls:
                classes.append(cls)
            # Rights components are part of the event; differing
            # rights can never hide behind matching cash.
            for field, tol in (("rights_ratio",
                                Decimal(profile["share_ratio_abs"])),
                               ("rights_price", Decimal("0.01"))):
                verdict, diff = _field_verdict(
                    la[field], ra[field], tolerance_abs=tol)
                # Both-absent rights aggregate to 0/None in B04:
                # ratio 0==0 is exact; price None==None is absence,
                # not missing data, when neither side has rights.
                if la["rights_ratio"] == 0 and ra["rights_ratio"] == 0:
                    verdict, diff = "EXACT", Decimal(0)
                verdicts.append(verdict)
                diffs[field] = {"verdict": verdict, "diff": _s(diff)}
                cls = _class_for_verdict(verdict)
                if cls:
                    classes.append(cls)
            if verdicts and all(v == "EXACT" for v in verdicts) \
                    and not classes:
                classes.append("EXACT_MATCH")
    if indep["status"] != "INDEPENDENT_EVIDENCED":
        classes.append("SOURCE_INDEPENDENCE_UNKNOWN")
    hist_ok = bool(lev and rev
                   and all(e.basis_level == "A" for e in lev + rev))
    result = _result_for(classes, indep["status"], scope,
                         historical_basis_ok=hist_ok)
    if comparability == "NOT_COMPARABLE" and result != "CONFLICTED":
        result = "UNRESOLVED"
    out = {"security_id": security_id, "ex_date": str(ex_date),
           "left_source": left_source, "right_source": right_source,
           "independence": indep, "comparability_status": comparability,
           "difference_classes": sorted(set(classes)),
           "result_status": result, "field_differences": diffs,
           "normalized": normalized,
           "formal_research_eligible": False}
    if persist:
        lref = _record_ref(left_source, lev[0] if lev else None)
        rref = _record_ref(right_source, rev[0] if rev else None)
        row = _persist_evidence(
            db, security_id=security_id, data_domain="CORPORATE_ACTION",
            logical_key=encode_source_record_id(
                ["corporate_action", security_id, ex_date.isoformat()]),
            scope=scope, cutoff=cutoff, observed_at=observed,
            left=lref, right=rref, independence=indep,
            comparability_status=comparability, classes=classes,
            result_status=result,
            tolerance_profile="dividend-cash-per-share-v2",
            normalized_left=normalized["left"],
            normalized_right=normalized["right"],
            field_differences=diffs, comparability_detail=comp,
            evidence_refs=[e.id for e in lev + rev],
            supersedes_evidence_id=supersedes_evidence_id,
            detail={"left_event_ids": [e.id for e in lev],
                    "right_event_ids": [e.id for e in rev],
                    "left_records": [_record_ref_json(left_source, e)
                                     for e in lev],
                    "right_records": [_record_ref_json(right_source, e)
                                      for e in rev],
                    "left_latest_ex_date": _s(lex),
                    "right_latest_ex_date": _s(rex)})
        out["evidence_id"] = row.id
        out["evidence_hash"] = row.evidence_hash
    return out


# --- 6. adjustment-factor comparison ---------------------------------------------

def compare_adjust_factors(db: Session, security_id: str,
                           effective_date: date, left_source: str,
                           right_source: str, cutoff: datetime, *,
                           prev_effective_date: date | None = None,
                           scope: str = "CURRENT",
                           observed_at: datetime | None = None,
                           persist: bool = True,
                           supersedes_evidence_id: str | None = None
                           ) -> dict:
    """Factor comparison. Absolute cumulative values compare only
    under identical convention AND identical known base; different
    bases compare the step ratio (prev -> effective) only when all
    four participating records pass identity/time/version/caliber/
    availability checks and are fully bound into the evidence.
    Historical PIT requires A-level evidence on every participating
    record. A visible B04 seven-dimension FAIL blocks any VERIFIED
    result here: cross-source agreement never bypasses B04."""
    parse_stock_identity(security_id)
    cutoff, observed = _aware(cutoff), _aware(observed_at) \
        if observed_at else _now()
    if scope not in ("CURRENT", "HISTORICAL_PIT"):
        raise ValueError("scope must be CURRENT or HISTORICAL_PIT")
    if prev_effective_date is not None and \
            not prev_effective_date < effective_date:
        raise ValueError(
            "prev_effective_date must be strictly before "
            "effective_date")
    indep = independence_assessment(db, left_source, right_source,
                                    "ADJUST_FACTOR", cutoff)
    sides, classes = {}, []
    for label, source in (("left", left_source), ("right", right_source)):
        def _at(eff, source=source):
            rows = db.scalars(select(Quant2StockAdjustFactor).where(
                Quant2StockAdjustFactor.security_id == security_id,
                Quant2StockAdjustFactor.effective_date == eff,
                Quant2StockAdjustFactor.source == source)).all()
            return _visible_record(rows, cutoff)
        cur, vc = _at(effective_date)
        prev, prev_vc = _at(prev_effective_date) \
            if prev_effective_date else (None, False)
        sides[label] = (cur, prev)
        if vc or prev_vc:
            classes.append("VERSION_CONFLICT")
        if cur is None:
            classes.append("MISSING_DATA")
        if prev_effective_date and prev is None:
            classes.append("MISSING_DATA")
    (lc, lp), (rc, rp) = sides["left"], sides["right"]
    normalized = {"left": {}, "right": {}}
    diffs, comp, comparability = {}, {"checks": {}}, "UNKNOWN"
    participating = [r for r in (lc, lp, rc, rp) if r is not None]
    if lc is not None and rc is not None:
        comp["checks"] = {
            "identity": all(r.security_id == security_id
                            for r in participating),
            "effective_date": lc.effective_date
            == rc.effective_date == effective_date,
            "prev_effective_date": str(prev_effective_date)
            if prev_effective_date else None,
            "convention": {"left": lc.factor_convention,
                           "right": rc.factor_convention},
            "base_date": {"left": _s(lc.base_date),
                          "right": _s(rc.base_date)}}
        normalized["left"]["factor"] = _canon_dec(lc.factor)
        normalized["right"]["factor"] = _canon_dec(rc.factor)
        same_basis = lc.factor_convention == rc.factor_convention \
            == "CUMULATIVE" and lc.base_date is not None \
            and lc.base_date == rc.base_date
        rel_tol = Decimal(TOLERANCE_PROFILES["factor-ratio-v2"]
                          ["ratio_rel"])

        def _rel_verdict(lv, rv):
            if lv is None or rv is None or lv <= 0 or rv <= 0:
                return "MISSING", None
            rel = abs(lv - rv) / rv
            if rel == 0:
                return "EXACT", rel
            return ("WITHIN_TOLERANCE" if rel <= rel_tol
                    else "CONFLICT"), rel

        if lc.factor_convention != "CUMULATIVE" or \
                rc.factor_convention != "CUMULATIVE":
            classes.append("SEMANTIC_MISMATCH")
            comparability = "NOT_COMPARABLE"
        elif same_basis:
            comparability = "COMPARABLE"
            verdict, rel = _rel_verdict(_finite(lc.factor),
                                        _finite(rc.factor))
            diffs["factor"] = {"verdict": verdict,
                               "rel_diff": _s(rel)}
            cls = _class_for_verdict(verdict)
            if cls:
                classes.append(cls)
            if verdict == "EXACT" and not classes:
                classes.append("EXACT_MATCH")
        else:
            # Different bases: step ratio only, with every one of
            # the four records checked for comparable caliber.
            comp["checks"]["absolute_comparison"] = \
                "REFUSED_DIFFERENT_OR_UNKNOWN_BASE"
            step_problems = []
            for label, cur, prev, source in (
                    ("left", lc, lp, left_source),
                    ("right", rc, rp, right_source)):
                if prev is None:
                    step_problems.append(f"{label}: prev record missing")
                    continue
                if prev.effective_date != prev_effective_date or \
                        not prev.effective_date < cur.effective_date:
                    step_problems.append(
                        f"{label}: prev date not strictly before")
                if prev.factor_convention != "CUMULATIVE" or \
                        cur.factor_convention != "CUMULATIVE":
                    step_problems.append(
                        f"{label}: convention not CUMULATIVE on both")
                if prev.base_date is None or cur.base_date is None \
                        or prev.base_date != cur.base_date:
                    step_problems.append(
                        f"{label}: prev/current base not proven equal")
                if _finite(prev.factor) is None or \
                        _finite(cur.factor) is None or \
                        _finite(prev.factor) <= 0 or \
                        _finite(cur.factor) <= 0:
                    step_problems.append(
                        f"{label}: factor missing/non-positive")
                # No intermediate step may hide inside the ratio.
                between = [r for r in db.scalars(
                    select(Quant2StockAdjustFactor).where(
                        Quant2StockAdjustFactor.security_id
                        == security_id,
                        Quant2StockAdjustFactor.source == source)).all()
                    if prev_effective_date < r.effective_date
                    < effective_date
                    and _pit_visible(
                        r.available_at, cutoff,
                        basis_level=r.basis_level,
                        quality_status=r.quality_status)]
                if between:
                    step_problems.append(
                        f"{label}: intermediate factor step visible "
                        "between prev and effective date")
            comp["checks"]["step_problems"] = step_problems
            if step_problems:
                comparability = "NOT_COMPARABLE"
                classes.append("SEMANTIC_MISMATCH")
                diffs["step_ratio"] = {"verdict": "MISSING",
                                       "diff": None}
            else:
                comparability = "COMPARABLE"
                ratios = {
                    "left": _finite(lc.factor) / _finite(lp.factor),
                    "right": _finite(rc.factor) / _finite(rp.factor)}
                normalized["left"]["step_ratio"] = _canon_dec(
                    ratios["left"])
                normalized["right"]["step_ratio"] = _canon_dec(
                    ratios["right"])
                verdict, rel = _rel_verdict(ratios["left"],
                                            ratios["right"])
                diffs["step_ratio"] = {"verdict": verdict,
                                       "rel_diff": _s(rel)}
                cls = _class_for_verdict(verdict)
                if cls:
                    classes.append(cls)
                if verdict == "EXACT" and not classes:
                    classes.append("EXACT_MATCH")
    if indep["status"] != "INDEPENDENT_EVIDENCED":
        classes.append("SOURCE_INDEPENDENCE_UNKNOWN")
    # Historical PIT: EVERY participating record needs A-level
    # evidence (current and prev, both sources).
    hist_ok = bool(lc and rc and lc.basis_level == "A"
                   and rc.basis_level == "A"
                   and (prev_effective_date is None or bool(
                       lp and rp and lp.basis_level == "A"
                       and rp.basis_level == "A")))
    result = _result_for(classes, indep["status"], scope,
                         historical_basis_ok=hist_ok)
    if comparability == "NOT_COMPARABLE" and result != "CONFLICTED":
        result = "UNRESOLVED"
    # B04 gate: a visible seven-dimension FAIL (e.g. 300750 numeric)
    # blocks VERIFIED here; absence of B04 evidence is recorded and
    # formal eligibility stays False regardless.
    b04 = factor_b04_status(db, security_id, effective_date,
                            observed)
    b04_fail = b04.get("status") == "B04_EVIDENCE" and any(
        v == "FAIL" for v in b04.get("dimensions", {}).values())
    if b04_fail and result in ("VERIFIED_CURRENT",
                               "VERIFIED_HISTORICAL_PIT"):
        result = "PENDING_VERIFICATION"
        if "UNRESOLVED" not in classes:
            classes.append("UNRESOLVED")
    out = {"security_id": security_id,
           "effective_date": str(effective_date),
           "left_source": left_source, "right_source": right_source,
           "independence": indep, "comparability_status": comparability,
           "difference_classes": sorted(set(classes)),
           "result_status": result, "field_differences": diffs,
           "normalized": normalized,
           "formal_research_eligible": False,
           "b04_status": b04.get("status"),
           "b04_gate": "cross-source match never substitutes B04 "
                       "seven-dimension factor verification"}
    if persist:
        bound = {
            "left_current": _record_ref_json(left_source, lc),
            "left_prev": _record_ref_json(left_source, lp),
            "right_current": _record_ref_json(right_source, rc),
            "right_prev": _record_ref_json(right_source, rp)}
        row = _persist_evidence(
            db, security_id=security_id, data_domain="ADJUST_FACTOR",
            logical_key=encode_source_record_id(
                ["adjust_factor", security_id,
                 effective_date.isoformat()]),
            scope=scope, cutoff=cutoff, observed_at=observed,
            left=_record_ref(left_source, lc),
            right=_record_ref(right_source, rc),
            independence=indep, comparability_status=comparability,
            classes=classes, result_status=result,
            tolerance_profile="factor-ratio-v2",
            normalized_left=normalized["left"],
            normalized_right=normalized["right"],
            field_differences=diffs, comparability_detail=comp,
            evidence_refs=[r.id for r in participating],
            supersedes_evidence_id=supersedes_evidence_id,
            detail={"bound_records": bound,
                    "prev_effective_date": str(prev_effective_date)
                    if prev_effective_date else None,
                    "b04_status": b04.get("status"),
                    "b04_evidence_id": b04.get("evidence_id")})
        out["evidence_id"] = row.id
        out["evidence_hash"] = row.evidence_hash
    return out


def factor_b04_status(db: Session, security_id: str,
                      effective_date: date, cutoff: datetime) -> dict:
    """Read-only view of B04 seven-dimension evidence visible at cutoff
    (verified_at and verification_cutoff both strictly before the
    query cutoff, except an exact-cutoff verification is visible to a
    later query). B05 never upgrades these dimensions."""
    parse_stock_identity(security_id)
    cutoff = _aware(cutoff)
    rows = [r for r in db.scalars(
        select(Quant2FactorVerificationEvidence).where(
            Quant2FactorVerificationEvidence.security_id == security_id,
            Quant2FactorVerificationEvidence.factor_effective_date
            == effective_date)).all()
        if _aware(r.verified_at) < cutoff
        and _aware(r.verification_cutoff) < cutoff]
    if not rows:
        return {"status": "NO_B04_EVIDENCE_VISIBLE_AT_CUTOFF",
                "formal_research_eligible": False}
    r = sorted(rows, key=lambda x: (_aware(x.verified_at), x.id))[-1]
    return {"status": "B04_EVIDENCE", "evidence_id": r.id,
            "dimensions": {
                "convention": r.dim_convention,
                "effective_date": r.dim_effective_date,
                "event_mapping": r.dim_event_mapping,
                "numeric": r.dim_numeric,
                "source_authenticity": r.dim_source_authenticity,
                "historical_availability":
                r.dim_historical_availability,
                "revision_completeness": r.dim_revision_completeness},
            "scope_current_semantics": r.scope_current_semantics,
            "scope_historical_pit": r.scope_historical_pit,
            "numeric_rel_diff": _s(r.numeric_rel_diff),
            "formal_research_eligible": r.formal_research_eligible}


# --- 7. PIT status / conflicts / governance --------------------------------------

def _evidence_row_visible(row, cutoff) -> bool:
    """Evidence visibility under the unified PIT predicate: the
    evidence itself, its verification cutoff and every bound source
    record must precede the query cutoff (bound records strictly
    before the verification cutoff)."""
    if not _pit_visible(row.available_at, cutoff):
        return False
    if not _aware(row.verification_cutoff) < cutoff:
        return False
    if not _aware(row.observed_at) < cutoff:
        return False
    for avail in (row.left_available_at, row.right_available_at):
        if avail is not None and not _aware(avail) < \
                _aware(row.verification_cutoff):
            return False
    return True


def _evidence_visible(db, cutoff, security_id=None, data_domain=None):
    q = select(Quant2CrossSourceEvidence)
    if security_id:
        q = q.where(Quant2CrossSourceEvidence.security_id == security_id)
    if data_domain:
        q = q.where(Quant2CrossSourceEvidence.data_domain == data_domain)
    rows = [r for r in db.scalars(q).all()
            if _evidence_row_visible(r, cutoff)]
    return sorted(rows, key=lambda r: (_aware(r.available_at), r.id))


def _governance_visible(db, evidence_row, cutoff):
    """Governance actions visible at cutoff for one evidence row.
    An action counts only if it is PIT-visible, strictly after the
    evidence became available, and its prev-action chain is intact
    in strict time order. Backdated or future actions never appear
    in a historical state."""
    rows = db.scalars(select(Quant2ConflictGovernanceVersion).where(
        Quant2ConflictGovernanceVersion.evidence_id
        == evidence_row.id)).all()
    rows = sorted(rows, key=lambda r: (_aware(r.available_at), r.id))
    visible, prev = [], None
    for r in rows:
        if not _pit_visible(r.available_at, cutoff):
            continue
        if not _aware(r.available_at) > \
                _aware(evidence_row.available_at):
            continue  # governance cannot predate its evidence
        expected_prev = prev.id if prev else None
        if r.prev_action_id != expected_prev:
            continue  # broken/forged chain: fail-closed
        if prev is not None and not _aware(r.available_at) > \
                _aware(prev.available_at):
            continue
        visible.append(r)
        prev = r
    return visible


def evidence_out(db, row, cutoff):
    superseded = any(
        _supersedes_valid_at(e, row, cutoff)
        for e in db.scalars(select(Quant2CrossSourceEvidence).where(
            Quant2CrossSourceEvidence.supersedes_evidence_id
            == row.id)).all())
    actions = _governance_visible(db, row, cutoff)
    return {
        "id": row.id, "security_id": row.security_id,
        "data_domain": row.data_domain, "logical_key": row.logical_key,
        "comparison_scope": row.comparison_scope,
        "verification_cutoff": _aware(row.verification_cutoff)
        .isoformat(),
        "available_at": _aware(row.available_at).isoformat(),
        "left_source": row.left_source,
        "left_record_id": row.left_record_id,
        "left_version": row.left_version,
        "left_raw_payload_hash": row.left_raw_payload_hash,
        "right_source": row.right_source,
        "right_record_id": row.right_record_id,
        "right_version": row.right_version,
        "right_raw_payload_hash": row.right_raw_payload_hash,
        "source_count": row.source_count,
        "independent_source_count": row.independent_source_count,
        "independence_status": row.independence_status,
        "comparability_status": row.comparability_status,
        "difference_classes": row.difference_classes,
        "result_status": "SUPERSEDED" if superseded
        else row.result_status,
        "stored_result_status": row.result_status,
        "rule_version": row.rule_version,
        "tolerance_profile": row.tolerance_profile,
        "normalized_left": row.normalized_left,
        "normalized_right": row.normalized_right,
        "field_differences": row.field_differences,
        "comparability_detail": row.comparability_detail,
        "independence_detail": row.independence_detail,
        "evidence_refs": row.evidence_refs,
        "detail": row.detail,
        "formal_research_eligible": False,
        "selected_candidate_source": row.selected_candidate_source,
        "selection_basis": row.selection_basis,
        "selection_scope": row.selection_scope,
        "supersedes_evidence_id": row.supersedes_evidence_id,
        "evidence_hash": row.evidence_hash,
        "governance_actions": [{
            "id": a.id, "action": a.action, "actor": a.actor,
            "basis": a.basis, "scope": a.scope,
            "selected_candidate_source": a.selected_candidate_source,
            "selected_candidate_record_id":
            a.selected_candidate_record_id,
            "prev_action_id": a.prev_action_id,
            "available_at": _aware(a.available_at).isoformat()}
            for a in actions]}


def _counts(items, key):
    out = {}
    for i in items:
        out[i[key]] = out.get(i[key], 0) + 1
    return out


def status_at_cutoff(db: Session, security_id: str, cutoff: datetime,
                     data_domain: str | None = None) -> dict:
    """Verification state reproducible at a historical cutoff: only
    evidence (and governance) PIT-visible at cutoff. Effective
    (current-at-cutoff) results and stored audit results are
    counted separately; superseded rows are audit history, not
    current state."""
    parse_stock_identity(security_id)
    cutoff = _aware(cutoff)
    rows = _evidence_visible(db, cutoff, security_id, data_domain)
    items = [evidence_out(db, r, cutoff) for r in rows]
    return {"security_id": security_id, "cutoff": cutoff.isoformat(),
            "evidence_visible": len(items),
            "by_result": _counts(items, "result_status"),
            "audit_by_stored_result":
            _counts(items, "stored_result_status"),
            "superseded": sum(1 for i in items
                              if i["result_status"] == "SUPERSEDED"),
            "items": items, "formal_research_eligible": False,
            "formal_blocker": "CROSS_SOURCE_NECESSARY_NOT_SUFFICIENT"}


def list_conflicts(db: Session, cutoff: datetime | None = None,
                   security_id: str | None = None) -> dict:
    """Current-at-cutoff conflicts only; superseded conflicts are
    reported separately as audit history."""
    cutoff = _aware(cutoff) if cutoff else _now()
    rows = _evidence_visible(db, cutoff, security_id)
    items = [evidence_out(db, r, cutoff) for r in rows]
    current = [i for i in items if i["result_status"] in
               ("CONFLICTED", "UNRESOLVED")]
    superseded = [i for i in items
                  if i["result_status"] == "SUPERSEDED"
                  and i["stored_result_status"] in
                  ("CONFLICTED", "UNRESOLVED")]
    return {"cutoff": cutoff.isoformat(), "conflicts": current,
            "count": len(current),
            "superseded_conflicts": superseded,
            "superseded_count": len(superseded)}


GOVERNANCE_SCOPES = ("CURRENT", "HISTORICAL_PIT",
                     "CURRENT_DISPLAY_ONLY")


def record_governance_action(db: Session, evidence_id: str, action: str,
                             *, actor: str, basis: str, scope: str,
                             selected_candidate_source: str | None = None,
                             selected_candidate_record_id: str | None
                             = None,
                             observed_at: datetime | None = None) -> dict:
    """Append a governance action. Candidate selection may only
    choose a record actually bound by this evidence (source and
    record id must match the binding), records basis + scope and
    retains originals; it never changes the evidence result or
    formal eligibility, and never deletes. Time order is strict:
    observed_at must be after the evidence availability and after
    every prior action; no time-offset tolerance is applied."""
    if action not in GOVERNANCE_ACTIONS:
        raise ValueError(f"action must be one of {GOVERNANCE_ACTIONS}")
    if not actor or not basis or not scope:
        raise ValueError("actor, basis and scope are required")
    if scope not in GOVERNANCE_SCOPES:
        raise ValueError(f"scope must be one of {GOVERNANCE_SCOPES}")
    ev = db.get(Quant2CrossSourceEvidence, evidence_id)
    if ev is None:
        raise ValueError(f"evidence {evidence_id} not found")
    bound = {ev.left_source: ev.left_record_id,
             ev.right_source: ev.right_record_id}
    if action == "SELECTED_CANDIDATE":
        if not selected_candidate_source:
            raise ValueError("SELECTED_CANDIDATE requires a source")
        if selected_candidate_source not in bound:
            raise ValueError("selected candidate must be a compared "
                             "source")
        bound_id = bound[selected_candidate_source]
        if bound_id is None:
            raise ValueError("selected candidate side has no bound "
                             "record to select")
        if selected_candidate_record_id is not None and \
                selected_candidate_record_id != bound_id:
            raise ValueError("selected candidate record is not the "
                             "record bound by this evidence")
        selected_candidate_record_id = bound_id
    elif selected_candidate_source is not None or \
            selected_candidate_record_id is not None:
        if selected_candidate_source not in bound or \
                selected_candidate_record_id != \
                bound.get(selected_candidate_source):
            raise ValueError("candidate selection must match the "
                             "evidence binding")
    observed = _aware(observed_at) if observed_at else _now()
    if not observed > _aware(ev.available_at):
        raise ValueError("governance observed_at must be strictly "
                         "after evidence available_at")
    prior = db.scalars(select(Quant2ConflictGovernanceVersion).where(
        Quant2ConflictGovernanceVersion.evidence_id
        == evidence_id)).all()
    if prior and not observed > max(_aware(a.available_at)
                                    for a in prior):
        raise ValueError("governance observed_at must be strictly "
                         "after every prior action (no backdating, "
                         "no time-offset tolerance)")
    # Strictly-before predicate: prior actions only, no offset.
    prev = _governance_visible(db, ev, observed)
    row = Quant2ConflictGovernanceVersion(
        evidence_id=evidence_id, security_id=ev.security_id,
        market=ev.market, code=ev.code, action=action, actor=actor,
        basis=basis, scope=scope,
        selected_candidate_source=selected_candidate_source,
        selected_candidate_record_id=selected_candidate_record_id,
        observed_at=observed, available_at=observed,
        prev_action_id=prev[-1].id if prev else None,
        action_hash=_hash({
            "evidence_id": evidence_id,
            "evidence_hash": ev.evidence_hash, "action": action,
            "actor": actor, "basis": basis, "scope": scope,
            "selected_candidate_source": selected_candidate_source,
            "selected_candidate_record_id":
            selected_candidate_record_id,
            "prev_action_id": prev[-1].id if prev else None,
            "observed_at": observed.isoformat()}),
        detail={"evidence_result_status": ev.result_status,
                "formal_research_eligible": False})
    db.add(row)
    db.commit()
    return {"id": row.id, "evidence_id": evidence_id, "action": action,
            "selected_candidate_source": selected_candidate_source,
            "selected_candidate_record_id":
            selected_candidate_record_id,
            "available_at": observed.isoformat(),
            "formal_research_eligible": False}


def coverage_report(db: Session, cutoff: datetime | None = None) -> dict:
    """Coverage at cutoff under the unified PIT predicate. Effective
    current-at-cutoff results and stored audit results are separate;
    superseded evidence never inflates verified coverage."""
    cutoff = _aware(cutoff) if cutoff else _now()
    lineage = list_source_lineage(db, cutoff)
    rows = _evidence_visible(db, cutoff)
    items = [evidence_out(db, r, cutoff) for r in rows]
    by_result = _counts(items, "result_status")
    return {
        "cutoff": cutoff.isoformat(),
        "lineage_versions_visible": len(lineage["items"]),
        "catalog_not_visible_at_cutoff":
        lineage["catalog_not_visible_at_cutoff"],
        "evidence_visible": len(items), "by_result": by_result,
        "audit_by_stored_result":
        _counts(items, "stored_result_status"),
        "superseded": by_result.get("SUPERSEDED", 0),
        "verified_current": by_result.get("VERIFIED_CURRENT", 0),
        "verified_historical_pit":
        by_result.get("VERIFIED_HISTORICAL_PIT", 0),
        "conflicted": by_result.get("CONFLICTED", 0),
        "unresolved": by_result.get("UNRESOLVED", 0),
        "data_coverage_gate": "PARTIAL",
        "cross_source_verified_gate": "BLOCKED",
        "source_independence_gate": "UNKNOWN",
        "authoritative_calendar_gate": "UNKNOWN",
        "formal_research_gate": "BLOCKED"}


# --- 8. controlled small-sample validation task ----------------------------------

def run_small_sample_validation(db: Session, provider, security_id: str,
                                *, limit_recent: int = 10) -> dict:
    """Allowlisted 3-sample controlled task: seed lineage, collect
    sina/tx unadjusted bars + cninfo/sina dividends + sina factors via
    the existing governed collectors (failures recorded, never
    fabricated, no retry storm), then compare at cutoff=now.
    Eastmoney/BaoStock are NOT hammered here: their 2026-12-18
    rate-limit / connection-reset evidence stands until a separate
    low-frequency probe is authorized."""
    parse_stock_identity(security_id)
    if security_id not in SAMPLE_ALLOWLIST:
        raise ValueError(
            f"controlled sample allowlist {SAMPLE_ALLOWLIST}; "
            f"{security_id} refused (no bulk collection in B05)")
    seed = seed_source_lineage(db)
    steps = {}
    steps["sina_daily"] = collect_stock(
        db, provider, security_id, source_kind="akshare_sina",
        limit_recent=limit_recent)
    steps["tx_daily"] = collect_stock(
        db, provider, security_id, source_kind="akshare_tx",
        limit_recent=limit_recent)
    steps["cninfo_dividend"] = collect_corporate_actions(
        db, provider, security_id,
        source_kind="akshare_cninfo_dividend", limit_recent=40)
    steps["sina_dividend"] = collect_corporate_actions(
        db, provider, security_id,
        source_kind="akshare_sina_dividend", limit_recent=40)
    steps["sina_factor"] = collect_adjust_factors(
        db, provider, security_id)
    cutoff = _now() + timedelta(seconds=1)
    comparisons = []
    bars = db.scalars(select(Quant2StockDailyVersion).where(
        Quant2StockDailyVersion.security_id == security_id,
        Quant2StockDailyVersion.source == "akshare_sina")).all()
    if bars:
        latest = max(r.trade_date for r in bars)
        comparisons.append(compare_stock_daily(
            db, security_id, latest, "akshare_sina", "akshare_tx",
            cutoff))
    events = db.scalars(select(Quant2CorporateActionVersion).where(
        Quant2CorporateActionVersion.security_id == security_id)).all()
    ex_dates = sorted({r.ex_date for r in events if r.ex_date})
    if ex_dates:
        comparisons.append(compare_corporate_actions(
            db, security_id, ex_dates[-1], "akshare_cninfo_dividend",
            "akshare_sina_dividend", cutoff))
    return {"security_id": security_id, "seed": seed, "steps": steps,
            "comparisons": comparisons,
            "formal_research_eligible": False}
