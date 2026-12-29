"""Product-layer descriptive analytics over REAL quant2_fund_nav rows.

Product-first round (owner direction 2026-12-28): screening /
experimental scoring / allocation / simulation read the real NAV
table instead of caller-pasted JSON. Hard boundaries, unchanged:

- FORMAL_RESEARCH stays BLOCKED (D02-B-C01). Nothing here is a
  formal screening/ranking/factor/backtest result, and no output
  may be presented as one.
- Real NAV rows carry available_at=NULL / basis unknown (AKShare
  disclosure time is not known). This layer NEVER fabricates a
  data grade or an available_at, never backfills, and never
  upgrades a row: every payload states available_at=UNKNOWN and
  pit_qualified=false. That is exactly why these descriptive
  results do not enter the S03/S04/S07 admission path (which
  requires grade A/B/C + PIT available_at and stays fail-closed
  for caller-supplied inputs).
- The experimental score is a transparent peer-percentile blend
  of historical descriptive metrics. S02.2 found no
  FDR-significant factor: the score is UNVERIFIED, is not a
  return prediction, and is not investment advice. Model
  decision weights (Qlib/Chronos) stay 0.
- Recommendation output is always NO_ACTION: an unverified
  score over non-PIT data can never justify a BUY/SELL here.
- Empty / insufficient real data yields honest empty states and
  INFEASIBLE / INSUFFICIENT_SAMPLE, never demo numbers.
- Read-only: this service writes nothing, places no orders and
  touches no holdings or sim ledger rows.
"""
from __future__ import annotations

import bisect
import copy
import math
import random
import statistics
import threading
import time
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import Quant2Fund, Quant2FundNav
from . import screener_service as screener
from .allocation_service import PROFILE_CAPS

LABEL = "EXPERIMENTAL_UNVERIFIED"
SCORE_VERSION = "product-nav-experimental-score-v1"
NOTE = ("Descriptive statistics over real stored NAV rows. "
        "EXPERIMENTAL / UNVERIFIED: not a formal research result, "
        "not a return prediction, not investment advice. "
        "available_at is UNKNOWN (disclosure time not stored); "
        "results are not PIT-qualified and FORMAL_RESEARCH "
        "remains BLOCKED.")
# Pool cap: coverage grows ~400 funds/day, so the old 2000 cap
# would have made default screening fail wholesale within days.
# Per-fund metrics caching + bisect scoring (below) keep repeat
# requests cheap; a cold full-pool compute at this cap is still
# heavy and a persisted metrics snapshot remains future work
# (needs a migration, i.e. owner approval).
MAX_COMPUTE_POOL = 10000
MIN_SIM_COMMON_DAYS = 60
# Transparent experimental-score blend (peer percentiles 0..100).
# Missing factor -> its weight is renormalised away, never
# zero-filled. Direction: +1 higher is better, -1 lower is better.
SCORE_FACTORS = (
    ("sharpe", 30.0, 1),
    ("max_drawdown", 20.0, 1),          # closer to 0 is better
    ("annualized_volatility", 15.0, -1),
    ("positive_month_ratio", 15.0, 1),
    ("return_1y", 10.0, 1),
    ("annual_fee_pct", 10.0, -1),
)


def _round(v, digits=6):
    return round(v, digits) if isinstance(v, float) and math.isfinite(v) else v


def coverage(db: Session) -> dict:
    """Real NAV coverage census. Zeros are honest empty states."""
    total_funds = db.scalar(select(func.count()).select_from(Quant2Fund)) or 0
    row = db.execute(select(
        func.count(), func.count(func.distinct(Quant2FundNav.fund_code)),
        func.min(Quant2FundNav.nav_date), func.max(Quant2FundNav.nav_date),
        func.sum(case((Quant2FundNav.available_at.is_(None), 1), else_=0)),
        func.sum(case((Quant2FundNav.accumulated_nav.is_(None), 1), else_=0)),
    )).one()
    sources = [r[0] for r in db.execute(
        select(Quant2FundNav.source).distinct()).all()]
    # Category facets over funds that actually have NAV, so the UI
    # dropdown never offers a category with zero usable funds.
    agg = _aggregates(db)
    cat_counts: dict[str, int] = defaultdict(int)
    cat_252: dict[str, int] = defaultdict(int)
    if agg:
        for fund in db.scalars(select(Quant2Fund).where(
                Quant2Fund.code.in_(list(agg)))).all():
            cat, _ = screener.classify(fund)
            cat_counts[cat] += 1
            if agg[fund.code]["count"] - 1 >= 252:
                cat_252[cat] += 1
    categories = [{"category": c, "funds_with_nav": n,
                   "funds_with_252_samples": cat_252.get(c, 0)}
                  for c, n in sorted(cat_counts.items(),
                                     key=lambda kv: (-kv[1], kv[0]))]
    funds_with_nav = int(row[1] or 0)
    return {
        "total_funds": int(total_funds),
        "funds_with_nav": int(row[1] or 0),
        "funds_without_nav": int(total_funds) - int(row[1] or 0),
        "nav_rows": int(row[0] or 0),
        "first_nav_date": str(row[2]) if row[2] else None,
        "latest_nav_date": str(row[3]) if row[3] else None,
        "available_at_unknown_rows": int(row[4] or 0),
        "available_at_known_rows": int(row[0] or 0) - int(row[4] or 0),
        "accumulated_nav_missing_rows": int(row[5] or 0),
        "sources": sorted(sources),
        "categories": categories,
        "coverage_pct": (round(funds_with_nav / total_funds, 6)
                         if total_funds else None),
        "funds_with_252_samples": sum(cat_252.values()),
    }


def _aggregates(db: Session, code: str | None = None) -> dict[str, dict]:
    # "count" is DISTINCT nav dates: duplicate rows across
    # sources must not inflate sample counts or the >=252
    # statistics. Raw row count is kept separately ("rows")
    # for cache fingerprinting.
    stmt = select(
        Quant2FundNav.fund_code,
        func.count(func.distinct(Quant2FundNav.nav_date)),
        func.min(Quant2FundNav.nav_date), func.max(Quant2FundNav.nav_date),
        func.sum(case((Quant2FundNav.accumulated_nav.is_(None), 1), else_=0)),
        func.sum(case((Quant2FundNav.available_at.is_(None), 1), else_=0)),
        func.count(),
    ).group_by(Quant2FundNav.fund_code)
    if code is not None:
        stmt = stmt.where(Quant2FundNav.fund_code == code)
    return {r[0]: {"count": int(r[1]), "first": r[2], "last": r[3],
                   "acc_missing": int(r[4] or 0),
                   "available_unknown": int(r[5] or 0),
                   "rows": int(r[6])}
            for r in db.execute(stmt).all()}


