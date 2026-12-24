"""S07 conditional recommendation engine (product layer, default off).

Pure computation: turns an S03 allocation result, an optional S04
simulation result, graded candidate signals and current simulated
holdings into conditional, evidence-carrying recommendations.
It never places orders and exposes no execution path; every
recommendation is marked requires_confirmation=True and only a
human decision outside this service may act on it.

Fail-closed admission, mirroring S03/S04:
- data_grade must be A/B/C (D/unknown never yields a suggestion);
- available_at must be timezone-aware, strictly before cutoff
  (PIT: available_at < cutoff) and not stale;
- a NAV basis (value + date not after cutoff) is required;
- a signal attributed to a model that is unvalidated or carries
  decision weight 0 (Qlib/Chronos today) can never be the basis
  of a suggestion;
- no feasible allocation, or a supplied simulation that is not
  OK/PARTIAL, yields NO_ACTION rather than a forced suggestion.

Scores behind S03 remain EXPERIMENTAL (S02.2); every suggestion
carries that risk warning verbatim in substance.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from app.config import settings
from app.quant2.services.allocation_service import AllocationResult
from app.quant2.services.simulation_service import SimulationResult

ACCEPTED_GRADES = ("A", "B", "C")
ENGINE_VERSION = "s07-recommendation-v1"
RISK_WARNING = ("Conditional research suggestion only, not investment "
                "advice and not an order. Underlying scores are "
                "EXPERIMENTAL (S02.2, no FDR-significant factor); "
                "unvalidated models carry decision weight 0. "
                "NAV at execution will differ (T+1 rules apply).")
NOTE = ("Default is NO_ACTION. Every non-NO_ACTION entry requires "
        "explicit user confirmation; this service has no trading "
        "interface and cannot submit subscription/redemption.")


@dataclass(frozen=True)
class CandidateSignal:
    fund_code: str
    score: float | None
    data_grade: str | None
    available_at: datetime | None
    source: str | None = None
    nav_value: Decimal | None = None
    nav_date: date | None = None
    model_name: str | None = None
    model_version: str | None = None
    model_validated: bool = False
    model_decision_weight: float = 0.0


@dataclass(frozen=True)
class CurrentHolding:
    fund_code: str
    shares: Decimal
    market_value: Decimal


@dataclass(frozen=True)
class RecommendationRequest:
    cutoff: datetime
    total_amount: Decimal
    allocation: AllocationResult | None = None
    simulation: SimulationResult | None = None
    simulation_horizon_days: int = 90
    min_trade_amount: Decimal = Decimal("100")
    rebalance_threshold_ratio: float = 0.02
    validity_days: int = 3
    max_signal_age_days: int = 30
    # Block BUY when simulated p5 max drawdown is worse than this.
    max_simulated_p5_drawdown: float = 0.20


@dataclass
class Recommendation:
    fund_code: str | None
    action: str  # BUY | SELL | HOLD | NO_ACTION
    amount: Decimal = Decimal("0")
    trigger_condition: str = ""
    data_time: str | None = None
    data_source: str | None = None
    nav_basis: dict | None = None
    risk_warning: str = RISK_WARNING
    valid_from: str | None = None
    valid_until: str | None = None
    invalidation_condition: str = ""
    model_version: str = ENGINE_VERSION
    basis: dict = field(default_factory=dict)
    requires_confirmation: bool = True


@dataclass
class RecommendationResult:
    status: str  # OK | NO_ACTION | INVALID_INPUT | DISABLED
    recommendations: list[Recommendation] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    note: str = NOTE


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) \
        and math.isfinite(v)


def _no_action(req, reasons, rejected=None):
    rec = Recommendation(
        fund_code=None, action="NO_ACTION",
        trigger_condition="no_valid_signal_or_precondition_unmet",
        valid_from=req.cutoff.isoformat() if req.cutoff else None,
        valid_until=(req.cutoff + timedelta(days=max(req.validity_days, 0))
                     ).isoformat() if req.cutoff else None,
        invalidation_condition="superseded_by_newer_evaluation",
        basis={"reasons": list(reasons)})
    return RecommendationResult(status="NO_ACTION",
                                recommendations=[rec],
                                reasons=list(reasons),
                                rejected=rejected or [])


def _validate(req) -> list[str]:
    r = []
    if req.cutoff is None or req.cutoff.tzinfo is None:
        r.append("cutoff_must_be_timezone_aware")
    if not isinstance(req.total_amount, Decimal) \
            or not req.total_amount.is_finite() or req.total_amount <= 0:
        r.append("total_amount_must_be_positive")
    if not isinstance(req.min_trade_amount, Decimal) \
            or not req.min_trade_amount.is_finite() \
            or req.min_trade_amount < 0:
        r.append("min_trade_amount_invalid")
    if not _finite(req.rebalance_threshold_ratio) \
            or not (0 <= req.rebalance_threshold_ratio < 1):
        r.append("rebalance_threshold_ratio_out_of_range")
    if req.validity_days <= 0:
        r.append("validity_days_must_be_positive")
    if req.max_signal_age_days < 0:
        r.append("max_signal_age_days_negative")
    if not _finite(req.max_simulated_p5_drawdown) \
            or req.max_simulated_p5_drawdown < 0:
        r.append("max_simulated_p5_drawdown_invalid")
    return r


def _admit(sig: CandidateSignal, req) -> str | None:
    if not (isinstance(sig.fund_code, str) and len(sig.fund_code) == 6
            and sig.fund_code.isdigit()):
        return "invalid_fund_code"
    if sig.data_grade not in ACCEPTED_GRADES:
        return "data_grade_not_accepted"
    if sig.available_at is None or sig.available_at.tzinfo is None:
        return "available_at_missing_or_naive"
    if not sig.available_at < req.cutoff:
        return "available_at_not_before_cutoff"
    if sig.available_at < req.cutoff - timedelta(
            days=req.max_signal_age_days):
        return "signal_stale"
    if not _finite(sig.score):
        return "score_missing_or_non_finite"
    if not sig.source:
        return "source_missing"
    if not isinstance(sig.nav_value, Decimal) \
            or not sig.nav_value.is_finite() or sig.nav_value <= 0 \
            or sig.nav_date is None:
        return "nav_basis_missing_or_invalid"
    if sig.nav_date > req.cutoff.date():
        return "nav_date_after_cutoff"
    if sig.model_name is not None and (
            not sig.model_validated
            or not _finite(sig.model_decision_weight)
            or sig.model_decision_weight <= 0):
        return "unvalidated_model_weight_zero"
    return None


def _simulation_blocks_buy(req) -> str | None:
    sim = req.simulation
    if sim is None:
        return None
    if sim.status not in ("OK", "PARTIAL"):
        return "simulation_not_usable"
    entry = sim.horizons.get(req.simulation_horizon_days) \
        or sim.horizons.get(str(req.simulation_horizon_days))
    if not entry or entry.get("status") != "OK":
        return "simulation_horizon_not_usable"
    p5dd = (entry.get("max_drawdown_quantiles") or {}).get("p5")
    if _finite(p5dd) and p5dd < -req.max_simulated_p5_drawdown:
        return "simulation_downside_beyond_limit"
    return None


def recommend(req: RecommendationRequest,
              candidates: list[CandidateSignal],
              holdings: list[CurrentHolding],
              enabled: bool | None = None) -> RecommendationResult:
    if enabled is None:
        enabled = settings.quant2_recommendation_enabled
    if not enabled:
        return RecommendationResult(
            status="DISABLED",
            reasons=["quant2_recommendation_enabled_is_off"])
    problems = _validate(req)
    if problems:
        return RecommendationResult(status="INVALID_INPUT",
                                    reasons=problems)

    rejected: list[dict] = []
    signals: dict[str, CandidateSignal] = {}
    for sig in candidates:
        if sig.fund_code in signals:
            rejected.append({"fund_code": sig.fund_code,
                             "reason": "duplicate_candidate"})
            continue
        why = _admit(sig, req)
        if why:
            rejected.append({"fund_code": sig.fund_code, "reason": why})
        else:
            signals[sig.fund_code] = sig

    held: dict[str, CurrentHolding] = {}
    for h in holdings:
        if h.fund_code in held or not isinstance(h.market_value, Decimal) \
                or not h.market_value.is_finite() or h.market_value < 0 \
                or not isinstance(h.shares, Decimal) \
                or not h.shares.is_finite() or h.shares < 0:
            rejected.append({"fund_code": h.fund_code,
                             "reason": "holding_invalid_or_duplicate"})
            continue
        held[h.fund_code] = h

    if req.allocation is None or req.allocation.status != "FEASIBLE" \
            or not req.allocation.positions:
        return _no_action(req, ["allocation_not_feasible"], rejected)
    buy_block = _simulation_blocks_buy(req)
    if buy_block == "simulation_not_usable" \
            or buy_block == "simulation_horizon_not_usable":
        return _no_action(req, [buy_block], rejected)

    targets = {p["fund_code"]: p for p in req.allocation.positions}
    cent = Decimal("0.01")
    threshold_amount = req.total_amount * Decimal(
        str(req.rebalance_threshold_ratio))
    recs: list[Recommendation] = []
    valid_from = req.cutoff.isoformat()
    valid_until = (req.cutoff + timedelta(days=req.validity_days)).isoformat()

    for code in sorted(set(targets) | set(held)):
        sig = signals.get(code)
        if sig is None:
            # No admissible signal: never suggest trading this fund
            # on D-grade/stale/future/model-weight-0 evidence.
            if (code in held or code in targets) and not any(
                    x["fund_code"] == code for x in rejected):
                rejected.append({"fund_code": code,
                                 "reason": "no_admissible_signal"})
            continue
        target_amount = Decimal(str(targets[code]["amount"])) \
            if code in targets else Decimal("0")
        current_amount = held[code].market_value if code in held \
            else Decimal("0")
        delta = (target_amount - current_amount).quantize(
            cent, rounding=ROUND_HALF_UP)
        basis = {
            "score": sig.score,
            "data_grade": sig.data_grade,
            "target_weight": targets[code]["weight"]
            if code in targets else 0.0,
            "target_amount": str(target_amount),
            "current_amount": str(current_amount),
            "delta_amount": str(delta),
            "allocation_status": req.allocation.status,
            "simulation_status": req.simulation.status
            if req.simulation else None,
        }
        common = dict(
            fund_code=code,
            data_time=sig.available_at.isoformat(),
            data_source=sig.source,
            nav_basis={"nav_value": str(sig.nav_value),
                       "nav_date": sig.nav_date.isoformat()},
            valid_from=valid_from, valid_until=valid_until,
            invalidation_condition=(
                "signal_superseded_or_expired; data_grade_downgrade; "
                "allocation_becomes_infeasible; nav_basis_stale"),
            model_version=(f"{sig.model_name}:{sig.model_version}"
                           if sig.model_name else ENGINE_VERSION),
            basis=basis, requires_confirmation=True)
        if abs(delta) < req.min_trade_amount \
                or abs(delta) < threshold_amount:
            if code in held:
                recs.append(Recommendation(
                    action="HOLD", amount=Decimal("0"),
                    trigger_condition="within_rebalance_band",
                    **common))
            continue
        if delta > 0:
            if buy_block:
                recs.append(Recommendation(
                    action="NO_ACTION", amount=Decimal("0"),
                    trigger_condition=buy_block, **common))
                continue
            recs.append(Recommendation(
                action="BUY", amount=delta,
                trigger_condition=(
                    "target_weight_above_current_beyond_band; "
                    "admissible_signal; feasible_allocation"),
                **common))
        else:
            recs.append(Recommendation(
                action="SELL", amount=-delta,
                trigger_condition=(
                    "target_weight_below_current_beyond_band; "
                    "admissible_signal; feasible_allocation"),
                **common))

    actionable = [r for r in recs if r.action in ("BUY", "SELL")]
    if not actionable:
        result = _no_action(req, ["no_actionable_delta"], rejected)
        # Preserve HOLD/NO_ACTION detail alongside the default.
        result.recommendations = recs + result.recommendations \
            if recs else result.recommendations
        return result
    return RecommendationResult(status="OK", recommendations=recs,
                                rejected=rejected)
