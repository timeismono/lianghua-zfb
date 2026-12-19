"""D02-B06 data-quality gates & coverage governance (R1 rework).

One unified evaluation (`evaluate_records`) is the single consumer
mechanism for quality checks AND coverage reporting, so a record can
never be "valid" in one place and invalid in the other. Three modes
are strictly separated (P0-3):

- ``census``  : whole-table quality census. Future versions merely
  existing in storage are counted, never treated as leakage.
- ``pit``     : quality check at a historical cutoff. Versions are
  first selected with strict ``available_at < cutoff``; future rows
  cannot influence missing/stale/anomaly/duplicate/coverage results.
- ``section`` : leakage audit of an actual research input section.
  Any ineligible row claimed into the section fails the whole batch.

Raw rows are never rewritten, NULL is never zero-filled, and a manual
adjudication can never grant formal-research eligibility.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Quant2CorporateActionVersion, Quant2CrossSourceEvidence,
    Quant2DataQuality, Quant2EtfDailyVersion, Quant2FundNavVersion,
    Quant2IndexDailyVersion, Quant2QualityAdjudication,
    Quant2QualityRuleVersion, Quant2QualityRun, Quant2StockAdjustFactor,
    Quant2StockDailyVersion,
)

RULE_VERSION = "b06-v1"
EXPLAINABLE_MISSING = {"SUSPENDED", "NOT_LISTED", "NOT_DISCLOSED",
                       "COLLECTION_FAILED", "NON_TRADING_DAY"}
# domain -> (model, subject attr, business-date attr, required fields,
#            default stale days, price fields)
DOMAINS = {
    "fund_nav": (Quant2FundNavVersion, "fund_code", "nav_date",
                 ("unit_nav",), 14, ("unit_nav",)),
    "index_daily": (Quant2IndexDailyVersion, "index_id", "trade_date",
                    ("close",), 7, ("open", "high", "low", "close")),
    "etf_daily": (Quant2EtfDailyVersion, "etf_security_id", "trade_date",
                  ("close",), 7, ("open", "high", "low", "close")),
    "stock_daily": (Quant2StockDailyVersion, "security_id", "trade_date",
                    ("close",), 7, ("open", "high", "low", "close")),
    "adjust_factor": (Quant2StockAdjustFactor, "security_id",
                      "effective_date", ("factor",), 400, ()),
    "corporate_action": (Quant2CorporateActionVersion, "security_id",
                         "ex_date", ("event_type",), 400, ()),
    "cross_source_evidence": (Quant2CrossSourceEvidence, "security_id",
                              None, ("result_status",), 30, ()),
}
UNBUILT_DOMAINS = {"commodity_contract": "MISSING",
                   "industry_index": "BLOCKED",
                   "historical_constituents": "PARTIAL"}
DEFAULT_CONFIG = {"stale_days": None, "change_pct_limit": "30",
                  "scale_jump_ratio": "3", "backfill_ratio_limit": "0.5",
                  "missing_ratio_limit": "0.2"}
# Frozen A02 rule: fund daily growth beyond 20% must be checked
# against corporate actions / dividend splits, whatever the config.
FUND_GROWTH_CHECK_PCT = Decimal("20")
NUMERIC_FIELDS = ("open", "high", "low", "close", "unit_nav",
                  "accumulated_nav", "daily_growth_pct", "change_pct",
                  "volume", "amount", "factor", "cash_amount",
                  "bonus_ratio", "capitalization_ratio", "split_ratio",
                  "rights_ratio", "rights_price")
NONNEGATIVE_FIELDS = ("volume", "amount", "cash_amount", "bonus_ratio",
                      "capitalization_ratio", "split_ratio",
                      "rights_ratio")
VERIFIED_RESULTS = ("VERIFIED_CURRENT", "VERIFIED_HISTORICAL_PIT")
UNVERIFIED_RESULTS = ("CONFLICTED", "UNRESOLVED", "PENDING_VERIFICATION",
                      "SUPERSEDED")
MODES = ("census", "pit", "section")
_SENTINEL = object()


# ------------------------------------------------------------------
# canonical hashing / config
# ------------------------------------------------------------------
def _canon(obj):
    """Deterministic canonical form (A02 frozen serialization rules):
    sorted keys, Decimal as normalized plain string, datetimes as
    UTC ISO with microseconds, length-safe JSON separators."""
    if obj is None or isinstance(obj, (bool, int, str)):
        return obj
    if isinstance(obj, Decimal):
        if not obj.is_finite():
            return f"Decimal({obj})"
        return format(obj.normalize(), "f") if obj else "0"
    if isinstance(obj, float):
        return repr(obj)
    if isinstance(obj, datetime):
        dt = obj if obj.tzinfo else obj.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): _canon(obj[k]) for k in sorted(obj, key=str)}
    if isinstance(obj, (list, tuple)):
        return [_canon(v) for v in obj]
    return str(obj)


def _hash(obj) -> str:
    return hashlib.sha256(json.dumps(
        _canon(obj), sort_keys=True, separators=(",", ":"),
        ensure_ascii=True).encode()).hexdigest()


def _decimal_config(key, value) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{key} must be a finite number")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{key} must be finite")
    try:
        d = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, AttributeError):
        raise ValueError(f"{key} must be a finite number") from None
    if not d.is_finite():
        raise ValueError(f"{key} must be finite")
    return d


def validate_config(cfg: dict) -> dict:
    """Strict type / finiteness / range validation. Returns the
    canonical config (Decimal values as normalized strings) so equal
    configs always hash identically."""
    if cfg is None:
        cfg = {}
    if not isinstance(cfg, dict):
        raise ValueError("quality config must be an object")
    out = dict(DEFAULT_CONFIG)
    for k, v in cfg.items():
        if k not in DEFAULT_CONFIG:
            raise ValueError(f"unknown quality config key: {k}")
        out[k] = v
    sd = out["stale_days"]
    if sd is not None:
        if isinstance(sd, bool) or not isinstance(sd, int):
            raise ValueError("stale_days must be an integer")
        if not 0 <= sd <= 3650:
            raise ValueError("stale_days must be within [0,3650]")
    limits = {"change_pct_limit": (Decimal(0), Decimal(10000), False),
              "scale_jump_ratio": (Decimal(1), Decimal(1000), False),
              "backfill_ratio_limit": (Decimal(0), Decimal(1), True),
              "missing_ratio_limit": (Decimal(0), Decimal(1), True)}
    for k, (lo, hi, inclusive_lo) in limits.items():
        d = _decimal_config(k, out[k])
        if d > hi or d < lo or (d == lo and not inclusive_lo):
            raise ValueError(f"{k} out of range ({lo},{hi}]")
        out[k] = format(d.normalize(), "f") if d else "0"
    return out


def _aware(dt):
    if dt is None:
        return None
    if isinstance(dt, str):
        dt = datetime.fromisoformat(dt)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _safe_decimal(value):
    """(Decimal|None, error|None). Never raises: NaN/Infinity/bool/
    unparseable inputs are quality issues, not crashes (P0-6)."""
    if value is None:
        return None, None
    if isinstance(value, bool):
        return None, "boolean is not numeric"
    if isinstance(value, float) and not math.isfinite(value):
        return None, "non-finite float"
    try:
        d = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None, "unparseable numeric"
    if not d.is_finite():
        return None, "non-finite Decimal (NaN/Infinity)"
    return d, None


def _issue(cat, key, status, detail, **extra):
    return {"category": cat, "entity_key": str(key), "status": status,
            "detail": detail, **extra}


# ------------------------------------------------------------------
# unified evaluation
# ------------------------------------------------------------------
def _logical_key(domain, r):
    if r.get("logical_key"):
        return str(r["logical_key"])
    return str(r.get("entity_key") or "")


def _identity(r):
    return (r.get("source"), r.get("source_record_id"),
            "" if r.get("version") is None else str(r.get("version")))


def _record_sort_key(r):
    avail = _aware(r.get("available_at"))
    return (_logical_key("", r), str(r.get("source") or ""),
            str(r.get("source_record_id") or ""),
            str(r.get("version") or ""), str(r.get("record_id") or ""),
            str(r.get("raw_payload_hash") or ""),
            avail.isoformat() if avail else "")


def evaluate_records(domain: str, records: list[dict], cutoff: datetime,
                     expected_keys: list[str] | None = None,
                     expected_reasons: dict | None = None,
                     config: dict | None = None, mode: str = "pit",
                     rule_version: str = RULE_VERSION) -> dict:
    """Single quality-judgement mechanism. Returns status, issues,
    summary, input_hash and per-record classifications; coverage and
    checks both consume exactly this result."""
    if domain not in DOMAINS:
        raise ValueError(f"unknown data domain: {domain}")
    if mode not in MODES:
        raise ValueError(f"unknown evaluation mode: {mode}")
    cfg = validate_config(config or {})
    cutoff = _aware(cutoff)
    stale_days = cfg["stale_days"]
    if stale_days is None:
        stale_days = DOMAINS[domain][4]
    required = DOMAINS[domain][3]
    price_fields = DOMAINS[domain][5]
    records = [dict(r) for r in records]
    for i, r in enumerate(records):
        r.setdefault("record_id", f"row{i}")
        r["logical_key"] = _logical_key(domain, r)
        r["entity_key"] = r["logical_key"]
        r["_idx"] = i

    # --- PIT visibility: strict available_at < cutoff (P0-3) ---
    def visible(r):
        avail = _aware(r.get("available_at"))
        return avail is not None and avail < cutoff

    future = [r for r in records
              if _aware(r.get("available_at")) is not None
              and _aware(r["available_at"]) >= cutoff]
    null_avail = [r for r in records if r.get("available_at") is None]
    if mode == "census":
        scope = list(records)
    elif mode == "section":
        scope = [r for r in records if r.get("in_research_section")]
    else:
        scope = [r for r in records if visible(r)]

    # --- version selection per (logical_key, source) (P0-5 / H) ---
    # Latest available_at wins; same-instant different payloads are a
    # conflict (none qualifies); same payload repeats are duplicates
    # (kept as raw rows, counted once). Different logical identities
    # are never merged, even with identical payloads. Weak identity
    # (no source_record_id) is never merged and never qualifies.
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in scope:
        if not r.get("source_record_id"):
            groups[("__weak__", r["_idx"])].append(r)
        else:
            groups[(r["logical_key"], str(r.get("source") or ""))].append(r)
    selected, superseded, duplicates, conflicts = [], [], [], []
    revisions = 0
    for key, rows in groups.items():
        rows_sorted = sorted(
            rows, key=lambda r: (
                _aware(r.get("available_at")) or datetime.min.replace(
                    tzinfo=timezone.utc),
                str(r.get("version") or ""), str(r.get("record_id"))))
        # revision / duplicate sequence over visible versions
        prev_payload = _SENTINEL
        for r in rows_sorted:
            payload = r.get("raw_payload_hash")
            if payload == prev_payload:
                duplicates.append(r)
            elif prev_payload is not _SENTINEL and payload is not None:
                revisions += 1
            if payload is not None:
                prev_payload = payload
        latest_avail = max(
            (_aware(r.get("available_at")) for r in rows_sorted
             if r.get("available_at") is not None), default=None)
        latest = [r for r in rows_sorted
                  if _aware(r.get("available_at")) == latest_avail] \
            if latest_avail is not None else list(rows_sorted)
        payloads = {r.get("raw_payload_hash") for r in latest}
        if len(latest) > 1 and len(payloads) > 1:
            conflicts.extend(latest)
            superseded.extend(r for r in rows_sorted if r not in latest)
        else:
            rep = sorted(latest, key=lambda r: (
                str(r.get("version") or ""), str(r.get("record_id"))))[0]
            selected.append(rep)
            superseded.extend(r for r in rows_sorted if r is not rep)
    selected_ids = {r["_idx"] for r in selected}
    duplicate_ids = {r["_idx"] for r in duplicates}
    conflict_ids = {r["_idx"] for r in conflicts}

    issues: list[dict] = []

    # --- duplicate / revision / weak-identity issues ---
    for r in scope:
        if not r.get("source_record_id"):
            issues.append(_issue(
                "duplicate", r["logical_key"], "WARNING",
                "weak identity: source_record_id missing; never merged "
                "and never counted valid (B05 strong identity)"))
    for r in duplicates:
        issues.append(_issue(
            "duplicate", r["logical_key"], "WARNING",
            "duplicate payload for same business identity; raw row "
            "retained, excluded from valid coverage/calculation"))
    for r in conflicts:
        issues.append(_issue(
            "duplicate", r["logical_key"], "INVALID",
            "same-instant conflicting payloads for same business "
            "identity; none qualifies until governed"))

    # --- per-selected-record validity (P0-2 / P0-6) ---
    def record_reasons(r):
        reasons = []
        for f in required:
            if r.get(f) is None:
                reasons.append(f"required field null: {f}")
        for f in NUMERIC_FIELDS:
            if f in r and r.get(f) is not None:
                d, err = _safe_decimal(r.get(f))
                if err:
                    reasons.append(f"illegal numeric {f}: {err}")
                elif f in price_fields and d <= 0:
                    reasons.append(f"non-positive price {f}={r.get(f)}")
                elif f == "factor" and d <= 0:
                    reasons.append(f"non-positive factor={r.get(f)}")
                elif f in NONNEGATIVE_FIELDS and d < 0:
                    reasons.append(f"negative {f}={r.get(f)}")
                elif f == "rights_price" and d < 0:
                    reasons.append(f"negative rights_price={r.get(f)}")
        if r.get("quality_status") in ("INVALID", "QUARANTINED"):
            reasons.append(f"quality_status={r['quality_status']}")
        if domain != "cross_source_evidence":
            if r.get("basis_level") not in ("A", "B"):
                reasons.append(
                    f"basis_level={r.get('basis_level') or 'UNKNOWN'} "
                    "not in trusted A/B")
            if r.get("evidence_class") in ("D_UNKNOWN",
                                           "BACKCALC_PRE_LAUNCH"):
                reasons.append(f"evidence_class={r['evidence_class']}")
        if not r.get("source_record_id"):
            reasons.append("weak identity")
        if domain == "adjust_factor" and \
                r.get("verification_status") != "VERIFIED":
            reasons.append("adjustment factor not VERIFIED "
                           f"({r.get('verification_status') or 'UNKNOWN'})")
        if domain == "corporate_action":
            if r.get("event_type") in (None, "UNKNOWN"):
                reasons.append("corporate action event_type UNKNOWN")
            if r.get("verification_status") not in (None, "VERIFIED"):
                reasons.append("corporate action not VERIFIED "
                               f"({r.get('verification_status')})")
        if domain == "cross_source_evidence":
            status = r.get("result_status")
            if status in UNVERIFIED_RESULTS or status not in VERIFIED_RESULTS:
                reasons.append(f"cross-source result {status} is not "
                               "valid verification evidence")
            if r.get("independence_status") != "INDEPENDENT_EVIDENCED":
                reasons.append("independence not evidenced")
            if r.get("comparability_status") != "COMPARABLE":
                reasons.append("comparability not established")
            for side in ("left_available_at", "right_available_at"):
                bound = _aware(r.get(side))
                if bound is None or bound >= cutoff:
                    reasons.append(f"bound record {side} not visible "
                                   "at cutoff")
            vc = _aware(r.get("verification_cutoff"))
            if vc is None or vc >= cutoff:
                reasons.append("verification_cutoff not before cutoff")
        # bound evidence / lineage / governance visibility (B05)
        for field in ("evidence_available_at", "lineage_available_at",
                      "governance_available_at"):
            bound = _aware(r.get(field))
            if bound is not None and bound >= cutoff:
                reasons.append(f"{field} not visible at cutoff")
        return reasons

    reasons_by_idx = {r["_idx"]: record_reasons(r) for r in selected}

    # --- anomaly issues on selected records (safe numerics) ---
    by_subject: dict[str, list[dict]] = defaultdict(list)
    for r in selected:
        by_subject[str(r.get("subject", ""))].append(r)
        o, h, lo, c = (_safe_decimal(r.get(x))[0]
                       for x in ("open", "high", "low", "close"))
        if None not in (o, h, lo, c) and min(o, h, lo, c) > 0 and not (
                lo <= o <= h and lo <= c <= h):
            issues.append(_issue("anomaly", r["logical_key"], "INVALID",
                                 "OHLC relationship violated"))
            reasons_by_idx[r["_idx"]].append("OHLC relationship violated")
        cur = r.get("currency")
        if cur is not None and len(str(cur)) != 3:
            issues.append(_issue("anomaly", r["logical_key"], "INVALID",
                                 f"currency anomaly: {cur}"))
            reasons_by_idx[r["_idx"]].append(f"currency anomaly: {cur}")
        for uf in ("volume_unit", "amount_unit"):
            if r.get(uf) == "UNKNOWN" and r.get(uf[:-5]) is not None:
                issues.append(_issue("anomaly", r["logical_key"], "WARNING",
                                     f"{uf} UNKNOWN with value present"))
        explained = bool(r.get("corporate_action_explained")
                         or r.get("dividend_split_explained"))
        if domain == "fund_nav":
            growth, err = _safe_decimal(r.get("daily_growth_pct"))
            if growth is not None and abs(growth) > FUND_GROWTH_CHECK_PCT \
                    and not explained:
                issues.append(_issue(
                    "anomaly", r["logical_key"], "WARNING",
                    f"fund daily_growth_pct {growth} exceeds 20%; "
                    "corporate action / dividend split check required "
                    "(A02 frozen rule)"))
        cp, _ = _safe_decimal(r.get("change_pct"))
        if cp is not None and abs(cp) > Decimal(cfg["change_pct_limit"]) \
                and not explained:
            issues.append(_issue(
                "anomaly", r["logical_key"], "WARNING",
                f"abnormal change_pct {cp} unexplained by corporate "
                "action (B04 evidence required)"))
    for subj, rows in by_subject.items():
        dated = []
        for r in rows:
            close, _ = _safe_decimal(r.get("close"))
            if close is not None and close > 0 and r.get("business_date"):
                dated.append((r["business_date"], close, r))
        dated.sort(key=lambda t: t[0])
        for (_, p, _), (_, c, cur_r) in zip(dated, dated[1:]):
            # both prices proven positive finite: ratio is safe
            if (c / p > Decimal(cfg["scale_jump_ratio"])
                    or p / c > Decimal(cfg["scale_jump_ratio"])) \
                    and not (cur_r.get("corporate_action_explained")
                             or cur_r.get("dividend_split_explained")):
                issues.append(_issue("anomaly", cur_r["logical_key"],
                                     "WARNING", "scale jump unexplained"))
    for r in selected:
        for reason in reasons_by_idx[r["_idx"]]:
            cat = "missing" if reason.startswith("required field") \
                else "anomaly"
            issues.append(_issue(cat, r["logical_key"], "INVALID", reason))

    # --- stale: subject-level, at cutoff, PIT-selected only ---
    stale_subjects = []
    for subj, rows in by_subject.items():
        refs = [r.get("stale_ref_date") or r.get("business_date")
                for r in rows]
        refs = [d for d in refs if d]
        if refs and max(refs) < cutoff.date() - timedelta(
                days=int(stale_days)):
            stale_subjects.append(subj)
            issues.append(_issue(
                "stale", subj, "STALE",
                f"latest {max(refs)} older than {stale_days}d at "
                f"cutoff {cutoff.date()}"))
    stale_set = set(stale_subjects)

    qualified = [r for r in selected
                 if not reasons_by_idx[r["_idx"]]
                 and str(r.get("subject", "")) not in stale_set]
    qualified_logical = {r["logical_key"] for r in qualified}

    # --- missing vs expected (future rows cannot fill) ---
    expected = list(expected_keys) if expected_keys is not None else None
    selected_logical = {r["logical_key"] for r in selected}
    missing_keys, explainable, unknown_missing = [], 0, 0
    if expected is not None:
        for k in expected:
            if k not in selected_logical:
                missing_keys.append(k)
                reason = (expected_reasons or {}).get(k, "UNKNOWN")
                if reason in EXPLAINABLE_MISSING:
                    explainable += 1
                    issues.append(_issue("missing", k, "WARNING",
                                         f"missing explainable: {reason}",
                                         reason=reason))
                else:
                    unknown_missing += 1
                    issues.append(_issue("missing", k, "INVALID",
                                         "missing unknown reason",
                                         reason="UNKNOWN"))
    missing_ratio = (Decimal(unknown_missing) / Decimal(len(expected))
                     if expected else None)
    missing_ratio_exceeded = bool(
        missing_ratio is not None
        and missing_ratio > Decimal(cfg["missing_ratio_limit"]))
    if missing_ratio_exceeded:
        issues.append(_issue(
            "missing", domain, "INVALID",
            f"unknown missing ratio {unknown_missing}/{len(expected)} "
            f"exceeds missing_ratio_limit {cfg['missing_ratio_limit']}"))

    # --- leakage / backfill ---
    leakage = backfill_claimed = 0
    if mode == "section":
        for r in scope:
            bad = None
            avail = _aware(r.get("available_at"))
            if avail is None:
                bad = "NULL available_at in research section"
            elif avail >= cutoff:
                bad = "available_at >= cutoff (equality is leakage)"
            elif r["_idx"] in conflict_ids:
                bad = "conflicting version in research section"
            elif r["_idx"] not in selected_ids:
                bad = "superseded/duplicate version in research section"
            elif reasons_by_idx.get(r["_idx"]):
                bad = ("ineligible record in research section: "
                       + "; ".join(reasons_by_idx[r["_idx"]]))
            elif str(r.get("subject", "")) in stale_set:
                bad = "stale subject in research section"
            if bad:
                leakage += 1
                issues.append(_issue("leakage", r["logical_key"],
                                     "INVALID", bad))
            if r.get("evidence_class") == "BACKFILL_UNVERIFIED":
                backfill_claimed += 1
                issues.append(_issue(
                    "backfill", r["logical_key"], "INVALID",
                    "backfill row claimed into historical section; "
                    "current consistency cannot prove historical"))
    basis_dist = Counter(r.get("basis_level") or "UNKNOWN"
                         for r in selected)
    evidence_dist = Counter(r.get("evidence_class") or "UNKNOWN"
                            for r in selected)
    backfill_n = evidence_dist.get("BACKFILL_UNVERIFIED", 0)
    if selected and Decimal(backfill_n) / Decimal(len(selected)) > \
            Decimal(cfg["backfill_ratio_limit"]):
        issues.append(_issue(
            "backfill", domain, "WARNING",
            f"backfill ratio {backfill_n}/{len(selected)} over limit"))
    elif backfill_n and mode != "section":
        issues.append(_issue("backfill", domain, "WARNING",
                             "backfill/unverified basis retained "
                             f"({backfill_n} selected)"))

    batch_failed = mode == "section" and (leakage > 0
                                          or backfill_claimed > 0)
    denominator_unknown = expected is None
    if batch_failed or missing_ratio_exceeded or \
            any(i["status"] == "INVALID" for i in issues):
        status = "FAIL"
    elif denominator_unknown and not records:
        status = "BLOCKED"  # empty domain, unproven denominator
    elif issues or denominator_unknown:
        status = "WARNING"
    else:
        status = "PASS"

    summary = {
        "domain": domain, "mode": mode, "rule_version": rule_version,
        "config": cfg, "cutoff": cutoff.isoformat(),
        "expected": len(expected) if expected is not None else None,
        "denominator_basis": ("EXPLICIT_EXPECTED" if expected is not None
                              else "UNKNOWN_AUTHORITATIVE_CALENDAR"),
        "raw_rows": len(records),
        "version_rows": len(records),
        "logical_records": len({r["logical_key"] for r in records}),
        "pit_visible_versions": sum(1 for r in records if visible(r)),
        "pit_visible_logical": len({r["logical_key"] for r in records
                                    if visible(r)}),
        "future_versions": len(future),
        "null_available_versions": len(null_avail),
        "selected_versions": len(selected),
        "selected_logical": len(selected_logical),
        "qualified_versions": len(qualified),
        "qualified_logical": len(qualified_logical),
        "actual": len(records),
        "valid_at_cutoff": len(qualified_logical),
        "invalid_selected": len(selected) - len(qualified),
        "missing": len(missing_keys),
        "missing_explainable": explainable,
        "missing_unknown": unknown_missing,
        "missing_ratio": (float(missing_ratio)
                          if missing_ratio is not None else None),
        "missing_ratio_limit": cfg["missing_ratio_limit"],
        "missing_ratio_exceeded": missing_ratio_exceeded,
        "stale_subjects": sorted(stale_subjects),
        "duplicate_payloads": len(duplicates),
        "duplicate_rows": len(duplicates),
        "superseded_versions": len(superseded),
        "conflict_versions": len(conflicts),
        "revisions": revisions,
        "leakage": leakage, "backfill_claimed": backfill_claimed,
        "backfill_ratio": (backfill_n / len(selected)) if selected else None,
        "basis_distribution": dict(basis_dist),
        "evidence_distribution": dict(evidence_dist),
        "issue_counts": dict(Counter(i["category"] for i in issues)),
        "batch_failed": batch_failed,
        "formal_research_eligible": False,
    }
    if domain == "cross_source_evidence":
        summary["cross_source_status"] = dict(Counter(
            r.get("result_status") for r in selected))
        summary["valid_verification_logical"] = len(qualified_logical)
    # input hash covers every input that can change the conclusion
    hash_input = {
        "domain": domain, "mode": mode, "rule_version": rule_version,
        "config": cfg, "cutoff": cutoff,
        "expected_keys": sorted(expected) if expected is not None else None,
        "expected_reasons": expected_reasons or {},
        "records": [{k: v for k, v in r.items() if not k.startswith("_")}
                    for r in sorted(records, key=_record_sort_key)],
    }
    return {"status": status, "issues": issues, "summary": summary,
            "input_hash": _hash(hash_input),
            "classifications": [
                {"record_id": r.get("record_id"),
                 "logical_key": r["logical_key"],
                 "identity": list(_identity(r)),
                 "selected": r["_idx"] in selected_ids,
                 "qualified": r in qualified,
                 "reasons": reasons_by_idx.get(r["_idx"], [])}
                for r in sorted(records, key=_record_sort_key)]}


def check_records(domain: str, records: list[dict], cutoff: datetime,
                  expected_keys: list[str] | None = None,
                  expected_reasons: dict | None = None,
                  config: dict | None = None, mode: str = "pit",
                  rule_version: str = RULE_VERSION) -> dict:
    return evaluate_records(domain, records, cutoff, expected_keys,
                            expected_reasons, config, mode, rule_version)


def audit_research_section(domain, records, cutoff, config=None,
                           rule_version=RULE_VERSION) -> dict:
    """Leakage audit of an actual claimed research section."""
    claimed = [dict(r, in_research_section=True) for r in records]
    return evaluate_records(domain, claimed, cutoff, None, None,
                            config, "section", rule_version)


# ------------------------------------------------------------------
# DB normalization: real identity/time/trust/binding fields (P0-3)
# ------------------------------------------------------------------
def _normalize(domain: str, row) -> dict:
    model, subj_attr, date_attr, required, _, prices = DOMAINS[domain]
    detail = getattr(row, "detail", None) or {}
    if not isinstance(detail, dict):
        detail = {}
    subject = str(getattr(row, subj_attr))
    business_date = getattr(row, date_attr) if date_attr else None
    logical = detail.get("logical_event_id") \
        if domain == "corporate_action" else None
    if not logical:
        if domain == "corporate_action":
            logical = (f"{getattr(row, 'source', '')}:"
                       f"{getattr(row, 'source_record_id', '')}")
        elif domain == "cross_source_evidence":
            logical = row.logical_key
        else:
            extra = getattr(row, "adjustment", None) or \
                getattr(row, "factor_convention", None) or ""
            logical = f"{subject}:{business_date}" + \
                (f":{extra}" if extra else "")
    d = {"record_id": row.id, "logical_key": str(logical),
         "entity_key": str(logical), "subject": subject,
         "business_date": business_date,
         "source": getattr(row, "source", None),
         "source_record_id": getattr(row, "source_record_id", None),
         "version": getattr(row, "version", None),
         "raw_payload_hash": getattr(row, "raw_payload_hash", None),
         "available_at": getattr(row, "available_at", None),
         "available_at_basis": getattr(row, "available_at_basis", None),
         "basis_level": getattr(row, "basis_level", None),
         "evidence_class": getattr(row, "evidence_class", None),
         "quality_status": getattr(row, "quality_status", None),
         "fetched_at": getattr(row, "fetched_at", None),
         "observed_at": getattr(row, "observed_at", None),
         "currency": getattr(row, "currency", None)
         or getattr(row, "cash_currency", None),
         "volume": getattr(row, "volume", None),
         "volume_unit": getattr(row, "volume_unit", None),
         "amount": getattr(row, "amount", None),
         "amount_unit": getattr(row, "amount_unit", None),
         "change_pct": getattr(row, "change_pct", None),
         "daily_growth_pct": getattr(row, "daily_growth_pct", None),
         "verification_status": getattr(row, "verification_status", None),
         "event_type": getattr(row, "event_type", None),
         "evidence_available_at": detail.get("evidence_available_at"),
         "evidence_version": detail.get("evidence_version"),
         "lineage_available_at": detail.get("lineage_available_at"),
         "governance_available_at": detail.get("governance_available_at"),
         "corporate_action_explained": bool(
             detail.get("corporate_action_explained")),
         "dividend_split_explained": bool(
             detail.get("dividend_split_explained"))}
    for f in set(required) | set(prices) | set(NUMERIC_FIELDS):
        if hasattr(row, f):
            d[f] = getattr(row, f)
    # timeliness reference per domain (P1-4): price/NAV domains age by
    # business date; event/factor/evidence domains age by their own
    # available/observed time, never by a decades-old ex-date.
    if domain in ("adjust_factor", "corporate_action",
                  "cross_source_evidence"):
        ref = _aware(d["available_at"]) or _aware(d["observed_at"])
        d["stale_ref_date"] = ref.date() if ref else None
    else:
        d["stale_ref_date"] = business_date
    if domain == "cross_source_evidence":
        d.update(
            source="cross_source_evidence", source_record_id=row.id,
            version=row.rule_version, raw_payload_hash=row.evidence_hash,
            basis_level=None, evidence_class=row.result_status,
            quality_status=("QUARANTINED" if row.result_status
                            in UNVERIFIED_RESULTS else None),
            result_status=row.result_status,
            independence_status=row.independence_status,
            comparability_status=row.comparability_status,
            verification_cutoff=row.verification_cutoff,
            left_source=row.left_source,
            left_source_record_id=row.left_source_record_id,
            left_version=row.left_version,
            left_raw_payload_hash=row.left_raw_payload_hash,
            left_available_at=row.left_available_at,
            right_source=row.right_source,
            right_source_record_id=row.right_source_record_id,
            right_version=row.right_version,
            right_raw_payload_hash=row.right_raw_payload_hash,
            right_available_at=row.right_available_at,
            business_date=row.verification_cutoff.date()
            if row.verification_cutoff else None)
    return d


# ------------------------------------------------------------------
# rule registry / runs / adjudication / coverage / history
# ------------------------------------------------------------------
_RULE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,59}$")


def register_rule_version(db: Session, domain: str, config: dict,
                          actor: str, now: datetime,
                          rule_version: str = RULE_VERSION):
    """Explicit registration. Same name + different config is an
    error, never a silent semantic change."""
    if domain not in DOMAINS:
        raise ValueError(f"unknown data domain: {domain}")
    if not actor or not str(actor).strip():
        raise ValueError("rule registration requires an actor")
    if not _RULE_RE.match(rule_version or ""):
        raise ValueError("invalid rule_version")
    cfg = validate_config(config)
    existing = db.scalar(select(Quant2QualityRuleVersion).where(
        Quant2QualityRuleVersion.rule_version == rule_version,
        Quant2QualityRuleVersion.data_domain == domain))
    if existing:
        if existing.config_hash != _hash(cfg):
            raise ValueError("rule version already registered with "
                             "different config; use a new version")
        return existing
    row = Quant2QualityRuleVersion(
        rule_version=rule_version, data_domain=domain, config=cfg,
        config_hash=_hash(cfg), actor=actor, available_at=_aware(now))
    db.add(row)
    db.flush()
    return row


def select_rule_version(db: Session, domain: str,
                        rule_version: str = RULE_VERSION):
    """Explicit selection of a registered rule; unregistered names
    fail instead of silently falling back to defaults."""
    row = db.scalar(select(Quant2QualityRuleVersion).where(
        Quant2QualityRuleVersion.rule_version == rule_version,
        Quant2QualityRuleVersion.data_domain == domain))
    if row is None:
        raise ValueError(f"rule version not registered: "
                         f"{domain}/{rule_version}")
    return row


def run_quality(db: Session, domain: str, cutoff: datetime, actor: str,
                now: datetime, config: dict | None = None,
                rule_version: str = RULE_VERSION,
                expected_keys=None, expected_reasons=None,
                mode: str = "pit") -> dict:
    """Persist run + issues (quant2_data_quality). Idempotent on
    (domain, rule_version, cutoff, input_hash); rollback on failure.
    A registered rule's config is authoritative: a differing caller
    config is rejected, never silently applied under the same name."""
    if domain not in DOMAINS:
        raise ValueError(f"unknown data domain: {domain}")
    existing_rule = db.scalar(select(Quant2QualityRuleVersion).where(
        Quant2QualityRuleVersion.rule_version == rule_version,
        Quant2QualityRuleVersion.data_domain == domain))
    if existing_rule is not None:
        if config is not None and \
                _hash(validate_config(config)) != existing_rule.config_hash:
            raise ValueError("config differs from registered rule "
                             "version; register a new version")
        effective_config = dict(existing_rule.config)
    else:
        effective_config = validate_config(config or {})
    model = DOMAINS[domain][0]
    records = [_normalize(domain, r) for r in db.scalars(select(model))]
    result = evaluate_records(domain, records, cutoff, expected_keys,
                              expected_reasons, effective_config, mode,
                              rule_version)
    existing = db.scalar(select(Quant2QualityRun).where(
        Quant2QualityRun.data_domain == domain,
        Quant2QualityRun.rule_version == rule_version,
        Quant2QualityRun.cutoff == _aware(cutoff),
        Quant2QualityRun.input_hash == result["input_hash"]))
    if existing:
        return {"run_id": existing.id, "status": existing.status,
                "summary": existing.summary, "idempotent_replay": True,
                "input_hash": existing.input_hash}
    try:
        register_rule_version(db, domain, effective_config, actor, now,
                              rule_version)
        run = Quant2QualityRun(
            data_domain=domain, rule_version=rule_version,
            cutoff=_aware(cutoff), input_hash=result["input_hash"],
            status=result["status"], summary=result["summary"],
            actor=actor, executed_at=_aware(now),
            available_at=_aware(now))
        db.add(run)
        db.flush()
        for i in result["issues"]:
            db.add(Quant2DataQuality(
                entity_type=domain, entity_key=i["entity_key"][:120],
                check_name=f"b06:{i['category']}"[:60],
                status=i["status"],
                detail=json.dumps(
                    {"run_id": run.id, "rule_version": rule_version,
                     "input_hash": result["input_hash"], **i},
                    default=str),
                source=rule_version, checked_at=_aware(now)))
        db.commit()
    except Exception:
        db.rollback()
        winner = db.scalar(select(Quant2QualityRun).where(
            Quant2QualityRun.data_domain == domain,
            Quant2QualityRun.rule_version == rule_version,
            Quant2QualityRun.cutoff == _aware(cutoff),
            Quant2QualityRun.input_hash == result["input_hash"]))
        if winner:
            return {"run_id": winner.id, "status": winner.status,
                    "summary": winner.summary, "idempotent_replay": True,
                    "input_hash": winner.input_hash}
        raise
    return {"run_id": run.id, "status": run.status,
            "summary": run.summary, "idempotent_replay": False,
            "input_hash": run.input_hash, "issues": result["issues"]}


_DECISIONS = ("ACKNOWLEDGED", "CONFIRMED_ISSUE", "EXPLAINED_MISSING",
              "QUARANTINE_CONFIRMED", "UNRESOLVED_CONFIRMED", "SUPERSEDED")


def adjudicate(db: Session, issue_id: str, decision: str, basis: str,
               actor: str, now: datetime, run_id: str | None = None,
               grant_formal: bool = False) -> Quant2QualityAdjudication:
    """Append-only adjudication bound to a real issue + run + basis.
    Can never grant formal eligibility or bypass PIT/independence."""
    if grant_formal:
        raise ValueError("adjudication can never grant formal-research "
                         "eligibility or bypass PIT/independence gates")
    if decision not in _DECISIONS:
        raise ValueError(f"unknown adjudication decision: {decision}")
    if not basis or not str(basis).strip():
        raise ValueError("adjudication requires a verifiable basis")
    if not actor or not str(actor).strip():
        raise ValueError("adjudication requires an actor")
    issue = db.get(Quant2DataQuality, issue_id)
    if issue is None:
        raise ValueError("quality issue not found")
    detail = {}
    try:
        detail = json.loads(issue.detail or "{}")
    except ValueError:
        pass
    issue_run_id = detail.get("run_id")
    if run_id is not None and issue_run_id is not None \
            and run_id != issue_run_id:
        raise ValueError("run_id does not match the issue's run")
    effective_run_id = run_id or issue_run_id
    run = None
    if effective_run_id:
        run = db.get(Quant2QualityRun, effective_run_id)
        if run is None:
            raise ValueError("adjudication run not found")
    if decision == "EXPLAINED_MISSING" and detail.get("category") != "missing":
        raise ValueError("EXPLAINED_MISSING only for missing issues")
    prev = db.scalar(select(Quant2QualityAdjudication).where(
        Quant2QualityAdjudication.issue_id == issue_id).order_by(
        Quant2QualityAdjudication.available_at.desc()))
    row = Quant2QualityAdjudication(
        issue_id=issue_id, run_id=effective_run_id,
        decision=decision, basis=basis, actor=actor,
        formal_research_eligible=False, observed_at=_aware(now),
        available_at=_aware(now),
        prev_adjudication_id=prev.id if prev else None,
        adjudication_hash=_hash([issue_id, effective_run_id, decision,
                                 basis, actor, _aware(now),
                                 prev.id if prev else None]),
        detail={"issue_category": detail.get("category"),
                "issue_status": issue.status,
                "entity_key": issue.entity_key,
                "rule_version": detail.get("rule_version"),
                "input_hash": detail.get("input_hash")})
    db.add(row)
    db.commit()
    return row


def coverage_report(db: Session, cutoff: datetime | None = None,
                    config: dict | None = None,
                    rule_version: str = RULE_VERSION) -> dict:
    """Coverage from the SAME unified evaluation as quality checks:
    same rule version, config, cutoff and input snapshot per domain.
    Expected stays UNKNOWN while the calendar is unproven."""
    cutoff = _aware(cutoff) if cutoff else datetime.now(timezone.utc)
    out = {}
    for domain, (model, subj, date_attr, *_rest) in DOMAINS.items():
        rows = [_normalize(domain, r) for r in db.scalars(select(model))]
        result = evaluate_records(domain, rows, cutoff, None, None,
                                  config, "pit", rule_version)
        s = result["summary"]
        dates = [r["business_date"] for r in rows if r["business_date"]]
        out[domain] = {
            "subjects": len({r["subject"] for r in rows}),
            "date_range": [str(min(dates)), str(max(dates))]
            if dates else None,
            "expected": None,
            "denominator_basis": "UNKNOWN_AUTHORITATIVE_CALENDAR",
            "actual": s["raw_rows"], "raw_rows": s["raw_rows"],
            "version_rows": s["version_rows"],
            "logical_records": s["logical_records"],
            "pit_visible_versions": s["pit_visible_versions"],
            "pit_visible_logical": s["pit_visible_logical"],
            "selected_versions": s["selected_versions"],
            "qualified_versions": s["qualified_versions"],
            "qualified_logical": s["qualified_logical"],
            "valid_at_cutoff": s["valid_at_cutoff"],
            "invalid_selected": s["invalid_selected"],
            "current_visible": s["raw_rows"],
            "historical_visible": s["pit_visible_versions"],
            "future_versions": s["future_versions"],
            "missing": None, "missing_explainable": None,
            "missing_unknown": None,
            "anomaly_invalid": sum(
                1 for i in result["issues"]
                if i["category"] == "anomaly" and i["status"] == "INVALID"),
            "quarantined": sum(1 for r in rows
                               if r["quality_status"] == "QUARANTINED"),
            "duplicate_payload_rows": s["duplicate_payloads"],
            "superseded_versions": s["superseded_versions"],
            "conflict_versions": s["conflict_versions"],
            "stale_subjects": s["stale_subjects"],
            "basis_distribution": s["basis_distribution"],
            "evidence_distribution": s["evidence_distribution"],
            "sources": sorted({r["source"] for r in rows if r["source"]}),
            "rule_version": rule_version, "input_hash": result["input_hash"],
            "quality_status": result["status"],
            "status": "MISSING" if not rows else "PARTIAL",
            "formal_research_eligible": False,
        }
        if domain == "cross_source_evidence":
            out[domain]["cross_source_status"] = \
                s.get("cross_source_status", {})
            out[domain]["valid_verification_logical"] = \
                s.get("valid_verification_logical", 0)
    for domain, status in UNBUILT_DOMAINS.items():
        out[domain] = {"status": status, "actual": 0, "expected": None,
                       "formal_research_eligible": False}
    return {"cutoff": cutoff.isoformat(), "domains": out,
            "rule_version": rule_version,
            "authoritative_calendar": "UNKNOWN",
            "formal_research_gate": "BLOCKED"}


def historical_quality(db: Session, cutoff: datetime,
                       domain: str | None = None,
                       limit: int = 200) -> dict:
    """Runs, issues and adjudications visible strictly before cutoff,
    with traceable detail (rule, input hash, decision chain)."""
    cutoff = _aware(cutoff)
    q = select(Quant2QualityRun).where(
        Quant2QualityRun.available_at < cutoff)
    if domain:
        q = q.where(Quant2QualityRun.data_domain == domain)
    runs = db.scalars(q.order_by(
        Quant2QualityRun.available_at).limit(limit)).all()
    run_ids = {r.id for r in runs}
    issues = []
    for row in db.scalars(select(Quant2DataQuality).where(
            Quant2DataQuality.check_name.like("b06:%"),
            Quant2DataQuality.checked_at < cutoff)).all():
        try:
            detail = json.loads(row.detail or "{}")
        except ValueError:
            detail = {}
        if detail.get("run_id") in run_ids:
            issues.append({"id": row.id, "domain": row.entity_type,
                           "entity_key": row.entity_key,
                           "check": row.check_name, "status": row.status,
                           "run_id": detail.get("run_id"),
                           "category": detail.get("category"),
                           "detail": detail.get("detail")})
    adjs = db.scalars(select(Quant2QualityAdjudication).where(
        Quant2QualityAdjudication.available_at < cutoff)
        .order_by(Quant2QualityAdjudication.available_at)).all()
    return {"cutoff": cutoff.isoformat(),
            "runs": [{"id": r.id, "domain": r.data_domain,
                      "rule_version": r.rule_version,
                      "input_hash": r.input_hash, "status": r.status,
                      "summary": r.summary,
                      "available_at": r.available_at.isoformat()}
                     for r in runs],
            "issues": issues[:limit],
            "adjudications": [
                {"id": a.id, "issue_id": a.issue_id, "run_id": a.run_id,
                 "decision": a.decision, "basis": a.basis,
                 "actor": a.actor,
                 "formal_research_eligible": False,
                 "prev_adjudication_id": a.prev_adjudication_id,
                 "available_at": a.available_at.isoformat()}
                for a in adjs],
            "adjudications_visible": len(adjs)}
