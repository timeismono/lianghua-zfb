"""S02 fund screener: classification, coverage gates, factor engine,
peer-standardized scoring, compare, walk-forward validation, templated
research reports. Research only: no allocation, no trade signals.
Qlib/Chronos decision weight stays 0 (unproven / forward-pending).
Returns use accumulated NAV (total-return basis) when complete; otherwise
the series is flagged WARNING and excluded from formal scoring.
available_at is unknown from AKShare: validation uses a conservative
T+2 disclosure assumption labelled ASSUMED_AVAILABLE_AT."""
from __future__ import annotations
import math
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from statistics import mean, pstdev, median
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session
from app.models import (Quant2Fund, Quant2FundFactorSnapshot, Quant2FundNav,
                        Quant2FundScreeningResult, Quant2ScreeningConfig,
                        Quant2ScreeningRun)
from . import research_gate_service as gate

CATEGORIES = ("股票型", "混合型", "债券型", "指数型", "ETF", "QDII", "货币型", "FOF", "其他", "UNKNOWN")
DEFAULT_WEIGHTS = {"risk_adjusted": 30, "risk_control": 25, "stability": 20,
                   "persistence": 15, "cost": 10}
# Per-category weight overrides (bond/money: risk control dominates).
CATEGORY_WEIGHTS = {
    "债券型": {"risk_adjusted": 25, "risk_control": 35, "stability": 20, "persistence": 10, "cost": 10},
    "货币型": {"risk_adjusted": 20, "risk_control": 40, "stability": 20, "persistence": 5, "cost": 15},
    "指数型": {"risk_adjusted": 30, "risk_control": 25, "stability": 15, "persistence": 15, "cost": 15},
    "ETF": {"risk_adjusted": 30, "risk_control": 25, "stability": 15, "persistence": 15, "cost": 15},
}
DEFAULT_GATES = {"min_samples": 252, "min_completeness": 0.98, "max_stale_days": 14,
                 "high_conf_samples": 756, "high_conf_completeness": 0.99}
TRADING_DAYS = 252
ASSUMED_LAG_DAYS = 2  # conservative disclosure assumption, labelled as such


def classify(fund: Quant2Fund) -> tuple[str, str]:
    """(category, reliability) from real archive fields only."""
    t = (fund.fund_type or "").strip()
    name = fund.name or ""
    # Exchange-traded ETF: archive fund_type is 指数型-股票 for 51/56/58/159/158
    # codes, so ETF must be detected from code segment + name (feeder funds
    # ETF联接 are OTC index funds, not ETFs).
    if "ETF" in name.upper() and "联接" not in name and fund.code[:3] in (
            "510", "511", "512", "513", "515", "516", "517", "518", "560", "561",
            "562", "563", "588", "589", "159", "158"):
        return "ETF", "high"
    if not t:
        return "UNKNOWN", "low"
    rules = [("货币", "货币型"), ("QDII", "QDII"), ("FOF", "FOF"), ("ETF", "ETF"),
             ("指数", "指数型"), ("债券", "债券型"), ("股票", "股票型"), ("混合", "混合型")]
    for key, cat in rules:
        if key in t:
            return cat, "high"
    if "ETF" in name.upper():
        return "ETF", "medium"
    return "其他", "medium"


def total_return_series(rows: list[Quant2FundNav]) -> tuple[list[date], list[float], str]:
    """Accumulated-NAV total-return series. Incomplete accumulated NAV ->
    WARNING basis (unit NAV is dividend-distorted; not formal-scoring grade)."""
    rows = sorted(rows, key=lambda r: r.nav_date)
    dates = [r.nav_date for r in rows]
    if rows and all(r.accumulated_nav is not None and float(r.accumulated_nav) > 0 for r in rows):
        return dates, [float(r.accumulated_nav) for r in rows], "accumulated_nav_total_return"
    return dates, [float(r.unit_nav) for r in rows], "WARNING_unit_nav_unadjusted"


def daily_returns(values: list[float]) -> list[float]:
    return [values[i] / values[i - 1] - 1 for i in range(1, len(values)) if values[i - 1] > 0]


def _window_return(dates, values, days):
    if not dates:
        return None
    cutoff = dates[-1] - timedelta(days=days)
    idx = [i for i, d in enumerate(dates) if d <= cutoff]
    if not idx or idx[-1] == len(values) - 1:
        return None
    return values[-1] / values[idx[-1]] - 1


def max_drawdown(values):
    peak, mdd, peak_i, trough_i, cur_peak_i = -1, 0.0, 0, 0, 0
    for i, v in enumerate(values):
        if v > peak:
            peak, cur_peak_i = v, i
        dd = v / peak - 1 if peak > 0 else 0
        if dd < mdd:
            mdd, peak_i, trough_i = dd, cur_peak_i, i
    recovery = None
    if mdd < 0:
        for j in range(trough_i + 1, len(values)):
            if values[j] >= values[peak_i]:
                recovery = j - trough_i
                break
    return mdd, recovery


