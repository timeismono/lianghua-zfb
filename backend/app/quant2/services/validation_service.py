"""S02.1 confidence / stability / expanded walk-forward validation / cost /
coverage detail. Research only; Qlib/Chronos decision weight stays 0.
Share classes (A/C/E...) of one underlying fund are NOT independent samples:
entity normalization drives peer counts, validation dedupe and bootstrap
grouping. available_at remains unknown -> ASSUMED_AVAILABLE_AT (nav_date+lag).
Missing fee/status data is labelled (COST_DATA_INCOMPLETE /
SURVIVORSHIP_BIAS_UNRESOLVED), never guessed."""
from __future__ import annotations
import copy
import math
import random
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from statistics import mean, median, pstdev
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.models import (Quant2FactorStabilityRun, Quant2Fund,
                        Quant2FundConfidenceSnapshot, Quant2FundNav,
                        Quant2ValidationRun)
from . import research_gate_service as gate

LEVELS = ("INSUFFICIENT", "LOW", "MEDIUM", "HIGH")
_PROTECTED_SUFFIX = ("ETF", "LOF", "QDII", "FOF", "REIT", "REITS")
_COMPANY_SUFFIX = re.compile(
    r"(基金管理有限责任公司|基金管理有限公司|基金管理公司|资产管理有限公司|"
    r"资产管理公司|基金有限公司|基金公司|有限公司|有限责任公司)$")


def _norm_text(s: str | None) -> str:
    s = (s or "").strip().upper()
    s = s.replace("（", "(").replace("）", ")").replace("　", "")
    return re.sub(r"[\s\-_·・,，.。/\\]+", "", s)


def _company_core(company: str | None) -> str:
    return _COMPANY_SUFFIX.sub("", _norm_text(company))


def fund_entity_key(fund: Quant2Fund) -> str:
    """Underlying-fund key: company core + name minus share-class suffix.
    A/C/E classes of the same fund map to one key; ETF/QDII/LOF suffixes are
    part of the product name and are never stripped."""
    name = _norm_text(fund.name)
    company = _company_core(fund.company)
    base = name
    for _ in range(3):  # e.g. "...混合A类", "...(C类)", "...-E"
        stripped = re.sub(r"\([A-Z]{1,2}类?\)$", "", base)
        stripped = re.sub(r"(?<=[\u4e00-\u9fff0-9)])[A-HJ-NPR-Y]类$", "", stripped)
        if not base.endswith(_PROTECTED_SUFFIX):
            stripped = re.sub(r"(?<=[\u4e00-\u9fff0-9)])[A-HJ-NPR-Y]$", "", stripped)
        stripped = re.sub(r"(前端|后端)$", "", stripped)
        if stripped == base:
            break
        base = stripped
    if company and base.startswith(company) and len(base) > len(company):
        base = base[len(company):]
    return f"{company or 'UNKNOWN_COMPANY'}|{base or name or fund.code}"


def factor_count(factors: dict | None) -> int:
    """Non-null scoring factors (the _DIM_FACTORS inputs)."""
    from .screener_service import _DIM_FACTORS
    if not factors:
        return 0
    keys = {k for specs in _DIM_FACTORS.values() for k, _ in specs}
    return sum(1 for k in keys if factors.get(k) is not None)


def confidence_for(coverage: dict, peer_entity_count: int, factor_count_: int,
                   stability=None, validation_status: str | None = None) -> dict:
    """HIGH/MEDIUM/LOW/INSUFFICIENT with explicit basis + caps.
    peer_entity_count=1 caps at LOW (percentile vs self is meaningless);
    no validation evidence caps at MEDIUM."""
    cov = coverage or {}
    samples = cov.get("samples") or 0
    completeness = cov.get("completeness") or 0
    stale = cov.get("stale_days")
    detail = {"samples": samples, "completeness": completeness, "stale_days": stale,
              "grade": cov.get("grade"), "peer_entity_count": peer_entity_count,
              "factor_count": factor_count_, "validation_status": validation_status,
              "stability": stability if isinstance(stability, (int, float)) else None}
    reasons, caps = [], []
    if not cov.get("legacy_coverage_eligible", cov.get("eligible")) or samples < 252:
        return {"level": "INSUFFICIENT", "formal_research_eligible": False,
                "archive_status": gate.ARCHIVE_STATUS, **detail,
                "reasons": cov.get("exclusion_reasons") or [f"samples {samples} < 252"],
                "caps": ["not eligible for formal scoring"]}
    points = 0
    if samples >= 756:
        points += 2; reasons.append(f"样本 {samples} ≥756")
    elif samples >= 504:
        points += 1; reasons.append(f"样本 {samples} ≥504")
    else:
        reasons.append(f"样本 {samples} 仅达门槛")
    if completeness >= 0.99:
        points += 2; reasons.append(f"完整率 {completeness:.3f} ≥0.99")
    elif completeness >= 0.98:
        points += 1; reasons.append(f"完整率 {completeness:.3f}")
    if stale is not None and stale <= 7:
        points += 1; reasons.append(f"新鲜度 {stale} 天")
    elif stale is not None and stale > 14:
        points -= 1; reasons.append(f"净值陈旧 {stale} 天")
    if peer_entity_count >= 30:
        points += 2; reasons.append(f"同类独立主体 {peer_entity_count} ≥30")
    elif peer_entity_count >= 10:
        points += 1; reasons.append(f"同类独立主体 {peer_entity_count}")
    else:
        reasons.append(f"同类独立主体仅 {peer_entity_count}")
    if factor_count_ >= 10:
        points += 1; reasons.append(f"有效因子 {factor_count_}")
    elif factor_count_ < 5:
        points -= 1; reasons.append(f"有效因子仅 {factor_count_}")
    stab = stability.get("overlap") if isinstance(stability, dict) else stability
    if isinstance(stab, (int, float)):
        detail["stability"] = stab
        if stab >= 0.8:
            points += 1; reasons.append(f"权重扰动重合率 {stab:.2f}")
        elif stab < 0.5:
            points -= 1; reasons.append(f"权重扰动重合率低 {stab:.2f}")
    if validation_status == "COMPLETED":
        points += 1; reasons.append("历史验证 COMPLETED")
    elif validation_status == "PARTIAL":
        reasons.append("历史验证 PARTIAL（证据有限）")
    else:
        reasons.append(f"无充分验证证据（{validation_status or 'NOT_RUN'}）")
    level = "HIGH" if points >= 7 else "MEDIUM" if points >= 4 else "LOW"

    def cap(max_level, why):
        nonlocal level
        if LEVELS.index(level) > LEVELS.index(max_level):
            level = max_level
        caps.append(why)
    if peer_entity_count <= 1:
        cap("LOW", "同类独立主体=1，最高 LOW")
    elif peer_entity_count < 5:
        cap("MEDIUM", "同类独立主体<5，最高 MEDIUM")
    if validation_status not in ("COMPLETED", "PARTIAL"):
        cap("MEDIUM", "无验证证据，最高 MEDIUM")
    if samples < 504:
        cap("MEDIUM", "样本<504，最高 MEDIUM")
    if factor_count_ < 5:
        cap("LOW", "有效因子<5，最高 LOW")
    return {"level": level, "points": points, **detail, "reasons": reasons,
            "caps": caps, "formal_research_eligible": False,
            "archive_status": gate.ARCHIVE_STATUS,
            "gate": gate.gate_payload(gate.QUALITY_DIAGNOSTIC)}