def _load_series(db: Session, codes: list[str]):
    """Real NAV rows for codes, one row per (fund, date).

    Rows are compact tuples (date, unit_nav, accumulated_nav,
    source): the full pool can exceed a million rows, so per-row
    dicts are avoided. Duplicate dates across sources are
    resolved deterministically (accumulated NAV present first,
    then source name) and counted, never averaged or merged.
    Returns (series_by_code, duplicate_dates_dropped_by_code).
    """
    if not codes:
        return {}, {}
    stmt = (select(Quant2FundNav.fund_code, Quant2FundNav.nav_date,
                   Quant2FundNav.unit_nav, Quant2FundNav.accumulated_nav,
                   Quant2FundNav.source)
            .where(Quant2FundNav.fund_code.in_(codes))
            .order_by(Quant2FundNav.fund_code, Quant2FundNav.nav_date,
                      Quant2FundNav.source))
    by_code: dict[str, dict[date, tuple]] = defaultdict(dict)
    dup: dict[str, int] = defaultdict(int)
    for code, nav_date, unit, acc, source in db.execute(stmt).all():
        entry = (nav_date, float(unit),
                 float(acc) if acc is not None else None, source)
        prev = by_code[code].get(nav_date)
        if prev is None:
            by_code[code][nav_date] = entry
        else:
            dup[code] += 1
            if prev[2] is None and acc is not None:
                by_code[code][nav_date] = entry
    series = {code: [by_date[d] for d in sorted(by_date)]
              for code, by_date in by_code.items()}
    return series, dict(dup)


def _basis_values(rows: list[tuple]) -> tuple[list[date], list[float], str]:
    dates = [r[0] for r in rows]
    if rows and all(r[2] is not None and r[2] > 0 for r in rows):
        return dates, [r[2] for r in rows], \
            "accumulated_nav_total_return"
    return dates, [r[1] for r in rows], \
        "WARNING_unit_nav_unadjusted"


def _metrics(fund: Quant2Fund, rows: list[tuple], agg: dict,
             as_of: date, duplicate_dates_dropped: int = 0) -> dict:
    dates, values, basis = _basis_values(rows)
    factors = screener.compute_factors(dates, values, fund)
    category, reliability = screener.classify(fund)
    latest = rows[-1] if rows else None
    return {
        "fund_code": fund.code,
        "name": fund.name,
        "category": category,
        "category_reliability": reliability,
        "fund_type": fund.fund_type,
        "company": fund.company,
        "share_class": fund.share_class,
        "nav_basis": basis,
        "nav_records": agg["count"],
        "samples": max(0, len(rows) - 1),
        "first_nav_date": str(dates[0]) if dates else None,
        "latest_nav_date": str(dates[-1]) if dates else None,
        "latest_unit_nav": latest[1] if latest else None,
        "latest_accumulated_nav": latest[2] if latest else None,
        "stale_days": (as_of - dates[-1]).days if dates else None,
        # A latest NAV dated after as_of is a data-quality defect,
        # never "extra fresh": flagged here, failed by the stale
        # filter and rejected by allocation below.
        "latest_nav_in_future": bool(dates and dates[-1] > as_of),
        "available_at": "UNKNOWN",
        "available_at_unknown_rows": agg["available_unknown"],
        "pit_qualified": False,
        "duplicate_dates_dropped": duplicate_dates_dropped,
        "return_1m": factors.get("return_1m"),
        "return_3m": factors.get("return_3m"),
        "return_6m": factors.get("return_6m"),
        "return_1y": factors.get("return_1y"),
        "return_3y": factors.get("return_3y"),
        "annualized_return": factors.get("annualized_return"),
        "annualized_volatility": factors.get("annualized_volatility"),
        "max_drawdown": factors.get("max_drawdown"),
        "sharpe_descriptive": factors.get("sharpe"),
        "sortino_descriptive": factors.get("sortino"),
        "calmar_descriptive": factors.get("calmar"),
        "positive_month_ratio": factors.get("positive_month_ratio"),
        "annual_fee_pct": factors.get("annual_fee_pct"),
        "_factors": factors,
    }


def _percentile(sorted_vals: list[float], v: float) -> float:
    if len(sorted_vals) == 1:
        return 50.0
    below = bisect.bisect_left(sorted_vals, v)
    equal = bisect.bisect_right(sorted_vals, v) - below
    return 100.0 * (below + 0.5 * equal) / len(sorted_vals)


def _score_pool(items: list[dict]) -> None:
    """Experimental peer-percentile score, in place.

    Peer scope is the fund's category when it has >=5 members in
    the pool, otherwise the whole pool; scope and peer count are
    reported per fund so a thin category never looks precise.
    """
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for it in items:
        by_cat[it["category"]].append(it)
    # Precompute sorted factor values once per scope: rebuilding
    # them per fund made scoring O(n^2 log n) in pool size.
    def scope_vals(peers):
        # Thin-sample funds never enter the peer distribution:
        # with min_samples=0 a 2-row fund would otherwise bend
        # every percentile while scoring on fee alone.
        return {key: sorted(
                    p["_factors"][key] * direction for p in peers
                    if p["_factors"].get(key) is not None
                    and p["samples"] >= 60)
                for key, _w, direction in SCORE_FACTORS}
    # Category scope requires >=5 DISTRIBUTION-ELIGIBLE peers
    # (samples>=60), and score_peer_count reports that eligible
    # count -- not raw category membership, which overstated
    # the distribution behind the percentile.
    eligible_by_cat = {
        c: [p for p in peers if p["samples"] >= 60]
        for c, peers in by_cat.items()}
    cat_vals = {c: scope_vals(peers)
                for c, peers in eligible_by_cat.items()
                if len(peers) >= 5}
    all_eligible = [p for p in items if p["samples"] >= 60]
    all_vals = scope_vals(items)
    for it in items:
        peers = eligible_by_cat[it["category"]]
        scope = "category"
        if len(peers) < 5:
            peers, scope = all_eligible, "all_pool"
        vals_by_key = (cat_vals[it["category"]] if scope == "category"
                       else all_vals)
        it["score_peer_scope"] = scope
        it["score_peer_count"] = len(peers)
        parts, used = [], []
        for key, weight, direction in SCORE_FACTORS:
            vals = vals_by_key[key]
            v = it["_factors"].get(key)
            if not vals or v is None:
                continue
            parts.append((_percentile(vals, v * direction), weight))
            used.append(key)
        total_w = sum(w for _, w in parts)
        # Score gate: renormalising over whichever factors happen
        # to exist let a thin fund score high on fee alone. A
        # score needs >=60 samples and >=3 factors, else null
        # with the reason named (never zero-filled).
        if it["samples"] < 60 or len(used) < 3:
            it["experimental_score"] = None
            it["score_unavailable_reason"] = (
                "insufficient_samples_or_factors_for_score")
        else:
            it["experimental_score"] = (
                round(sum(s * w for s, w in parts) / total_w, 2)
                if total_w else None)
            it["score_unavailable_reason"] = (
                None if total_w else "no_score_factors_available")
        it["score_factors_used"] = used
        it["score_label"] = LABEL
        it["score_version"] = SCORE_VERSION


