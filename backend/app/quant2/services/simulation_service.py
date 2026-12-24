"""S04 return scenario simulation (product layer, default off).

Joint bootstrap: each simulated day resamples one whole historical
date row across ALL funds, preserving cross-fund correlation.
Per-fund independent sampling and summing per-fund medians are
explicitly forbidden by design and not implemented.

Admission is fail-closed, mirroring S03:
- data_grade must be A/B/C (D or unknown rejects the whole run,
  never upgraded, never silently dropped -- weights must not be
  renormalised behind the caller's back);
- available_at must be timezone-aware and strictly before cutoff
  (PIT: available_at < cutoff);
- weights + cash must sum to 1; returns must be finite and > -1.

Sample honesty: only dates present for every fund are used. A
horizon longer than the common sample (or a common sample below
MIN_COMMON_DAYS) yields INSUFFICIENT_SAMPLE for that horizon and
produces no numbers for it. Output is a historical-resampling
scenario distribution, NOT a return promise or prediction.
"""
from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from app.config import settings

ACCEPTED_GRADES = ("A", "B", "C")
DEFAULT_HORIZONS = (7, 30, 90, 180, 365)
MIN_COMMON_DAYS = 60
MIN_PATHS, MAX_PATHS = 100, 20000
QUANTILES = (0.05, 0.25, 0.50, 0.75, 0.95)
SCENARIO_NAMES = ("pessimistic_p5", "conservative_p25", "median_p50",
                  "optimistic_p75", "extreme_p95")
NOTE = ("Historical joint-bootstrap scenario distribution only; "
        "not a return promise, prediction, or investment advice. "
        "Past resampling does not bound future outcomes.")


@dataclass(frozen=True)
class FundReturnSeries:
    fund_code: str
    weight: float
    data_grade: str | None
    available_at: datetime | None
    # (trading_date, daily simple return) pairs; dates must be unique.
    daily_returns: tuple[tuple[date, float], ...]
    annual_fee_rate: float = 0.0


@dataclass(frozen=True)
class SimulationRequest:
    cutoff: datetime
    cash_weight: float = 0.0
    horizons: tuple[int, ...] = DEFAULT_HORIZONS
    n_paths: int = 2000
    seed: int = 20261224
    amount: Decimal | None = None


@dataclass
class SimulationResult:
    status: str  # OK | PARTIAL | INSUFFICIENT_SAMPLE | INVALID_INPUT | DISABLED
    reasons: list[str] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    common_days: int = 0
    sample_start: str | None = None
    sample_end: str | None = None
    annualised_volatility: float | None = None
    horizons: dict = field(default_factory=dict)
    note: str = NOTE


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) \
        and math.isfinite(v)


def _validate(req, series):
    reasons, rejected = [], []
    if req.cutoff is None or req.cutoff.tzinfo is None:
        reasons.append("cutoff_must_be_timezone_aware")
    if not _finite(req.cash_weight) or not (0 <= req.cash_weight < 1):
        reasons.append("cash_weight_out_of_range")
    if not req.horizons or any(not isinstance(h, int) or isinstance(h, bool)
                               or h <= 0 for h in req.horizons):
        reasons.append("horizons_must_be_positive_ints")
    if not isinstance(req.n_paths, int) or isinstance(req.n_paths, bool) \
            or not (MIN_PATHS <= req.n_paths <= MAX_PATHS):
        reasons.append("n_paths_out_of_range")
    if req.amount is not None and (not isinstance(req.amount, Decimal)
                                   or not req.amount.is_finite()
                                   or req.amount <= 0):
        reasons.append("amount_must_be_positive")
    if not series:
        reasons.append("no_fund_series")
        return reasons, rejected
    seen, total_w = set(), 0.0
    for s in series:
        why = None
        if not (isinstance(s.fund_code, str) and len(s.fund_code) == 6
                and s.fund_code.isdigit()):
            why = "invalid_fund_code"
        elif s.fund_code in seen:
            why = "duplicate_fund"
        elif s.data_grade not in ACCEPTED_GRADES:
            why = "data_grade_not_accepted"
        elif s.available_at is None or s.available_at.tzinfo is None:
            why = "available_at_missing_or_naive"
        elif req.cutoff is not None and req.cutoff.tzinfo is not None \
                and not s.available_at < req.cutoff:
            why = "available_at_not_before_cutoff"
        elif not _finite(s.weight) or s.weight <= 0:
            why = "weight_must_be_positive"
        elif not _finite(s.annual_fee_rate) or s.annual_fee_rate < 0:
            why = "annual_fee_rate_invalid"
        elif not s.daily_returns:
            why = "empty_return_series"
        else:
            dates = [d for d, _ in s.daily_returns]
            if len(set(dates)) != len(dates):
                why = "duplicate_return_dates"
            elif any(not _finite(r) or r <= -1 for _, r in s.daily_returns):
                why = "return_non_finite_or_below_minus_one"
        seen.add(s.fund_code)
        if why:
            rejected.append({"fund_code": s.fund_code, "reason": why})
        elif _finite(s.weight):
            total_w += s.weight
    if rejected:
        reasons.append("fund_series_rejected")
    elif _finite(req.cash_weight) \
            and abs(total_w + req.cash_weight - 1.0) > 1e-6:
        reasons.append("weights_plus_cash_must_sum_to_one")
    return reasons, rejected