def cost_analysis(fund: Quant2Fund, factors: dict | None = None,
                  gross_return: float | None = None, holding_years: float = 1.0) -> dict:
    """Management/custody fees are already deducted in NAV (never deducted
    again); subscription/redemption (and ETF trading costs) are investor-paid.
    Missing investor-paid rates -> COST_DATA_INCOMPLETE, gross only."""
    def pct(v):
        return float(v) if v is not None else None
    mgmt, custody = pct(fund.management_fee_pct), pct(fund.custody_fee_pct)
    sub, red = pct(fund.subscription_fee_pct), pct(fund.redemption_fee_pct)
    from .screener_service import classify
    category = classify(fund)[0]
    out = {"category": category,
           "already_in_nav": {"management_fee_pct": mgmt, "custody_fee_pct": custody,
                              "note": "管理/托管费已在净值中扣除，不重复扣减"},
           "investor_paid": {"subscription_fee_pct": sub, "redemption_fee_pct": red,
                             "etf_trading_cost": ("券商佣金/买卖价差不在档案内，未计"
                                                  if category == "ETF" else None)},
           "gross_return": gross_return, "holding_years": holding_years,
           "formula": "net=(1-申购费率)*(1+gross)*(1-赎回费率)-1（费率以档案百分比计；"
                      "实际申赎费率随渠道/持有期变化，此为模拟）",
           "channel_note": "申购/赎回费率因渠道与持有期限而异，档案费率仅作研究模拟。"}
    if sub is None or red is None:
        out.update(status="COST_DATA_INCOMPLETE", net_return=None, cost_drag=None,
                   missing=[k for k, v in (("subscription_fee_pct", sub),
                                            ("redemption_fee_pct", red)) if v is None])
        return out
    if gross_return is None:
        out.update(status="COMPLETE", net_return=None, cost_drag=None,
                   note="费率齐全；未给毛收益，未模拟")
        return out
    net = (1 - sub / 100) * (1 + gross_return) * (1 - red / 100) - 1
    out.update(status="COMPLETE", net_return=round(net, 6),
               cost_drag=round(gross_return - net, 6))
    return out


# --- shared loaders -------------------------------------------------------
def _eligible_items(db: Session, as_of: date, relax_stale: bool = True) -> list[dict]:
    gate.require_formal(gate.FORMAL_SCREENING_RANKING_FACTOR, cutoff=as_of,
                        reason_codes=("LEGACY_NAV_NOT_PIT",))
    from . import screener_service as svc
    funds = db.scalars(select(Quant2Fund)).all()
    agg = svc._nav_aggregates(db)
    gates = {"max_stale_days": 10 ** 6} if relax_stale else None
    items = []
    for f in funds:
        a = agg.get(f.code)
        if not a or a["count"] == 0:
            continue
        cov = svc.coverage(f, a["count"], a["first"], a["last"],
                           a["acc_missing"] == 0, a["warnings"], as_of, gates=gates)
        if not cov["legacy_coverage_eligible"]:
            continue
        rows = db.scalars(select(Quant2FundNav).where(
            Quant2FundNav.fund_code == f.code, Quant2FundNav.nav_date <= as_of)
            .order_by(Quant2FundNav.nav_date)).all()
        dates, values, basis = svc.total_return_series(rows)
        items.append({"fund": f, "code": f.code, "category": cov["category"],
                      "coverage": cov, "dates": dates, "values": values,
                      "nav_basis": basis, "entity_key": fund_entity_key(f),
                      "factors": svc.compute_factors(dates, values, f)})
    return items


def _series_map(db: Session, codes: list[str]) -> dict:
    from . import screener_service as svc
    out = {}
    for code in codes:
        rows = db.scalars(select(Quant2FundNav).where(Quant2FundNav.fund_code == code)
                          .order_by(Quant2FundNav.nav_date)).all()
        out[code] = svc.total_return_series(rows)[:2]
    return out


def _normalize(weights: dict) -> dict:
    total = sum(weights.values()) or 1
    return {k: round(v * 100 / total, 4) for k, v in weights.items()}


def _perturb(weights: dict, factors_mult: dict) -> dict:
    return _normalize({k: v * factors_mult.get(k, 1.0) for k, v in weights.items()})