# Per-fund descriptive-metrics cache (process-local). Keyed by
# the fund's NAV fingerprint (row count / first / last date /
# accumulated-missing / available-unknown counts): any sync that
# adds or removes rows changes the key and recomputes. A same-
# shape in-place value correction would not change the key, so
# entries also expire after _METRICS_CACHE_TTL_SECONDS. This is
# a descriptive-layer latency guard, never a data store: cold
# restart recomputes from real rows, and stale_days /
# latest_nav_in_future are always recomputed for as_of.
_METRICS_CACHE: dict[tuple, tuple[float, dict]] = {}
_METRICS_CACHE_LOCK = threading.Lock()
_METRICS_CACHE_TTL_SECONDS = 3600.0
_METRICS_CACHE_MAX = 20000


def _metrics_for_selected(db, selected, agg, as_of):
    now = time.monotonic()
    items_by_code: dict[str, dict] = {}
    misses: list[Quant2Fund] = []
    with _METRICS_CACHE_LOCK:
        for fund in selected:
            a = agg[fund.code]
            key = (fund.code, a["count"], a["rows"], a["first"],
                   a["last"], a["acc_missing"],
                   a["available_unknown"],
                   fund.name, fund.fund_type, fund.company,
                   fund.share_class,
                   str(fund.management_fee_pct),
                   str(fund.custody_fee_pct))
            hit = _METRICS_CACHE.get(key)
            if hit and now - hit[0] < _METRICS_CACHE_TTL_SECONDS:
                items_by_code[fund.code] = copy.deepcopy(hit[1])
            else:
                misses.append(fund)
    if misses:
        series, dup = _load_series(db, [f.code for f in misses])
        fresh = {}
        for fund in misses:
            rows = series.get(fund.code, [])
            if not rows:
                continue
            item = _metrics(fund, rows, agg[fund.code], as_of,
                            dup.get(fund.code, 0))
            fresh[fund.code] = item
            items_by_code[fund.code] = copy.deepcopy(item)
        with _METRICS_CACHE_LOCK:
            if len(_METRICS_CACHE) > _METRICS_CACHE_MAX:
                _METRICS_CACHE.clear()
            for fund in misses:
                if fund.code not in fresh:
                    continue
                a = agg[fund.code]
                key = (fund.code, a["count"], a["rows"],
                       a["first"], a["last"], a["acc_missing"],
                       a["available_unknown"],
                       fund.name, fund.fund_type, fund.company,
                       fund.share_class,
                       str(fund.management_fee_pct),
                       str(fund.custody_fee_pct))
                _METRICS_CACHE[key] = (now, fresh[fund.code])
    items = []
    for fund in selected:
        item = items_by_code.get(fund.code)
        if item is None:
            continue
        # as_of-dependent fields are never served from cache.
        last = agg[fund.code]["last"]
        item["stale_days"] = (as_of - last).days if last else None
        item["latest_nav_in_future"] = bool(last and last > as_of)
        items.append(item)
    return items

def _pool(db: Session, *, category: str = "", q: str = "",
          min_samples: int = 60, as_of: date | None = None,
          fund_codes: list[str] | None = None) -> tuple[list[dict], dict]:
    """Descriptive metrics for every fund passing the filters.

    Returns (items, accounting). Funds without NAV / below the
    sample floor are counted in accounting, never scored.
    """
    as_of = as_of or date.today()
    agg = _aggregates(db)
    funds = db.scalars(select(Quant2Fund)).all()
    accounting = {"total_funds": len(funds), "no_nav": 0,
                  "below_min_samples": 0, "filtered_out": 0,
                  "missing_requested_codes": [],
                  "excluded_requested": []}
    wanted = set(fund_codes) if fund_codes else None
    # Scoring basis is the whole eligible pool (has NAV, meets
    # min_samples), never the narrowed view: searching one fund
    # used to re-base its score to ~50 and basket allocation
    # weights used scores inconsistent with the screening page.
    # Category/q/basket selection happens AFTER scoring.
    eligible: list[Quant2Fund] = []
    for fund in funds:
        a = agg.get(fund.code)
        in_scope = wanted is None or fund.code in wanted
        if a is None or a["count"] == 0:
            if in_scope:
                accounting["no_nav"] += 1
                if wanted is not None:
                    accounting["excluded_requested"].append(
                        {"fund_code": fund.code,
                         "reason": "no_stored_nav"})
            continue
        if a["count"] - 1 < min_samples:
            if in_scope:
                accounting["below_min_samples"] += 1
                if wanted is not None:
                    accounting["excluded_requested"].append(
                        {"fund_code": fund.code,
                         "reason": "below_min_samples",
                         "samples": a["count"] - 1,
                         "min_samples": min_samples})
            continue
        eligible.append(fund)
    if wanted is not None:
        known = {f.code for f in funds}
        accounting["missing_requested_codes"] = sorted(wanted - known)
    if len(eligible) > MAX_COMPUTE_POOL:
        raise ValueError(
            f"compute_pool_too_large:{len(eligible)}>{MAX_COMPUTE_POOL}; "
            "raise min_samples")
    scored = _metrics_for_selected(db, eligible, agg, as_of)
    _score_pool(scored)
    items = []
    for it in scored:
        if wanted is not None and it["fund_code"] not in wanted:
            continue
        if category and it["category"] != category:
            accounting["filtered_out"] += 1
            continue
        if q and q not in it["fund_code"] and q not in (it["name"] or ""):
            accounting["filtered_out"] += 1
            continue
        items.append(it)
    accounting["pool_size"] = len(items)
    accounting["eligible_pool_size"] = len(scored)
    accounting["score_pool_size"] = len(scored)
    accounting["score_basis"] = (
        f"eligible_pool_min_samples_{min_samples}")
    return items, accounting


