"""S02.2 factor research engine: registry, point-in-time panel, single-factor
IC with BH-FDR, factor correlation / VIF, ablation, internal-proxy regimes,
nested walk-forward with purged selection and a sealed test segment.

Research only: no allocation, no trade signals. Qlib/Chronos decision weight
stays 0. available_at is unknown from AKShare -> every factor observation
uses nav_date + lag <= cutoff, labelled ASSUMED_AVAILABLE_AT (default T+2).
Returns use accumulated NAV (total-return basis); incomplete accumulated NAV
excludes the fund from the research sample. One representative per underlying
entity (A class preferred) so share classes are never independent samples.
Pure stdlib statistics (backend has no numpy dependency): Spearman/Pearson,
normal-approx t p-values via math.erf, BH FDR, Gauss-Jordan VIF, Jacobi
eigenvalues for the correlation-matrix condition number.
"""
from __future__ import annotations
import bisect
import math
import random
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from statistics import mean, median, pstdev, stdev
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import (Quant2FactorAblationRun, Quant2FactorCorrelationRun,
                        Quant2FactorExperiment, Quant2FactorIcResult,
                        Quant2FactorRegistry, Quant2Fund, Quant2FundNav)
from . import screener_service as svc
from . import validation_service as vsvc
from . import research_gate_service as gate

FACTOR_VERSION = "factor-registry-v1"
CONFIG_VERSION = "s022-v1"
HORIZONS = (30, 91, 182, 365)          # ~1/3/6/12 months
PRIMARY_HORIZON = 365
MIN_SUBJECTS = 10                       # per cutoff / per category
MIN_WINDOWS = 3
_SCORED = {k: (dim, d) for dim, specs in svc._DIM_FACTORS.items() for k, d in specs}

# (name, category, direction, lookback, calculation)
_DEFS = {
    # --- 13 scored factors (screener_service._DIM_FACTORS) ---
    "sharpe": ("Sharpe 比率", "质量", 1, "全历史",
               "年化收益/日收益年化波动（无风险利率取 0，与 compute_factors 一致）"),
    "sortino": ("Sortino 比率", "质量", 1, "全历史", "年化收益/下行波动"),
    "calmar": ("Calmar 比率", "质量", 1, "全历史", "年化收益/|最大回撤|"),
    "max_drawdown": ("最大回撤", "风险", 1, "全历史",
                     "累计净值峰谷最大跌幅（负值，越接近 0 越好，方向 +1）"),
    "annualized_volatility": ("年化波动率", "风险", -1, "全历史",
                              "日收益总体标准差×√252"),
    "cvar_95_daily": ("CVaR95（日）", "风险", -1, "全历史",
                      "日收益最差 5% 均值的相反数"),
    "positive_month_ratio": ("正收益月占比", "稳定性", 1, "全历史",
                             "月末净值环比为正的月份比例"),
    "rolling_1y_positive_ratio": ("滚动1年正收益占比", "稳定性", 1, "全历史",
                                  "所有滚动 365 天收益为正的比例"),
    "max_consecutive_losing_months": ("最长连续亏损月", "稳定性", -1, "全历史",
                                      "月收益连续为负的最长月数"),
    "return_1y": ("近1年收益", "动量", 1, "365天", "累计净值 365 天总回报"),
    "return_3y": ("近3年收益", "动量", 1, "1096天", "累计净值 1096 天总回报"),
    "rolling_1y_median": ("滚动1年收益中位数", "动量", 1, "全历史",
                          "所有滚动 365 天收益的中位数"),
    "annual_fee_pct": ("年费率合计", "成本", -1, "档案当前值",
                       "管理费+托管费（档案百分比，两者齐全才计算，绝不猜测）"),
    # --- computed by compute_factors but not scored (descriptive) ---
    "return_1m": ("近1月收益", "动量", 1, "30天", "累计净值 30 天总回报"),
    "return_3m": ("近3月收益", "动量", 1, "91天", "累计净值 91 天总回报"),
    "return_6m": ("近6月收益", "动量", 1, "182天", "累计净值 182 天总回报"),
    "annualized_return": ("年化收益", "收益", 1, "全历史",
                          "(末值/初值)^(1/年数)-1，年数>0.25 才计算"),
    "return_since_inception": ("成立以来收益", "收益", 1, "全历史", "末值/初值-1"),
    "downside_volatility": ("下行波动率", "风险", -1, "全历史",
                            "sqrt(mean(min(r,0)^2))×√252"),
    "var_95_daily": ("VaR95（日）", "风险", -1, "全历史",
                     "日收益 5% 分位数的相反数"),
    "positive_quarter_ratio": ("正收益季占比", "稳定性", 1, "全历史",
                               "季末净值环比为正的季度比例"),
    "drawdown_recovery_days": ("回撤修复天数", "稳定性", -1, "全历史",
                               "最大回撤谷底到净值回到峰值的交易日数，未修复为缺失"),
    # --- no verified data source in S02 -> not computable, never faked ---
    "benchmark_correlation": ("基准相关性", "基准关联", 1, "—",
                              "需已验证基准收益序列与基金对齐，S02 无此数据"),
    "beta": ("Beta", "基准关联", -1, "—", "需基准收益序列回归，S02 无此数据"),
    "alpha": ("Alpha", "基准关联", 1, "—", "需基准收益序列回归，S02 无此数据"),
    "tracking_error": ("跟踪误差", "基准关联", -1, "—",
                       "需基准收益序列，S02 无此数据"),
    "information_ratio": ("信息比率", "基准关联", 1, "—",
                          "需基准收益序列，S02 无此数据"),
    "peer_correlation": ("同类相关性", "基准关联", -1, "—",
                         "需同类组合收益序列口径定义，S02 未实现"),
    "holdings_overlap": ("持仓重叠度", "资金持仓", -1, "—",
                         "需持仓披露对齐（报告期/披露日），S02 无可靠 join"),
    "industry_concentration": ("行业集中度", "资金持仓", -1, "—",
                               "需持仓行业分类 join，S02 无可靠数据"),
    "management_fee_pct": ("管理费率（单项）", "成本", -1, "档案当前值",
                           "compute_factors 可输出，但档案覆盖稀疏，单项不参与研究"),
    "custody_fee_pct": ("托管费率（单项）", "成本", -1, "档案当前值",
                        "compute_factors 可输出，但档案覆盖稀疏，单项不参与研究"),
    "subscription_fee_pct": ("申购费率", "成本", -1, "档案当前值",
                             "渠道/持有期相关且档案覆盖稀疏，不参与因子研究"),
    "redemption_fee_pct": ("赎回费率", "成本", -1, "档案当前值",
                           "渠道/持有期相关且档案覆盖稀疏，不参与因子研究"),
}
_NOT_COMPUTABLE = {k for k in _DEFS if k not in _SCORED and k not in (
    "return_1m", "return_3m", "return_6m", "annualized_return",
    "return_since_inception", "downside_volatility", "var_95_daily",
    "positive_quarter_ratio", "drawdown_recovery_days")}
RESEARCH_FACTORS = [k for k in _DEFS if k not in _NOT_COMPUTABLE]
ALL_CATEGORIES = ("股票型", "混合型", "债券型", "指数型", "ETF", "QDII",
                  "货币型", "FOF", "其他")


def _registry_entry(fid: str) -> dict:
    name, category, direction, lookback, calc = _DEFS[fid]
    scored = fid in _SCORED
    status = ("IMPLEMENTED" if fid in RESEARCH_FACTORS else "NOT_COMPUTABLE")
    fee = fid.endswith("_fee_pct")
    return {
        "factor_id": fid, "name": name, "category": category,
        "scoring_dimension": _SCORED[fid][0] if scored else None,
        "participates_in_scoring": scored,
        "calculation_method": calc,
        "input_fields": (["quant2_funds.management_fee_pct",
                          "quant2_funds.custody_fee_pct"] if fid == "annual_fee_pct"
                         else [f"quant2_funds.{fid}"] if fee
                         else ["quant2_fund_nav.accumulated_nav",
                               "quant2_fund_nav.nav_date"]),
        "required_data": ("档案费率字段齐全" if fee else
                          "累计净值完整且样本≥252（研究样本门禁）"
                          if status == "IMPLEMENTED" else
                          "已验证基准/持仓数据（当前缺失）"),
        "frequency": "档案快照（非时变）" if fee else "日频净值，截面时点计算",
        "lookback": lookback,
        "normalization": "同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）",
        "applicable_types": list(ALL_CATEGORIES),
        "missing_policy": "缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一",
        "event_time": "nav_date（净值日期）" if not fee else "档案抓取时点",
        "available_at": "ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）",
        "version": FACTOR_VERSION,
        "implementation_status": status,
        "direction": direction,
        "note": (None if status == "IMPLEMENTED" else
                 "PROPOSED/NOT_COMPUTABLE：无已验证数据，不参与评分与因子研究，绝不伪造。"),
    }


FACTOR_REGISTRY = [_registry_entry(k) for k in _DEFS]
_REGISTRY_BY_ID = {e["factor_id"]: e for e in FACTOR_REGISTRY}
DIRECTIONS = {k: _DEFS[k][2] for k in RESEARCH_FACTORS}


# --- pure-stdlib statistics -------------------------------------------------
def _ranks(vals: list[float]) -> list[float]:
    """Average ranks (ties share the mean rank), 0-based."""
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    r = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j) / 2
        for k in range(i, j + 1):
            r[order[k]] = avg
        i = j + 1
    return r


def pearson(xs, ys):
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    mx, my = mean(xs), mean(ys)
    denom = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    if denom == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom


def spearman(xs, ys):
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    return pearson(_ranks(xs), _ranks(ys))


def _norm_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2))


def ic_t_test(ics: list[float]) -> dict:
    """One-sample t on the window-IC series, normal approximation p-value.
    Overlapping forward labels make windows dependent: p is optimistic and
    labelled as such; BH-FDR + non-overlapping sensitivity accompany it."""
    n = len(ics)
    if n < 2:
        return {"t_stat": None, "p_value": None}
    sd = stdev(ics)
    if sd == 0:
        return {"t_stat": None, "p_value": 0.0 if mean(ics) != 0 else 1.0}
    t = mean(ics) / (sd / math.sqrt(n))
    return {"t_stat": round(t, 4), "p_value": round(2 * _norm_sf(abs(t)), 6)}