def weight_scenarios() -> list[dict]:
    """Single-dimension ±10%, deterministic multi-dimension perturbations,
    and reasonable alternative weight sets. Category overrides are perturbed
    the same way so category weight differences are preserved."""
    from .screener_service import CATEGORY_WEIGHTS, DEFAULT_WEIGHTS
    dims = list(DEFAULT_WEIGHTS)
    scenarios = []

    def add(name, mult=None, base=None):
        w = _perturb(base or DEFAULT_WEIGHTS, mult or {})
        cw = {cat: _perturb(cw_, mult or {}) for cat, cw_ in CATEGORY_WEIGHTS.items()}
        if base is not None:  # alternative set: keep category tilt vs default
            cw = {cat: _normalize({d: w[d] + (cw_[d] - DEFAULT_WEIGHTS[d]) for d in dims})
                  for cat, cw_ in CATEGORY_WEIGHTS.items()}
        scenarios.append({"name": name, "weights": w, "category_weights": cw})
    for d in dims:
        add(f"{d}+10%", {d: 1.10})
        add(f"{d}-10%", {d: 0.90})
    rng = random.Random(20261216)
    for i in range(8):
        add(f"multi_perturb_{i + 1}", {d: rng.choice((0.9, 1.0, 1.1)) for d in dims})
    add("equal_weights", base={d: 20 for d in dims})
    add("risk_heavy", base={"risk_adjusted": 20, "risk_control": 40, "stability": 20,
                            "persistence": 10, "cost": 10})
    add("return_heavy", base={"risk_adjusted": 35, "risk_control": 15, "stability": 15,
                              "persistence": 25, "cost": 10})
    add("stability_heavy", base={"risk_adjusted": 20, "risk_control": 25, "stability": 35,
                                 "persistence": 10, "cost": 10})
    add("cost_heavy", base={"risk_adjusted": 25, "risk_control": 20, "stability": 15,
                            "persistence": 15, "cost": 25})
    return scenarios


def _score_copy(items: list[dict], weights: dict, category_weights: dict) -> list[dict]:
    from . import screener_service as svc
    copies = [{"code": it["code"], "category": it["category"], "factors": it["factors"],
               "entity_key": it.get("entity_key")} for it in items]
    svc.score_peers(copies, weights, category_weights)
    return copies


def _rank_compare(base: list[dict], other: list[dict]) -> dict:
    from .screener_service import _spearman
    b = {i["code"]: i for i in base if i.get("composite_score") is not None}
    o = {i["code"]: i for i in other if i.get("composite_score") is not None}
    common = sorted(set(b) & set(o))
    if len(common) < 3:
        return {"status": "NOT_TESTED", "common_funds": len(common)}
    changes = [abs(b[c]["category_rank"] - o[c]["category_rank"]) for c in common]
    def top(items_map, pct):
        by_cat = defaultdict(list)
        for c in common:
            by_cat[items_map[c]["category"]].append(c)
        out = set()
        for codes in by_cat.values():
            ranked = sorted(codes, key=lambda c: items_map[c]["category_rank"])
            out |= set(ranked[:max(1, int(len(ranked) * pct))])
        return out
    def overlap(pct):
        tb, to = top(b, pct), top(o, pct)
        return round(len(tb & to) / len(tb), 4) if tb else None
    sp = _spearman([b[c]["composite_score"] for c in common],
                   [o[c]["composite_score"] for c in common])
    return {"status": "COMPLETED", "common_funds": len(common),
            "mean_abs_rank_change": round(mean(changes), 3),
            "max_rank_change": max(changes),
            "spearman_score": round(sp, 4) if sp is not None else None,
            "top10_overlap": overlap(0.10), "top20_overlap": overlap(0.20)}


def _anomaly_report(db: Session, items: list[dict]) -> dict:
    funds = db.scalars(select(Quant2Fund)).all()
    fee_missing = {k: sum(1 for f in funds if getattr(f, k) is None)
                   for k in ("management_fee_pct", "custody_fee_pct",
                             "subscription_fee_pct", "redemption_fee_pct")}
    extreme = []
    for it in items:
        f = it["factors"]
        flags = []
        if f.get("return_1y") is not None and abs(f["return_1y"]) > 1.0:
            flags.append(f"return_1y={f['return_1y']:.2%}")
        if f.get("max_drawdown") is not None and f["max_drawdown"] < -0.5:
            flags.append(f"max_drawdown={f['max_drawdown']:.2%}")
        if f.get("annualized_volatility") is not None and f["annualized_volatility"] > 0.6:
            flags.append(f"volatility={f['annualized_volatility']:.2%}")
        if flags:
            extreme.append({"code": it["code"], "flags": flags})
    from .screener_service import _DIM_FACTORS
    missing_factors = {k: sum(1 for it in items if it["factors"].get(k) is None)
                       for specs in _DIM_FACTORS.values() for k, _ in specs}
    warnings = sum(it["coverage"]["corporate_action_warnings"] for it in items)
    return {"archive_funds": len(funds), "eligible_funds": len(items),
            "missing_fee_counts": fee_missing, "extreme_funds": extreme[:50],
            "extreme_fund_count": len(extreme), "missing_factor_counts": missing_factors,
            "corporate_action_warnings": warnings,
            "funds_with_warnings": sum(1 for it in items
                                       if it["coverage"]["corporate_action_warnings"] > 0)}


