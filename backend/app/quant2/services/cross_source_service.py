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

RULE_VERSION = "cross-source-v1"
DATA_DOMAINS = ("STOCK_DAILY", "ADJUST_FACTOR", "CORPORATE_ACTION",
                "FUND_NAV", "FUND_PROFILE", "ETF_DAILY", "INDEX_DAILY",
                "COMMODITY", "UNKNOWN")
DIFFERENCE_CLASSES = (
    "EXACT_MATCH", "ROUNDING_DIFFERENCE", "UNIT_MISMATCH",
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
TOLERANCE_PROFILES = {
    "stock-daily-cny-v1": {
        "domain": "STOCK_DAILY", "version": "v1",
        "price_abs": "0.01", "volume_abs_shares": "1",
        "amount_abs_cny": "1", "amount_rel": "0.000001",
        "source": "A-share minimum price tick 0.01 CNY; volume/amount "
                  "reported as integers (shares / CNY)",
        "conditions": "CNY unadjusted bars, known units only"},
    "dividend-cash-per-share-v1": {
        "domain": "CORPORATE_ACTION", "version": "v1",
        "cash_abs_per_share": "0.00005",
        "source": "half of the coarsest reported precision evidenced "
                  "2026-12-18 (sina 3dp per-10-shares vs cninfo 4dp): "
                  "0.0005 per 10 shares = 0.00005 per share",
        "conditions": "cash normalized to CNY/share; rounding class "
                      "additionally requires precision evidence"},
    "factor-ratio-v1": {
        "domain": "ADJUST_FACTOR", "version": "v1",
        "ratio_rel": "0.000001",
        "source": "B04 DEFAULT_TOLERANCE retained unchanged; 300750 "
                  "rel diff 2.34e-5 stays FAIL (no widening)",
        "conditions": "same CUMULATIVE convention; step ratio only "
                      "when bases differ"},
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
            not rec.get("independence_evidence_ref"):
        raise ValueError("INDEPENDENT_EVIDENCED requires an evidence ref")
    payload = _lineage_payload(rec)
    ph = _hash(payload)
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


def _lineage_visible(db, provider_id, data_domain, cutoff):
    rows = db.scalars(select(Quant2SourceLineageVersion).where(
        Quant2SourceLineageVersion.provider_id == provider_id,
        Quant2SourceLineageVersion.data_domain == data_domain)).all()
    vis = [r for r in rows if r.available_at is not None
           and _aware(r.available_at) < cutoff
           and r.basis_level in ("A", "B")]
    if not vis:
        return None
    top = max(_aware(r.available_at) for r in vis)
    return sorted([r for r in vis if _aware(r.available_at) == top],
                  key=lambda r: r.id)[0]


def _lineage_visible_any(db, provider_id, cutoff):
    rows = db.scalars(select(Quant2SourceLineageVersion).where(
        Quant2SourceLineageVersion.provider_id == provider_id)).all()
    vis = [r for r in rows if r.available_at is not None
           and _aware(r.available_at) < cutoff
           and r.basis_level in ("A", "B")]
    if not vis:
        return None
    top = max(_aware(r.available_at) for r in vis)
    return sorted([r for r in vis if _aware(r.available_at) == top],
                  key=lambda r: r.id)[0]


def list_source_lineage(db: Session, cutoff: datetime | None = None):
    cutoff = _aware(cutoff) if cutoff else _now()
    keys = {(r.provider_id, r.data_domain) for r in db.scalars(
        select(Quant2SourceLineageVersion)).all()}
    items = []
    for provider_id, domain in sorted(keys):
        row = _lineage_visible(db, provider_id, domain, cutoff)
        if row is not None:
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
    cutoff. Same provider or same evidenced upstream => SAME_UPSTREAM
    (pseudo-independence). Different upstreams count as independent
    ONLY with evidenced independence claims on both sides; otherwise
    UNKNOWN and independent_source_count stays None (never guessed)."""
    cutoff = _aware(cutoff)
    left = _lineage_visible(db, left_source, data_domain, cutoff)
    right = _lineage_visible(db, right_source, data_domain, cutoff)
    # upstream identity is provider-level: a factor interface and a
    # daily interface of the same upstream are still pseudo-independent
    # across domains, so fall back to any-domain lineage for identity
    if left is None:
        left = _lineage_visible_any(db, left_source, cutoff)
    if right is None:
        right = _lineage_visible_any(db, right_source, cutoff)
    detail = {
        "left_source": left_source, "right_source": right_source,
        "left_upstream": left.upstream_source_id if left else None,
        "right_upstream": right.upstream_source_id if right else None,
        "left_lineage_version": left.version if left else None,
        "right_lineage_version": right.version if right else None,
        "lineage_visible_at_cutoff": bool(left and right)}
    if left_source == right_source:
        status, count = "SAME_UPSTREAM", 1
        detail["reason"] = "identical provider_id"
    elif left is not None and right is not None \
            and left.upstream_source_id \
            and left.upstream_source_id == right.upstream_source_id:
        status, count = "SAME_UPSTREAM", 1
        detail["reason"] = ("same upstream via different interface/"
                            "library/aggregator: pseudo-independence")
    elif left is not None and right is not None \
            and left.upstream_source_id and right.upstream_source_id \
            and left.independence_status == "INDEPENDENT_EVIDENCED" \
            and right.independence_status == "INDEPENDENT_EVIDENCED" \
            and left.independence_evidence_ref \
            and right.independence_evidence_ref:
        status, count = "INDEPENDENT_EVIDENCED", 2
        detail["reason"] = "distinct upstreams with evidence refs"
        detail["evidence_refs"] = [left.independence_evidence_ref,
                                   right.independence_evidence_ref]
    else:
        status, count = "UNKNOWN", None
        detail["reason"] = ("independence not proven (missing lineage "
                            "at cutoff, unknown upstream, or no "
                            "independence evidence)")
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


def _decimal_places(v) -> int | None:
    d = _finite(v)
    if d is None:
        return None
    exp = d.normalize().as_tuple().exponent  # DB Numeric scale padding
    # (280.24230000) must not fabricate reported precision
    return max(0, -exp) if isinstance(exp, int) else None


def rounding_bound(left_value, right_value, *, divisor=Decimal(1)):
    """Half-unit of the coarser reported precision, in normalized
    units. Evidence-based: derived from the values' own decimal
    places, never from a widened tolerance."""
    lp, rp = _decimal_places(left_value), _decimal_places(right_value)
    if lp is None or rp is None:
        return None
    coarse = min(lp, rp)
    return (Decimal(1).scaleb(-coarse) / Decimal(2)) / divisor


def _field_verdict(left, right, *, tolerance_abs, rounding=None):
    """EXACT / ROUNDING / WITHIN_TOLERANCE / CONFLICT / MISSING."""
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


# --- 3. evidence persistence --------------------------------------------------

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
        "field_differences": field_differences}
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
    vis = [r for r in rows if r.available_at is not None
           and _aware(r.available_at) < cutoff
           and r.quality_status in VALID_QUALITY
           and r.basis_level in ("A", "B")]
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
            "available_at": _aware(row.available_at)
            if row.available_at else None}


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
        checks = {
            "identity": left.security_id == right.security_id
            == security_id,
            "market": left.market == right.market,
            "trade_date": left.trade_date == right.trade_date
            == trade_date,
            "currency": left.currency == right.currency,
            "adjustment_basis": left.adjustment == right.adjustment
            and left.adjustment != "UNKNOWN",
            "shared_cutoff": True}
        comp["checks"] = checks
        comp["adjustment"] = {"left": left.adjustment,
                              "right": right.adjustment}
        if not checks["adjustment_basis"]:
            classes.append("SEMANTIC_MISMATCH")
        if not all(checks.values()):
            comparability = "NOT_COMPARABLE"
        else:
            comparability = "COMPARABLE"
            profile = TOLERANCE_PROFILES["stock-daily-cny-v1"]
            price_tol = Decimal(profile["price_abs"])
            for field in ("open", "high", "low", "close"):
                lv, rv = _finite(getattr(left, field)), \
                    _finite(getattr(right, field))
                normalized["left"][field] = _canon_dec(lv)
                normalized["right"][field] = _canon_dec(rv)
                verdict, diff = _field_verdict(
                    lv, rv, tolerance_abs=price_tol,
                    rounding=rounding_bound(lv, rv))
                diffs[field] = {"verdict": verdict, "diff": _s(diff)}
                if verdict == "MISSING":
                    classes.append("MISSING_DATA")
                elif verdict == "ROUNDING":
                    classes.append("ROUNDING_DIFFERENCE")
                elif verdict == "CONFLICT":
                    classes.append("NUMERIC_CONFLICT")
            for field, unit_field, normalizer, tol_key in (
                    ("volume", "volume_unit", normalize_volume,
                     "volume_abs_shares"),
                    ("amount", "amount_unit", normalize_amount,
                     "amount_abs_cny")):
                lv = normalizer(getattr(left, field),
                                getattr(left, unit_field))
                rv = normalizer(getattr(right, field),
                                getattr(right, unit_field))
                normalized["left"][field] = _canon_dec(lv)
                normalized["right"][field] = _canon_dec(rv)
                if getattr(left, field) is None or \
                        getattr(right, field) is None:
                    diffs[field] = {"verdict": "MISSING", "diff": None}
                    classes.append("MISSING_DATA")
                elif lv is None or rv is None:
                    diffs[field] = {"verdict": "UNIT_UNKNOWN",
                                    "diff": None,
                                    "left_unit": getattr(left, unit_field),
                                    "right_unit":
                                    getattr(right, unit_field)}
                    classes.append("UNIT_MISMATCH")
                else:
                    verdict, diff = _field_verdict(
                        lv, rv,
                        tolerance_abs=Decimal(profile[tol_key]))
                    diffs[field] = {"verdict": verdict, "diff": _s(diff)}
                    if verdict == "CONFLICT":
                        classes.append("NUMERIC_CONFLICT")
            if not classes:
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
            tolerance_profile="stock-daily-cny-v1",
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
    vis = [r for r in rows if r.available_at is not None
           and _aware(r.available_at) < cutoff
           and r.quality_status in VALID_QUALITY
           and r.basis_level in ("A", "B")]
    at = [r for r in vis if r.ex_date == ex_date]
    # latest version per logical event (source_record_id)
    by_key = {}
    for r in at:
        cur = by_key.get(r.source_record_id)
        if cur is None or _aware(r.available_at) > \
                _aware(cur.available_at):
            by_key[r.source_record_id] = r
    latest_ex = max((r.ex_date for r in vis if r.ex_date), default=None)
    return sorted(by_key.values(), key=lambda r: r.source_record_id), \
        latest_ex, rows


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
    and compare cash/share components. Granularity differences (e.g.
    annual+special split vs single row) and supplier lag are classified,
    never silently resolved."""
    parse_stock_identity(security_id)
    cutoff, observed = _aware(cutoff), _aware(observed_at) \
        if observed_at else _now()
    indep = independence_assessment(db, left_source, right_source,
                                    "CORPORATE_ACTION", cutoff)
    sides, classes, comp = {}, [], {"checks": {}}
    for label, source in (("left", left_source), ("right", right_source)):
        events, latest_ex, _ = _events_visible(
            db, security_id, source, ex_date, cutoff)
        sides[label] = (events, latest_ex)
        if not events:
            classes.append("MISSING_DATA")
            if latest_ex is not None and latest_ex < ex_date:
                classes.append("SOURCE_LAG")
    (lev, lex), (rev, rex) = sides["left"], sides["right"]
    normalized = {"left": {}, "right": {}}
    diffs, comparability = {}, "UNKNOWN"
    if lev and rev:
        comp["checks"] = {
            "identity": True, "ex_date": True,
            "event_count": {"left": len(lev), "right": len(rev)},
            "subtypes": {"left": [e.event_subtype for e in lev],
                         "right": [e.event_subtype for e in rev]},
            "announcement_semantics": {
                "left": sorted({e.detail.get(
                    "announcement_semantics", "UNKNOWN")
                    if isinstance(e.detail, dict) else "UNKNOWN"
                    for e in lev}),
                "right": sorted({e.detail.get(
                    "announcement_semantics", "UNKNOWN")
                    if isinstance(e.detail, dict) else "UNKNOWN"
                    for e in rev})}}
        if len(lev) != len(rev):
            classes.append("EVENT_GRANULARITY_MISMATCH")
        if {e.record_date for e in lev} != {e.record_date for e in rev}:
            classes.append("TEMPORAL_MISMATCH")
            comp["checks"]["record_date"] = {
                "left": [_s(e.record_date) for e in lev],
                "right": [_s(e.record_date) for e in rev]}
        la, ra = _aggregate_events(lev), _aggregate_events(rev)
        for label, agg in (("left", la), ("right", ra)):
            normalized[label] = {
                "cash_per_share": _canon_dec(agg["cash_per_share"]),
                "share_ratio": _canon_dec(agg["share_ratio"]),
                "unknown": agg["unknown"]}
        comparability = "COMPARABLE"
        profile = TOLERANCE_PROFILES["dividend-cash-per-share-v1"]
        # rounding evidence from raw reported cash precision (per-10)
        lraw = [e.cash_amount for e in lev if e.cash_amount is not None]
        rraw = [e.cash_amount for e in rev if e.cash_amount is not None]
        bound = None
        if len(lraw) == 1 and len(rraw) == 1:
            bound = rounding_bound(lraw[0], rraw[0],
                                   divisor=Decimal(10))
        verdict, diff = _field_verdict(
            la["cash_per_share"], ra["cash_per_share"],
            tolerance_abs=Decimal(profile["cash_abs_per_share"]),
            rounding=bound)
        diffs["cash_per_share"] = {"verdict": verdict, "diff": _s(diff),
                                   "rounding_bound": _s(bound)}
        if verdict == "MISSING":
            classes.append("MISSING_DATA")
        elif verdict == "ROUNDING":
            classes.append("ROUNDING_DIFFERENCE")
        elif verdict == "CONFLICT":
            classes.append("NUMERIC_CONFLICT")
        verdict, diff = _field_verdict(
            la["share_ratio"], ra["share_ratio"],
            tolerance_abs=Decimal("0.00000001"))
        diffs["share_ratio"] = {"verdict": verdict, "diff": _s(diff)}
        if verdict == "MISSING":
            classes.append("MISSING_DATA")
        elif verdict == "CONFLICT":
            classes.append("NUMERIC_CONFLICT")
        if not classes:
            classes.append("EXACT_MATCH")
    if indep["status"] != "INDEPENDENT_EVIDENCED":
        classes.append("SOURCE_INDEPENDENCE_UNKNOWN")
    hist_ok = bool(lev and rev
                   and all(e.basis_level == "A" for e in lev + rev))
    result = _result_for(classes, indep["status"], scope,
                         historical_basis_ok=hist_ok)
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
            tolerance_profile="dividend-cash-per-share-v1",
            normalized_left=normalized["left"],
            normalized_right=normalized["right"],
            field_differences=diffs, comparability_detail=comp,
            evidence_refs=[e.id for e in lev + rev],
            supersedes_evidence_id=supersedes_evidence_id,
            detail={"left_event_ids": [e.id for e in lev],
                    "right_event_ids": [e.id for e in rev],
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
    """Factor comparison. Absolute cumulative values compare only under
    identical convention AND identical known base; different/unknown
    bases compare the step ratio (prev -> effective) when both sides
    evidence it, else NOT_COMPARABLE. Never bypasses B04 verification:
    a cross-source match here does not verify the factor."""
    parse_stock_identity(security_id)
    cutoff, observed = _aware(cutoff), _aware(observed_at) \
        if observed_at else _now()
    indep = independence_assessment(db, left_source, right_source,
                                    "ADJUST_FACTOR", cutoff)
    sides, classes = {}, []
    for label, source in (("left", left_source), ("right", right_source)):
        def _at(eff):
            rows = db.scalars(select(Quant2StockAdjustFactor).where(
                Quant2StockAdjustFactor.security_id == security_id,
                Quant2StockAdjustFactor.effective_date == eff,
                Quant2StockAdjustFactor.source == source)).all()
            row, vc = _visible_record(rows, cutoff)
            return row, vc
        cur, vc = _at(effective_date)
        prev = _at(prev_effective_date)[0] \
            if prev_effective_date else None
        sides[label] = (cur, prev)
        if vc:
            classes.append("VERSION_CONFLICT")
        if cur is None:
            classes.append("MISSING_DATA")
    (lc, lp), (rc, rp) = sides["left"], sides["right"]
    normalized = {"left": {}, "right": {}}
    diffs, comp, comparability = {}, {"checks": {}}, "UNKNOWN"
    if lc is not None and rc is not None:
        comp["checks"] = {
            "identity": True, "effective_date": True,
            "convention": {"left": lc.factor_convention,
                           "right": rc.factor_convention},
            "base_date": {"left": _s(lc.base_date),
                          "right": _s(rc.base_date)}}
        normalized["left"]["factor"] = _canon_dec(lc.factor)
        normalized["right"]["factor"] = _canon_dec(rc.factor)
        same_basis = lc.factor_convention == rc.factor_convention \
            == "CUMULATIVE" and lc.base_date is not None \
            and lc.base_date == rc.base_date
        rel_tol = Decimal(TOLERANCE_PROFILES["factor-ratio-v1"]
                          ["ratio_rel"])
        if lc.factor_convention != rc.factor_convention or \
                lc.factor_convention == "UNKNOWN":
            classes.append("SEMANTIC_MISMATCH")
            comparability = "NOT_COMPARABLE"
        elif same_basis:
            comparability = "COMPARABLE"
            lv, rv = _finite(lc.factor), _finite(rc.factor)
            if lv is None or rv is None:
                classes.append("MISSING_DATA")
                diffs["factor"] = {"verdict": "MISSING", "diff": None}
            else:
                rel = abs(lv - rv) / rv if rv else None
                diffs["factor"] = {
                    "verdict": "EXACT" if rel == 0 else
                    "WITHIN_TOLERANCE" if rel <= rel_tol else "CONFLICT",
                    "rel_diff": _s(rel)}
                if rel > rel_tol:
                    classes.append("NUMERIC_CONFLICT")
        else:
            # different/unknown bases: step ratio only
            comp["checks"]["absolute_comparison"] = \
                "REFUSED_DIFFERENT_OR_UNKNOWN_BASE"
            ratios = {}
            for label, cur, prev in (("left", lc, lp),
                                     ("right", rc, rp)):
                if cur is not None and prev is not None and \
                        _finite(cur.factor) and _finite(prev.factor):
                    ratios[label] = _finite(cur.factor) / \
                        _finite(prev.factor)
            if len(ratios) == 2:
                comparability = "COMPARABLE"
                normalized["left"]["step_ratio"] = _canon_dec(
                    ratios["left"])
                normalized["right"]["step_ratio"] = _canon_dec(
                    ratios["right"])
                rel = abs(ratios["left"] - ratios["right"]) / \
                    ratios["right"]
                diffs["step_ratio"] = {
                    "verdict": "EXACT" if rel == 0 else
                    "WITHIN_TOLERANCE" if rel <= rel_tol else "CONFLICT",
                    "rel_diff": _s(rel)}
                if rel > rel_tol:
                    classes.append("NUMERIC_CONFLICT")
            else:
                comparability = "NOT_COMPARABLE"
                classes.append("SEMANTIC_MISMATCH")
                diffs["step_ratio"] = {"verdict": "MISSING",
                                       "diff": None}
        if not classes:
            classes.append("EXACT_MATCH")
    if indep["status"] != "INDEPENDENT_EVIDENCED":
        classes.append("SOURCE_INDEPENDENCE_UNKNOWN")
    hist_ok = bool(lc and rc and lc.basis_level == "A"
                   and rc.basis_level == "A")
    result = _result_for(classes, indep["status"], scope,
                         historical_basis_ok=hist_ok)
    if comparability == "NOT_COMPARABLE" and result != "CONFLICTED":
        result = "UNRESOLVED"
    out = {"security_id": security_id,
           "effective_date": str(effective_date),
           "left_source": left_source, "right_source": right_source,
           "independence": indep, "comparability_status": comparability,
           "difference_classes": sorted(set(classes)),
           "result_status": result, "field_differences": diffs,
           "normalized": normalized,
           "formal_research_eligible": False,
           "b04_gate": "cross-source match never substitutes B04 "
                       "seven-dimension factor verification"}
    if persist:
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
            tolerance_profile="factor-ratio-v1",
            normalized_left=normalized["left"],
            normalized_right=normalized["right"],
            field_differences=diffs, comparability_detail=comp,
            supersedes_evidence_id=supersedes_evidence_id)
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

def _evidence_visible(db, cutoff, security_id=None, data_domain=None):
    q = select(Quant2CrossSourceEvidence)
    if security_id:
        q = q.where(Quant2CrossSourceEvidence.security_id == security_id)
    if data_domain:
        q = q.where(Quant2CrossSourceEvidence.data_domain == data_domain)
    rows = db.scalars(q).all()
    vis = []
    for r in rows:
        if not _aware(r.available_at) < cutoff:
            continue  # future evidence never rewrites an old cutoff
        if not _aware(r.verification_cutoff) < cutoff:
            continue
        # defense: bound source records must precede verification cutoff
        for avail in (r.left_available_at, r.right_available_at):
            if avail is not None and not _aware(avail) < \
                    _aware(r.verification_cutoff):
                break
        else:
            vis.append(r)
            continue
    return sorted(vis, key=lambda r: (_aware(r.available_at), r.id))


def _governance_visible(db, evidence_id, cutoff):
    rows = db.scalars(select(Quant2ConflictGovernanceVersion).where(
        Quant2ConflictGovernanceVersion.evidence_id == evidence_id)).all()
    return sorted([r for r in rows
                   if _aware(r.available_at) < cutoff],
                  key=lambda r: (_aware(r.available_at), r.id))


def evidence_out(db, row, cutoff):
    superseded = any(
        _aware(e.available_at) < cutoff
        for e in db.scalars(select(Quant2CrossSourceEvidence).where(
            Quant2CrossSourceEvidence.supersedes_evidence_id
            == row.id)).all())
    actions = _governance_visible(db, row.id, cutoff)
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
            "available_at": _aware(a.available_at).isoformat()}
            for a in actions]}