def bh_fdr(pvals: list[float | None]) -> list[float | None]:
    """Benjamini-Hochberg q-values aligned with input (None passes through)."""
    idx = [i for i, p in enumerate(pvals) if p is not None]
    m = len(idx)
    q: list[float | None] = [None] * len(pvals)
    if m == 0:
        return q
    order = sorted(idx, key=lambda i: pvals[i])
    prev = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        prev = min(prev, pvals[i] * m / rank)
        q[i] = round(min(1.0, prev), 6)
    return q


def zscore(vals: list[float]) -> list[float]:
    if not vals:
        return []
    m, sd = mean(vals), pstdev(vals)
    if sd == 0:
        return [0.0] * len(vals)
    return [(v - m) / sd for v in vals]


def quintile_stats(pairs: list[tuple[float, float]]) -> dict:
    """pairs: (direction-adjusted factor percentile 0..100 or rank key, label)
    pooled across windows. Q1 = lowest factor quintile, Q5 = highest."""
    if len(pairs) < 25:
        return {"status": "INSUFFICIENT_SAMPLE", "n": len(pairs)}
    ordered = sorted(pairs, key=lambda p: p[0])
    groups = [ordered[int(i * len(ordered) / 5):int((i + 1) * len(ordered) / 5)]
              for i in range(5)]
    means = [mean(y for _, y in g) for g in groups]
    medians = [median(y for _, y in g) for g in groups]
    mono = spearman([1, 2, 3, 4, 5], means)
    steps = sum(1 for i in range(4) if means[i + 1] > means[i])
    return {"status": "COMPLETED", "n": len(pairs),
            "q1_q5_mean_label": [round(v, 6) for v in means],
            "q1_q5_median_label": [round(v, 6) for v in medians],
            "q5_minus_q1": round(means[4] - means[0], 6),
            "monotonicity_spearman": round(mono, 4) if mono is not None else None,
            "adjacent_increases": f"{steps}/4"}