def _regime_analysis(db: Session, items: list[dict], max_cutoffs: int = 8) -> dict:
    """Market-regime sensitivity: calendar years classified by cross-fund
    median return (大涨/大跌 terciles) and median volatility; score at each
    year-end (lag 2d, ASSUMED_AVAILABLE_AT) vs forward 365d return."""
    from . import screener_service as svc
    series = {it["code"]: (it["dates"], it["values"]) for it in items}
    funds = {it["code"]: it["fund"] for it in items}
    year_ret, year_vol = defaultdict(list), defaultdict(list)
    for it in items:
        for y, r in (it["factors"].get("calendar_year_returns") or {}).items():
            year_ret[int(y)].append(r)
        by_year = defaultdict(list)
        rets = svc.daily_returns(it["values"])
        for d, r in zip(it["dates"][1:], rets):
            by_year[d.year].append(r)
        for y, rs in by_year.items():
            if len(rs) >= 60:
                year_vol[y].append(pstdev(rs) * math.sqrt(252))
    med_ret = {y: median(v) for y, v in year_ret.items() if len(v) >= 5}
    med_vol = {y: median(v) for y, v in year_vol.items() if len(v) >= 5}
    if len(med_ret) < 3:
        return {"status": "NOT_TESTED", "reason": "可划分市场阶段的年份不足（需≥3年、每年≥5只）",
                "year_median_returns": {str(y): round(v, 4) for y, v in sorted(med_ret.items())}}
    srt = sorted(med_ret.values())
    lo, hi = srt[len(srt) // 3], srt[(2 * len(srt)) // 3]
    vol_med = median(med_vol.values()) if med_vol else None
    windows = []
    for year in sorted(med_ret)[-max_cutoffs:]:
        cutoff = date(year, 12, 31)
        witems = _window_items(series, funds, cutoff, lag_days=2, horizon_days=365)
        if len(witems) < 10:
            continue
        svc.score_peers(witems, svc.DEFAULT_WEIGHTS)
        scored = [i for i in witems if i.get("composite_score") is not None]
        ic = svc._spearman([i["composite_score"] for i in scored],
                           [i["forward_return"] for i in scored])
        ranked = sorted(scored, key=lambda i: -i["composite_score"])
        k = max(1, int(len(ranked) * 0.2))
        regime = "大涨年" if med_ret[year] >= hi else "大跌年" if med_ret[year] <= lo else "震荡年"
        vol_regime = None
        if vol_med is not None and year in med_vol:
            vol_regime = "高波动" if med_vol[year] >= vol_med else "低波动"
        windows.append({"year": year, "regime": regime, "vol_regime": vol_regime,
                        "median_return": round(med_ret[year], 4), "funds": len(scored),
                        "rank_ic": round(ic, 4) if ic is not None else None,
                        "top20_forward_return": round(mean(i["forward_return"] for i in ranked[:k]), 6)})
    if not windows:
        return {"status": "NOT_TESTED", "reason": "各年末窗口合格基金或后续数据不足",
                "year_median_returns": {str(y): round(v, 4) for y, v in sorted(med_ret.items())}}
    by_regime = {}
    for key in ("regime", "vol_regime"):
        groups = defaultdict(list)
        for w in windows:
            if w[key] and w["rank_ic"] is not None:
                groups[w[key]].append(w)
        by_regime[key] = {g: {"windows": len(ws),
                              "mean_rank_ic": round(mean(w["rank_ic"] for w in ws), 4),
                              "mean_top20_forward_return": round(
                                  mean(w["top20_forward_return"] for w in ws), 6)}
                          for g, ws in groups.items()}
    return {"status": "PARTIAL" if len(windows) < 4 else "COMPLETED",
            "method": "按样本基金年度收益中位数三分位划分大涨/震荡/大跌，按波动中位数划分高/低波动；"
                      "年末评分（ASSUMED_AVAILABLE_AT T+2）对后续365天收益",
            "windows": windows, "by_regime": by_regime}


def stability_analysis(db: Session, as_of: date | None = None) -> dict:
    gate.require_formal(gate.FORMAL_SCREENING_RANKING_FACTOR, cutoff=as_of,
                        reason_codes=("LEGACY_NAV_NOT_PIT",))
    from . import screener_service as svc
    if as_of is None:
        as_of = db.scalar(select(func.max(Quant2FundNav.nav_date))) or date.today()
    items = _eligible_items(db, as_of)
    base_out = {"as_of": str(as_of), "eligible_funds": len(items),
                "eligible_entities": len({i["entity_key"] for i in items}),
                "model_weights": {"qlib": 0, "chronos": 0},
                "anomalies": _anomaly_report(db, items)}
    if len(items) < 3:
        return {**base_out, "status": "BLOCKED",
                "reason": f"合格基金仅 {len(items)} 只，权重稳定性需≥3只（同类独立主体越多越可信）"}
    base = _score_copy(items, svc.DEFAULT_WEIGHTS, svc.CATEGORY_WEIGHTS)
    scenarios, rank_history = [], defaultdict(list)
    for it in base:
        if it.get("category_rank"):
            rank_history[it["code"]].append(it["category_rank"])
    for sc in weight_scenarios():
        scored = _score_copy(items, sc["weights"], sc["category_weights"])
        for it in scored:
            if it.get("category_rank"):
                rank_history[it["code"]].append(it["category_rank"])
        scenarios.append({"name": sc["name"], "weights": sc["weights"],
                          **_rank_compare(base, scored)})
    fund_intervals = []
    base_map = {i["code"]: i for i in base}
    for it in items:
        ranks = rank_history[it["code"]]
        fund_intervals.append({"code": it["code"], "category": it["category"],
                               "entity_key": it["entity_key"],
                               "base_rank": base_map[it["code"]].get("category_rank"),
                               "category_size": base_map[it["code"]].get("peer_count"),
                               "rank_min": min(ranks), "rank_max": max(ranks),
                               "rank_mean": round(mean(ranks), 2),
                               "rank_span": max(ranks) - min(ranks)})
    fund_intervals.sort(key=lambda x: -x["rank_span"])
    overlaps = [s["top20_overlap"] for s in scenarios if s.get("top20_overlap") is not None]
    # time-window sensitivity: truncate history to last 1/2/3/5 years
    windows = {}
    for years in (1, 2, 3, 5):
        cutoff = as_of - timedelta(days=int(years * 365.25))
        witems = []
        for it in items:
            pairs = [(d, v) for d, v in zip(it["dates"], it["values"]) if d >= cutoff]
            if len(pairs) < 180:
                continue
            witems.append({"code": it["code"], "category": it["category"],
                           "entity_key": it["entity_key"],
                           "factors": svc.compute_factors([d for d, _ in pairs],
                                                          [v for _, v in pairs], it["fund"])})
        if len(witems) < 3:
            windows[f"{years}y"] = {"status": "NOT_TESTED", "funds": len(witems),
                                    "reason": "截断后样本≥180的基金不足3只"}
            continue
        scored = _score_copy(witems, svc.DEFAULT_WEIGHTS, svc.CATEGORY_WEIGHTS)
        windows[f"{years}y"] = _rank_compare(base, scored)
    return {**base_out, "status": "PARTIAL" if len(items) < 10 else "COMPLETED",
            "base_weights": svc.DEFAULT_WEIGHTS, "scenarios": scenarios,
            "mean_top20_overlap": round(mean(overlaps), 4) if overlaps else None,
            "fund_rank_intervals": fund_intervals, "time_windows": windows,
            "market_regimes": _regime_analysis(db, items),
            "note": "单维度±10%（相对扰动后归一化到100，类别权重差异保留）、多维度扰动与合理权重集；"
                    "排名为同类内排名。历史描述，不构成预测。"}


# --- expanded walk-forward validation --------------------------------------
def _window_items(series: dict, funds: dict, cutoff: date, lag_days: int,
                  horizon_days: int) -> list[dict]:
    """Score inputs at a cutoff using ONLY nav_date+lag<=cutoff data
    (ASSUMED_AVAILABLE_AT); forward return measured after cutoff.
    Deduped to one representative per underlying entity (prefer A class,
    then longest history) so A/C are not independent samples."""
    from . import screener_service as svc
    by_entity: dict[str, dict] = {}
    for code, (dates, values) in series.items():
        hist = [(d, v) for d, v in zip(dates, values)
                if d + timedelta(days=lag_days) <= cutoff]
        fwd = [(d, v) for d, v in zip(dates, values) if d > cutoff]
        if len(hist) < 253 or not fwd or (fwd[-1][0] - cutoff).days < horizon_days * 0.8:
            continue
        target = min(fwd, key=lambda x: abs((x[0] - cutoff).days - horizon_days))
        fund = funds[code]
        item = {"code": code, "category": svc.classify(fund)[0], "fund": fund,
                "entity_key": fund_entity_key(fund), "hist_len": len(hist),
                "factors": svc.compute_factors([d for d, _ in hist],
                                               [v for _, v in hist], fund),
                "forward_return": target[1] / hist[-1][1] - 1,
                "forward_end": str(target[0])}
        prev = by_entity.get(item["entity_key"])
        rank = (0 if fund.share_class == "A" else 1, -len(hist))
        if prev is None or rank < prev["_rank"]:
            item["_rank"] = rank
            by_entity[item["entity_key"]] = item
    return list(by_entity.values())


def _top_forward(ranked: list[dict], pct: float) -> float:
    k = max(1, int(len(ranked) * pct))
    return mean(i["forward_return"] for i in ranked[:k])


def _portfolio_drawdown(series: dict, codes: list[str], cutoff: date,
                        horizon_days: int) -> float | None:
    """Equal-weight top-portfolio NAV path over the forward window."""
    paths = []
    for code in codes:
        dates, values = series[code]
        base = [v for d, v in zip(dates, values) if d <= cutoff]
        fwd = [(d, v) for d, v in zip(dates, values)
               if cutoff < d <= cutoff + timedelta(days=horizon_days + 31)]
        if base and fwd:
            paths.append({d: v / base[-1] for d, v in fwd})
    if not paths:
        return None
    all_dates = sorted({d for p in paths for d in p})
    last = [1.0] * len(paths)
    nav = []
    for d in all_dates:
        for i, p in enumerate(paths):
            if d in p:
                last[i] = p[d]
        nav.append(mean(last))
    from .screener_service import max_drawdown
    return round(max_drawdown(nav)[0], 6)


def _bootstrap_entity_ic(observations: list[dict], iterations: int = 500,
                         seed: int = 42) -> dict:
    """Bootstrap pooled Rank IC resampling underlying entities (grouped),
    fixed seed -> reproducible."""
    from .screener_service import _spearman
    by_entity = defaultdict(list)
    for o in observations:
        by_entity[o["entity_key"]].append(o)
    entities = sorted(by_entity)
    if len(entities) < 5 or iterations < 10:
        return {"status": "NOT_TESTED", "entities": len(entities),
                "reason": "独立主体<5，Bootstrap CI 不可信"}
    rng = random.Random(seed)
    ics = []
    for _ in range(iterations):
        sample = []
        for _ in entities:
            sample.extend(by_entity[rng.choice(entities)])
        ic = _spearman([o["score"] for o in sample], [o["forward_return"] for o in sample])
        if ic is not None:
            ics.append(ic)
    if not ics:
        return {"status": "NOT_TESTED", "entities": len(entities)}
    ics.sort()
    return {"status": "COMPLETED", "method": "按基金主体分组重抽样（pooled Rank IC）",
            "entities": len(entities), "iterations": iterations, "seed": seed,
            "ci_95": [round(ics[int(0.025 * len(ics))], 4),
                      round(ics[min(len(ics) - 1, int(0.975 * len(ics)))], 4)],
            "bootstrap_mean_ic": round(mean(ics), 4)}


def _validation_for_lag(series, funds, cutoffs, lag, horizon, min_funds):
    from . import screener_service as svc
    windows, observations, prev_top20, prev_scores = [], [], None, None
    for cutoff in cutoffs:
        items = _window_items(series, funds, cutoff, lag, horizon)
        if len(items) < min_funds:
            continue
        svc.score_peers(items, svc.DEFAULT_WEIGHTS)
        scored = [i for i in items if i.get("composite_score") is not None]
        if len(scored) < min_funds:
            continue
        ic = svc._spearman([i["composite_score"] for i in scored],
                           [i["forward_return"] for i in scored])
        ranked = sorted(scored, key=lambda i: -i["composite_score"])
        k20 = max(1, int(len(ranked) * 0.2))
        top20 = ranked[:k20]
        top20_codes = {i["code"] for i in top20}
        turnover = (round(1 - len(top20_codes & prev_top20) / len(prev_top20), 4)
                    if prev_top20 else None)
        rank_stab = None
        if prev_scores:
            common = [i for i in scored if i["code"] in prev_scores]
            if len(common) >= 3:
                rank_stab = svc._spearman([prev_scores[i["code"]] for i in common],
                                          [i["composite_score"] for i in common])
        costs = [cost_analysis(i["fund"], i["factors"], gross_return=i["forward_return"])
                 for i in top20]
        complete = [c for c in costs if c["status"] == "COMPLETE"]
        bench = {}
        for name, key in (("C_simple_return_1y", "return_1y"), ("D_sharpe", "sharpe")):
            cand = [i for i in scored if i["factors"].get(key) is not None]
            if len(cand) >= min_funds:
                branked = sorted(cand, key=lambda i: -i["factors"][key])
                bic = svc._spearman([i["factors"][key] for i in cand],
                                    [i["forward_return"] for i in cand])
                bench[name] = {"funds": len(cand),
                               "rank_ic": round(bic, 4) if bic is not None else None,
                               "top20_forward_return": round(_top_forward(branked, 0.2), 6)}
            else:
                bench[name] = {"status": "NOT_TESTED", "funds": len(cand)}
        bench["A_peer_equal_weight"] = {
            "top20_forward_return": None,
            "equal_weight_forward_return": round(mean(i["forward_return"] for i in scored), 6)}
        bench["B_multifactor"] = {
            "rank_ic": round(ic, 4) if ic is not None else None,
            "top20_forward_return": round(_top_forward(ranked, 0.2), 6)}
        windows.append({
            "cutoff": str(cutoff), "funds": len(scored),
            "entities": len({i["entity_key"] for i in scored}),
            "rank_ic": round(ic, 4) if ic is not None else None,
            "top10_forward_return": round(_top_forward(ranked, 0.10), 6),
            "top20_forward_return": round(_top_forward(ranked, 0.20), 6),
            "equal_weight_forward_return": round(mean(i["forward_return"] for i in scored), 6),
            "top20_excess_vs_equal_weight": round(
                _top_forward(ranked, 0.2) - mean(i["forward_return"] for i in scored), 6),
            "top20_portfolio_max_drawdown": _portfolio_drawdown(
                series, [i["code"] for i in top20], cutoff, horizon),
            "turnover_vs_prev_top20": turnover,
            "rank_stability_spearman": round(rank_stab, 4) if rank_stab is not None else None,
            "cost": {"status": "COMPLETE" if len(complete) == len(costs)
                     else "COST_DATA_INCOMPLETE",
                     "complete_ratio": round(len(complete) / len(costs), 3) if costs else None,
                     "top20_gross_return": round(_top_forward(ranked, 0.2), 6),
                     "top20_net_return": (round(mean(c["net_return"] for c in complete), 6)
                                          if complete and len(complete) == len(costs) else None)},
            "benchmarks": bench})
        observations.extend({"entity_key": i["entity_key"], "score": i["composite_score"],
                             "forward_return": i["forward_return"]} for i in scored)
        prev_top20 = top20_codes
        prev_scores = {i["code"]: i["composite_score"] for i in scored}
    return windows, observations


def _summarize_windows(windows: list[dict]) -> dict:
    ics = [w["rank_ic"] for w in windows if w["rank_ic"] is not None]
    def avg(key):
        vals = [w[key] for w in windows if w.get(key) is not None]
        return round(mean(vals), 6) if vals else None
    bench = {}
    for name in ("A_peer_equal_weight", "B_multifactor", "C_simple_return_1y", "D_sharpe"):
        tops = [w["benchmarks"][name].get("top20_forward_return") for w in windows]
        tops = [t for t in tops if t is not None]
        bics = [w["benchmarks"][name].get("rank_ic") for w in windows]
        bics = [t for t in bics if t is not None]
        bench[name] = {"mean_top20_forward_return": round(mean(tops), 6) if tops else None,
                       "mean_rank_ic": round(mean(bics), 4) if bics else None,
                       "windows": len(tops) or len(bics)}
    bench["A_peer_equal_weight"]["mean_equal_weight_forward_return"] = avg(
        "equal_weight_forward_return")
    return {"windows_count": len(windows),
            "mean_rank_ic": round(mean(ics), 4) if ics else None,
            "median_rank_ic": round(median(ics), 4) if ics else None,
            "ic_std": round(pstdev(ics), 4) if len(ics) > 1 else None,
            "positive_ic_ratio": round(sum(1 for i in ics if i > 0) / len(ics), 3) if ics else None,
            "mean_top10_forward_return": avg("top10_forward_return"),
            "mean_top20_forward_return": avg("top20_forward_return"),
            "mean_equal_weight_forward_return": avg("equal_weight_forward_return"),
            "mean_top20_excess": avg("top20_excess_vs_equal_weight"),
            "mean_turnover": avg("turnover_vs_prev_top20"),
            "mean_rank_stability": avg("rank_stability_spearman"),
            "worst_top20_portfolio_drawdown": (
                min(w["top20_portfolio_max_drawdown"] for w in windows
                    if w["top20_portfolio_max_drawdown"] is not None)
                if any(w["top20_portfolio_max_drawdown"] is not None for w in windows) else None),
            "benchmarks": bench}


def validation_v2(db: Session, horizon_days: int = 365, lags=(2, 3, 5),
                  min_funds: int = 10, bootstrap_iterations: int = 500,
                  seed: int = 42, max_cutoffs: int = 8) -> dict:
    gate.require_formal(gate.FORMAL_BACKTEST_MODEL,
                        reason_codes=("LEGACY_NAV_NOT_PIT",
                                      "ASSUMED_LAG_NOT_PIT"))
    """Expanded walk-forward: strict time order, ASSUMED_AVAILABLE_AT lag
    sensitivity, entity dedupe, benchmarks, turnover, cost, bootstrap CI.
    Cutoffs capped at the most recent `max_cutoffs` year-ends for runtime
    (100+ funds x lags x windows factor recomputation)."""
    from . import screener_service as svc
    agg = svc._nav_aggregates(db)
    funds, codes = {}, []
    for code, a in agg.items():
        f = db.get(Quant2Fund, code)
        if f is None:
            continue
        cov = svc.coverage(f, a["count"], a["first"], a["last"], a["acc_missing"] == 0,
                           a["warnings"], a["last"] or date.today(),
                           gates={"max_stale_days": 10 ** 6})
        if cov["samples"] >= svc.DEFAULT_GATES["min_samples"] and cov["category"] != "UNKNOWN":
            codes.append(code); funds[code] = f
    entities = {fund_entity_key(funds[c]) for c in codes}
    statuses = Counter((f.status or "unknown") for f in funds.values())
    delisted_like = sum(n for s, n in statuses.items()
                        if s.lower() not in ("unknown", "active", "normal", "正常", "存续"))
    survivorship = ("RESOLVED" if delisted_like > 0 else "SURVIVORSHIP_BIAS_UNRESOLVED")
    base = {"method": "walk-forward yearly cutoffs; score from nav_date+lag<=cutoff "
                      "(ASSUMED_AVAILABLE_AT); one representative per underlying entity; "
                      "forward total return over horizon",
            "horizon_days": horizon_days, "lags": list(lags),
            "eligible_funds_with_history": len(codes),
            "eligible_entities": len(entities),
            "max_cutoffs": max_cutoffs,
            "survivorship": {"status": survivorship, "archive_status_counts": dict(statuses),
                             "note": "档案 status 无清盘/合并标记时无法重构已消失基金，幸存者偏差未解决。"
                                     if survivorship != "RESOLVED" else "档案含非存续状态基金。"},
            "model_weights": {"qlib": 0, "chronos": 0}}
    if len(entities) < min_funds:
        return {**base, "status": "BLOCKED",
                "reason": f"独立主体仅 {len(entities)} 个（{len(codes)} 只份额），需≥{min_funds} "
                          "才有意义的 Rank IC/Top 统计；先经 nav_batch 扩大覆盖。"}
    series = _series_map(db, codes)
    by_year = {}
    for dates, _ in series.values():
        for d in dates:
            by_year[d.year] = max(by_year.get(d.year, d), d)
    cutoffs = [by_year[y] for y in sorted(by_year)][-max_cutoffs:]
    lag_results, primary_windows, primary_obs = {}, [], []
    for lag in lags:
        windows, obs = _validation_for_lag(series, funds, cutoffs, lag,
                                           horizon_days, min_funds)
        lag_results[str(lag)] = {**_summarize_windows(windows), "windows": windows}
        if lag == lags[0]:
            primary_windows, primary_obs = windows, obs
    if not primary_windows:
        return {**base, "status": "BLOCKED", "lag_sensitivity": lag_results,
                "reason": "无窗口同时满足合格主体数与后续数据要求"}
    summary = _summarize_windows(primary_windows)
    cost_status = ("COMPLETE" if all(w["cost"]["status"] == "COMPLETE"
                                     for w in primary_windows)
                   else "COST_DATA_INCOMPLETE")
    reasons = []
    if len(primary_windows) < 3:
        reasons.append(f"窗口仅 {len(primary_windows)} 个")
    if len(entities) < 30:
        reasons.append(f"独立主体 {len(entities)} <30")
    if cost_status != "COMPLETE":
        reasons.append("费用数据不完整（毛收益为主）")
    if survivorship != "RESOLVED":
        reasons.append("SURVIVORSHIP_BIAS_UNRESOLVED")
    return {**base, "status": "PARTIAL" if reasons else "COMPLETED",
            "partial_reasons": reasons, "primary_lag_days": lags[0],
            "windows": primary_windows, "summary": summary,
            "lag_sensitivity": {lag: {k: v for k, v in r.items() if k != "windows"}
                                for lag, r in lag_results.items()},
            "cost_status": cost_status,
            "bootstrap": _bootstrap_entity_ic(primary_obs, bootstrap_iterations, seed),
            "interpretation": "历史描述性评分与后续收益关系；不证明未来预测能力。"}


def coverage_detail(db: Session, as_of: date | None = None) -> dict:
    from . import screener_service as svc
    from . import nav_batch_service
    as_of = as_of or date.today()
    funds = db.scalars(select(Quant2Fund)).all()
    agg = svc._nav_aggregates(db)
    grades, cats, cat_eligible, cat_entities = Counter(), Counter(), Counter(), defaultdict(set)
    entities, eligible_entities = set(), set()
    eligible = with_nav = 0
    archive_sum = fee_sum = 0.0
    field_counts = Counter()
    for f in funds:
        a = agg.get(f.code, {"count": 0, "first": None, "last": None,
                             "acc_missing": 0, "warnings": 0})
        cov = svc.coverage(f, a["count"], a["first"], a["last"],
                           a["count"] > 0 and a["acc_missing"] == 0, a["warnings"], as_of)
        grades[cov["grade"]] += 1
        cats[cov["category"]] += 1
        key = fund_entity_key(f)
        entities.add(key)
        cat_entities[cov["category"]].add(key)
        if a["count"] > 0:
            with_nav += 1
        if cov["legacy_coverage_eligible"]:
            eligible += 1
            cat_eligible[cov["category"]] += 1
            eligible_entities.add(key)
        archive_sum += cov["archive_completeness"]
        fee_sum += cov["fee_completeness"]
        for field in ("fund_type", "company", "manager", "established_on", "scale_cny",
                      "share_class", "management_fee_pct", "custody_fee_pct",
                      "subscription_fee_pct", "redemption_fee_pct"):
            if getattr(f, field) not in (None, ""):
                field_counts[field] += 1
    n = len(funds) or 1
    batch = nav_batch_service.status(db)
    done, queue = batch.get("done", 0), batch.get("queue", 0)
    return {"as_of": str(as_of), "total_funds": len(funds), "with_nav_history": with_nav,
            "without_nav_history": len(funds) - with_nav,
            "nav_records": sum(a["count"] for a in agg.values()),
            "eligible_for_scoring": 0,
            "legacy_coverage_eligible": eligible,
            "insufficient_data": len(funds) - eligible,
            "independent_entities": len(entities),
            "eligible_entities": 0,  # formal (C01 gate)
            "legacy_eligible_entities": len(eligible_entities),
            "grades": {g: grades.get(g, 0) for g in "ABCD"},
            "categories": {c: {"funds": cats.get(c, 0), "eligible": cat_eligible.get(c, 0),
                               "entities": len(cat_entities.get(c, ()))}
                           for c in svc.CATEGORIES if cats.get(c)},
            "archive_completeness_avg": round(archive_sum / n, 3),
            "fee_completeness_avg": round(fee_sum / n, 3),
            "field_completeness": {k: round(v / n, 3) for k, v in sorted(field_counts.items())},
            "nav_batch": {**batch,
                          "progress_pct": round(100 * done / (done + queue), 1)
                          if done + queue else None},
            "status_counts": dict(Counter((f.status or "unknown") for f in funds)),
            "gate": gate.gate_payload(gate.QUALITY_DIAGNOSTIC),
            "note": "Legacy 覆盖诊断（LEGACY_UNVERIFIED）；正式评分 BLOCKED。"
                    "A/C 份额按底层主体去重后计独立样本。"}


# --- persistence wrappers ---------------------------------------------------
def run_stability(db: Session, as_of: date | None = None,
                  created_by: str | None = None) -> Quant2FactorStabilityRun:
    gate.require_formal(gate.FORMAL_SCREENING_RANKING_FACTOR, cutoff=as_of,
                        reason_codes=("LEGACY_NAV_NOT_PIT",))
    run = Quant2FactorStabilityRun(status="RUNNING", as_of_date=as_of,
                                   params={"as_of": str(as_of) if as_of else None},
                                   created_by=created_by)
    db.add(run); db.commit(); db.refresh(run)
    try:
        result = stability_analysis(db, as_of)
        run.result = result
        run.status = result.get("status", "COMPLETED")
        run.as_of_date = date.fromisoformat(result["as_of"])
        _snapshot_confidence(db, result)
    except Exception as exc:
        db.rollback()
        run.status = "FAILED"; run.error = f"{type(exc).__name__}: {exc}"
    run.finished_at = datetime.now(timezone.utc)
    db.commit(); db.refresh(run)
    return run


def _snapshot_confidence(db: Session, stability_result: dict) -> None:
    """Persist per-fund confidence using stability rank-span as evidence."""
    if stability_result.get("status") == "BLOCKED":
        return
    as_of = date.fromisoformat(stability_result["as_of"])
    items = _eligible_items(db, as_of)
    entities_by_cat = defaultdict(set)
    for it in items:
        entities_by_cat[it["category"]].add(it["entity_key"])
    spans = {f["code"]: f for f in stability_result.get("fund_rank_intervals", [])}
    latest_val = db.scalar(select(Quant2ValidationRun).order_by(
        Quant2ValidationRun.started_at.desc()))
    val_status = (latest_val.result or {}).get("status") if latest_val else None
    for it in items:
        span = spans.get(it["code"], {})
        size = span.get("category_size") or 1
        stab = 1 - min(1.0, (span.get("rank_span") or 0) / max(1, size - 1)) if size > 1 else 0.0
        detail = confidence_for(it["coverage"], len(entities_by_cat[it["category"]]),
                                factor_count(it["factors"]), stability=round(stab, 4),
                                validation_status=val_status)
        db.add(Quant2FundConfidenceSnapshot(
            fund_code=it["code"], as_of_date=as_of, level=detail["level"],
            entity_key=it["entity_key"],
            peer_entity_count=len(entities_by_cat[it["category"]]),
            factor_count=factor_count(it["factors"]), validation_status=val_status,
            detail=detail))


def run_validation(db: Session, params: dict | None = None,
                   created_by: str | None = None) -> Quant2ValidationRun:
    gate.require_formal(gate.FORMAL_BACKTEST_MODEL,
                        reason_codes=("LEGACY_NAV_NOT_PIT",
                                      "ASSUMED_LAG_NOT_PIT"))
    params = params or {}
    run = Quant2ValidationRun(status="RUNNING", params=params, created_by=created_by)
    db.add(run); db.commit(); db.refresh(run)
    try:
        result = validation_v2(
            db, horizon_days=int(params.get("horizon_days", 365)),
            lags=tuple(params.get("lags") or (2, 3, 5)),
            bootstrap_iterations=int(params.get("bootstrap_iterations", 500)),
            seed=int(params.get("seed", 42)))
        run.result = result
        run.status = result.get("status", "COMPLETED")
    except Exception as exc:
        db.rollback()
        run.status = "FAILED"; run.error = f"{type(exc).__name__}: {exc}"
    run.finished_at = datetime.now(timezone.utc)
    db.commit(); db.refresh(run)
    return run


def latest_confidence(db: Session, limit: int = 100) -> dict:
    """Persisted legacy confidence: archive metadata only (C01); levels
    are never re-served as formal confidence/research results."""
    total = db.scalar(select(func.count()).select_from(
        Quant2FundConfidenceSnapshot)) or 0
    return {"status": "BLOCKED" if total else "NOT_RUN",
            "counts": {}, "total": 0, "items": [],
            "archived_snapshots": int(total),
            "archive_status": gate.ARCHIVE_STATUS,
            "gate": gate.archive_payload(kind="confidence_snapshot"),
            "note": "历史置信度已归档 LEGACY_UNVERIFIED；正式研究 BLOCKED。"}