def _public(item: dict) -> dict:
    return {k: _round(v) if isinstance(v, float) else v
            for k, v in item.items() if not k.startswith("_")}


_SORT_KEYS = {
    "score": ("experimental_score", True),
    "return_1y": ("return_1y", True),
    "return_3m": ("return_3m", True),
    "annualized_return": ("annualized_return", True),
    "volatility": ("annualized_volatility", False),
    "max_drawdown": ("max_drawdown", True),
    "sharpe": ("sharpe_descriptive", True),
    "fee": ("annual_fee_pct", False),
    "stale": ("stale_days", False),
    "samples": ("samples", True),
}


def _metric_filter(items: list[dict], *, min_score=None,
                   max_volatility=None, max_drawdown=None,
                   min_return_1y=None, max_fee_pct=None,
                   max_stale_days=None) -> list[dict]:
    """Descriptive metric filters applied AFTER peer scoring, so
    narrowing the view never re-bases the experimental score.
    A missing metric fails its filter (never treated as passing)."""
    def ok(it):
        if min_score is not None and not (
                it["experimental_score"] is not None
                and it["experimental_score"] >= min_score):
            return False
        if max_volatility is not None and not (
                it["annualized_volatility"] is not None
                and it["annualized_volatility"] <= max_volatility):
            return False
        if max_drawdown is not None and not (
                it["max_drawdown"] is not None
                and abs(it["max_drawdown"]) <= max_drawdown):
            return False
        if min_return_1y is not None and not (
                it["return_1y"] is not None
                and it["return_1y"] >= min_return_1y):
            return False
        if max_fee_pct is not None and not (
                it["annual_fee_pct"] is not None
                and it["annual_fee_pct"] <= max_fee_pct):
            return False
        if max_stale_days is not None and not (
                it["stale_days"] is not None
                and 0 <= it["stale_days"] <= max_stale_days):
            return False
        return True
    return [it for it in items if ok(it)]


def screening(db: Session, *, category: str = "", q: str = "",
              min_samples: int = 60, sort: str = "score",
              limit: int = 50, offset: int = 0,
              as_of: date | None = None, min_score=None,
              max_volatility=None, max_drawdown=None,
              min_return_1y=None, max_fee_pct=None,
              max_stale_days=None) -> dict:
    items, accounting = _pool(db, category=category, q=q,
                              min_samples=min_samples, as_of=as_of)
    before = len(items)
    items = _metric_filter(
        items, min_score=min_score, max_volatility=max_volatility,
        max_drawdown=max_drawdown, min_return_1y=min_return_1y,
        max_fee_pct=max_fee_pct, max_stale_days=max_stale_days)
    accounting["metric_filtered_out"] = before - len(items)
    accounting["filters_applied"] = {
        k: v for k, v in {
            "min_score": min_score, "max_volatility": max_volatility,
            "max_drawdown": max_drawdown,
            "min_return_1y": min_return_1y,
            "max_fee_pct": max_fee_pct,
            "max_stale_days": max_stale_days}.items() if v is not None}
    key, desc = _SORT_KEYS.get(sort, _SORT_KEYS["score"])
    items.sort(key=lambda it: (it.get(key) is None,
                               -(it.get(key) or 0) if desc
                               else (it.get(key) or 0),
                               it["fund_code"]))
    page = items[offset:offset + limit]
    return {
        "status": "OK" if items else "EMPTY",
        "label": LABEL, "score_version": SCORE_VERSION,
        "total": len(items), "limit": limit, "offset": offset,
        "has_more": offset + limit < len(items),
        "page": offset // limit + 1 if limit else 1,
        "pages": (len(items) + limit - 1) // limit if limit else 0,
        "items": [_public(it) for it in page],
        "accounting": accounting,
        "coverage": coverage(db),
        "note": NOTE,
    }


def fund_detail(db: Session, code: str, *, series_limit: int = 500,
                as_of: date | None = None) -> dict | None:
    fund = db.get(Quant2Fund, code)
    if fund is None:
        return None
    agg = _aggregates(db, code).get(code)
    if agg is None or agg["count"] == 0:
        cat, reliability = screener.classify(fund)
        return {"status": "NO_NAV_DATA", "fund_code": code,
                "name": fund.name, "category": cat,
                "category_reliability": reliability,
                "nav_records": 0, "series": [], "chart": [],
                "chart_total_points": 0, "label": LABEL,
                "available_at": "UNKNOWN", "pit_qualified": False,
                "note": NOTE}
    series, dup = _load_series(db, [code])
    rows = series.get(code, [])
    item = _metrics(fund, rows, agg, as_of or date.today(),
                    dup.get(code, 0))
    item.pop("_factors", None)
    tail = rows[-series_limit:] if series_limit > 0 else []
    chart, chart_total, step = _chart_payload(rows)
    return {
        "status": "OK", "label": LABEL, **_public(item),
        "series": [{"date": str(r[0]), "unit_nav": r[1],
                    "accumulated_nav": r[2],
                    "source": r[3]} for r in tail],
        "series_total": len(rows), "series_returned": len(tail),
        "chart": chart, "chart_total_points": chart_total,
        "chart_downsample_step": step,
        "note": NOTE,
    }