def _solve_linear(a: list[list[float]], b: list[float]) -> list[float] | None:
    """Gauss-Jordan with partial pivoting; None if (near-)singular."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            return None
        m[col], m[piv] = m[piv], m[col]
        div = m[col][col]
        m[col] = [v / div for v in m[col]]
        for r in range(n):
            if r != col and m[r][col] != 0:
                factor = m[r][col]
                m[r] = [v - factor * w for v, w in zip(m[r], m[col])]
    return [m[i][n] for i in range(n)]


def vif_from_matrix(rows: list[list[float]], names: list[str]) -> dict:
    """VIF per column: regress column on all others (complete-case rows,
    already z-scored within category/window). Pure-python normal equations."""
    k = len(names)
    out = {}
    if len(rows) < k + 5:
        return {name: {"vif": None, "r2": None, "status": "INSUFFICIENT_SAMPLE"}
                for name in names}
    cols = [[r[j] for r in rows] for j in range(k)]
    for j, name in enumerate(names):
        others = [c for c in range(k) if c != j]
        y = cols[j]
        # normal equations on centred data (no intercept needed)
        a = [[sum(cols[p][i] * cols[q][i] for i in range(len(y))) for q in others]
             for p in others]
        b = [sum(cols[p][i] * y[i] for i in range(len(y))) for p in others]
        beta = _solve_linear(a, b)
        if beta is None:  # ridge fallback, declared
            for d in range(len(a)):
                a[d][d] += 1e-6 * len(y)
            beta = _solve_linear(a, b)
        if beta is None:
            out[name] = {"vif": None, "r2": None, "status": "SINGULAR"}
            continue
        ybar = mean(y)
        ss_tot = sum((v - ybar) ** 2 for v in y)
        ss_res = sum((y[i] - sum(beta[t] * cols[others[t]][i]
                                 for t in range(len(others)))) ** 2
                     for i in range(len(y)))
        r2 = 1 - ss_res / ss_tot if ss_tot > 0 else None
        vif = (1 / (1 - r2)) if r2 is not None and r2 < 0.9999 else None
        out[name] = {"vif": round(vif, 3) if vif is not None else None,
                     "r2": round(r2, 4) if r2 is not None else None,
                     "status": "COMPLETED" if vif is not None else "COLLINEAR_R2>=0.9999"}
    return out


def jacobi_eigenvalues(matrix: list[list[float]], sweeps: int = 60) -> list[float]:
    """Eigenvalues of a symmetric matrix via cyclic Jacobi rotations."""
    n = len(matrix)
    a = [row[:] for row in matrix]
    for _ in range(sweeps):
        off = math.sqrt(sum(a[i][j] ** 2 for i in range(n) for j in range(n) if i != j))
        if off < 1e-12:
            break
        for p in range(n - 1):
            for q in range(p + 1, n):
                if abs(a[p][q]) < 1e-15:
                    continue
                theta = 0.5 * math.atan2(2 * a[p][q], a[q][q] - a[p][p]) \
                    if a[p][p] != a[q][q] else math.pi / 4
                c, s = math.cos(theta), math.sin(theta)
                for k in range(n):
                    akp, akq = a[k][p], a[k][q]
                    a[k][p] = c * akp - s * akq
                    a[k][q] = s * akp + c * akq
                for k in range(n):
                    apk, aqk = a[p][k], a[q][k]
                    a[p][k] = c * apk - s * aqk
                    a[q][k] = s * apk + c * aqk
    return sorted((a[i][i] for i in range(n)), reverse=True)


# --- point-in-time panel ----------------------------------------------------
def research_universe(db: Session) -> tuple[list[dict], dict]:
    gate.require_formal(gate.FORMAL_SCREENING_RANKING_FACTOR,
                        reason_codes=("LEGACY_NAV_NOT_PIT",
                                      "ASSUMED_LAG_NOT_PIT"))
    """Funds with NAV history passing research gates (>=252 samples,
    accumulated NAV complete, category known), deduped to one representative
    per underlying entity (A class first, then longest history). Coverage
    gates from screener_service are reused for category/completeness; stale /
    share-class / completeness gates are relaxed for historical research and
    the relaxation is declared in the returned quality dict."""
    agg = svc._nav_aggregates(db)
    funds = {f.code: f for f in db.scalars(select(Quant2Fund)).all()}
    by_entity: dict[str, dict] = {}
    excluded = Counter()
    for code, a in agg.items():
        fund = funds.get(code)
        if fund is None or a["count"] == 0:
            continue
        cov = svc.coverage(fund, a["count"], a["first"], a["last"],
                           a["acc_missing"] == 0, a["warnings"],
                           a["last"] or date.today(), gates={"max_stale_days": 10 ** 6})
        if cov["samples"] < svc.DEFAULT_GATES["min_samples"]:
            excluded["samples<252"] += 1
            continue
        if a["acc_missing"] > 0:
            excluded["accumulated_nav_incomplete"] += 1
            continue
        if cov["category"] == "UNKNOWN":
            excluded["category_unknown"] += 1
            continue
        item = {"fund": fund, "code": code, "category": cov["category"],
                "coverage": cov, "entity_key": vsvc.fund_entity_key(fund),
                "nav_records": a["count"], "first_nav": a["first"], "last_nav": a["last"]}
        rank = (0 if fund.share_class == "A" else 1, -a["count"], code)
        prev = by_entity.get(item["entity_key"])
        if prev is None or rank < prev["_rank"]:
            item["_rank"] = rank
            by_entity[item["entity_key"]] = item
        else:
            excluded["share_class_duplicate_entity"] += 1
    items = sorted(by_entity.values(), key=lambda i: i["code"])
    for it in items:
        it.pop("_rank", None)
    quality = {"archive_funds": len(funds),
               "funds_with_nav": sum(1 for a in agg.values() if a["count"] > 0),
               "nav_records": sum(a["count"] for a in agg.values()),
               "research_subjects": len(items),
               "excluded": dict(excluded),
               "subjects_by_category": dict(Counter(i["category"] for i in items)),
               "gates": "samples>=252, accumulated NAV complete, category known; "
                        "one representative per entity (A preferred); stale/"
                        "completeness/share-class scoring gates relaxed for "
                        "historical panel (declared)",
               "survivorship": "SURVIVORSHIP_BIAS_UNRESOLVED unless archive "
                               "contains delisted/merged funds",
               "available_at_basis": "ASSUMED_AVAILABLE_AT (T+2 default)"}
    return items, quality


def _cutoff_dates(first: date, last: date, frequency: str) -> list[date]:
    """Semiannual (Jun 30 / Dec 31) cutoffs by default: doubles windows vs
    annual while keeping 12m labels only 50% overlapped; purge/embargo and
    non-overlapping sensitivity handle the dependence explicitly."""
    out = []
    for year in range(first.year, last.year + 1):
        cands = [date(year, 12, 31)] if frequency == "annual" else \
            [date(year, 6, 30), date(year, 12, 31)]
        out.extend(c for c in cands if first <= c <= last)
    return out


def build_panel(db: Session, lag_days: int = svc.ASSUMED_LAG_DAYS,
                horizons=HORIZONS, frequency: str = "semiannual",
                max_cutoffs: int = 32, universe: list[dict] | None = None,
                quality: dict | None = None) -> dict:
    gate.require_formal(gate.FORMAL_SCREENING_RANKING_FACTOR,
                        reason_codes=("LEGACY_NAV_NOT_PIT",
                                      "ASSUMED_LAG_NOT_PIT"))
    """Rows: one per (cutoff, entity) with factor values computed ONLY from
    nav_date+lag<=cutoff history and forward total-return labels per horizon
    (raw, peer-relative; benchmark-relative NOT_COMPUTABLE, no benchmark)."""
    if universe is None:
        universe, quality = research_universe(db)
    series: dict[str, tuple[list[date], list[float]]] = {}
    for it in universe:
        rows = db.scalars(select(Quant2FundNav).where(
            Quant2FundNav.fund_code == it["code"])
            .order_by(Quant2FundNav.nav_date)).all()
        dates, values, basis = svc.total_return_series(rows)
        it["nav_basis"] = basis
        series[it["code"]] = (dates, values)
    if not universe:
        return {"rows": [], "cutoffs": [], "series": series, "universe": universe,
                "quality": quality or {}, "lag_days": lag_days,
                "status": "BLOCKED", "reason": "no fund passes research gates"}
    first = min(it["first_nav"] for it in universe if it["first_nav"])
    last = max(it["last_nav"] for it in universe if it["last_nav"])
    cutoffs = _cutoff_dates(first, last, frequency)[-max_cutoffs:]
    rows = []
    for cutoff in cutoffs:
        window = []
        for it in universe:
            dates, values = series[it["code"]]
            hist_end = bisect.bisect_right(dates, cutoff - timedelta(days=lag_days))
            if hist_end < 253:  # >=252 return samples
                continue
            hist_dates, hist_values = dates[:hist_end], values[:hist_end]
            labels = {}
            for h in horizons:
                target_date = cutoff + timedelta(days=h)
                idx = bisect.bisect_left(dates, target_date)
                # nearest NAV within +-45d of target, strictly after cutoff,
                # and at least 80% of the horizon must have elapsed
                best = None
                for cand in (idx - 1, idx):
                    if 0 <= cand < len(dates) and dates[cand] > cutoff:
                        gap = abs((dates[cand] - target_date).days)
                        if best is None or gap < best[0]:
                            best = (gap, cand)
                if best is None or best[0] > 45 or \
                        (dates[best[1]] - cutoff).days < h * 0.8:
                    labels[h] = None
                else:
                    labels[h] = {"forward_return": values[best[1]] / hist_values[-1] - 1,
                                 "forward_end": str(dates[best[1]]),
                                 "peer_relative_return": None,
                                 "benchmark_relative_return": None,
                                 "benchmark_status": "NOT_COMPUTABLE: no verified "
                                                     "benchmark series in S02"}
            if all(v is None for v in labels.values()):
                continue
            window.append({
                "cutoff": cutoff, "code": it["code"], "category": it["category"],
                "entity_key": it["entity_key"], "fund": it["fund"],
                "hist_samples": hist_end - 1, "hist_last_nav": str(hist_dates[-1]),
                "factors": svc.compute_factors(hist_dates, hist_values, it["fund"]),
                "labels": labels})
        # peer-relative label: minus same-category median at this cutoff
        for h in horizons:
            by_cat: dict[str, list[float]] = defaultdict(list)
            for r in window:
                if r["labels"][h]:
                    by_cat[r["category"]].append(r["labels"][h]["forward_return"])
            med = {c: median(v) for c, v in by_cat.items() if len(v) >= 3}
            for r in window:
                if r["labels"][h] and r["category"] in med:
                    r["labels"][h]["peer_relative_return"] = \
                        r["labels"][h]["forward_return"] - med[r["category"]]
        rows.extend(window)
    used_cutoffs = sorted({r["cutoff"] for r in rows})
    return {"rows": rows, "cutoffs": used_cutoffs, "series": series,
            "universe": universe, "quality": quality or {}, "lag_days": lag_days,
            "frequency": frequency, "horizons": list(horizons),
            "status": "COMPLETED" if rows else "BLOCKED",
            "reason": None if rows else "no cutoff window has >=253-sample "
                                         "history plus a forward label",
            "method": f"{frequency} cutoffs; factors from nav_date+{lag_days}d<="
                      "cutoff (ASSUMED_AVAILABLE_AT); labels are accumulated-NAV "
                      "total returns to nearest NAV within +-45d of cutoff+"
                      "horizon (>=80% elapsed); peer-relative = minus same-"
                      "category median; benchmark-relative NOT_COMPUTABLE"}


def _dir_value(row: dict, factor_id: str):
    v = row["factors"].get(factor_id)
    return None if v is None else v * DIRECTIONS[factor_id]


def _within_cat_percentiles(rows: list[dict], factor_id: str) -> dict[int, float]:
    """Direction-adjusted percentile (0..100) within category, keyed by id(row)."""
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if _dir_value(r, factor_id) is not None:
            by_cat[r["category"]].append(r)
    out = {}
    for peers in by_cat.values():
        vals = sorted(_dir_value(r, factor_id) for r in peers)
        for r in peers:
            out[id(r)] = svc._percentile(vals, _dir_value(r, factor_id))
    return out


def _label(row: dict, horizon: int, kind: str = "peer"):
    lab = row["labels"].get(horizon)
    if not lab:
        return None
    if kind == "peer" and lab["peer_relative_return"] is not None:
        return lab["peer_relative_return"]
    return lab["forward_return"]


def _top_bottom(window_rows: list[dict], score: dict[int, float], horizon: int):
    scored = [r for r in window_rows if id(r) in score
              and _label(r, horizon, "raw") is not None]
    if len(scored) < MIN_SUBJECTS:
        return None
    ranked = sorted(scored, key=lambda r: -score[id(r)])
    k = max(1, int(len(ranked) * 0.2))
    top, bottom = ranked[:k], ranked[-k:]
    eq = mean(_label(r, horizon, "raw") for r in scored)
    return {"n": len(scored), "top20": top, "bottom20": bottom,
            "top20_return": mean(_label(r, horizon, "raw") for r in top),
            "bottom20_return": mean(_label(r, horizon, "raw") for r in bottom),
            "equal_weight_return": eq,
            "top20_excess": mean(_label(r, horizon, "raw") for r in top) - eq,
            "spread": mean(_label(r, horizon, "raw") for r in top)
            - mean(_label(r, horizon, "raw") for r in bottom)}


# --- single-factor IC -------------------------------------------------------
def _ic_for_scope(panel: dict, factor_id: str, horizon: int, scope: str,
                  cutoffs: list[date] | None = None) -> dict:
    """scope: 'pooled' (within-category standardized, peer-relative label,
    ETF excluded as EXPLORATORY) or a category name (raw label)."""
    rows = panel["rows"]
    if scope == "pooled":
        rows = [r for r in rows if r["category"] != "ETF"]
    else:
        rows = [r for r in rows if r["category"] == scope]
    if cutoffs is not None:
        keep = set(cutoffs)
        rows = [r for r in rows if r["cutoff"] in keep]
    by_cutoff: dict[date, list[dict]] = defaultdict(list)
    for r in rows:
        if _dir_value(r, factor_id) is not None and _label(r, horizon) is not None:
            by_cutoff[r["cutoff"]].append(r)
    ics, pearsons, tops, quintile_pairs, turnovers = [], [], [], [], []
    subjects: set[str] = set()
    prev_top: set[str] | None = None
    window_detail = []
    for cutoff in sorted(by_cutoff):
        window = by_cutoff[cutoff]
        if len(window) < MIN_SUBJECTS:
            continue
        if scope == "pooled":
            pct = _within_cat_percentiles(window, factor_id)
            xs = [pct[id(r)] for r in window]
            # Pearson on within-category z-scores (direction-adjusted)
            zmap: dict[int, float] = {}
            by_cat: dict[str, list[dict]] = defaultdict(list)
            for r in window:
                by_cat[r["category"]].append(r)
            for peers in by_cat.values():
                zs = zscore([_dir_value(r, factor_id) for r in peers])
                for r, z in zip(peers, zs):
                    zmap[id(r)] = z
            xz = [zmap[id(r)] for r in window]
            score = pct
        else:
            xs = [_dir_value(r, factor_id) for r in window]
            xz = zscore(xs)
            ranks = _ranks(xs)
            score = {id(r): ranks[i] for i, r in enumerate(window)}
        ys = [_label(r, horizon) for r in window]
        ic = spearman(xs, ys)
        if ic is None:
            continue
        ics.append(ic)
        pc = pearson(xz, ys)
        if pc is not None:
            pearsons.append(pc)
        subjects.update(r["entity_key"] for r in window)
        tb = _top_bottom(window, score, horizon)
        if tb:
            tops.append(tb)
            top_keys = {r["entity_key"] for r in tb["top20"]}
            if prev_top:
                turnovers.append(1 - len(top_keys & prev_top) / len(prev_top))
            prev_top = top_keys
        pct_all = _within_cat_percentiles(window, factor_id) if scope == "pooled" \
            else {id(r): 100 * (score[id(r)] + 0.5) / len(window) for r in window}
        quintile_pairs.extend((pct_all[id(r)], _label(r, horizon)) for r in window)
        window_detail.append({"cutoff": str(cutoff), "n": len(window),
                              "rank_ic": round(ic, 4)})
    base = {"factor_id": factor_id, "horizon_days": horizon, "scope": scope,
            "windows": len(ics), "subjects": len(subjects),
            "direction_adjusted": True,
            "label": "peer_relative_return" if scope == "pooled" else "forward_return",
            "window_ics": window_detail}
    if scope == "ETF":
        base["etf_note"] = "BLOCKED/EXPLORATORY: ETF NAV/price basis and upstream " \
                           "coverage unverified; excluded from pooled scope"
    if len(subjects) < MIN_SUBJECTS or len(ics) < MIN_WINDOWS:
        return {**base, "status": "INSUFFICIENT_SAMPLE",
                "reason": f"subjects={len(subjects)} (need >={MIN_SUBJECTS}), "
                          f"windows={len(ics)} (need >={MIN_WINDOWS})",
                "mean_rank_ic": round(mean(ics), 4) if ics else None,
                "p_value": None, "q_value": None}
    sd = stdev(ics) if len(ics) > 1 else 0.0
    t = ic_t_test(ics)
    ci_half = 1.96 * sd / math.sqrt(len(ics)) if sd else 0.0
    # Top20 portfolio drawdown: forward equal-weight path (pooled all
    # horizons; category scope primary horizon only, declared simplification)
    dd = None
    if scope == "pooled" or horizon == PRIMARY_HORIZON:
        dds = []
        for cutoff in sorted(by_cutoff):
            window = by_cutoff[cutoff]
            if len(window) < MIN_SUBJECTS:
                continue
            score = (_within_cat_percentiles(window, factor_id) if scope == "pooled"
                     else {id(r): _dir_value(r, factor_id) for r in window})
            tb = _top_bottom(window, score, horizon)
            if tb:
                d = vsvc._portfolio_drawdown(panel["series"],
                                             [r["code"] for r in tb["top20"]],
                                             cutoff, horizon)
                if d is not None:
                    dds.append(d)
        if dds:
            dd = {"mean_top20_portfolio_max_drawdown": round(mean(dds), 6),
                  "worst_top20_portfolio_max_drawdown": round(min(dds), 6),
                  "windows": len(dds)}
    return {**base, "status": "EXPLORATORY" if scope == "ETF" else "COMPLETED",
            "mean_rank_ic": round(mean(ics), 4),
            "median_rank_ic": round(median(ics), 4),
            "ic_std": round(sd, 4),
            "icir": round(mean(ics) / sd, 4) if sd else None,
            "positive_ic_ratio": round(sum(1 for i in ics if i > 0) / len(ics), 3),
            "mean_pearson_ic": round(mean(pearsons), 4) if pearsons else None,
            "ci_95_t_approx": [round(mean(ics) - ci_half, 4),
                               round(mean(ics) + ci_half, 4)],
            "t_stat": t["t_stat"], "p_value": t["p_value"], "q_value": None,
            "top20_return": round(mean(x["top20_return"] for x in tops), 6) if tops else None,
            "bottom20_return": round(mean(x["bottom20_return"] for x in tops), 6) if tops else None,
            "top_minus_bottom": round(mean(x["spread"] for x in tops), 6) if tops else None,
            "top20_excess_vs_equal_weight": round(mean(x["top20_excess"] for x in tops), 6) if tops else None,
            "equal_weight_return": round(mean(x["equal_weight_return"] for x in tops), 6) if tops else None,
            "top20_drawdown": dd,
            "mean_top20_turnover": round(mean(turnovers), 4) if turnovers else None,
            "quintiles": quintile_stats(quintile_pairs) if scope == "pooled"
            else {"status": "POOLED_ONLY",
                  "note": "五分组明细在 pooled 范围给出，类别范围保留 Top/Bottom"}}


def factor_ic_table(panel: dict, horizons=HORIZONS,
                    cutoffs: list[date] | None = None) -> dict:
    gate.require_formal(gate.FORMAL_SCREENING_RANKING_FACTOR,
                        reason_codes=("LEGACY_NAV_NOT_PIT",
                                      "ASSUMED_LAG_NOT_PIT"))
    """Every research factor x horizon x scope, BH-FDR across ALL attempts
    with a p-value in this table (attempt count recorded)."""
    categories = sorted({r["category"] for r in panel["rows"]})
    scopes = ["pooled"] + categories
    results = []
    for fid in RESEARCH_FACTORS:
        for h in horizons:
            for scope in scopes:
                results.append(_ic_for_scope(panel, fid, h, scope, cutoffs))
    qs = bh_fdr([r.get("p_value") for r in results])
    for r, q in zip(results, qs):
        r["q_value"] = q
    tested = sum(1 for r in results if r.get("p_value") is not None)
    return {"results": results, "scopes": scopes, "horizons": list(horizons),
            "attempts_total": len(results), "attempts_with_p_value": tested,
            "fdr_method": "Benjamini-Hochberg across all factor x horizon x "
                          "scope attempts with a p-value in this table",
            "p_value_method": "window-IC one-sample t, normal approximation "
                              "(math.erfc); overlapping labels -> optimistic",
            "overlap_note": "Semiannual cutoffs with 12m labels overlap 50%; "
                            "purge/embargo in nested selection and a "
                            "non-overlapping (annual-cutoff) sensitivity are "
                            "reported alongside. IC windows are not independent.",
            "sample_note": f"subjects are deduped entities; scope needs "
                           f">={MIN_SUBJECTS} subjects and >={MIN_WINDOWS} windows "
                           "else INSUFFICIENT_SAMPLE; ETF scope EXPLORATORY and "
                           "excluded from pooled"}


def _ic_lookup(ic_table: dict, factor_id: str, horizon: int, scope: str = "pooled"):
    for r in ic_table["results"]:
        if (r["factor_id"], r["horizon_days"], r["scope"]) == (factor_id, horizon, scope):
            return r
    return None


# --- factor correlation / redundancy ----------------------------------------
def _z_rows(rows: list[dict], factor_ids: list[str]) -> list[dict]:
    """Within (cutoff, category) z-scores of raw factor values."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[(r["cutoff"], r["category"])].append(r)
    out = []
    for peers in groups.values():
        zmaps = {}
        for fid in factor_ids:
            present = [r for r in peers if r["factors"].get(fid) is not None]
            zs = zscore([r["factors"][fid] for r in present])
            zmaps[fid] = {id(r): z for r, z in zip(present, zs)}
        for r in peers:
            out.append({fid: zmaps[fid].get(id(r)) for fid in factor_ids})
    return out