def status_at_cutoff(db: Session, security_id: str, cutoff: datetime,
                     data_domain: str | None = None) -> dict:
    """Verification state reproducible at a historical cutoff: only
    evidence (and governance) available strictly before cutoff."""
    parse_stock_identity(security_id)
    cutoff = _aware(cutoff)
    rows = _evidence_visible(db, cutoff, security_id, data_domain)
    items = [evidence_out(db, r, cutoff) for r in rows]
    by_result = {}
    for i in items:
        by_result[i["result_status"]] = \
            by_result.get(i["result_status"], 0) + 1
    return {"security_id": security_id, "cutoff": cutoff.isoformat(),
            "evidence_visible": len(items), "by_result": by_result,
            "items": items, "formal_research_eligible": False,
            "formal_blocker": "CROSS_SOURCE_NECESSARY_NOT_SUFFICIENT"}


def list_conflicts(db: Session, cutoff: datetime | None = None,
                   security_id: str | None = None) -> dict:
    cutoff = _aware(cutoff) if cutoff else _now()
    rows = _evidence_visible(db, cutoff, security_id)
    items = [evidence_out(db, r, cutoff) for r in rows
             if r.result_status in ("CONFLICTED", "UNRESOLVED")]
    return {"cutoff": cutoff.isoformat(), "conflicts": items,
            "count": len(items)}