def _chart_payload(rows: list[tuple]):
    """Full-history basis value + running drawdown, downsampled
    to <=750 points (last point always kept) so the UI can draw
    NAV/drawdown without shipping every row. The downsampling
    step is returned and disclosed, never hidden."""
    dates, values, _basis = _basis_values(rows)
    peak, chart_all = None, []
    for d, v in zip(dates, values):
        peak = v if peak is None else max(peak, v)
        chart_all.append({"date": str(d), "value": round(v, 6),
                          "drawdown": round(v / peak - 1.0, 6)
                          if peak else None})
    step = max(1, (len(chart_all) + 749) // 750)
    chart = chart_all[::step]
    if chart_all and chart[-1] is not chart_all[-1]:
        chart.append(chart_all[-1])
    return chart, len(chart_all), step


# --- Single-fund on-demand viewing (data on demand) -------------------
# Owner simplified route 2026-12-28: a fund not yet in the stored
# NAV pool can be viewed descriptively from ONE explicit click.
# The fetch itself lives in the route (provider call); everything
# here is pure in-memory arithmetic over the returned records.
# Nothing is written to quant2_fund_nav or any business table, the
# fund is never scored (peer-percentile needs a peer pool a single
# on-demand fund does not have), never enters allocation /
# simulation / basket, and available_at stays UNKNOWN: fetched_at
# is only the server observation moment, never a disclosure time.
ONDEMAND_SOURCE = "akshare_fund_open_fund_info_em_ondemand"
ONDEMAND_NOTE = (
    "On-demand single-fund descriptive view fetched in memory "
    "via the existing AKShare NAV path; NOT stored in the "
    "database and not part of the stored NAV pool. "
    "EXPERIMENTAL / UNVERIFIED: not a formal research result, "
    "not a return prediction, not investment advice, and no "
    "experimental score is given (single fund, no peer pool). "
    "available_at is UNKNOWN (disclosure time not provided); "
    "fetched_at is only the server observation moment. Results "
    "are not PIT-qualified and FORMAL_RESEARCH remains BLOCKED.")


def ondemand_detail(fund: Quant2Fund, records, *,
                    series_limit: int = 500,
                    as_of: date | None = None,
                    fetched_at: datetime | None = None) -> dict:
    """Descriptive metrics + chart over in-memory NavRecords.

    Duplicate dates resolve deterministically (accumulated NAV
    present wins) and are counted; non-positive unit NAV rows are
    dropped and counted, never repaired. Fewer than 2 usable
    points is an honest INSUFFICIENT_SAMPLE with null metrics,
    never a fabricated zero drawdown/return.
    """
    by_date: dict[date, tuple] = {}
    duplicates = invalid = 0
    for rec in records:
        unit = float(rec.unit_nav) if rec.unit_nav is not None else None
        if unit is None or not math.isfinite(unit) or unit <= 0:
            invalid += 1
            continue
        acc = (float(rec.accumulated_nav)
               if rec.accumulated_nav is not None else None)
        if acc is not None and (not math.isfinite(acc) or acc <= 0):
            acc = None
        entry = (rec.nav_date, unit, acc, ONDEMAND_SOURCE)
        prev = by_date.get(rec.nav_date)
        if prev is None:
            by_date[rec.nav_date] = entry
        else:
            duplicates += 1
            if prev[2] is None and acc is not None:
                by_date[rec.nav_date] = entry
    rows = [by_date[d] for d in sorted(by_date)]
    agg = {"count": len(rows),
           "available_unknown": len(rows)}
    item = _metrics(fund, rows, agg, as_of or date.today(), duplicates)
    item.pop("_factors", None)
    if len(rows) < 2:
        for key in ("return_1m", "return_3m", "return_6m",
                    "return_1y", "return_3y", "annualized_return",
                    "annualized_volatility", "max_drawdown",
                    "sharpe_descriptive", "sortino_descriptive",
                    "calmar_descriptive", "positive_month_ratio"):
            item[key] = None
    tail = rows[-series_limit:] if series_limit > 0 else []
    chart, chart_total, step = _chart_payload(rows)
    return {
        "status": "OK" if len(rows) >= 2 else "INSUFFICIENT_SAMPLE",
        "label": LABEL, **_public(item),
        "experimental_score": None,
        "score_label": LABEL,
        "score_unavailable_reason":
            "single_fund_no_peer_pool_ondemand_not_scored",
        "stored": False,
        "persistence": "not_stored_memory_only",
        "source": ONDEMAND_SOURCE,
        "fetched_at": fetched_at.isoformat() if fetched_at else None,
        "invalid_rows_dropped": invalid,
        "series": [{"date": str(r[0]), "unit_nav": r[1],
                    "accumulated_nav": r[2],
                    "source": r[3]} for r in tail],
        "series_total": len(rows), "series_returned": len(tail),
        "chart": chart, "chart_total_points": chart_total,
        "chart_downsample_step": step,
        "note": ONDEMAND_NOTE,
    }


class OnDemandLimiter:
    """Process-local guard for the interactive fetch path.

    One fetch at a time (busy callers get an honest refusal, no
    queue), a minimum interval between fetch starts, and a daily
    cap per Asia/Shanghai calendar day. State is in memory only:
    a restart resets the counters, so this is an upstream-
    politeness guard, never an audit record. The deployed api is
    a single uvicorn worker; if that ever changes this limiter
    must move to shared state (which would need its own owner
    approval, as it implies persistence).
    """

    def __init__(self, *, min_interval_seconds: float = 10.0,
                 daily_cap: int = 50, clock=time.monotonic,
                 today=None):
        self.min_interval_seconds = min_interval_seconds
        self.daily_cap = daily_cap
        self._clock = clock
        self._today = today or (
            lambda: datetime.now(ZoneInfo("Asia/Shanghai")).date())
        self._lock = threading.Lock()
        self._last_start: float | None = None
        self._day: date | None = None
        self._day_count = 0

    def acquire(self):
        """(ok, reason, retry_after_seconds). On ok the caller
        MUST call release() when the fetch finishes."""
        if not self._lock.acquire(blocking=False):
            return False, "ondemand_fetch_in_progress", None
        now = self._clock()
        today = self._today()
        if self._day != today:
            self._day, self._day_count = today, 0
        if self._day_count >= self.daily_cap:
            self._lock.release()
            return False, "ondemand_daily_cap_reached", None
        if self._last_start is not None:
            wait = self.min_interval_seconds - (now - self._last_start)
            if wait > 0:
                self._lock.release()
                return False, "ondemand_cooldown", round(wait, 1)
        self._last_start = now
        self._day_count += 1
        return True, None, None

    def release(self):
        self._lock.release()


def _distribute(selected: list[dict], investable: float, min_w: float,
                max_w: float, category_cap: float) -> dict | None:
    """Score-appetite water-filling with per-fund/category caps."""
    weights = {it["fund_code"]: min_w for it in selected}
    cat_used: dict[str, float] = defaultdict(float)
    for it in selected:
        cat_used[it["category"]] += min_w
        if cat_used[it["category"]] > category_cap + 1e-9:
            return None
    remaining = investable - min_w * len(selected)
    if remaining < -1e-9:
        return None
    base = min(it["experimental_score"] for it in selected)
    appetite = {it["fund_code"]: (it["experimental_score"] - base) + 1.0
                for it in selected}
    active = list(selected)
    while remaining > 1e-12 and active:
        total_app = sum(appetite[it["fund_code"]] for it in active)
        # Shares are computed from the round-start remainder:
        # using the shrinking remainder inside the loop gave
        # earlier funds systematically larger weights than
        # later equal-score funds (pure ordering bias).
        round_remaining = remaining
        progressed = False
        for it in list(active):
            share = round_remaining * appetite[it["fund_code"]] \
                / total_app
            room = min(max_w - weights[it["fund_code"]],
                       category_cap - cat_used[it["category"]])
            add = min(share, max(room, 0.0))
            if add > 1e-15:
                weights[it["fund_code"]] += add
                cat_used[it["category"]] += add
                remaining -= add
                progressed = True
            if room <= 1e-12:
                active.remove(it)
        if not progressed:
            break
    return weights if remaining <= 1e-9 else None


def allocation(db: Session, *, amount: Decimal, horizon_days: int,
               risk_profile: str, max_funds: int = 10,
               cash_reserve_ratio: float = 0.05, category: str = "",
               fund_codes: list[str] | None = None,
               min_samples: int = 252,
               max_stale_days: int = 30,
               category_cap: float = 0.60,
               as_of: date | None = None) -> dict:
    """Descriptive allocation from real NAV metrics (EXPERIMENTAL).

    Constraints are never relaxed to force a portfolio:
    INFEASIBLE carries reasons. Historical max drawdown is a
    descriptive statistic, not an expected-drawdown forecast.
    """
    base = {"label": LABEL, "score_version": SCORE_VERSION,
            "note": NOTE, "positions": []}
    if risk_profile not in PROFILE_CAPS:
        return {**base, "status": "INFEASIBLE",
                "reasons": ["unknown_risk_profile"]}
    if not isinstance(amount, Decimal) or amount <= 0 \
            or amount > Decimal("100000000000"):
        return {**base, "status": "INVALID_INPUT",
                "reasons": ["amount_out_of_range"]}
    amount = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if amount <= 0:
        return {**base, "status": "INVALID_INPUT",
                "reasons": ["amount_below_one_cent"]}
    base["amount"] = str(amount)
    if not (0 <= cash_reserve_ratio < 1) or max_funds < 1 \
            or not (0 < category_cap <= 1):
        return {**base, "status": "INFEASIBLE",
                "reasons": ["constraint_out_of_range"]}
    items, accounting = _pool(db, category=category,
                              min_samples=min_samples, as_of=as_of,
                              fund_codes=fund_codes)
    dd_limit, max_w = PROFILE_CAPS[risk_profile]
    effective_category_cap = 1.0 if category else category_cap
    min_w = 0.03
    investable = 1.0 - cash_reserve_ratio
    # Explicit basket (user picked the funds): a 2-3 fund basket
    # can never absorb the investable weight under the profile
    # per-fund cap, so allocation was always INFEASIBLE. For an
    # explicit basket only, widen per-fund/category caps to the
    # basket size and disclose it; the historical-drawdown limit
    # is never relaxed. Auto allocation keeps strict caps.
    explicit_basket = bool(fund_codes)
    base["explicit_basket"] = explicit_basket
    base["per_fund_cap_profile"] = max_w
    rejected = []
    candidates = []
    for it in items:
        if it["experimental_score"] is None:
            rejected.append({"fund_code": it["fund_code"],
                             "reason": "experimental_score_unavailable"})
        elif it["max_drawdown"] is None:
            rejected.append({"fund_code": it["fund_code"],
                             "reason": "max_drawdown_unavailable"})
        elif it.get("latest_nav_in_future"):
            rejected.append({"fund_code": it["fund_code"],
                             "reason": "latest_nav_in_future",
                             "latest_nav_date": it["latest_nav_date"]})
        elif it["stale_days"] is not None \
                and it["stale_days"] > max_stale_days:
            rejected.append({"fund_code": it["fund_code"],
                             "reason": "latest_nav_stale",
                             "stale_days": it["stale_days"]})
        else:
            candidates.append(it)
    candidates.sort(key=lambda it: (-it["experimental_score"],
                                    it["fund_code"]))
    if explicit_basket and candidates:
        max_w = max(max_w, investable / len(candidates))
        effective_category_cap = 1.0
    base["per_fund_cap_effective"] = round(max_w, 6)
    base["category_cap_effective"] = effective_category_cap
    # Widening disclosure covers BOTH caps: an explicit basket
    # also lifts the category cap to 1.0 even when the per-fund
    # cap needed no widening (large basket, one category).
    base["cap_widened_for_explicit_basket"] = bool(
        explicit_basket and (
            max_w > PROFILE_CAPS[risk_profile][1]
            or effective_category_cap > category_cap))
    base["accounting"] = accounting
    base["rejected"] = rejected
    base["candidate_count"] = len(candidates)
    if not candidates:
        return {**base, "status": "INFEASIBLE",
                "reasons": ["no_candidates_with_real_nav_metrics"]}
    selected = candidates[:max_funds]
    rest = candidates[max_funds:]
    weights = None
    swaps = 0
    while selected:
        if len(selected) * min_w > investable + 1e-9:
            selected = selected[:-1]
            continue
        if explicit_basket:
            # Widening follows the CURRENT selection size: after
            # drawdown removals the initial-candidate cap could
            # no longer absorb the investable weight and falsely
            # report INFEASIBLE for a viable smaller basket.
            max_w = max(PROFILE_CAPS[risk_profile][1],
                        investable / len(selected))
            effective_category_cap = 1.0
            base["per_fund_cap_effective"] = round(max_w, 6)
            base["category_cap_effective"] = effective_category_cap
            base["cap_widened_for_explicit_basket"] = bool(
                max_w > PROFILE_CAPS[risk_profile][1]
                or effective_category_cap > category_cap)
        weights = _distribute(selected, investable, min_w, max_w,
                              effective_category_cap)
        if weights is None:
            # Caps cannot absorb: try swapping in a different
            # category, else shrink honestly.
            cats = {it["category"] for it in selected}
            swap = next((c for c in rest if c["category"] not in cats),
                        None)
            swaps += 1
            if swap is not None and len(selected) > 1 and swaps <= 100:
                rest.remove(swap)
                rest.append(selected[-1])
                selected = selected[:-1] + [swap]
                continue
            if len(selected) > 1:
                # Category-concentrated selection: shrink the
                # lowest-score tail and retry instead of a false
                # INFEASIBLE when a smaller subset can absorb.
                selected = selected[:-1]
                continue
            return {**base, "status": "INFEASIBLE",
                    "reasons": ["caps_cannot_absorb_investable_weight"],
                    "not_selected_fund_codes": [
                        it["fund_code"] for it in candidates]}
        wdd = sum(weights[it["fund_code"]] * abs(it["max_drawdown"])
                  for it in selected)
        if wdd <= dd_limit + 1e-9:
            break
        worst = max(selected, key=lambda it: abs(it["max_drawdown"]))
        replacement = next(
            (c for c in rest
             if abs(c["max_drawdown"]) < abs(worst["max_drawdown"])),
            None)
        selected = [it for it in selected if it is not worst]
        if replacement is not None:
            rest.remove(replacement)
            selected.append(replacement)
        elif not selected:
            return {**base, "status": "INFEASIBLE",
                    "reasons": ["historical_drawdown_limit_unachievable"],
                    "weighted_historical_drawdown": round(wdd, 6),
                    "drawdown_limit": dd_limit}
        weights = None
    if not selected or weights is None:
        return {**base, "status": "INFEASIBLE",
                "reasons": ["historical_drawdown_limit_unachievable"]}
    wdd = sum(weights[it["fund_code"]] * abs(it["max_drawdown"])
              for it in selected)
    q = Decimal("0.000001")
    cash_w = Decimal(str(cash_reserve_ratio)).quantize(q)
    dec_w = {c: Decimal(str(w)).quantize(q) for c, w in weights.items()}
    dec_w[max(dec_w, key=lambda k: dec_w[k])] += \
        Decimal(1) - cash_w - sum(dec_w.values())
    cent = Decimal("0.01")
    positions, spent = [], Decimal("0")
    for it in sorted(selected, key=lambda x: -weights[x["fund_code"]]):
        amt = (amount * dec_w[it["fund_code"]]).quantize(
            cent, rounding=ROUND_HALF_UP)
        spent += amt
        positions.append({
            "fund_code": it["fund_code"], "name": it["name"],
            "category": it["category"],
            "weight": float(dec_w[it["fund_code"]]),
            "amount": str(amt),
            "experimental_score": it["experimental_score"],
            "score_label": LABEL,
            "historical_max_drawdown": it["max_drawdown"],
            "annualized_volatility": it["annualized_volatility"],
            "return_1y": it["return_1y"],
            "latest_nav_date": it["latest_nav_date"],
            "latest_unit_nav": it["latest_unit_nav"],
            "nav_basis": it["nav_basis"],
            "available_at": "UNKNOWN", "pit_qualified": False,
        })
    # Cent rounding can overshoot a tiny amount (e.g. 0.02 split
    # three ways rounds to 0.01 x3): pull the excess back from
    # the largest positions so cash never goes negative, and
    # disclose the adjustment instead of hiding it.
    rounding_adjusted = False
    if spent > amount:
        excess = spent - amount
        for pos in sorted(positions,
                          key=lambda p: -Decimal(p["amount"])):
            if excess <= 0:
                break
            cut = min(excess, Decimal(pos["amount"]))
            pos["amount"] = str(Decimal(pos["amount"]) - cut)
            excess -= cut
            spent -= cut
            rounding_adjusted = True
    fees = [it["annual_fee_pct"] for it in selected]
    weighted_fee = (sum(weights[it["fund_code"]] * it["annual_fee_pct"]
                        for it in selected) / 100.0
                    if all(f is not None for f in fees) else None)
    cat_weights: dict[str, float] = defaultdict(float)
    for p in positions:
        cat_weights[p["category"]] += p["weight"]
    return {
        **base, "status": "FEASIBLE_EXPERIMENTAL", "reasons": [],
        "risk_profile": risk_profile, "horizon_days": horizon_days,
        "positions": positions,
        "cash_weight": float(cash_w), "cash_amount": str(amount - spent),
        "weighted_historical_drawdown": round(wdd, 6),
        "drawdown_limit": dd_limit,
        "weighted_annual_fee_rate": (round(weighted_fee, 6)
                                     if weighted_fee is not None else None),
        "category_weights": {k: round(v, 6)
                             for k, v in cat_weights.items()},
        # Basket/auto candidates that did not make the final
        # selection (max_funds cut, min-weight shrink, drawdown
        # swaps) are named, never silently dropped.
        "not_selected_fund_codes": [
            it["fund_code"] for it in candidates
            if it["fund_code"] not in weights],
        "amount_rounding_adjusted": rounding_adjusted,
    }


def _quantile(sorted_vals, q):
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = q * (len(sorted_vals) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    if lo == hi:
        return sorted_vals[int(pos)]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def simulation(db: Session, *, positions: list[dict],
               cash_weight: float = 0.0,
               horizons: tuple[int, ...] = (7, 30, 90, 180, 365),
               n_paths: int = 2000, seed: int = 20261228,
               amount: Decimal | None = None) -> dict:
    """Joint-bootstrap scenarios over real NAV daily returns.

    Whole-date-row resampling preserves cross-fund correlation.
    Management/custody fees are already reflected in NAV and are
    NOT deducted again; subscription/redemption fees and taxes
    are excluded and stated. Scenario distribution only.
    """
    base = {"label": LABEL, "note": NOTE +
            " Historical joint-bootstrap scenario distribution only; "
            "not a return promise. NAV already reflects "
            "management/custody fees; subscription/redemption fees "
            "excluded."}
    rejected, seen, total_w = [], set(), 0.0
    for p in positions:
        code, weight = p.get("fund_code"), p.get("weight")
        if code in seen:
            rejected.append({"fund_code": code, "reason": "duplicate_fund"})
        elif not isinstance(weight, (int, float)) \
                or isinstance(weight, bool) \
                or not math.isfinite(weight) or weight <= 0:
            rejected.append({"fund_code": code,
                             "reason": "weight_must_be_positive"})
        else:
            total_w += weight
        seen.add(code)
    if not positions:
        rejected.append({"fund_code": None, "reason": "no_positions"})
    if rejected:
        return {**base, "status": "INVALID_INPUT", "rejected": rejected,
                "reasons": ["position_rejected"]}
    if not (0 <= cash_weight < 1) \
            or abs(total_w + cash_weight - 1.0) > 1e-6:
        return {**base, "status": "INVALID_INPUT", "rejected": [],
                "reasons": ["weights_plus_cash_must_sum_to_one"]}
    if not (100 <= n_paths <= 20000) or not horizons \
            or any(h <= 0 or h > 3650 for h in horizons):
        return {**base, "status": "INVALID_INPUT", "rejected": [],
                "reasons": ["simulation_parameters_out_of_range"]}
    # Bound total bootstrap work: n_paths x longest horizon is
    # the inner-loop step count. Without this an authenticated
    # caller could pin a worker with 20000 x 3650 steps.
    if n_paths * max(horizons) > 20_000_000:
        return {**base, "status": "INVALID_INPUT", "rejected": [],
                "reasons": ["simulation_work_too_large_"
                            "reduce_paths_or_horizon"]}
    codes = [p["fund_code"] for p in positions]
    series, _dup = _load_series(db, codes)
    missing = [c for c in codes if not series.get(c)]
    if missing:
        return {**base, "status": "INVALID_INPUT",
                "rejected": [{"fund_code": c,
                              "reason": "no_real_nav_rows"}
                             for c in missing],
                "reasons": ["fund_without_real_nav"]}
    # Returns are taken between consecutive COMMON dates (all
    # funds present), never from each fund's own previous row:
    # a fund missing dates (suspension, QDII calendar) would
    # otherwise contribute a multi-day return labelled as one
    # day and misalign the joint bootstrap.
    per_fund, bases = [], {}
    for p in positions:
        dates, values, basis = _basis_values(series[p["fund_code"]])
        bases[p["fund_code"]] = basis
        per_fund.append(dict(zip(dates, values)))
    common_dates = sorted(
        set.intersection(*(set(d) for d in per_fund)))
    weights = [p["weight"] for p in positions]
    common, rows = [], []
    excluded_gap_intervals = 0
    for prev_d, d in zip(common_dates, common_dates[1:]):
        # An interval spanning >7 calendar days (suspension,
        # QDII holiday mismatch) is not a 1-day return: exclude
        # and count it instead of distorting horizon/volatility.
        if (d - prev_d).days > 7:
            excluded_gap_intervals += 1
            continue
        if any(per_fund[i][prev_d] <= 0
               for i in range(len(weights))):
            continue
        common.append(d)
        rows.append(sum(
            weights[i] * (per_fund[i][d] / per_fund[i][prev_d] - 1)
            for i in range(len(weights))))
    feasible = [h for h in sorted(set(horizons))
                if len(common) >= MIN_SIM_COMMON_DAYS
                and len(common) >= h]
    out_h: dict[str, dict] = {}
    for h in sorted(set(horizons)):
        if h not in feasible:
            out_h[str(h)] = {"status": "INSUFFICIENT_SAMPLE",
                             "common_days": len(common),
                             "required_days": max(MIN_SIM_COMMON_DAYS, h)}
    result = {**base, "common_days": len(common),
              "excluded_gap_intervals": excluded_gap_intervals,
              "max_interval_calendar_days": 7,
              "sample_start": str(common[0]) if common else None,
              "sample_end": str(common[-1]) if common else None,
              "nav_bases": bases, "horizons": out_h, "rejected": []}
    if not feasible:
        return {**result, "status": "INSUFFICIENT_SAMPLE",
                "reasons": ["common_sample_below_required_days"]}
    result["status"] = "OK" if len(feasible) == len(set(horizons)) \
        else "PARTIAL"
    result["reasons"] = []
    if len(rows) >= 2:
        result["annualised_volatility"] = round(
            statistics.stdev(rows) * math.sqrt(252), 6)
    rng = random.Random(seed)
    n = len(common)
    snapshots = {h: {"ret": [], "maxdd": []} for h in feasible}
    for _ in range(n_paths):
        wealth = peak = 1.0
        maxdd = 0.0
        for step in range(1, max(feasible) + 1):
            wealth *= 1.0 + rows[rng.randrange(n)]
            peak = max(peak, wealth)
            maxdd = min(maxdd, wealth / peak - 1.0)
            snap = snapshots.get(step)
            if snap is not None:
                snap["ret"].append(wealth - 1.0)
                snap["maxdd"].append(maxdd)
    for h in feasible:
        snap = snapshots[h]
        rets = sorted(snap["ret"])
        quantiles = {f"p{int(q * 100)}": round(_quantile(rets, q), 6)
                     for q in (0.05, 0.25, 0.5, 0.75, 0.95)}
        entry = {
            "status": "OK", "horizon_days": h, "n_paths": n_paths,
            "seed": seed, "return_quantiles": quantiles,
            "mean_return": round(statistics.fmean(snap["ret"]), 6),
            "prob_loss": round(
                sum(1 for v in snap["ret"] if v < 0) / len(snap["ret"]), 6),
            "max_drawdown_quantiles": {
                f"p{int(q * 100)}": round(
                    _quantile(sorted(snap["maxdd"]), q), 6)
                for q in (0.5, 0.9)},
        }
        if amount is not None:
            entry["terminal_amounts"] = {
                k: str((amount * Decimal(str(1.0 + v))).quantize(
                    Decimal("0.01")))
                for k, v in quantiles.items()}
        out_h[str(h)] = entry
    return result


def recommendation(db: Session, *, total_amount: Decimal,
                   risk_profile: str = "balanced",
                   horizon_days: int = 90, max_funds: int = 10,
                   cash_reserve_ratio: float = 0.05,
                   category: str = "") -> dict:
    """Always NO_ACTION (unverified score + non-PIT data).

    The descriptive allocation is attached as a hypothetical
    reference only; it is not a buy/sell suggestion and carries
    no execution path.
    """
    alloc = allocation(db, amount=total_amount,
                       horizon_days=horizon_days,
                       risk_profile=risk_profile, max_funds=max_funds,
                       cash_reserve_ratio=cash_reserve_ratio,
                       category=category)
    reasons = ["experimental_score_unverified",
               "available_at_unknown_not_pit",
               "formal_research_blocked",
               "default_no_action"]
    if alloc["status"] != "FEASIBLE_EXPERIMENTAL":
        reasons.append("descriptive_allocation_infeasible")
    return {
        "status": "NO_ACTION", "label": LABEL, "note": NOTE,
        "reasons": reasons,
        "recommendations": [{
            "fund_code": None, "action": "NO_ACTION",
            "amount": "0",
            "trigger_condition":
                "no_verified_signal_product_layer_descriptive_only",
            "risk_warning": NOTE,
            "requires_confirmation": True,
            "basis": {"reasons": reasons},
        }],
        "hypothetical_allocation": {
            "status": alloc["status"],
            "positions": alloc.get("positions", []),
            "cash_weight": alloc.get("cash_weight"),
            "label": LABEL,
            "is_action_suggestion": False,
        },
    }
