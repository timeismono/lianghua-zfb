"""S03 capital allocation engine (product layer, default off).

Deterministic greedy selection + capped water-filling projection.
No third-party optimiser dependency. This service only computes a
candidate portfolio from caller-supplied scored candidates; it never
places orders, never touches holdings, and refuses to fabricate a
portfolio when constraints conflict (status INFEASIBLE with reasons).

Candidate admission is fail-closed:
- data_grade must be A/B/C (D or unknown is rejected, never upgraded);
- available_at must be timezone-aware and strictly before the cutoff
  (PIT: available_at < cutoff) and not older than max_score_age_days;
- score / drawdown / liquidity must be finite numbers in range.

Weights are fractions of total capital: sum(fund weights) + cash = 1.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from app.config import settings

# Risk profile hard caps: (max weighted drawdown, max single-fund weight).
PROFILE_CAPS = {
    "conservative": (0.08, 0.20),
    "balanced": (0.15, 0.30),
    "aggressive": (0.25, 0.40),
}
ACCEPTED_GRADES = ("A", "B", "C")
EPS = 1e-9


@dataclass(frozen=True)
class AllocationCandidate:
    fund_code: str
    score: float | None
    data_grade: str | None
    available_at: datetime | None
    industry: str | None = None
    expected_drawdown: float | None = None  # positive ratio, e.g. 0.12
    liquidity_score: float | None = None    # 0..1, higher is better
    annual_fee_rate: float | None = None    # e.g. 0.006


@dataclass(frozen=True)
class AllocationRequest:
    amount: Decimal
    horizon_days: int
    risk_profile: str
    cutoff: datetime
    max_drawdown_limit: float | None = None
    max_funds: int = 10
    min_liquidity_score: float | None = None
    industry_cap: float = 0.40
    cash_reserve_ratio: float = 0.05
    fee_budget_rate: float | None = None
    min_weight: float = 0.03
    max_weight: float | None = None
    max_score_age_days: int = 30


@dataclass
class AllocationResult:
    status: str  # FEASIBLE | INFEASIBLE | DISABLED
    reasons: list[str] = field(default_factory=list)
    positions: list[dict] = field(default_factory=list)
    cash_weight: float = 0.0
    cash_amount: Decimal = Decimal("0")
    weighted_drawdown: float | None = None
    weighted_fee_rate: float | None = None
    industry_weights: dict = field(default_factory=dict)
    rejected: list[dict] = field(default_factory=list)
    note: str = ("Descriptive allocation from supplied scores; scores are "
                 "EXPERIMENTAL (S02.2), not a return prediction. "
                 "No order is placed.")


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _validate_request(req: AllocationRequest) -> list[str]:
    r = []
    if not isinstance(req.amount, Decimal) or not req.amount.is_finite() or req.amount <= 0:
        r.append("amount_must_be_positive")
    if req.horizon_days <= 0:
        r.append("horizon_days_must_be_positive")
    if req.risk_profile not in PROFILE_CAPS:
        r.append("unknown_risk_profile")
    if req.cutoff is None or req.cutoff.tzinfo is None:
        r.append("cutoff_must_be_timezone_aware")
    if req.max_funds < 1:
        r.append("max_funds_must_be_at_least_1")
    if not _finite(req.cash_reserve_ratio) or not (0 <= req.cash_reserve_ratio < 1):
        r.append("cash_reserve_ratio_out_of_range")
    if not _finite(req.industry_cap) or not (0 < req.industry_cap <= 1):
        r.append("industry_cap_out_of_range")
    if not _finite(req.min_weight) or req.min_weight <= 0:
        r.append("min_weight_must_be_positive")
    if req.max_weight is not None and (not _finite(req.max_weight)
                                       or req.max_weight < req.min_weight
                                       or req.max_weight > 1):
        r.append("max_weight_out_of_range")
    if req.max_drawdown_limit is not None and (
            not _finite(req.max_drawdown_limit) or req.max_drawdown_limit <= 0):
        r.append("max_drawdown_limit_must_be_positive")
    if req.fee_budget_rate is not None and (
            not _finite(req.fee_budget_rate) or req.fee_budget_rate < 0):
        r.append("fee_budget_rate_out_of_range")
    if req.min_liquidity_score is not None and (
            not _finite(req.min_liquidity_score)
            or not (0 <= req.min_liquidity_score <= 1)):
        r.append("min_liquidity_score_out_of_range")
    if req.max_score_age_days < 0:
        r.append("max_score_age_days_negative")
    return r


def _admit(c: AllocationCandidate, req: AllocationRequest,
           min_liquidity: float) -> str | None:
    """Return rejection reason or None if admitted."""
    if not (isinstance(c.fund_code, str) and len(c.fund_code) == 6
            and c.fund_code.isdigit()):
        return "invalid_fund_code"
    if c.data_grade not in ACCEPTED_GRADES:
        return "data_grade_not_accepted"
    if c.available_at is None or c.available_at.tzinfo is None:
        return "available_at_missing_or_naive"
    if not c.available_at < req.cutoff:
        return "available_at_not_before_cutoff"
    if c.available_at < req.cutoff - timedelta(days=req.max_score_age_days):
        return "score_stale"
    if not _finite(c.score):
        return "score_missing_or_non_finite"
    if not _finite(c.expected_drawdown) or c.expected_drawdown < 0:
        return "expected_drawdown_missing_or_invalid"
    if not _finite(c.liquidity_score) or not (0 <= c.liquidity_score <= 1):
        return "liquidity_score_missing_or_invalid"
    if c.liquidity_score < min_liquidity - EPS:
        return "liquidity_below_threshold"
    if req.industry_cap < 1 and not c.industry:
        return "industry_missing_under_cap"
    if req.fee_budget_rate is not None and (
            not _finite(c.annual_fee_rate) or c.annual_fee_rate < 0):
        return "fee_rate_missing_under_budget"
    return None


def _distribute(selected, investable, min_w, max_w, industry_cap):
    """Water-filling: start at min_w, distribute remainder by score
    (shifted positive) respecting per-fund and per-industry caps.
    Returns weights dict or None if caps cannot absorb investable."""
    weights = {c.fund_code: min_w for c in selected}
    industry_used: dict[str, float] = {}
    for c in selected:
        if c.industry:
            industry_used[c.industry] = industry_used.get(c.industry, 0.0) + min_w
            if industry_used[c.industry] > industry_cap + 1e-9:
                return None
    remaining = investable - min_w * len(selected)
    if remaining < -1e-9:
        return None
    base = min(c.score for c in selected)
    appetite = {c.fund_code: (c.score - base) + 1.0 for c in selected}
    active = list(selected)
    while remaining > 1e-12 and active:
        total_app = sum(appetite[c.fund_code] for c in active)
        progressed = False
        for c in list(active):
            share = remaining * appetite[c.fund_code] / total_app
            room = max_w - weights[c.fund_code]
            if c.industry:
                room = min(room, industry_cap - industry_used.get(c.industry, 0.0))
            add = min(share, max(room, 0.0))
            if add > 1e-15:
                weights[c.fund_code] += add
                if c.industry:
                    industry_used[c.industry] = industry_used.get(c.industry, 0.0) + add
                remaining -= add
                progressed = True
            if room <= 1e-12:
                active.remove(c)
        if not progressed:
            break
    if remaining > 1e-9:
        return None
    return weights


def _weighted(selected, weights, attr):
    return sum(weights[c.fund_code] * getattr(c, attr) for c in selected)


def allocate(req: AllocationRequest,
             candidates: list[AllocationCandidate],
             enabled: bool | None = None) -> AllocationResult:
    if enabled is None:
        enabled = settings.quant2_allocation_enabled
    if not enabled:
        return AllocationResult(status="DISABLED",
                                reasons=["quant2_allocation_enabled_is_off"])
    reasons = _validate_request(req)
    if reasons:
        return AllocationResult(status="INFEASIBLE", reasons=reasons)

    profile_dd, profile_max_w = PROFILE_CAPS[req.risk_profile]
    dd_limit = profile_dd if req.max_drawdown_limit is None else min(
        profile_dd, req.max_drawdown_limit)
    max_w = profile_max_w if req.max_weight is None else min(
        profile_max_w, req.max_weight)
    if max_w < req.min_weight:
        return AllocationResult(status="INFEASIBLE",
                                reasons=["max_weight_below_min_weight"])
    horizon_liquidity = 0.6 if req.horizon_days < 90 else (
        0.4 if req.horizon_days < 365 else 0.2)
    min_liquidity = max(horizon_liquidity, req.min_liquidity_score or 0.0)
    investable = 1.0 - req.cash_reserve_ratio

    rejected, admitted, seen = [], [], set()
    for c in candidates:
        if c.fund_code in seen:
            rejected.append({"fund_code": c.fund_code, "reason": "duplicate_candidate"})
            continue
        seen.add(c.fund_code)
        why = _admit(c, req, min_liquidity)
        if why:
            rejected.append({"fund_code": c.fund_code, "reason": why})
        else:
            admitted.append(c)
    if not admitted:
        return AllocationResult(status="INFEASIBLE",
                                reasons=["no_admissible_candidates"],
                                rejected=rejected)
    admitted.sort(key=lambda c: (-c.score, c.fund_code))

    # Greedy selection bounded by count, min-weight budget, industry room
    # for at least min_weight each, and total cap absorption.
    selected: list[AllocationCandidate] = []
    industry_min: dict[str, float] = {}
    for c in admitted:
        if len(selected) >= req.max_funds:
            break
        if (len(selected) + 1) * req.min_weight > investable + EPS:
            break
        if c.industry and industry_min.get(c.industry, 0.0) + req.min_weight \
                > req.industry_cap + EPS:
            continue
        selected.append(c)
        if c.industry:
            industry_min[c.industry] = industry_min.get(c.industry, 0.0) + req.min_weight

    # Try the greedy set, then drop the worst offender on drawdown/fee
    # violations; never relax a constraint to force output.
    dropped_for_limits = False
    while selected:
        weights = _distribute(selected, investable, req.min_weight,
                              max_w, req.industry_cap)
        if weights is None:
            # Caps cannot absorb investable: need more funds/industries.
            reason = ("drawdown_or_fee_limit_unachievable"
                      if dropped_for_limits
                      else "caps_cannot_absorb_investable_weight")
            return AllocationResult(status="INFEASIBLE", reasons=[reason],
                                    rejected=rejected)
        wdd = _weighted(selected, weights, "expected_drawdown")
        wfee = (_weighted(selected, weights, "annual_fee_rate")
                if req.fee_budget_rate is not None else None)
        dd_bad = wdd > dd_limit + 1e-9
        fee_bad = wfee is not None and wfee > req.fee_budget_rate + 1e-12
        if not dd_bad and not fee_bad:
            return _build_result(req, selected, weights, wdd, wfee, rejected)
        if len(selected) == 1:
            break
        attr = "expected_drawdown" if dd_bad else "annual_fee_rate"
        worst = max(selected, key=lambda c: (getattr(c, attr), c.fund_code))
        # Dropping must keep min-weight feasibility of the remainder.
        selected = [c for c in selected if c is not worst]
        dropped_for_limits = True
    return AllocationResult(
        status="INFEASIBLE",
        reasons=["drawdown_or_fee_limit_unachievable"],
        rejected=rejected)


def _build_result(req, selected, weights, wdd, wfee, rejected):
    # Quantise weights to 1e-6; residual goes to the largest position so
    # sum(fund weights) + cash == 1 exactly at that precision.
    q = Decimal("0.000001")
    cash_w = Decimal(str(req.cash_reserve_ratio)).quantize(q)
    dec_w = {code: Decimal(str(w)).quantize(q) for code, w in weights.items()}
    residual = Decimal(1) - cash_w - sum(dec_w.values())
    largest = max(dec_w, key=lambda k: dec_w[k])
    dec_w[largest] += residual
    cent = Decimal("0.01")
    positions, spent = [], Decimal("0")
    for c in selected:
        amt = (req.amount * dec_w[c.fund_code]).quantize(cent, rounding=ROUND_HALF_UP)
        spent += amt
        positions.append({
            "fund_code": c.fund_code,
            "weight": float(dec_w[c.fund_code]),
            "amount": amt,
            "score": c.score,
            "data_grade": c.data_grade,
            "available_at": c.available_at.isoformat(),
            "industry": c.industry,
        })
    industry_weights: dict[str, float] = {}
    for p in positions:
        if p["industry"]:
            industry_weights[p["industry"]] = round(
                industry_weights.get(p["industry"], 0.0) + p["weight"], 6)
    return AllocationResult(
        status="FEASIBLE",
        positions=positions,
        cash_weight=float(cash_w),
        cash_amount=req.amount - spent,
        weighted_drawdown=round(wdd, 6),
        weighted_fee_rate=(round(wfee, 6) if wfee is not None else None),
        industry_weights=industry_weights,
        rejected=rejected)