def compute_factors(dates: list[date], values: list[float], fund: Quant2Fund | None = None) -> dict:
    """Pure arithmetic over caller-supplied arrays. Not a data path:
    it reads no DB, persists nothing and grants no eligibility; every
    DB/persist/serve consumer is gated (D02-B-C01)."""
    rets = daily_returns(values)
    n = len(rets)
    f: dict = {"samples": n, "basis_points": len(values)}
    for label, days in (("return_1m", 30), ("return_3m", 91), ("return_6m", 182),
                        ("return_1y", 365), ("return_3y", 1096)):
        f[label] = _window_return(dates, values, days)
    f["return_since_inception"] = values[-1] / values[0] - 1 if len(values) > 1 else None
    years = (dates[-1] - dates[0]).days / 365.25 if len(dates) > 1 else 0
    f["annualized_return"] = ((values[-1] / values[0]) ** (1 / years) - 1) if years > 0.25 else None
    # rolling 1y returns stability (two-pointer, O(n); j = latest k<i with
    # dates[i]-dates[k] >= 365d, identical semantics to the O(n^2) scan --
    # needed for S02.1 validation over 100+ funds x many windows)
    roll = []
    j = -1
    for i in range(len(values)):
        while j + 1 < i and (dates[i] - dates[j + 1]).days >= 365:
            j += 1
        if j >= 0 and (dates[i] - dates[j]).days >= 365:
            roll.append(values[i] / values[j] - 1)
    f["rolling_1y_median"] = median(roll) if roll else None
    f["rolling_1y_positive_ratio"] = (sum(1 for r in roll if r > 0) / len(roll)) if roll else None
    if n >= 20:
        sd = pstdev(rets)
        f["annualized_volatility"] = sd * math.sqrt(TRADING_DAYS)
        downside = [min(r, 0) for r in rets]
        f["downside_volatility"] = math.sqrt(mean([d * d for d in downside])) * math.sqrt(TRADING_DAYS)
        ann = f["annualized_return"]
        f["sharpe"] = ann / f["annualized_volatility"] if ann is not None and f["annualized_volatility"] > 0 else None
        f["sortino"] = ann / f["downside_volatility"] if ann is not None and f["downside_volatility"] > 0 else None
        srt = sorted(rets)
        f["var_95_daily"] = -srt[max(0, int(0.05 * n) - 1)]
        tail = srt[:max(1, int(0.05 * n))]
        f["cvar_95_daily"] = -mean(tail)
    else:
        for k in ("annualized_volatility", "downside_volatility", "sharpe", "sortino",
                  "var_95_daily", "cvar_95_daily"):
            f[k] = None
    mdd, recovery = max_drawdown(values)
    f["max_drawdown"] = mdd
    f["drawdown_recovery_days"] = recovery
    f["calmar"] = (f["annualized_return"] / abs(mdd)) if f["annualized_return"] is not None and mdd < 0 else None
    # monthly / quarterly stability
    def period_returns(fmt):
        buckets: dict = {}
        for d, v in zip(dates, values):
            buckets[fmt(d)] = v  # last value in period
        keys = sorted(buckets)
        return [buckets[keys[i]] / buckets[keys[i - 1]] - 1 for i in range(1, len(keys))]
    months = period_returns(lambda d: (d.year, d.month))
    quarters = period_returns(lambda d: (d.year, (d.month - 1) // 3))
    f["positive_month_ratio"] = sum(1 for r in months if r > 0) / len(months) if months else None
    f["positive_quarter_ratio"] = sum(1 for r in quarters if r > 0) / len(quarters) if quarters else None
    streak = worst = 0
    for r in months:
        streak = streak + 1 if r < 0 else 0
        worst = max(worst, streak)
    f["max_consecutive_losing_months"] = worst
    f["return_distribution"] = ({"p10": sorted(rets)[int(0.1 * n)], "median": median(rets),
                                 "p90": sorted(rets)[int(0.9 * n)]} if n >= 20 else None)
    # market-phase: calendar-year returns (descriptive only)
    years_map: dict = {}
    for d, v in zip(dates, values):
        years_map.setdefault(d.year, [v, v])[1] = v
    f["calendar_year_returns"] = {str(y): round(b / a - 1, 6) for y, (a, b) in sorted(years_map.items())}
    if fund is not None:
        fees = [fund.management_fee_pct, fund.custody_fee_pct,
                fund.subscription_fee_pct, fund.redemption_fee_pct]
        f["management_fee_pct"] = float(fees[0]) if fees[0] is not None else None
        f["custody_fee_pct"] = float(fees[1]) if fees[1] is not None else None
        f["subscription_fee_pct"] = float(fees[2]) if fees[2] is not None else None
        f["redemption_fee_pct"] = float(fees[3]) if fees[3] is not None else None
        known = [float(x) for x in fees[:2] if x is not None]
        f["annual_fee_pct"] = sum(known) if len(known) == 2 else None  # never guessed
    # no reliable benchmark/holdings join in S02 -> explicitly not computable
    for k in ("benchmark_correlation", "beta", "alpha", "tracking_error",
              "information_ratio", "peer_correlation", "holdings_overlap", "industry_concentration"):
        f[k] = None
    f["market_linkage_note"] = "NOT_COMPUTABLE: no verified benchmark series / holdings join in S02"
    return {k: (round(v, 8) if isinstance(v, float) else v) for k, v in f.items()}


def coverage(fund: Quant2Fund, nav_count: int, first: date | None, last: date | None,
             accumulated_complete: bool, warning_count: int, as_of: date,
             gates: dict | None = None) -> dict:
    g = {**DEFAULT_GATES, **(gates or {})}
    category, reliability = classify(fund)
    archive_fields = [fund.fund_type, fund.company, fund.manager, fund.established_on,
                      fund.scale_cny, fund.share_class]
    archive_completeness = sum(1 for x in archive_fields if x not in (None, "")) / len(archive_fields)
    fee_fields = [fund.management_fee_pct, fund.custody_fee_pct,
                  fund.subscription_fee_pct, fund.redemption_fee_pct]
    fee_completeness = sum(1 for x in fee_fields if x is not None) / len(fee_fields)
    span_days = (last - first).days if first and last else 0
    # ~243 actual trading days/yr (252 weekdays minus holidays); using 252
    # would cap real completeness at ~0.96 and fail every real fund.
    expected = max(1, int(span_days * 243 / 365.25)) if span_days else 0
    completeness = min(1.0, nav_count / expected) if expected else 0.0
    samples = max(0, nav_count - 1)
    stale_days = (as_of - last).days if last else None
    reasons = []
    if samples < g["min_samples"]:
        reasons.append(f"INSUFFICIENT_DATA: samples {samples} < {g['min_samples']}")
    if nav_count and completeness < g["min_completeness"]:
        reasons.append(f"completeness {completeness:.3f} < {g['min_completeness']}")
    if stale_days is None or stale_days > g["max_stale_days"]:
        reasons.append(f"stale: last NAV {last}, {stale_days} days before as_of")
    if not accumulated_complete and nav_count:
        reasons.append("WARNING: accumulated NAV incomplete, total-return basis unverified")
    if category == "UNKNOWN":
        reasons.append("category UNKNOWN (archive fund_type missing)")
    if fund.share_class is None and category != "ETF":
        reasons.append("share class unconfirmed")
    eligible = not reasons
    if nav_count == 0:
        grade = "D"
    elif samples >= g["high_conf_samples"] and completeness >= g["high_conf_completeness"] and accumulated_complete:
        grade = "A"
    elif samples >= g["min_samples"] and completeness >= g["min_completeness"]:
        grade = "B"
    elif samples >= 60:
        grade = "C"
    else:
        grade = "D"
    # C01: legacy coverage grade is a quality diagnostic only. It is
    # never formal eligibility (no versioned PIT/B05/B06 evidence).
    return {"category": category, "category_reliability": reliability, "grade": grade,
            "eligible": False, "formal_research_eligible": False,
            "legacy_coverage_eligible": eligible,
            "exclusion_reasons": reasons, "samples": samples,
            "nav_records": nav_count, "first_nav_date": str(first) if first else None,
            "latest_nav_date": str(last) if last else None, "stale_days": stale_days,
            "completeness": round(completeness, 4),
            "archive_completeness": round(archive_completeness, 3),
            "fee_completeness": round(fee_completeness, 3),
            "accumulated_complete": accumulated_complete,
            "corporate_action_warnings": warning_count,
            "source": fund.source, "gates": g}


# --- scoring: peer percentile within category, robust to extremes ---
_DIM_FACTORS = {
    "risk_adjusted": [("sharpe", 1), ("sortino", 1), ("calmar", 1)],
    "risk_control": [("max_drawdown", 1), ("annualized_volatility", -1), ("cvar_95_daily", -1)],
    "stability": [("positive_month_ratio", 1), ("rolling_1y_positive_ratio", 1),
                  ("max_consecutive_losing_months", -1)],
    "persistence": [("return_1y", 1), ("return_3y", 1), ("rolling_1y_median", 1)],
    "cost": [("annual_fee_pct", -1)],
}


def _percentile(sorted_vals: list[float], v: float) -> float:
    if len(sorted_vals) == 1:
        return 50.0
    below = sum(1 for x in sorted_vals if x < v)
    equal = sum(1 for x in sorted_vals if x == v)
    return 100 * (below + 0.5 * equal) / len(sorted_vals)


def score_peers(items: list[dict], weights: dict, category_weights: dict | None = None) -> None:
    """Pure arithmetic over caller-supplied items (see compute_factors
    gate boundary); DB/persist/serve ranking paths are BLOCKED.
    items: [{category, factors, ...}] scored in place. Missing factor ->
    dimension uses available factors; missing dimension -> weights renormalize
    (never zero-filled)."""
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for it in items:
        by_cat[it["category"]].append(it)
    for cat, peers in by_cat.items():
        w = {**weights, **((category_weights or CATEGORY_WEIGHTS).get(cat, {}))}
        dim_scores: dict[int, dict] = {id(p): {} for p in peers}
        for dim, specs in _DIM_FACTORS.items():
            for key, direction in specs:
                vals = sorted(p["factors"][key] * direction for p in peers
                              if p["factors"].get(key) is not None)
                if not vals:
                    continue
                for p in peers:
                    v = p["factors"].get(key)
                    if v is None:
                        continue
                    dim_scores[id(p)].setdefault(dim, []).append(_percentile(vals, v * direction))
        for p in peers:
            dims = {d: round(mean(s), 2) for d, s in dim_scores[id(p)].items() if s}
            avail_w = sum(w[d] for d in dims)
            p["dimension_scores"] = dims
            p["composite_score"] = (round(sum(dims[d] * w[d] for d in dims) / avail_w, 2)
                                    if avail_w else None)
            p["weights_used"] = {d: w[d] for d in dims}
            p["peer_count"] = len(peers)
        ranked = sorted([p for p in peers if p["composite_score"] is not None],
                        key=lambda p: -p["composite_score"])
        for i, p in enumerate(ranked, 1):
            p["category_rank"] = i


def get_or_create_default_config(db: Session) -> Quant2ScreeningConfig:
    cfg = db.scalar(select(Quant2ScreeningConfig).where(
        Quant2ScreeningConfig.name == "default", Quant2ScreeningConfig.version == 1))
    if cfg is None:
        cfg = Quant2ScreeningConfig(name="default", version=1, weights=DEFAULT_WEIGHTS,
                                    gates=DEFAULT_GATES, category_weights=CATEGORY_WEIGHTS)
        db.add(cfg); db.commit(); db.refresh(cfg)
    return cfg


def _nav_aggregates(db: Session, codes: list[str] | None = None):
    stmt = select(Quant2FundNav.fund_code, func.count(), func.min(Quant2FundNav.nav_date),
                  func.max(Quant2FundNav.nav_date),
                  func.sum(case((Quant2FundNav.accumulated_nav.is_(None), 1), else_=0)),
                  func.sum(case((Quant2FundNav.quality_status == "WARNING", 1), else_=0))
                  ).group_by(Quant2FundNav.fund_code)
    if codes is not None:
        stmt = stmt.where(Quant2FundNav.fund_code.in_(codes))
    return {r[0]: {"count": r[1], "first": r[2], "last": r[3],
                   "acc_missing": int(r[4] or 0), "warnings": int(r[5] or 0)}
            for r in db.execute(stmt).all()}


def coverage_summary(db: Session, as_of: date | None = None) -> dict:
    as_of = as_of or date.today()
    funds = db.scalars(select(Quant2Fund)).all()
    agg = _nav_aggregates(db)
    grades, cats, eligible = Counter(), Counter(), 0
    for f in funds:
        a = agg.get(f.code, {"count": 0, "first": None, "last": None, "acc_missing": 0, "warnings": 0})
        cov = coverage(f, a["count"], a["first"], a["last"],
                       a["count"] > 0 and a["acc_missing"] == 0, a["warnings"], as_of)
        grades[cov["grade"]] += 1
        cats[cov["category"]] += 1
        eligible += 1 if cov["legacy_coverage_eligible"] else 0
    return {"as_of": str(as_of), "total_funds": len(funds),
            "with_nav_history": sum(1 for f in funds if agg.get(f.code, {}).get("count", 0) > 0),
            "nav_records": sum(a["count"] for a in agg.values()),
            "eligible_for_scoring": 0,
            "legacy_coverage_eligible": eligible,
            "insufficient_data": len(funds) - eligible,
            "grades": dict(grades), "categories": dict(cats),
            "gate": gate.gate_payload(gate.QUALITY_DIAGNOSTIC),
            "note": "Legacy coverage diagnostic only (LEGACY_UNVERIFIED); "
                    "formal scoring/ranking is BLOCKED (D02-B-C01)."}


def run_screening(db: Session, criteria: dict | None = None, config: Quant2ScreeningConfig | None = None,
                  as_of: date | None = None, created_by: str | None = None) -> Quant2ScreeningRun:
    # C01 hard block before any read/compute/persistence: legacy
    # Quant2FundNav (nav_date<=as_of, assumed lag, latest NAV, single
    # quality_status) can never ground formal screening/ranking.
    gate.require_formal(gate.FORMAL_SCREENING_RANKING_FACTOR,
                        cutoff=as_of,
                        reason_codes=("LEGACY_NAV_NOT_PIT",))
    criteria = criteria or {}
    config = config or get_or_create_default_config(db)
    as_of = as_of or date.today()
    run = Quant2ScreeningRun(status="RUNNING", criteria=criteria, config_id=config.id,
                             config_version=f"{config.name}-v{config.version}",
                             as_of_date=as_of, created_by=created_by)
    db.add(run); db.commit(); db.refresh(run)
    try:
        stmt = select(Quant2Fund)
        if criteria.get("codes"):
            stmt = stmt.where(Quant2Fund.code.in_(criteria["codes"]))
        if criteria.get("company"):
            stmt = stmt.where(Quant2Fund.company == criteria["company"])
        if criteria.get("share_class"):
            stmt = stmt.where(Quant2Fund.share_class == criteria["share_class"])
        funds = db.scalars(stmt).all()
        agg = _nav_aggregates(db, [f.code for f in funds] if criteria.get("codes") else None)
        items, excluded = [], []
        for f in funds:
            a = agg.get(f.code, {"count": 0, "first": None, "last": None, "acc_missing": 0, "warnings": 0})
            cov = coverage(f, a["count"], a["first"], a["last"],
                           a["count"] > 0 and a["acc_missing"] == 0, a["warnings"], as_of,
                           gates=config.gates)
            if criteria.get("category") and cov["category"] != criteria["category"]:
                continue
            base = {"fund": f, "category": cov["category"], "coverage": cov}
            (items if cov["legacy_coverage_eligible"] else excluded).append(base)
        # factors only for eligible funds (series load is bounded by gates)
        for it in items:
            rows = db.scalars(select(Quant2FundNav).where(
                Quant2FundNav.fund_code == it["fund"].code,
                Quant2FundNav.nav_date <= as_of).order_by(Quant2FundNav.nav_date)).all()
            dates, values, basis = total_return_series(rows)
            it["factors"] = compute_factors(dates, values, it["fund"])
            it["nav_basis"] = basis
            it["latest_nav_date"] = str(dates[-1]) if dates else None
        score_peers(items, config.weights or DEFAULT_WEIGHTS, config.category_weights)
        # S02.1: entity-normalized peer counts + confidence (A/C share classes
        # of one underlying fund are not independent samples)
        from . import validation_service as vsvc
        from app.models import Quant2FundConfidenceSnapshot, Quant2ValidationRun
        latest_val = db.scalar(select(Quant2ValidationRun).order_by(
            Quant2ValidationRun.started_at.desc()))
        validation_status = (latest_val.result or {}).get("status") if latest_val else None
        entities_by_cat: dict[str, set] = defaultdict(set)
        for it in items:
            it["entity_key"] = vsvc.fund_entity_key(it["fund"])
            entities_by_cat[it["category"]].add(it["entity_key"])
        for it in items:
            it["peer_entity_count"] = len(entities_by_cat[it["category"]])
            it["factor_count"] = vsvc.factor_count(it["factors"])
            it["confidence_detail"] = vsvc.confidence_for(
                it["coverage"], it["peer_entity_count"], it["factor_count"],
                validation_status=validation_status)
            it["cost"] = vsvc.cost_analysis(it["fund"], it["factors"],
                                            gross_return=it["factors"].get("return_1y"))
        # optional factor filters (applied after scoring; filtered-out keep reason)
        def passes(it):
            fc = it["factors"]
            checks = [("min_return_1y", fc.get("return_1y"), lambda v, t: v >= t),
                      ("max_drawdown_limit", fc.get("max_drawdown"), lambda v, t: v >= t),
                      ("max_volatility", fc.get("annualized_volatility"), lambda v, t: v <= t),
                      ("min_sharpe", fc.get("sharpe"), lambda v, t: v >= t),
                      ("min_score", it.get("composite_score"), lambda v, t: v >= t)]
            for key, val, fn in checks:
                if key in criteria and (val is None or not fn(val, criteria[key])):
                    return f"filter {key} not met (value={val})"
            return None
        scored_by_cat = Counter()
        for it in items:
            reason = passes(it)
            f, cov, dims = it["fund"], it["coverage"], it.get("dimension_scores", {})
            db.add(Quant2FundFactorSnapshot(run_id=run.id, fund_code=f.code, as_of_date=as_of,
                                            nav_basis=it["nav_basis"], factors=it["factors"],
                                            source=f.source))
            db.add(Quant2FundScreeningResult(
                run_id=run.id, fund_code=f.code, category=it["category"],
                share_class=f.share_class, coverage_grade=cov["grade"], coverage=cov,
                eligible=reason is None, exclusion_reason=reason,
                composite_score=Decimal(str(it["composite_score"])) if it.get("composite_score") is not None else None,
                return_score=Decimal(str(dims["persistence"])) if "persistence" in dims else None,
                risk_score=Decimal(str(dims["risk_control"])) if "risk_control" in dims else None,
                stability_score=Decimal(str(dims["stability"])) if "stability" in dims else None,
                cost_score=Decimal(str(dims["cost"])) if "cost" in dims else None,
                persistence_score=Decimal(str(dims["persistence"])) if "persistence" in dims else None,
                category_rank=it.get("category_rank"), category_size=it.get("peer_count"),
                confidence=it["confidence_detail"]["level"],
                rationale={"dimension_scores": dims, "weights_used": it.get("weights_used"),
                           "peer_count": it.get("peer_count"),
                           "peer_entity_count": it.get("peer_entity_count"),
                           "entity_key": it.get("entity_key"),
                           "factor_count": it.get("factor_count"),
                           "confidence_detail": it["confidence_detail"],
                           "cost_analysis": it.get("cost"),
                           "note": "Historical descriptive score; not a future-return prediction. "
                                   "Qlib/Chronos weight=0."}))
            db.add(Quant2FundConfidenceSnapshot(
                fund_code=f.code, as_of_date=as_of, level=it["confidence_detail"]["level"],
                entity_key=it.get("entity_key"), peer_entity_count=it.get("peer_entity_count"),
                factor_count=it.get("factor_count"), validation_status=validation_status,
                screening_run_id=run.id, detail=it["confidence_detail"]))
            if reason is None:
                scored_by_cat[it["category"]] += 1
        for it in excluded:
            f, cov = it["fund"], it["coverage"]
            db.add(Quant2FundScreeningResult(
                run_id=run.id, fund_code=f.code, category=it["category"],
                share_class=f.share_class, coverage_grade=cov["grade"], coverage=cov,
                eligible=False, exclusion_reason="; ".join(cov["exclusion_reasons"])[:200],
                confidence="INSUFFICIENT",
                rationale={"entity_key": vsvc.fund_entity_key(f),
                           "confidence_detail": vsvc.confidence_for(cov, 0, 0),
                           "note": "INSUFFICIENT_DATA: archive shown, never formally ranked."}))
        run.total_funds = len(items) + len(excluded)
        run.scored = sum(scored_by_cat.values())
        run.excluded = run.total_funds - run.scored
        run.summary = {"scored_by_category": dict(scored_by_cat),
                       "excluded_by_category": dict(Counter(i["category"] for i in excluded)),
                       "coverage_grades": dict(Counter(i["coverage"]["grade"] for i in items + excluded))}
        run.status = "COMPLETED"
    except Exception as exc:  # failure recorded, never silently swallowed
        db.rollback()
        run.status = "FAILED"; run.error = f"{type(exc).__name__}: {exc}"
    from datetime import datetime, timezone
    run.finished_at = datetime.now(timezone.utc)
    db.commit(); db.refresh(run)
    return run


def fund_analysis(db: Session, code: str, as_of: date | None = None) -> dict | None:
    f = db.get(Quant2Fund, code)
    if f is None:
        return None
    as_of = as_of or date.today()
    rows = db.scalars(select(Quant2FundNav).where(
        Quant2FundNav.fund_code == code, Quant2FundNav.nav_date <= as_of)
        .order_by(Quant2FundNav.nav_date)).all()
    agg = _nav_aggregates(db, [code]).get(code, {"count": 0, "first": None, "last": None,
                                                 "acc_missing": 0, "warnings": 0})
    cov = coverage(f, agg["count"], agg["first"], agg["last"],
                   agg["count"] > 0 and agg["acc_missing"] == 0, agg["warnings"], as_of)
    dates, values, basis = total_return_series(rows)
    # C01: raw NAV browse + coverage diagnostic only; factor values
    # from legacy NAV are formal-factor consumption and stay BLOCKED.
    factors = None
    # drawdown curve (downsampled to <=400 points)
    dd_curve = []
    peak = -1
    for d, v in zip(dates, values):
        peak = max(peak, v)
        dd_curve.append({"date": str(d), "drawdown": round(v / peak - 1, 6) if peak > 0 else 0})
    step = max(1, len(dd_curve) // 400)
    nav_curve = [{"date": str(d), "value": round(v, 6)} for d, v in zip(dates, values)][::step]
    return {"code": f.code, "name": f.name, "category": cov["category"],
            "share_class": f.share_class, "company": f.company, "manager": f.manager,
            "established_on": str(f.established_on) if f.established_on else None,
            "scale_cny": str(f.scale_cny) if f.scale_cny is not None else None,
            "source": f.source, "fetched_at": f.fetched_at.isoformat() if f.fetched_at else None,
            "coverage": cov, "nav_basis": basis, "factors": factors,
            "gate": gate.gate_payload(gate.RAW_BROWSE, cutoff=as_of,
                                      reason_codes=("LEGACY_NAV_NOT_PIT",)),
            "archive_status": gate.ARCHIVE_STATUS,
            "nav_curve": nav_curve, "drawdown_curve": dd_curve[::step],
            "available_at_basis": "UNKNOWN (legacy NAV; assumed T+N is not PIT evidence)"}


def compare_funds(db: Session, codes: list[str], as_of: date | None = None) -> dict:
    gate.require_formal(gate.FORMAL_SCREENING_RANKING_FACTOR,
                        cutoff=as_of,
                        reason_codes=("LEGACY_NAV_NOT_PIT",))
    as_of = as_of or date.today()
    analyses = [fund_analysis(db, c, as_of) for c in codes]
    analyses = [a for a in analyses if a]
    # common-period correlation on daily total returns
    series = {}
    for a in analyses:
        rows = db.scalars(select(Quant2FundNav).where(
            Quant2FundNav.fund_code == a["code"], Quant2FundNav.nav_date <= as_of)
            .order_by(Quant2FundNav.nav_date)).all()
        dates, values, _ = total_return_series(rows)
        series[a["code"]] = {d: r for d, r in zip(dates[1:], daily_returns(values))}
    corr = {}
    for i, a in enumerate(analyses):
        for b in analyses[i + 1:]:
            common = sorted(set(series[a["code"]]) & set(series[b["code"]]))
            if len(common) >= 60:
                xa = [series[a["code"]][d] for d in common]
                xb = [series[b["code"]][d] for d in common]
                ma, mb = mean(xa), mean(xb)
                denom = math.sqrt(sum((x - ma) ** 2 for x in xa) * sum((x - mb) ** 2 for x in xb))
                corr[f"{a['code']}|{b['code']}"] = {
                    "correlation": round(sum((x - ma) * (y - mb) for x, y in zip(xa, xb)) / denom, 4)
                    if denom else None, "common_days": len(common)}
            else:
                corr[f"{a['code']}|{b['code']}"] = {"correlation": None, "common_days": len(common),
                                                   "note": "insufficient common history"}
    cats = {a["category"] for a in analyses}
    return {"as_of": str(as_of), "funds": analyses, "correlations": corr,
            "category_warning": ("不同类别基金比较：风险/收益口径不同，仅作研究参考"
                                 if len(cats) > 1 else None),
            "note": "Common-period returns; share classes never merged; historical only."}


def _spearman(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        for rank, i in enumerate(order):
            r[i] = rank
        return r
    rx, ry = ranks(xs), ranks(ys)
    mx, my = mean(rx), mean(ry)
    denom = math.sqrt(sum((x - mx) ** 2 for x in rx) * sum((y - my) ** 2 for y in ry))
    return sum((x - mx) * (y - my) for x, y in zip(rx, ry)) / denom if denom else None


def walk_forward_validation(db: Session, horizon_days: int = 365, lag_days: int = ASSUMED_LAG_DAYS,
                            min_funds: int = 10) -> dict:
    gate.require_formal(gate.FORMAL_BACKTEST_MODEL,
                        reason_codes=("LEGACY_NAV_NOT_PIT",
                                      "ASSUMED_LAG_NOT_PIT"))
    """Score eligible funds at yearly cutoffs using only NAV available by then
    (nav_date + lag <= cutoff, ASSUMED_AVAILABLE_AT), compare with forward
    return. Descriptive-score validity check, not a prediction claim."""
    agg = _nav_aggregates(db)
    eligible_codes = []
    for code, a in agg.items():
        f = db.get(Quant2Fund, code)
        if f is None:
            continue
        cov = coverage(f, a["count"], a["first"], a["last"],
                       a["acc_missing"] == 0, a["warnings"], a["last"] or date.today(),
                       gates={"max_stale_days": 10 ** 6})
        if cov["samples"] >= DEFAULT_GATES["min_samples"] and cov["category"] != "UNKNOWN":
            eligible_codes.append(code)
    base = {"method": "walk-forward yearly cutoffs; score from data with nav_date+lag<=cutoff "
                      "(ASSUMED_AVAILABLE_AT); forward total return over horizon",
            "horizon_days": horizon_days, "lag_days": lag_days,
            "eligible_funds_with_history": len(eligible_codes),
            "survivorship_note": "Archive includes delisted/merged funds present in source; "
                                 "funds absent from current archive cannot be reconstructed (bias remains).",
            "model_weights": {"qlib": 0, "chronos": 0}}
    if len(eligible_codes) < min_funds:
        return {**base, "status": "BLOCKED",
                "reason": f"only {len(eligible_codes)} funds have >=252-sample history; "
                          f"need >={min_funds} for meaningful Rank IC / Top-decile stats. "
                          "Expand NAV coverage via nav_batch (P0-P3) before claiming validation."}
    series = {}
    for code in eligible_codes:
        rows = db.scalars(select(Quant2FundNav).where(Quant2FundNav.fund_code == code)
                          .order_by(Quant2FundNav.nav_date)).all()
        series[code] = total_return_series(rows)[:2]
    all_dates = sorted({d for dates, _ in series.values() for d in dates})
    by_year = {}
    for d in all_dates:
        by_year[d.year] = d  # last available date per year
    cutoffs = [by_year[y] for y in sorted(by_year)]
    windows = []
    for cutoff in cutoffs:
        items = []
        for code, (dates, values) in series.items():
            hist = [(d, v) for d, v in zip(dates, values) if d + timedelta(days=lag_days) <= cutoff]
            fwd = [(d, v) for d, v in zip(dates, values) if d > cutoff]
            if len(hist) < 253 or not fwd or (fwd[-1][0] - cutoff).days < horizon_days * 0.8:
                continue
            target = min(fwd, key=lambda x: abs((x[0] - cutoff).days - horizon_days))
            f = db.get(Quant2Fund, code)
            items.append({"code": code, "category": classify(f)[0],
                          "factors": compute_factors([d for d, _ in hist], [v for _, v in hist], f),
                          "forward_return": target[1] / hist[-1][1] - 1})
        if len(items) < min_funds:
            continue
        score_peers(items, DEFAULT_WEIGHTS)
        scored = [i for i in items if i.get("composite_score") is not None]
        ic = _spearman([i["composite_score"] for i in scored],
                       [i["forward_return"] for i in scored])
        ranked = sorted(scored, key=lambda i: -i["composite_score"])
        def top(pct):
            k = max(1, int(len(ranked) * pct))
            return round(mean(i["forward_return"] for i in ranked[:k]), 6)
        windows.append({"cutoff": str(cutoff), "funds": len(scored),
                        "rank_ic_spearman": round(ic, 4) if ic is not None else None,
                        "top10_forward_return": top(0.10), "top20_forward_return": top(0.20),
                        "equal_weight_forward_return": round(mean(i["forward_return"] for i in scored), 6),
                        "codes": [i["code"] for i in ranked]})
    if not windows:
        return {**base, "status": "BLOCKED", "reason": "no cutoff window has enough funds+forward data"}
    ics = [w["rank_ic_spearman"] for w in windows if w["rank_ic_spearman"] is not None]
    stability = None
    if len(windows) >= 2:
        a, b = set(windows[-2]["codes"][:10]), set(windows[-1]["codes"][:10])
        stability = round(len(a & b) / max(1, len(a)), 3)
    return {**base, "status": "PARTIAL" if len(windows) < 3 or len(eligible_codes) < 30 else "COMPLETED",
            "windows": [{k: v for k, v in w.items() if k != "codes"} for w in windows],
            "mean_rank_ic": round(mean(ics), 4) if ics else None,
            "top10_rank_stability": stability,
            "turnover_note": "Top-10 overlap reported; transaction-cost sensitivity: OTC subscription/"
                             "redemption fees vary by channel and are not in archive for most funds, "
                             "so net-of-cost validation is NOT_TESTED.",
            "interpretation": "Historical descriptive score vs subsequent return; "
                              "does not establish future predictive ability."}


def research_report(result: Quant2FundScreeningResult, fund: Quant2Fund,
                    factors: dict | None) -> dict:
    """Legacy screening result: archive metadata only (C01). Scores,
    ranks and confidence are never re-served as a research result."""
    return {"fund_code": fund.code,
            "generated_by": "d02-b-c01 archive gate",
            "report": "历史筛选结果已归档为 LEGACY_UNVERIFIED：正式研究门禁 "
                      "BLOCKED，不提供评分/排名/置信度作为研究结果。",
            "gate": gate.archive_payload(run_id=result.run_id,
                                         kind="screening_result"),
            "archive_status": gate.ARCHIVE_STATUS,
            "disclaimer": "研究解释，不构成投资建议或买卖信号。"}