def _corr_matrices(zrows: list[dict], factor_ids: list[str]):
    pearson_m, spearman_m, counts = {}, {}, {}
    for a in factor_ids:
        pearson_m[a], spearman_m[a], counts[a] = {}, {}, {}
        for b in factor_ids:
            pairs = [(z[a], z[b]) for z in zrows
                     if z.get(a) is not None and z.get(b) is not None]
            counts[a][b] = len(pairs)
            if a == b:
                pearson_m[a][b] = spearman_m[a][b] = 1.0
            elif len(pairs) >= 10:
                xs, ys = [p[0] for p in pairs], [p[1] for p in pairs]
                pc, sc = pearson(xs, ys), spearman(xs, ys)
                pearson_m[a][b] = round(pc, 4) if pc is not None else None
                spearman_m[a][b] = round(sc, 4) if sc is not None else None
            else:
                pearson_m[a][b] = spearman_m[a][b] = None
    return pearson_m, spearman_m, counts


def factor_correlation(panel: dict, ic_table: dict | None = None) -> dict:
    gate.require_formal(gate.FORMAL_SCREENING_RANKING_FACTOR,
                        reason_codes=("LEGACY_NAV_NOT_PIT",
                                      "ASSUMED_LAG_NOT_PIT"))
    rows = [r for r in panel["rows"] if r["category"] != "ETF"]
    if not rows:
        return {"status": "BLOCKED", "reason": "empty panel"}
    latest = max(r["cutoff"] for r in rows)
    pooled_z = _z_rows(rows, RESEARCH_FACTORS)
    latest_z = _z_rows([r for r in rows if r["cutoff"] == latest], RESEARCH_FACTORS)
    p_pool, s_pool, counts = _corr_matrices(pooled_z, RESEARCH_FACTORS)
    p_lat, s_lat, _ = _corr_matrices(latest_z, RESEARCH_FACTORS)
    # greedy clusters on pooled |Spearman| >= 0.7
    remaining = list(RESEARCH_FACTORS)
    clusters = []
    while remaining:
        seed = remaining.pop(0)
        cluster = [seed]
        changed = True
        while changed:
            changed = False
            for cand in list(remaining):
                if any(s_pool[cand][m] is not None and abs(s_pool[cand][m]) >= 0.7
                       for m in cluster):
                    cluster.append(cand)
                    remaining.remove(cand)
                    changed = True
        clusters.append(cluster)
    high_pairs = []
    for i, a in enumerate(RESEARCH_FACTORS):
        for b in RESEARCH_FACTORS[i + 1:]:
            rho = s_pool[a][b]
            if rho is not None and abs(rho) >= 0.7:
                high_pairs.append({
                    "pair": [a, b], "spearman_pooled": rho,
                    "pearson_pooled": p_pool[a][b], "n": counts[a][b],
                    "same_category": _REGISTRY_BY_ID[a]["category"]
                    == _REGISTRY_BY_ID[b]["category"],
                    "same_scoring_dimension":
                        _REGISTRY_BY_ID[a]["scoring_dimension"] is not None and
                        _REGISTRY_BY_ID[a]["scoring_dimension"]
                        == _REGISTRY_BY_ID[b]["scoring_dimension"],
                    "redundancy_basis": "|rho|>=0.7 pooled within-category "
                                        "standardized; cluster representative = "
                                        "strongest |mean Rank IC| (12m pooled)"})
    high_pairs.sort(key=lambda x: -abs(x["spearman_pooled"]))
    # VIF + condition number on complete-case pooled z rows; factors with
    # too little coverage (e.g. fees) drop out and are declared.
    coverage = {fid: sum(1 for z in pooled_z if z.get(fid) is not None)
                for fid in RESEARCH_FACTORS}
    usable = [f for f in RESEARCH_FACTORS if coverage[f] >= max(30, len(pooled_z) // 4)]
    complete = [[z[f] for f in usable] for z in pooled_z
                if all(z.get(f) is not None for f in usable)]
    vif = vif_from_matrix(complete, usable) if usable else {}
    for f in RESEARCH_FACTORS:
        if f not in vif:
            vif[f] = {"vif": None, "r2": None, "status": "EXCLUDED_LOW_COVERAGE",
                      "coverage_rows": coverage[f]}
    cond = {"status": "NOT_TESTED"}
    if len(usable) >= 2 and len(complete) >= len(usable) + 5:
        corr = [[pearson([r[i] for r in complete], [r[j] for r in complete])
                 or (1.0 if i == j else 0.0) for j in range(len(usable))]
                for i in range(len(usable))]
        eigs = jacobi_eigenvalues(corr)
        pos = [e for e in eigs if e > 1e-10]
        cond = {"status": "COMPLETED",
                "method": "Jacobi eigenvalues of complete-case Pearson "
                          "correlation matrix (pure python)",
                "factors": usable, "complete_case_rows": len(complete),
                "eigenvalues": [round(e, 4) for e in eigs],
                "condition_number_corr_matrix":
                    round(eigs[0] / pos[-1], 2) if pos else None,
                "condition_number_design_sqrt":
                    round(math.sqrt(eigs[0] / pos[-1]), 2) if pos else None,
                "note": "min eigenvalue <=1e-10 treated as singular direction "
                        "and excluded from the ratio (declared)"}
    reps = {}
    if ic_table:
        for cluster in clusters:
            if len(cluster) > 1:
                def strength(fid):
                    r = _ic_lookup(ic_table, fid, PRIMARY_HORIZON)
                    return abs(r["mean_rank_ic"]) if r and r.get("mean_rank_ic") is not None else -1
                reps[cluster[0]] = max(cluster, key=strength)
    return {"status": "COMPLETED", "latest_cutoff": str(latest),
            "factors": RESEARCH_FACTORS,
            "pooled_rows": len(pooled_z), "latest_rows": len(latest_z),
            "standardization": "within (cutoff, category) z-score of raw factor "
                               "values; pairwise-complete correlations",
            "pearson_pooled": p_pool, "spearman_pooled": s_pool,
            "pearson_latest": p_lat, "spearman_latest": s_lat,
            "pair_counts_pooled": counts,
            "clusters_abs_rho_ge_0_7": [c for c in clusters if len(c) > 1],
            "singletons": [c[0] for c in clusters if len(c) == 1],
            "cluster_representatives": reps,
            "high_correlation_pairs": high_pairs,
            "vif": vif, "vif_method": "OLS R2 of each factor on all usable "
                                       "others, complete-case pooled z rows, "
                                       "pure-python Gauss-Jordan normal equations",
            "condition_number": cond}


# --- model scores (ablation / nested share these) ---------------------------
def _composite_scores(rows: list[dict], drop_dim: str | None = None) -> dict[int, float]:
    """Original multifactor composite (score_peers) per cutoff; drop_dim
    zeroes that dimension in base AND category weights (ablation F)."""
    weights = dict(svc.DEFAULT_WEIGHTS)
    cat_weights = {c: dict(w) for c, w in svc.CATEGORY_WEIGHTS.items()}
    if drop_dim:
        weights[drop_dim] = 0
        for w in cat_weights.values():
            w[drop_dim] = 0
    out: dict[int, float] = {}
    by_cutoff: dict[date, list[dict]] = defaultdict(list)
    for r in rows:
        by_cutoff[r["cutoff"]].append(r)
    for window in by_cutoff.values():
        copies = [{"category": r["category"], "factors": r["factors"], "_row": r}
                  for r in window]
        svc.score_peers(copies, weights, cat_weights)
        for c in copies:
            if c.get("composite_score") is not None:
                out[id(c["_row"])] = c["composite_score"]
    return out


def _factor_mean_scores(rows: list[dict], factor_ids: list[str]) -> dict[int, float]:
    """Mean within-category direction-adjusted percentile of given factors
    (available factors only; missing never zero-filled)."""
    by_cutoff: dict[date, list[dict]] = defaultdict(list)
    for r in rows:
        by_cutoff[r["cutoff"]].append(r)
    out: dict[int, float] = {}
    for window in by_cutoff.values():
        pct_maps = [_within_cat_percentiles(window, fid) for fid in factor_ids]
        for r in window:
            vals = [m[id(r)] for m in pct_maps if id(r) in m]
            if vals:
                out[id(r)] = mean(vals)
    return out


def _bootstrap_score_ic(obs: list[dict], iterations: int, seed: int) -> dict:
    """Entity-grouped bootstrap of pooled Rank IC. Ranks are fixed from the
    full sample (declared approximation) so resampling is Pearson on ranks."""
    by_entity: dict[str, list[tuple[float, float]]] = defaultdict(list)
    if len(obs) < 20:
        return {"status": "NOT_TESTED", "reason": "observations<20"}
    rs = _ranks([o["score"] for o in obs])
    ry = _ranks([o["label"] for o in obs])
    for o, a, b in zip(obs, rs, ry):
        by_entity[o["entity_key"]].append((a, b))
    entities = sorted(by_entity)
    if len(entities) < 5 or iterations < 10:
        return {"status": "NOT_TESTED", "entities": len(entities)}
    rng = random.Random(seed)
    ics = []
    for _ in range(iterations):
        sample = []
        for _ in entities:
            sample.extend(by_entity[rng.choice(entities)])
        ic = pearson([s[0] for s in sample], [s[1] for s in sample])
        if ic is not None:
            ics.append(ic)
    if not ics:
        return {"status": "NOT_TESTED", "entities": len(entities)}
    ics.sort()
    return {"status": "COMPLETED", "entities": len(entities),
            "iterations": iterations, "seed": seed,
            "method": "entity-grouped resampling, fixed full-sample ranks",
            "ci_95": [round(ics[int(0.025 * len(ics))], 4),
                      round(ics[min(len(ics) - 1, int(0.975 * len(ics)))], 4)],
            "bootstrap_mean_ic": round(mean(ics), 4)}


def _evaluate_scores(panel: dict, rows: list[dict], scores: dict[int, float],
                     horizon: int, bootstrap_iterations: int = 0,
                     seed: int = 42) -> dict:
    """Pooled (ETF-excluded) evaluation of a score map over given rows."""
    rows = [r for r in rows if r["category"] != "ETF"
            and _label(r, horizon) is not None]
    by_cutoff: dict[date, list[dict]] = defaultdict(list)
    for r in rows:
        if id(r) in scores:
            by_cutoff[r["cutoff"]].append(r)
    ics, tops, turnovers, obs = [], [], [], []
    prev_top = None
    for cutoff in sorted(by_cutoff):
        window = by_cutoff[cutoff]
        if len(window) < MIN_SUBJECTS:
            continue
        ic = spearman([scores[id(r)] for r in window],
                      [_label(r, horizon) for r in window])
        if ic is not None:
            ics.append(ic)
        tb = _top_bottom(window, scores, horizon)
        if tb:
            tops.append((cutoff, tb))
            keys = {r["entity_key"] for r in tb["top20"]}
            if prev_top:
                turnovers.append(1 - len(keys & prev_top) / len(prev_top))
            prev_top = keys
        obs.extend({"entity_key": r["entity_key"], "score": scores[id(r)],
                    "label": _label(r, horizon)} for r in window)
    if len(ics) < 1:
        return {"status": "INSUFFICIENT_SAMPLE", "windows": len(ics),
                "observations": len(obs)}
    dds = []
    for cutoff, tb in tops:
        d = vsvc._portfolio_drawdown(panel["series"],
                                     [r["code"] for r in tb["top20"]],
                                     cutoff, horizon)
        if d is not None:
            dds.append(d)
    sd = stdev(ics) if len(ics) > 1 else 0.0
    out = {"status": "COMPLETED" if len(ics) >= MIN_WINDOWS else "PARTIAL",
           "windows": len(ics), "observations": len(obs),
           "subjects": len({o["entity_key"] for o in obs}),
           "mean_rank_ic": round(mean(ics), 4),
           "median_rank_ic": round(median(ics), 4),
           "ic_std": round(sd, 4),
           "positive_ic_ratio": round(sum(1 for i in ics if i > 0) / len(ics), 3),
           "top20_return": round(mean(t["top20_return"] for _, t in tops), 6) if tops else None,
           "bottom20_return": round(mean(t["bottom20_return"] for _, t in tops), 6) if tops else None,
           "equal_weight_return": round(mean(t["equal_weight_return"] for _, t in tops), 6) if tops else None,
           "top20_excess_vs_equal_weight": round(mean(t["top20_excess"] for _, t in tops), 6) if tops else None,
           "top_minus_bottom": round(mean(t["spread"] for _, t in tops), 6) if tops else None,
           "worst_top20_portfolio_drawdown": round(min(dds), 6) if dds else None,
           "mean_top20_turnover": round(mean(turnovers), 4) if turnovers else None}
    if bootstrap_iterations:
        out["bootstrap"] = _bootstrap_score_ic(obs, bootstrap_iterations, seed)
    return out


SLIM_RULE = ("Pre-declared: train-segment pooled 12m IC only; select factors "
             "with BH q<0.10 and mean Rank IC>0; if fewer than 2 pass, relax "
             "to q<0.20 and mean IC>0.02 (labelled RELAXED); if still none, "
             "candidate = original multifactor (no slimming justified, "
             "labelled NO_FACTOR_PASSED). Greedy redundancy pruning: drop a "
             "selected factor if |Spearman rho|>=0.85 vs an already-kept "
             "stronger factor (train pooled correlation).")


def select_slim_factors(train_ic: dict, train_corr_spearman: dict) -> dict:
    gate.require_formal(gate.FORMAL_SCREENING_RANKING_FACTOR,
                        reason_codes=("LEGACY_NAV_NOT_PIT",
                                      "ASSUMED_LAG_NOT_PIT"))
    cands = []
    for fid in RESEARCH_FACTORS:
        r = _ic_lookup(train_ic, fid, PRIMARY_HORIZON)
        if r and r.get("mean_rank_ic") is not None and r.get("q_value") is not None:
            cands.append((fid, r["mean_rank_ic"], r["q_value"]))
    strict = [c for c in cands if c[2] < 0.10 and c[1] > 0]
    relaxed = [c for c in cands if c[2] < 0.20 and c[1] > 0.02]
    chosen, mode = (strict, "STRICT_Q_LT_0.10") if len(strict) >= 2 else \
        (relaxed, "RELAXED_Q_LT_0.20") if relaxed else ([], "NO_FACTOR_PASSED")
    chosen.sort(key=lambda c: -c[1])
    kept, pruned = [], []
    for fid, ic, q in chosen:
        clash = next((k for k in kept
                       if train_corr_spearman.get(fid, {}).get(k) is not None
                       and abs(train_corr_spearman[fid][k]) >= 0.85), None)
        if clash:
            pruned.append({"factor_id": fid, "pruned_vs": clash,
                           "rho": train_corr_spearman[fid][clash]})
        else:
            kept.append(fid)
    return {"mode": mode, "selected_factors": kept, "pruned_redundant": pruned,
            "evidence": [{"factor_id": f, "train_mean_rank_ic": ic, "train_q": q}
                         for f, ic, q in chosen],
            "rule": SLIM_RULE}


def ablation_models(panel: dict, slim: dict, top_single: list[str]) -> dict:
    gate.require_formal(gate.FORMAL_SCREENING_RANKING_FACTOR,
                        reason_codes=("LEGACY_NAV_NOT_PIT",
                                      "ASSUMED_LAG_NOT_PIT"))
    rows = panel["rows"]
    models = {
        "A_equal_weight": {"factor_count": 0, "scores": None,
                           "definition": "同类等权基准（无排序信号，Top20=等权收益）"},
        "B_original_multifactor": {
            "factor_count": len(_SCORED), "scores": _composite_scores(rows),
            "definition": "原始五维度加权同类百分位评分（13 因子）"},
        "C_momentum_only": {
            "factor_count": 3,
            "scores": _factor_mean_scores(rows, ["return_1y", "return_3y",
                                                 "rolling_1y_median"]),
            "definition": "仅动量：return_1y/return_3y/rolling_1y_median 同类百分位均值"},
        "D_risk_only": {
            "factor_count": 3,
            "scores": _factor_mean_scores(rows, ["max_drawdown",
                                                 "annualized_volatility",
                                                 "cvar_95_daily"]),
            "definition": "仅风险：max_drawdown/annualized_volatility/cvar_95_daily"},
        "E_stability_only": {
            "factor_count": 3,
            "scores": _factor_mean_scores(rows, ["positive_month_ratio",
                                                 "rolling_1y_positive_ratio",
                                                 "max_consecutive_losing_months"]),
            "definition": "仅稳定性：positive_month_ratio/rolling_1y_positive_"
                          "ratio/max_consecutive_losing_months"},
    }
    for dim in svc.DEFAULT_WEIGHTS:
        models[f"F_drop_{dim}"] = {
            "factor_count": len(_SCORED) - len(svc._DIM_FACTORS[dim]),
            "scores": _composite_scores(rows, drop_dim=dim),
            "definition": f"原始模型去掉 {dim} 维度（权重重归一）"}
    base = models["B_original_multifactor"]["scores"]
    for fid in top_single:
        single = _factor_mean_scores(rows, [fid])
        models[f"G_original_plus_{fid}"] = {
            "factor_count": len(_SCORED) + 1,
            "scores": {k: 0.5 * base[k] + 0.5 * single[k]
                       for k in base if k in single},
            "definition": f"0.5×原始综合分 + 0.5×{fid} 同类百分位"
                          "（单因子由训练段证据选出）"}
    if slim["selected_factors"]:
        models["H_slim"] = {
            "factor_count": len(slim["selected_factors"]),
            "scores": _factor_mean_scores(rows, slim["selected_factors"]),
            "definition": "精简模型：仅训练段 FDR/IC 证据支持因子 "
                          f"{slim['selected_factors']}（{slim['mode']}）"}
    else:
        models["H_slim"] = {"factor_count": len(_SCORED), "scores": base,
                            "definition": "精简模型：训练段无因子通过证据门槛，"
                                          "候选=原始多因子（NO_FACTOR_PASSED）"}
    return models


def run_ablation(panel: dict, models: dict, horizons=(PRIMARY_HORIZON, 182),
                 bootstrap_iterations: int = 300, seed: int = 42) -> dict:
    gate.require_formal(gate.FORMAL_BACKTEST_MODEL,
                        reason_codes=("LEGACY_NAV_NOT_PIT",
                                      "ASSUMED_LAG_NOT_PIT"))
    """Consistent sample: rows where every scored model has a score and the
    label exists (per horizon); A is the equal-weight benchmark on the same
    rows. Primary horizon 12m, secondary 6m."""
    out = {"horizons": list(horizons), "primary_horizon_days": PRIMARY_HORIZON,
           "models": {}}
    scored_models = {k: v for k, v in models.items() if v["scores"] is not None}
    for horizon in horizons:
        sample = [r for r in panel["rows"] if r["category"] != "ETF"
                  and _label(r, horizon) is not None
                  and all(id(r) in m["scores"] for m in scored_models.values())]
        eq_rows = sample
        by_cutoff: dict[date, list[dict]] = defaultdict(list)
        for r in eq_rows:
            by_cutoff[r["cutoff"]].append(r)
        eq_returns = [mean(_label(r, horizon, "raw") for r in w)
                      for w in by_cutoff.values() if len(w) >= MIN_SUBJECTS]
        for name, model in models.items():
            entry = out["models"].setdefault(name, {
                "definition": model["definition"],
                "factor_count": model["factor_count"], "by_horizon": {}})
            if model["scores"] is None:
                entry["by_horizon"][str(horizon)] = {
                    "status": "BENCHMARK", "windows": len(eq_returns),
                    "observations": len(sample),
                    "subjects": len({r["entity_key"] for r in sample}),
                    "mean_rank_ic": None,
                    "top20_return": round(mean(eq_returns), 6) if eq_returns else None,
                    "equal_weight_return": round(mean(eq_returns), 6) if eq_returns else None,
                    "top20_excess_vs_equal_weight": 0.0,
                    "note": "等权基准本身即 Top20 参照，超额恒为 0"}
            else:
                entry["by_horizon"][str(horizon)] = _evaluate_scores(
                    panel, sample, model["scores"], horizon,
                    bootstrap_iterations=bootstrap_iterations, seed=seed)
        out.setdefault("consistent_sample", {})[str(horizon)] = {
            "rows": len(sample),
            "subjects": len({r["entity_key"] for r in sample}),
            "cutoffs": len(by_cutoff),
            "note": "所有模型在同一行样本上评估（每行各模型均有分数且标签存在）"}
    return out


# --- internal-proxy regimes -------------------------------------------------
def regime_analysis(panel: dict, models: dict) -> dict:
    gate.require_formal(gate.FORMAL_BACKTEST_MODEL,
                        reason_codes=("LEGACY_NAV_NOT_PIT",
                                      "ASSUMED_LAG_NOT_PIT"))
    """Regime proxy built ONLY from information available at each cutoff:
    trailing-365d equal-weight return of sample entities present then, and
    median annualized volatility; high/low vol threshold is the expanding
    median of prior cutoffs. Explicitly NOT a market index."""
    rows = [r for r in panel["rows"] if r["category"] != "ETF"]
    by_cutoff: dict[date, list[dict]] = defaultdict(list)
    for r in rows:
        by_cutoff[r["cutoff"]].append(r)
    regimes: dict[date, dict] = {}
    prior_vols: list[float] = []
    for cutoff in sorted(by_cutoff):
        window = by_cutoff[cutoff]
        trailing = []
        for r in window:
            dates, values = panel["series"][r["code"]]
            end = bisect.bisect_right(dates, cutoff - timedelta(days=panel["lag_days"]))
            start = bisect.bisect_right(dates, cutoff - timedelta(days=365 + panel["lag_days"]))
            if end > start >= 0 and start < len(values) and values[start] > 0:
                trailing.append(values[end - 1] / values[start] - 1)
        vols = [r["factors"]["annualized_volatility"] for r in window
                if r["factors"].get("annualized_volatility") is not None]
        proxy_ret = mean(trailing) if trailing else None
        med_vol = median(vols) if vols else None
        trend = ("上涨" if proxy_ret is not None and proxy_ret > 0.05 else
                 "下跌" if proxy_ret is not None and proxy_ret < -0.05 else "震荡")
        vol_regime = None
        if med_vol is not None and len(prior_vols) >= 2:
            vol_regime = "高波动" if med_vol >= median(prior_vols) else "低波动"
        regimes[cutoff] = {"cutoff": str(cutoff), "trend": trend,
                           "vol_regime": vol_regime,
                           "proxy_trailing_1y_equal_weight_return":
                               round(proxy_ret, 6) if proxy_ret is not None else None,
                           "median_annualized_volatility":
                               round(med_vol, 6) if med_vol is not None else None,
                           "subjects": len(window)}
        if med_vol is not None:
            prior_vols.append(med_vol)
    out = {"status": "COMPLETED" if regimes else "BLOCKED",
           "proxy_note": "内部样本等权代理（非市场指数）：cutoff 时点样本主体过去 "
                         "365 天等权收益均值定涨/跌/震荡（±5%），中位年化波动 vs "
                         "此前 cutoff 扩张中位数定高/低波动；只用当时信息。",
           "cutoff_regimes": [regimes[c] for c in sorted(regimes)],
           "by_trend": {}, "by_vol": {}}
    for key, field in (("by_trend", "trend"), ("by_vol", "vol_regime")):
        groups: dict[str, list[date]] = defaultdict(list)
        for cutoff, info in regimes.items():
            if info[field]:
                groups[info[field]].append(cutoff)
        for name, cutoffs in sorted(groups.items()):
            factor_ics = {}
            for fid in RESEARCH_FACTORS:
                r = _ic_for_scope(panel, fid, PRIMARY_HORIZON, "pooled", cutoffs)
                factor_ics[fid] = {"mean_rank_ic": r.get("mean_rank_ic"),
                                   "windows": r["windows"],
                                   "status": r["status"]}
            seg_rows = [r for r in rows if r["cutoff"] in set(cutoffs)]
            out[key][name] = {
                "cutoffs": [str(c) for c in cutoffs], "windows": len(cutoffs),
                "factor_ic_12m_pooled": factor_ics,
                "multifactor_B": _evaluate_scores(
                    panel, seg_rows, models["B_original_multifactor"]["scores"],
                    PRIMARY_HORIZON),
                "slim_H": _evaluate_scores(
                    panel, seg_rows, models["H_slim"]["scores"], PRIMARY_HORIZON)}
    return out


def _regime_dependent(regimes: dict, factor_id: str) -> dict:
    """Declared rule: >=3 windows in each of two trend regimes, mean ICs of
    opposite sign and differing by >0.05 -> REGIME_DEPENDENT evidence."""
    vals = {}
    for name, seg in (regimes.get("by_trend") or {}).items():
        info = seg["factor_ic_12m_pooled"].get(factor_id) or {}
        if info.get("mean_rank_ic") is not None and seg["windows"] >= 3:
            vals[name] = info["mean_rank_ic"]
    dependent = False
    names = list(vals)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = vals[names[i]], vals[names[j]]
            if a * b < 0 and abs(a - b) > 0.05:
                dependent = True
    return {"dependent": dependent, "trend_mean_ics": vals}


# --- nested walk-forward ----------------------------------------------------
def split_cutoffs(cutoffs: list[date]) -> dict:
    """Time-ordered 60/20/20 split by cutoff count."""
    n = len(cutoffs)
    if n < 5:
        return {"status": "INSUFFICIENT_SAMPLE", "cutoffs": n,
                "reason": "nested 切分需 >=5 个 cutoff（train/validation/test）"}
    n_train = max(2, int(n * 0.6))
    n_val = max(1, int(n * 0.2))
    if n_train + n_val >= n:
        n_val = max(1, n - n_train - 1)
    return {"status": "COMPLETED",
            "train": cutoffs[:n_train],
            "validation": cutoffs[n_train:n_train + n_val],
            "test": cutoffs[n_train + n_val:]}


def _purge(cutoffs: list[date], next_segment_start: date | None,
           horizon: int = PRIMARY_HORIZON) -> tuple[list[date], list[date]]:
    """Drop selection cutoffs whose forward label window reaches into the
    next segment (embargo = horizon). Returns (kept, purged)."""
    if next_segment_start is None:
        return cutoffs, []
    kept = [c for c in cutoffs if c + timedelta(days=horizon) <= next_segment_start]
    return kept, [c for c in cutoffs if c not in kept]


def _segment_eval(panel, models, cutoffs, bootstrap_iterations, seed):
    rows = [r for r in panel["rows"] if r["cutoff"] in set(cutoffs)]
    out = {}
    for name in ("B_original_multifactor", "H_slim"):
        out[name] = _evaluate_scores(panel, rows, models[name]["scores"],
                                     PRIMARY_HORIZON,
                                     bootstrap_iterations=bootstrap_iterations,
                                     seed=seed)
    eq = []
    by_cutoff: dict[date, list[dict]] = defaultdict(list)
    for r in rows:
        if r["category"] != "ETF" and _label(r, PRIMARY_HORIZON, "raw") is not None:
            by_cutoff[r["cutoff"]].append(r)
    for w in by_cutoff.values():
        if len(w) >= MIN_SUBJECTS:
            eq.append(mean(_label(r, PRIMARY_HORIZON, "raw") for r in w))
    out["A_equal_weight"] = {"status": "BENCHMARK", "windows": len(eq),
                             "equal_weight_return": round(mean(eq), 6) if eq else None,
                             "top20_excess_vs_equal_weight": 0.0}
    # cost status on B Top20 (gross unless every fee complete)
    costs_complete, costs_total = 0, 0
    scores = models["B_original_multifactor"]["scores"]
    for cutoff, window in by_cutoff.items():
        tb = _top_bottom(window, scores, PRIMARY_HORIZON)
        if not tb:
            continue
        for r in tb["top20"]:
            costs_total += 1
            c = vsvc.cost_analysis(r["fund"], r["factors"],
                                   gross_return=_label(r, PRIMARY_HORIZON, "raw"))
            costs_complete += 1 if c["status"] == "COMPLETE" else 0
    out["cost"] = {"status": "COMPLETE" if costs_total and costs_complete == costs_total
                   else "COST_DATA_INCOMPLETE",
                   "complete_ratio": round(costs_complete / costs_total, 3)
                   if costs_total else None,
                   "note": "费用后收益仅在申赎费率齐全时计算；否则如实标 "
                           "COST_DATA_INCOMPLETE 并报告毛收益"}
    return out


def nested_validation(db: Session, panel: dict, params: dict,
                      slim: dict, models: dict) -> dict:
    gate.require_formal(gate.FORMAL_BACKTEST_MODEL,
                        reason_codes=("LEGACY_NAV_NOT_PIT",
                                      "ASSUMED_LAG_NOT_PIT"))
    cutoffs = panel["cutoffs"]
    split = split_cutoffs(cutoffs)
    if split["status"] != "COMPLETED":
        return split
    train, val, test = split["train"], split["validation"], split["test"]
    train_kept, train_purged = _purge(train, val[0])
    val_kept, val_purged = _purge(val, test[0])
    boot = int(params.get("bootstrap_iterations", 300))
    seed = int(params.get("seed", 42))
    segments = {}
    for name, seg_cutoffs in (("train", train), ("validation", val), ("test", test)):
        segments[name] = {"cutoffs": [str(c) for c in seg_cutoffs],
                          **_segment_eval(panel, models, seg_cutoffs, boot, seed)}
    # model selection on validation only (purged), frozen before test
    val_eval = _segment_eval(panel, models, val_kept or val, 0, seed)
    b_ic = val_eval["B_original_multifactor"].get("mean_rank_ic")
    h_ic = val_eval["H_slim"].get("mean_rank_ic")
    chosen = "H_slim" if (h_ic is not None and (b_ic is None or h_ic > b_ic)) \
        else "B_original_multifactor"
    # lag sensitivity: rebuild panel at T+3/T+5, frozen slim factor set,
    # evaluate B/H on sealed-test cutoffs only
    lag_sensitivity = {}
    for lag in params.get("lags", [2, 3, 5]):
        if lag == panel["lag_days"]:
            lag_sensitivity[str(lag)] = {
                "note": "primary panel lag",
                "test_B_mean_rank_ic": segments["test"]["B_original_multifactor"].get("mean_rank_ic"),
                "test_H_mean_rank_ic": segments["test"]["H_slim"].get("mean_rank_ic")}
            continue
        lag_panel = build_panel(db, lag_days=int(lag), horizons=(PRIMARY_HORIZON,),
                                frequency=panel["frequency"],
                                max_cutoffs=len(cutoffs) + 4,
                                universe=panel["universe"], quality=panel["quality"])
        lag_models = {
            "B_original_multifactor": {"scores": _composite_scores(lag_panel["rows"])},
            "H_slim": {"scores": (_factor_mean_scores(lag_panel["rows"],
                                                      slim["selected_factors"])
                                  if slim["selected_factors"]
                                  else _composite_scores(lag_panel["rows"]))}}
        seg = _segment_eval(lag_panel, lag_models, test, 0, seed)
        lag_sensitivity[str(lag)] = {
            "test_B_mean_rank_ic": seg["B_original_multifactor"].get("mean_rank_ic"),
            "test_H_mean_rank_ic": seg["H_slim"].get("mean_rank_ic"),
            "test_B_top20_excess": seg["B_original_multifactor"].get("top20_excess_vs_equal_weight"),
            "test_H_top20_excess": seg["H_slim"].get("top20_excess_vs_equal_weight")}
    # non-overlapping sensitivity: annual (Dec) cutoffs only, 12m labels
    annual = [c for c in cutoffs if c.month == 12]
    non_overlap = {}
    for name in ("B_original_multifactor", "H_slim"):
        rows = [r for r in panel["rows"] if r["cutoff"] in set(annual)]
        non_overlap[name] = _evaluate_scores(panel, rows, models[name]["scores"],
                                            PRIMARY_HORIZON)
    return {"status": "COMPLETED",
            "method": "cutoff 时间序 60/20/20；因子/权重选择只用 purged train，"
                      "模型选择只用 purged validation，封存 test 只评估冻结方案"
                      "（B/H/A 均报告但选择在 test 之前冻结）；purge=剔除标签窗"
                      "伸入下一段的 cutoff（embargo=365天）",
            "split": {"train": [str(c) for c in train],
                      "validation": [str(c) for c in val],
                      "test_sealed": [str(c) for c in test],
                      "train_purged": [str(c) for c in train_purged],
                      "validation_purged": [str(c) for c in val_purged],
                      "train_selection_cutoffs": [str(c) for c in train_kept],
                      "validation_selection_cutoffs": [str(c) for c in val_kept]},
            "slim_selection": slim,
            "model_selection": {"chosen_on_validation": chosen,
                                "validation_purged_B_mean_rank_ic": b_ic,
                                "validation_purged_H_mean_rank_ic": h_ic,
                                "rule": "validation（purged）12m Mean Rank IC 较高者，"
                                        "test 评估前冻结"},
            "segments": segments,
            "sealed_test_chosen_model": chosen,
            "lag_sensitivity_test": lag_sensitivity,
            "non_overlapping_annual_sensitivity": non_overlap,
            "overlap_note": "半年 cutoff 的 12m 标签重叠 50%；选择环节已 purge，"
                            "全样本 IC 仍含重叠依赖（p 值乐观），非重叠敏感性见上"}


# --- factor status judgement (rules declared before seeing results) ---------
STATUS_RULES = {
    "INSUFFICIENT_SAMPLE": "pooled 12m 主体<10 或窗口<3",
    "INVALID": "方向调整后 Mean Rank IC<0 且 BH q<0.10（显著反向）",
    "PROMISING": "pooled 12m q<0.10 且 Mean IC>=0.03 且 t-CI 不跨零 且正IC比例>=0.6 "
                 "且样本充足类别中过半 Mean IC>0 且非单一环境有效",
    "REGIME_DEPENDENT": "两个趋势环境（各>=3窗口）Mean IC 反号且差>0.05，"
                        "且未达 PROMISING 全条件",
    "REDUNDANT": "与更强因子 |rho|>=0.7 同簇且非簇代表（或 VIF>10），且未达 PROMISING",
    "WEAK": "Mean IC>0 但 q>=0.10 或 CI 跨零，且正IC比例>=0.55 或 6m q<0.10",
    "UNPROVEN": "其余：证据不足以支持或否定",
    "NOT_COMPUTABLE": "无已验证数据，不参与研究",
}


def judge_factors(ic_table: dict, correlation: dict, regimes: dict) -> dict:
    gate.require_formal(gate.FORMAL_SCREENING_RANKING_FACTOR,
                        reason_codes=("LEGACY_NAV_NOT_PIT",
                                      "ASSUMED_LAG_NOT_PIT"))
    clusters = correlation.get("clusters_abs_rho_ge_0_7") or []
    reps = correlation.get("cluster_representatives") or {}
    cluster_of = {}
    for cluster in clusters:
        rep = reps.get(cluster[0])
        for fid in cluster:
            cluster_of[fid] = {"cluster": cluster, "representative": rep}
    out = {}
    for fid in RESEARCH_FACTORS:
        primary = _ic_lookup(ic_table, fid, PRIMARY_HORIZON) or {}
        six = _ic_lookup(ic_table, fid, 182) or {}
        regime = _regime_dependent(regimes, fid)
        cat_ics = {}
        for scope in ic_table["scopes"]:
            if scope in ("pooled", "ETF"):
                continue
            r = _ic_lookup(ic_table, fid, PRIMARY_HORIZON, scope)
            if r and r["status"] == "COMPLETED" and r.get("mean_rank_ic") is not None:
                cat_ics[scope] = r["mean_rank_ic"]
        cat_consistent = (sum(1 for v in cat_ics.values() if v > 0)
                          > len(cat_ics) / 2) if cat_ics else False
        mean_ic, q = primary.get("mean_rank_ic"), primary.get("q_value")
        ci = primary.get("ci_95_t_approx") or [None, None]
        pos = primary.get("positive_ic_ratio")
        vif = (correlation.get("vif") or {}).get(fid, {}).get("vif")
        redundant = bool(cluster_of.get(fid)
                         and cluster_of[fid]["representative"] not in (None, fid)) \
            or (vif is not None and vif > 10)
        if primary.get("status") == "INSUFFICIENT_SAMPLE" or mean_ic is None:
            status = "INSUFFICIENT_SAMPLE"
        elif mean_ic < 0 and q is not None and q < 0.10:
            status = "INVALID"
        elif (q is not None and q < 0.10 and mean_ic >= 0.03
              and ci[0] is not None and ci[0] > 0
              and pos is not None and pos >= 0.6 and cat_consistent
              and not regime["dependent"]):
            status = "PROMISING"
        elif regime["dependent"]:
            status = "REGIME_DEPENDENT"
        elif redundant:
            status = "REDUNDANT"
        elif mean_ic > 0 and ((pos is not None and pos >= 0.55)
                              or (six.get("q_value") is not None
                                  and six["q_value"] < 0.10)):
            status = "WEAK"
        else:
            status = "UNPROVEN"
        entry = _REGISTRY_BY_ID[fid]
        out[fid] = {
            "factor_id": fid, "name": entry["name"], "category": entry["category"],
            "participates_in_scoring": entry["participates_in_scoring"],
            "status": status,
            "primary_12m_pooled": {k: primary.get(k) for k in (
                "mean_rank_ic", "median_rank_ic", "icir", "positive_ic_ratio",
                "p_value", "q_value", "ci_95_t_approx", "windows", "subjects",
                "top_minus_bottom", "mean_top20_turnover")},
            "category_mean_ics_12m": cat_ics,
            "category_consistent": cat_consistent,
            "regime": regime, "vif": vif,
            "cluster": cluster_of.get(fid),
            "explanation": _explain(fid, status, primary, cat_ics, regime, vif)}
    for fid in _NOT_COMPUTABLE:
        entry = _REGISTRY_BY_ID[fid]
        out[fid] = {"factor_id": fid, "name": entry["name"],
                    "category": entry["category"],
                    "participates_in_scoring": False, "status": "NOT_COMPUTABLE",
                    "explanation": f"{entry['name']}：{entry['note']}"}
    return {"rules": STATUS_RULES, "factors": out,
            "status_counts": dict(Counter(v["status"] for v in out.values()))}


def _explain(fid, status, primary, cat_ics, regime, vif) -> str:
    name = _REGISTRY_BY_ID[fid]["name"]
    if status == "INSUFFICIENT_SAMPLE":
        return (f"{name}（{fid}）：样本不足（主体 {primary.get('subjects')}、"
                f"窗口 {primary.get('windows')}），不作有效性判断。")
    text = (f"{name}（{fid}）判定 {status}：12m pooled Mean Rank IC="
            f"{primary.get('mean_rank_ic')}，BH q={primary.get('q_value')}，"
            f"正IC比例={primary.get('positive_ic_ratio')}，窗口="
            f"{primary.get('windows')}，主体={primary.get('subjects')}，"
            f"Top-Bottom={primary.get('top_minus_bottom')}。")
    if cat_ics:
        text += f"类别 Mean IC：{cat_ics}。"
    if regime.get("dependent"):
        text += f"环境依赖：趋势环境 Mean IC {regime['trend_mean_ics']}。"
    if vif is not None:
        text += f"VIF={vif}。"
    text += "历史研究证据，不构成未来预测或买卖信号；Qlib/Chronos 权重=0。"
    return text


# --- orchestration + persistence --------------------------------------------
def _sync_registry(db: Session, experiment_id: str | None,
                   statuses: dict | None = None) -> None:
    for entry in FACTOR_REGISTRY:
        row = db.scalar(select(Quant2FactorRegistry).where(
            Quant2FactorRegistry.factor_id == entry["factor_id"],
            Quant2FactorRegistry.version == FACTOR_VERSION))
        status = ((statuses or {}).get("factors", {}).get(entry["factor_id"], {})
                  .get("status"))
        if row is None:
            row = Quant2FactorRegistry(
                factor_id=entry["factor_id"], version=FACTOR_VERSION,
                name=entry["name"], category=entry["category"],
                implementation_status=entry["implementation_status"],
                direction=entry["direction"], definition=entry)
            db.add(row)
        row.definition = entry
        if status:
            row.research_status = status
        if experiment_id:
            row.last_experiment_id = experiment_id
    db.commit()


def run_factor_research(db: Session, params: dict | None = None,
                        created_by: str | None = None,
                        kind: str = "research") -> dict:
    gate.require_formal(gate.FORMAL_SCREENING_RANKING_FACTOR,
                        reason_codes=("LEGACY_NAV_NOT_PIT",
                                      "ASSUMED_LAG_NOT_PIT"))
    """Full S02.2 pipeline, synchronous, persisted. Returns the experiment
    dict (also stored in quant2_factor_experiments.result)."""
    params = dict(params or {})
    horizons = tuple(params.get("horizons") or HORIZONS)
    lag = int(params.get("lag_days", svc.ASSUMED_LAG_DAYS))
    boot = int(params.get("bootstrap_iterations", 300))
    seed = int(params.get("seed", 42))
    exp = Quant2FactorExperiment(
        kind=kind, status="RUNNING", params=params, factor_version=FACTOR_VERSION,
        config_version=CONFIG_VERSION, created_by=created_by)
    db.add(exp); db.commit(); db.refresh(exp)
    started = time.monotonic()
    try:
        universe, quality = research_universe(db)
        panel = build_panel(db, lag_days=lag, horizons=horizons,
                            frequency=params.get("frequency", "semiannual"),
                            max_cutoffs=int(params.get("max_cutoffs", 32)),
                            universe=universe, quality=quality)
        if panel["status"] == "BLOCKED" or len(universe) < MIN_SUBJECTS:
            result = {"status": "BLOCKED", "run_id": exp.id, "kind": kind,
                      "reason": panel.get("reason") or
                      f"research subjects {len(universe)} < {MIN_SUBJECTS}",
                      "data_quality": quality, "registry": FACTOR_REGISTRY,
                      "model_weights": {"qlib": 0, "chronos": 0}}
            exp.result, exp.result_status, exp.status = result, "BLOCKED", "BLOCKED"
            exp.sample_size = len(panel["rows"])
            exp.independent_subjects = len(universe)
            exp.data_quality = quality
            _finish(db, exp, started)
            return {**result, "experiment": _experiment_out(exp)}
        ic_table = factor_ic_table(panel, horizons)
        correlation = factor_correlation(panel, ic_table)
        # slim / single-factor selection: purged train segment ONLY
        split = split_cutoffs(panel["cutoffs"])
        if split["status"] == "COMPLETED":
            train_kept, _ = _purge(split["train"], split["validation"][0])
            selection_cutoffs = train_kept or split["train"]
        else:
            selection_cutoffs = panel["cutoffs"]
        train_ic = factor_ic_table(panel, (PRIMARY_HORIZON,), selection_cutoffs)
        train_rows = [r for r in panel["rows"] if r["cutoff"] in set(selection_cutoffs)
                      and r["category"] != "ETF"]
        _, train_spearman, _ = _corr_matrices(_z_rows(train_rows, RESEARCH_FACTORS),
                                              RESEARCH_FACTORS)
        slim = select_slim_factors(train_ic, train_spearman)
        slim["selection_cutoffs"] = [str(c) for c in selection_cutoffs]
        ranked_single = sorted(
            ((fid, (_ic_lookup(train_ic, fid, PRIMARY_HORIZON) or {})
              .get("mean_rank_ic")) for fid in RESEARCH_FACTORS),
            key=lambda x: -(x[1] if x[1] is not None else -9))
        top_single = [fid for fid, ic in ranked_single[:3] if ic is not None]
        models = ablation_models(panel, slim, top_single)
        ablation = run_ablation(panel, models, bootstrap_iterations=boot, seed=seed)
        ablation["slim_selection"] = slim
        ablation["top_single_factors_from_train"] = top_single
        regimes = regime_analysis(panel, models)
        nested = nested_validation(db, panel, params, slim, models)
        statuses = judge_factors(ic_table, correlation, regimes)
        subjects = len({r["entity_key"] for r in panel["rows"]})
        result_status = "PARTIAL" if (
            subjects < 30 or len(panel["cutoffs"]) < 6
            or nested.get("status") != "COMPLETED") else "COMPLETED"
        result = {
            "status": result_status, "run_id": exp.id, "kind": kind,
            "factor_version": FACTOR_VERSION, "config_version": CONFIG_VERSION,
            "params": params, "lag_days": lag,
            "available_at_basis": f"ASSUMED_AVAILABLE_AT (T+{lag})",
            "sample": {"subjects": subjects,
                       "subjects_by_category": quality["subjects_by_category"],
                       "panel_rows": len(panel["rows"]),
                       "cutoffs": [str(c) for c in panel["cutoffs"]],
                       "cutoff_frequency": panel["frequency"],
                       "horizons_days": list(horizons),
                       "method": panel["method"]},
            "data_quality": quality,
            "registry": FACTOR_REGISTRY,
            "ic": ic_table, "correlation": correlation, "ablation": ablation,
            "regimes": regimes, "nested": nested, "factor_status": statuses,
            "model_weights": {"qlib": 0, "chronos": 0},
            "interpretation": "历史因子研究证据；不证明未来预测能力，不构成投资"
                              "建议或买卖信号。费用后口径见 nested cost 状态。"}
        exp.result = result
        exp.result_status = result_status
        exp.status = result_status
        exp.as_of_date = panel["cutoffs"][-1] if panel["cutoffs"] else None
        if split["status"] == "COMPLETED":
            exp.train_period = {"cutoffs": [str(c) for c in split["train"]]}
            exp.validation_period = {"cutoffs": [str(c) for c in split["validation"]]}
            exp.test_period = {"cutoffs": [str(c) for c in split["test"]],
                               "sealed": True}
        exp.sample_size = len(panel["rows"])
        exp.independent_subjects = subjects
        exp.data_quality = quality
        db.commit()
        # detail rows
        for r in ic_table["results"]:
            db.add(Quant2FactorIcResult(
                run_id=exp.id, factor_id=r["factor_id"],
                horizon_days=r["horizon_days"], scope=r["scope"],
                status=r["status"], mean_rank_ic=r.get("mean_rank_ic"),
                p_value=r.get("p_value"), q_value=r.get("q_value"),
                windows=r["windows"], subjects=r["subjects"], detail=r))
        db.add(Quant2FactorCorrelationRun(run_id=exp.id, status=correlation["status"],
                                          result=correlation))
        db.add(Quant2FactorAblationRun(run_id=exp.id, status="COMPLETED",
                                       result=ablation))
        db.commit()
        _sync_registry(db, exp.id, statuses)
        _finish(db, exp, started)
        return {**result, "experiment": _experiment_out(exp)}
    except Exception as exc:
        db.rollback()
        exp.status, exp.result_status = "FAILED", "FAILED"
        exp.error = f"{type(exc).__name__}: {exc}"
        _finish(db, exp, started)
        raise


def _finish(db: Session, exp: Quant2FactorExperiment, started: float) -> None:
    exp.execution_seconds = round(time.monotonic() - started, 3)
    exp.finished_at = datetime.now(timezone.utc)
    db.commit(); db.refresh(exp)


def _experiment_out(exp: Quant2FactorExperiment) -> dict:
    return {"id": exp.id, "kind": exp.kind, "status": exp.status,
            "result_status": exp.result_status, "params": exp.params,
            "factor_version": exp.factor_version,
            "config_version": exp.config_version,
            "as_of_date": str(exp.as_of_date) if exp.as_of_date else None,
            "train_period": exp.train_period,
            "validation_period": exp.validation_period,
            "test_period": exp.test_period,
            "sample_size": exp.sample_size,
            "independent_subjects": exp.independent_subjects,
            "data_quality": exp.data_quality,
            "execution_seconds": exp.execution_seconds, "error": exp.error,
            "created_by": exp.created_by,
            "started_at": exp.started_at.isoformat() if exp.started_at else None,
            "finished_at": exp.finished_at.isoformat() if exp.finished_at else None}


def latest_experiment(db: Session) -> dict | None:
    """Archive metadata projection only (D02-B-C01-R1).

    The persisted legacy row (incl. its full ``result`` payload) is
    preserved untouched in the DB, but routine consumers can never
    obtain a re-consumable research result through this entry point:
    only gated archive metadata is returned.
    """
    exp = db.scalar(select(Quant2FactorExperiment).order_by(
        Quant2FactorExperiment.started_at.desc()))
    if exp is None:
        return None
    return {**_experiment_out(exp), "result": None,
            "archive_status": gate.ARCHIVE_STATUS,
            "gate": gate.archive_payload(run_id=exp.id,
                                         kind="factor_experiment")}