def _quantile(sorted_vals, q):
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = q * (len(sorted_vals) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    if lo == hi:
        return sorted_vals[int(pos)]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def _summarise(values):
    sv = sorted(values)
    return {f"p{int(q * 100)}": round(_quantile(sv, q), 6)
            for q in QUANTILES}


def simulate(req: SimulationRequest, series: list[FundReturnSeries],
             enabled: bool | None = None) -> SimulationResult:
    if enabled is None:
        enabled = settings.quant2_simulation_enabled
    if not enabled:
        return SimulationResult(
            status="DISABLED",
            reasons=["quant2_simulation_enabled_is_off"])
    reasons, rejected = _validate(req, series)
    if reasons:
        return SimulationResult(status="INVALID_INPUT", reasons=reasons,
                                rejected=rejected)

    # Common-date matrix: rows are dates, columns are funds. Only
    # dates observed for every fund enter; no forward filling.
    per_fund = [dict(s.daily_returns) for s in series]
    common = sorted(set.intersection(*(set(d) for d in per_fund)))
    result = SimulationResult(status="OK", common_days=len(common))
    if common:
        result.sample_start = common[0].isoformat()
        result.sample_end = common[-1].isoformat()
    horizons = sorted(set(req.horizons))
    feasible = [h for h in horizons
                if len(common) >= MIN_COMMON_DAYS and len(common) >= h]
    for h in horizons:
        if h not in feasible:
            result.horizons[h] = {
                "status": "INSUFFICIENT_SAMPLE",
                "common_days": len(common),
                "required_days": max(MIN_COMMON_DAYS, h)}
    if not feasible:
        result.status = "INSUFFICIENT_SAMPLE"
        result.reasons = ["common_sample_below_required_days"]
        return result
    if len(feasible) < len(horizons):
        result.status = "PARTIAL"

    weights = [s.weight for s in series]
    # Net daily factor per fund: fee accrues daily on top of return.
    fee_factor = [1.0 - s.annual_fee_rate / 365.0 for s in series]
    rows_gross, rows_net = [], []
    for d in common:
        gross = net = 0.0
        for i, pf in enumerate(per_fund):
            r = pf[d]
            gross += weights[i] * r
            net += weights[i] * ((1.0 + r) * fee_factor[i] - 1.0)
        rows_gross.append(gross)
        rows_net.append(net)
    if len(rows_net) >= 2:
        result.annualised_volatility = round(
            statistics.stdev(rows_net) * math.sqrt(252), 6)

    # One shared set of paths; snapshot terminal wealth and running
    # max drawdown at each feasible horizon. The same resampled date
    # index applies to every fund (whole-row resampling).
    max_h = max(feasible)
    rng = random.Random(req.seed)
    n = len(common)
    snapshots = {h: {"gross": [], "net": [], "maxdd": []}
                 for h in feasible}
    for _ in range(req.n_paths):
        wealth_g = wealth_n = peak = 1.0
        maxdd = 0.0
        for step in range(1, max_h + 1):
            idx = rng.randrange(n)
            wealth_g *= 1.0 + rows_gross[idx]
            wealth_n *= 1.0 + rows_net[idx]
            if wealth_n > peak:
                peak = wealth_n
            dd = wealth_n / peak - 1.0
            if dd < maxdd:
                maxdd = dd
            snap = snapshots.get(step)
            if snap is not None:
                snap["gross"].append(wealth_g - 1.0)
                snap["net"].append(wealth_n - 1.0)
                snap["maxdd"].append(maxdd)

    for h in feasible:
        snap = snapshots[h]
        net_q = _summarise(snap["net"])
        entry = {
            "status": "OK",
            "horizon_days": h,
            "n_paths": req.n_paths,
            "seed": req.seed,
            "gross_return_quantiles": _summarise(snap["gross"]),
            "net_return_quantiles": net_q,
            "net_mean_return": round(statistics.fmean(snap["net"]), 6),
            "prob_loss_net": round(
                sum(1 for v in snap["net"] if v < 0) / len(snap["net"]), 6),
            "max_drawdown_quantiles": _summarise(snap["maxdd"]),
            "scenarios": [
                {"name": name, "net_return": net_q[f"p{int(q * 100)}"],
                 **({"terminal_amount": str(
                     (req.amount * Decimal(str(
                         1.0 + net_q[f"p{int(q * 100)}"]))).quantize(
                             Decimal("0.01")))}
                    if req.amount is not None else {})}
                for name, q in zip(SCENARIO_NAMES, QUANTILES)],
        }
        result.horizons[h] = entry
    return result