def record_governance_action(db: Session, evidence_id: str, action: str,
                             *, actor: str, basis: str, scope: str,
                             selected_candidate_source: str | None = None,
                             selected_candidate_record_id: str | None
                             = None,
                             observed_at: datetime | None = None) -> dict:
    """Append a governance action. Candidate selection records basis +
    scope and retains originals/other sources; it never changes the
    evidence result or formal eligibility, and never deletes."""
    if action not in GOVERNANCE_ACTIONS:
        raise ValueError(f"action must be one of {GOVERNANCE_ACTIONS}")
    if not actor or not basis or not scope:
        raise ValueError("actor, basis and scope are required")
    if action == "SELECTED_CANDIDATE" and not selected_candidate_source:
        raise ValueError("SELECTED_CANDIDATE requires a source")
    ev = db.get(Quant2CrossSourceEvidence, evidence_id)
    if ev is None:
        raise ValueError(f"evidence {evidence_id} not found")
    if selected_candidate_source and selected_candidate_source not in (
            ev.left_source, ev.right_source):
        raise ValueError("selected candidate must be a compared source")
    observed = _aware(observed_at) if observed_at else _now()
    prev = _governance_visible(db, evidence_id,
                               observed + timedelta(seconds=1))
    row = Quant2ConflictGovernanceVersion(
        evidence_id=evidence_id, security_id=ev.security_id,
        market=ev.market, code=ev.code, action=action, actor=actor,
        basis=basis, scope=scope,
        selected_candidate_source=selected_candidate_source,
        selected_candidate_record_id=selected_candidate_record_id,
        observed_at=observed, available_at=observed,
        prev_action_id=prev[-1].id if prev else None,
        action_hash=_hash({"evidence_id": evidence_id, "action": action,
                           "actor": actor, "basis": basis,
                           "scope": scope,
                           "selected": selected_candidate_source,
                           "observed_at": observed.isoformat()}),
        detail={"evidence_result_status": ev.result_status,
                "formal_research_eligible": False})
    db.add(row)
    db.commit()
    return {"id": row.id, "evidence_id": evidence_id, "action": action,
            "available_at": observed.isoformat(),
            "formal_research_eligible": False}


def coverage_report(db: Session, cutoff: datetime | None = None) -> dict:
    cutoff = _aware(cutoff) if cutoff else _now()
    lineage = list_source_lineage(db, cutoff)
    evidence = _evidence_visible(db, cutoff)
    by_result = {}
    for r in evidence:
        by_result[r.result_status] = by_result.get(r.result_status, 0) + 1
    return {
        "cutoff": cutoff.isoformat(),
        "lineage_versions_visible": len(lineage["items"]),
        "catalog_not_visible_at_cutoff":
        lineage["catalog_not_visible_at_cutoff"],
        "evidence_visible": len(evidence), "by_result": by_result,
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
