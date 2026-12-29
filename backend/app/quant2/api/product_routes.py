"""S08 product API layer for S03/S04/S07/S09 under /api/v1/quant2/*.

Master QUANT2_ENABLED=false -> 404 (existing quant2 pattern).
Each feature switch off -> 403 with explicit DISABLED status.
Reads need login; every POST needs login + CSRF. Compute endpoints
persist nothing and place no orders; sim-ledger writes only touch
isolated sim_* tables. Responses carry data time, source, accepted
grades and the formal-research gate state. D-grade inputs are
rejected by the services and passed through, never upgraded.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf
from app.config import settings
from app.database import get_db
from app.models import Quant2Fund, Quant2FundNav, User
from ..services import allocation_service as alloc
from ..services import nav_product_service as navprod
from ..services import recommendation_service as rec
from ..services import research_gate_service as gate
from ..services import sim_ledger_service as sim
from ..services import simulation_service as simul
from ..services import system_acceptance_service as s10
from .data_routes import require_quant2_enabled

router = APIRouter(tags=["quant2-product"],
                   dependencies=[Depends(require_quant2_enabled)])

ACCEPTED_GRADES = ["A", "B", "C"]


def _meta(data_time=None, source="caller_supplied"):
    return {
        "data_time": data_time.isoformat() if isinstance(data_time, datetime)
        else data_time,
        "source": source,
        "accepted_data_grades": ACCEPTED_GRADES,
        "d_grade_policy": "rejected_never_upgraded",
        "model_weights": {"qlib": 0, "chronos": 0},
        "gate": gate.gate_payload(gate.FORMAL_BACKTEST_MODEL),
    }


def _require_switch(enabled: bool, name: str):
    if not enabled:
        raise HTTPException(status_code=403, detail={
            "status": "DISABLED", "switch": name,
            "reason": f"{name}_is_off", **_meta()})


def _nav_meta(db: Session):
    """Provenance for real-NAV product payloads: EXPERIMENTAL,
    available_at UNKNOWN, formal gate BLOCKED, weights 0."""
    latest = db.scalar(select(func.max(Quant2FundNav.nav_date)))
    return {
        "data_time": str(latest) if latest else None,
        "source": "quant2_fund_nav_real_rows",
        "label": navprod.LABEL,
        "score_version": navprod.SCORE_VERSION,
        "available_at": "UNKNOWN",
        "pit_qualified": False,
        "formal_research_eligible": False,
        "not_investment_advice": True,
        "model_weights": {"qlib": 0, "chronos": 0},
        "gate": gate.gate_payload(gate.FORMAL_SCREENING_RANKING_FACTOR),
    }


def _require_nav_switches(db: Session, *switches: tuple[bool, str]):
    for enabled, name in switches:
        if not enabled:
            # Static meta: a disabled switch must not scan the
            # NAV table (or leak data_time, or 500 on DB error
            # instead of answering 403 DISABLED).
            raise HTTPException(status_code=403, detail={
                "status": "DISABLED", "switch": name,
                "reason": f"{name}_is_off",
                "source": "quant2_fund_nav_real_rows",
                "label": navprod.LABEL,
                "available_at": "UNKNOWN", "pit_qualified": False,
                "formal_research_eligible": False,
                "not_investment_advice": True,
                "model_weights": {"qlib": 0, "chronos": 0},
                "gate": gate.gate_payload(
                    gate.FORMAL_SCREENING_RANKING_FACTOR)})


def _product_nav_switch():
    return (settings.quant2_product_nav_enabled,
            "quant2_product_nav_enabled")


@router.get("/quant2/system/acceptance")
def system_acceptance(user: User = Depends(get_current_user)):
    _require_switch(settings.quant2_system_acceptance_enabled,
                    "quant2_system_acceptance_enabled")
    return {**s10.evaluate(), **_meta()}


@router.get("/quant2/product/status")
def product_status(user: User = Depends(get_current_user)):
    return {
        "quant2_enabled": settings.quant2_enabled,
        "switches": {
            "allocation": settings.quant2_allocation_enabled,
            "simulation": settings.quant2_simulation_enabled,
            "recommendation": settings.quant2_recommendation_enabled,
            "sim_ledger": settings.quant2_sim_enabled,
            "product_nav": settings.quant2_product_nav_enabled,
            "product_nav_ondemand":
                settings.quant2_product_nav_ondemand_enabled,
        },
        "pages": {
            "allocation": "IMPLEMENTED", "simulation": "IMPLEMENTED",
            "recommendation": "IMPLEMENTED", "sim_ledger": "IMPLEMENTED",
            "product_nav_screening": "IMPLEMENTED_EXPERIMENTAL",
            "minute_monitor": "BLOCKED_NO_COMPLIANT_SOURCE",
        },
        "label": navprod.LABEL,
        "formal_research_eligible": False,
        "not_investment_advice": True,
        **_meta(),
    }


# --- S03 allocation -------------------------------------------------

class AllocCandidateIn(BaseModel):
    fund_code: str = Field(min_length=6, max_length=6)
    score: float | None = None
    data_grade: str | None = None
    available_at: datetime | None = None
    industry: str | None = None
    expected_drawdown: float | None = None
    liquidity_score: float | None = None
    annual_fee_rate: float | None = None


class AllocIn(BaseModel):
    amount: Decimal = Field(gt=0)
    horizon_days: int = Field(gt=0, le=3650)
    risk_profile: str
    cutoff: datetime
    candidates: list[AllocCandidateIn] = Field(min_length=1, max_length=500)
    max_drawdown_limit: float | None = Field(default=None, ge=0, le=1)
    max_funds: int = Field(default=10, ge=1, le=100)
    min_liquidity_score: float | None = Field(default=None, ge=0)
    industry_cap: float = Field(default=0.40, ge=0, le=1)
    cash_reserve_ratio: float = Field(default=0.05, ge=0, le=1)
    fee_budget_rate: float | None = Field(default=None, ge=0, le=1)
    min_weight: float = Field(default=0.03, ge=0, le=1)
    max_weight: float | None = Field(default=None, ge=0, le=1)
    max_score_age_days: int = Field(default=30, ge=0, le=3650)


@router.post("/quant2/allocation/compute")
def allocation_compute(body: AllocIn, session=Depends(require_csrf)):
    _require_switch(settings.quant2_allocation_enabled,
                    "quant2_allocation_enabled")
    req = alloc.AllocationRequest(
        amount=body.amount, horizon_days=body.horizon_days,
        risk_profile=body.risk_profile, cutoff=body.cutoff,
        max_drawdown_limit=body.max_drawdown_limit,
        max_funds=body.max_funds,
        min_liquidity_score=body.min_liquidity_score,
        industry_cap=body.industry_cap,
        cash_reserve_ratio=body.cash_reserve_ratio,
        fee_budget_rate=body.fee_budget_rate,
        min_weight=body.min_weight, max_weight=body.max_weight,
        max_score_age_days=body.max_score_age_days)
    cands = [alloc.AllocationCandidate(**c.model_dump())
             for c in body.candidates]
    r = alloc.allocate(req, cands)
    return {
        "status": r.status, "reasons": r.reasons,
        "positions": [{**p, "amount": str(p["amount"])}
                      for p in r.positions],
        "cash_weight": r.cash_weight, "cash_amount": str(r.cash_amount),
        "weighted_drawdown": r.weighted_drawdown,
        "weighted_fee_rate": r.weighted_fee_rate,
        "industry_weights": r.industry_weights,
        "rejected": r.rejected, "note": r.note,
        **_meta(body.cutoff),
    }


# --- S04 simulation -------------------------------------------------

class ReturnPointIn(BaseModel):
    date: date
    daily_return: float


class FundSeriesIn(BaseModel):
    fund_code: str = Field(min_length=6, max_length=6)
    weight: float
    data_grade: str | None = None
    available_at: datetime | None = None
    daily_returns: list[ReturnPointIn] = Field(min_length=1, max_length=5000)
    annual_fee_rate: float = 0.0


class SimulIn(BaseModel):
    cutoff: datetime
    series: list[FundSeriesIn] = Field(min_length=1, max_length=100)
    cash_weight: float = 0.0
    horizons: list[int] = Field(default=[7, 30, 90, 180, 365],
                                min_length=1, max_length=10)
    n_paths: int = Field(default=2000, ge=100, le=20000)
    seed: int = 20261224
    amount: Decimal | None = Field(default=None, gt=0)


@router.post("/quant2/simulation/compute")
def simulation_compute(body: SimulIn, session=Depends(require_csrf)):
    _require_switch(settings.quant2_simulation_enabled,
                    "quant2_simulation_enabled")
    req = simul.SimulationRequest(
        cutoff=body.cutoff, cash_weight=body.cash_weight,
        horizons=tuple(body.horizons), n_paths=body.n_paths,
        seed=body.seed, amount=body.amount)
    series = [simul.FundReturnSeries(
        fund_code=s.fund_code, weight=s.weight, data_grade=s.data_grade,
        available_at=s.available_at,
        daily_returns=tuple((p.date, p.daily_return)
                            for p in s.daily_returns),
        annual_fee_rate=s.annual_fee_rate) for s in body.series]
    r = simul.simulate(req, series)
    return {
        "status": r.status, "reasons": r.reasons, "rejected": r.rejected,
        "common_days": r.common_days, "sample_start": r.sample_start,
        "sample_end": r.sample_end,
        "annualised_volatility": r.annualised_volatility,
        "horizons": {str(k): v for k, v in r.horizons.items()},
        "note": r.note, **_meta(body.cutoff),
    }


# --- S07 recommendation ---------------------------------------------

class SignalIn(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    fund_code: str = Field(min_length=6, max_length=6)
    score: float | None = None
    data_grade: str | None = None
    available_at: datetime | None = None
    source: str | None = None
    nav_value: Decimal | None = None
    nav_date: date | None = None
    model_name: str | None = None
    model_version: str | None = None
    model_validated: bool = False
    model_decision_weight: float = 0.0


class HoldingIn(BaseModel):
    fund_code: str = Field(min_length=6, max_length=6)
    shares: Decimal = Field(ge=0)
    market_value: Decimal = Field(ge=0)


class AllocPositionIn(BaseModel):
    fund_code: str = Field(min_length=6, max_length=6)
    weight: float
    amount: Decimal


class RecIn(BaseModel):
    cutoff: datetime
    total_amount: Decimal = Field(gt=0)
    candidates: list[SignalIn] = Field(default_factory=list, max_length=500)
    holdings: list[HoldingIn] = Field(default_factory=list, max_length=500)
    allocation_status: str | None = None
    allocation_positions: list[AllocPositionIn] = Field(
        default_factory=list, max_length=100)
    simulation_status: str | None = None
    simulation_horizon_days: int = Field(default=90, gt=0, le=3650)
    min_trade_amount: Decimal = Field(default=Decimal("100"), ge=0)
    rebalance_threshold_ratio: float = 0.02
    validity_days: int = Field(default=3, ge=0, le=365)
    max_signal_age_days: int = Field(default=30, ge=0, le=3650)


@router.post("/quant2/recommendation/compute")
def recommendation_compute(body: RecIn, session=Depends(require_csrf)):
    _require_switch(settings.quant2_recommendation_enabled,
                    "quant2_recommendation_enabled")
    allocation = None
    if body.allocation_status is not None:
        allocation = alloc.AllocationResult(
            status=body.allocation_status,
            positions=[{"fund_code": p.fund_code, "weight": p.weight,
                        "amount": p.amount}
                       for p in body.allocation_positions])
    simulation = None
    if body.simulation_status is not None:
        simulation = simul.SimulationResult(status=body.simulation_status)
    req = rec.RecommendationRequest(
        cutoff=body.cutoff, total_amount=body.total_amount,
        allocation=allocation, simulation=simulation,
        simulation_horizon_days=body.simulation_horizon_days,
        min_trade_amount=body.min_trade_amount,
        rebalance_threshold_ratio=body.rebalance_threshold_ratio,
        validity_days=body.validity_days,
        max_signal_age_days=body.max_signal_age_days)
    r = rec.recommend(
        req,
        [rec.CandidateSignal(**c.model_dump()) for c in body.candidates],
        [rec.CurrentHolding(**h.model_dump()) for h in body.holdings])
    return {
        "status": r.status, "reasons": r.reasons, "rejected": r.rejected,
        "recommendations": [{
            "fund_code": x.fund_code, "action": x.action,
            "amount": str(x.amount),
            "trigger_condition": x.trigger_condition,
            "data_time": x.data_time, "data_source": x.data_source,
            "nav_basis": x.nav_basis, "risk_warning": x.risk_warning,
            "valid_from": x.valid_from, "valid_until": x.valid_until,
            "invalidation_condition": x.invalidation_condition,
            "model_version": x.model_version, "basis": x.basis,
            "requires_confirmation": x.requires_confirmation,
        } for x in r.recommendations],
        "note": r.note, **_meta(body.cutoff),
    }


# --- S09 sim ledger ---------------------------------------------------
# sim_accounts.owner_user_id (0029) binds every account to its
# creator; cross-user access returns 404 (existence never leaks).

class SimAccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    initial_cash_cny: Decimal = Field(gt=0)


class SimSubscribeIn(BaseModel):
    fund_code: str = Field(min_length=6, max_length=6)
    amount_cny: Decimal = Field(gt=0)
    submitted_at: datetime
    fee_rate: Decimal = Field(default=Decimal("0"), ge=0, lt=1)


class SimRedeemIn(BaseModel):
    fund_code: str = Field(min_length=6, max_length=6)
    shares: Decimal = Field(gt=0)
    submitted_at: datetime
    fee_rate: Decimal = Field(default=Decimal("0"), ge=0, lt=1)
    cash_lag_trading_days: int | None = Field(default=None, ge=0, le=60)


class SimNavIn(BaseModel):
    fund_code: str = Field(min_length=6, max_length=6)
    nav_date: date
    nav: Decimal = Field(gt=0)


class SimConfirmIn(BaseModel):
    as_of: date
    navs: list[SimNavIn] = Field(min_length=1, max_length=500)


class SimSettleIn(BaseModel):
    as_of: date


def _sim_guard(fn):
    try:
        return fn()
    except sim.SimAccountNotFoundError:
        raise HTTPException(status_code=404,
                            detail="sim account not found") from None
    except sim.SimDisabledError:
        raise HTTPException(status_code=403, detail={
            "status": "DISABLED", "switch": "quant2_sim_enabled",
            "reason": "quant2_sim_enabled_is_off", **_meta()}) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


def _order_out(o):
    return {"id": o.id, "account_id": o.account_id,
            "fund_code": o.fund_code, "order_type": o.order_type,
            "status": o.status,
            "amount_cny": str(o.amount_cny) if o.amount_cny is not None else None,
            "shares": str(o.shares) if o.shares is not None else None,
            "nav": str(o.nav) if o.nav is not None else None,
            "submitted_at": o.submitted_at.isoformat()
            if o.submitted_at else None,
            "trade_date": str(o.trade_date), "nav_date": str(o.nav_date),
            "confirm_date": str(o.confirm_date),
            "cash_arrival_date": str(o.cash_arrival_date)
            if o.cash_arrival_date else None,
            "calendar_basis": o.calendar_basis}


@router.post("/quant2/sim/accounts")
def sim_create_account(body: SimAccountIn, db: Session = Depends(get_db),
                       session=Depends(require_csrf)):
    _require_switch(settings.quant2_sim_enabled, "quant2_sim_enabled")
    acct = _sim_guard(lambda: sim.create_account(
        db, owner_user_id=session.user.id, name=body.name,
        initial_cash_cny=body.initial_cash_cny))
    db.commit()
    return {"id": acct.id, "name": acct.name,
            "initial_cash_cny": str(acct.initial_cash_cny),
            "ledger": "simulated_isolated_from_real_holdings",
            **_meta(source="sim_ledger")}


@router.get("/quant2/sim/accounts/{account_id}")
def sim_account_state(account_id: str, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    _require_switch(settings.quant2_sim_enabled, "quant2_sim_enabled")
    cash = _sim_guard(lambda: sim.cash_state(
        db, account_id, owner_user_id=user.id))
    pos = _sim_guard(lambda: sim.positions(
        db, account_id, owner_user_id=user.id))
    hist = _sim_guard(lambda: sim.history(
        db, account_id, owner_user_id=user.id))
    return {
        "account_id": account_id,
        "cash": {k: str(v) for k, v in cash.items()},
        "positions": {k: str(v) for k, v in pos.items()},
        "history": [{k: (str(v) if isinstance(v, (Decimal, date, datetime))
                         else v) for k, v in h.items()} for h in hist],
        "ledger": "simulated_isolated_from_real_holdings",
        **_meta(source="sim_ledger"),
    }


@router.post("/quant2/sim/accounts/{account_id}/subscribe")
def sim_subscribe(account_id: str, body: SimSubscribeIn,
                  db: Session = Depends(get_db),
                  session=Depends(require_csrf)):
    _require_switch(settings.quant2_sim_enabled, "quant2_sim_enabled")
    order = _sim_guard(lambda: sim.submit_subscribe(
        db, account_id, owner_user_id=session.user.id,
        fund_code=body.fund_code,
        amount_cny=body.amount_cny, submitted_at=body.submitted_at,
        fee_rate=body.fee_rate))
    db.commit()
    return {**_order_out(order), **_meta(body.submitted_at, "sim_ledger")}


@router.post("/quant2/sim/accounts/{account_id}/redeem")
def sim_redeem(account_id: str, body: SimRedeemIn,
               db: Session = Depends(get_db),
               session=Depends(require_csrf)):
    _require_switch(settings.quant2_sim_enabled, "quant2_sim_enabled")
    order = _sim_guard(lambda: sim.submit_redeem(
        db, account_id, owner_user_id=session.user.id,
        fund_code=body.fund_code, shares=body.shares,
        submitted_at=body.submitted_at, fee_rate=body.fee_rate,
        cash_lag_trading_days=body.cash_lag_trading_days))
    db.commit()
    return {**_order_out(order), **_meta(body.submitted_at, "sim_ledger")}


@router.post("/quant2/sim/accounts/{account_id}/confirm")
def sim_confirm(account_id: str, body: SimConfirmIn,
                db: Session = Depends(get_db),
                session=Depends(require_csrf)):
    _require_switch(settings.quant2_sim_enabled, "quant2_sim_enabled")
    nav_map = {(n.fund_code, n.nav_date): n.nav for n in body.navs}
    orders = _sim_guard(lambda: sim.confirm_due(
        db, account_id, owner_user_id=session.user.id,
        as_of=body.as_of, nav_by_fund_date=nav_map))
    db.commit()
    return {"confirmed": [_order_out(o) for o in orders],
            **_meta(str(body.as_of), "caller_supplied_nav")}


@router.post("/quant2/sim/accounts/{account_id}/settle-cash")
def sim_settle(account_id: str, body: SimSettleIn,
               db: Session = Depends(get_db),
               session=Depends(require_csrf)):
    _require_switch(settings.quant2_sim_enabled, "quant2_sim_enabled")
    total = _sim_guard(lambda: sim.settle_cash_due(
        db, account_id, owner_user_id=session.user.id,
        as_of=body.as_of))
    db.commit()
    return {"settled_cash_cny": str(total),
            **_meta(str(body.as_of), "sim_ledger")}


# --- Product-layer real-NAV descriptive analytics ---------------------
# Reads stored quant2_fund_nav rows (never caller-pasted numbers,
# never demo data). EXPERIMENTAL_UNVERIFIED, available_at UNKNOWN,
# FORMAL_RESEARCH BLOCKED, recommendation always NO_ACTION.
# Screening/detail/coverage need quant2_product_nav_enabled;
# allocation/simulation/recommendation additionally need their
# S03/S04/S07 feature switch. All default off.

@router.get("/quant2/product/nav/coverage")
def product_nav_coverage(db: Session = Depends(get_db),
                         user: User = Depends(get_current_user)):
    _require_nav_switches(db, _product_nav_switch())
    return {"status": "OK", "coverage": navprod.coverage(db),
            "note": navprod.NOTE, **_nav_meta(db)}


@router.get("/quant2/product/nav/funds")
def product_nav_funds(category: str = "", q: str = "",
                      min_samples: int = Query(60, ge=0, le=10000),
                      sort: str = Query(
                          "score",
                          pattern="^(score|return_1y|return_3m|"
                                  "annualized_return|volatility|"
                                  "max_drawdown|sharpe|fee|stale|"
                                  "samples)$"),
                      limit: int = Query(50, ge=1, le=500),
                      offset: int = Query(0, ge=0),
                      min_score: float | None = Query(
                          None, ge=0, le=100),
                      max_volatility: float | None = Query(
                          None, ge=0, le=5),
                      max_drawdown: float | None = Query(
                          None, ge=0, le=1),
                      min_return_1y: float | None = Query(
                          None, ge=-1, le=10),
                      max_fee_pct: float | None = Query(
                          None, ge=0, le=20),
                      max_stale_days: int | None = Query(
                          None, ge=0, le=3650),
                      db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    _require_nav_switches(db, _product_nav_switch())
    try:
        out = navprod.screening(
            db, category=category, q=q, min_samples=min_samples,
            sort=sort, limit=limit, offset=offset,
            min_score=min_score, max_volatility=max_volatility,
            max_drawdown=max_drawdown, min_return_1y=min_return_1y,
            max_fee_pct=max_fee_pct, max_stale_days=max_stale_days)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {**out, **_nav_meta(db)}


@router.get("/quant2/product/nav/funds/{code}")
def product_nav_fund_detail(
        code: str, series_limit: int = Query(500, ge=0, le=5000),
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user)):
    _require_nav_switches(db, _product_nav_switch())
    out = navprod.fund_detail(db, code, series_limit=series_limit)
    if out is None:
        raise HTTPException(status_code=404,
                            detail="fund not in data center")
    return {**out, **_nav_meta(db)}


# --- Single-fund on-demand viewing (data on demand) -------------------
# One explicit click -> one AKShare NAV fetch for ONE fund, in
# memory only: nothing is written to quant2_fund_nav or any
# business table, the fund is not scored and cannot enter
# allocation/simulation/basket. Gated by its OWN default-off
# switch on top of product_nav: quant2_product_nav_enabled means
# stored rows only, and akshare_enabled (batch/sync collection)
# is neither required nor opened by this path. POST + CSRF even
# though read-only, because it triggers an external request.
# Process-local limiter: concurrency 1, >=10s between fetch
# starts, 50/day (Asia/Shanghai); restart resets counters.
_ondemand_limiter = navprod.OnDemandLimiter()
ONDEMAND_TIMEOUT_SECONDS = 60.0


def _ondemand_provider():
    from ..providers.akshare_provider import AkshareProvider
    # retries=1: a no-NAV-page fund is a deterministic upstream
    # shape; retrying only hammers upstream. Failure is reported
    # honestly and the user may click again after the cooldown.
    return AkshareProvider(retries=1)


def _ondemand_meta():
    return {
        "source": navprod.ONDEMAND_SOURCE,
        "stored": False,
        "label": navprod.LABEL,
        "available_at": "UNKNOWN",
        "pit_qualified": False,
        "formal_research_eligible": False,
        "not_investment_advice": True,
        "model_weights": {"qlib": 0, "chronos": 0},
        "gate": gate.gate_payload(gate.FORMAL_SCREENING_RANKING_FACTOR),
    }


class NavOnDemandIn(BaseModel):
    series_limit: int = Field(default=500, ge=0, le=5000)


@router.post("/quant2/product/nav/ondemand/{code}")
def product_nav_ondemand(code: str, body: NavOnDemandIn,
                         db: Session = Depends(get_db),
                         session=Depends(require_csrf)):
    for enabled, name in (
            _product_nav_switch(),
            (settings.quant2_product_nav_ondemand_enabled,
             "quant2_product_nav_ondemand_enabled")):
        if not enabled:
            raise HTTPException(status_code=403, detail={
                "status": "DISABLED", "switch": name,
                "reason": f"{name}_is_off", **_ondemand_meta()})
    from ..providers.base import ProviderUnavailable, valid_fund_code
    from ..services.nav_batch_service import (
        FAILURE_NO_NAV_PAGE, FAILURE_RATE_LIMIT, classify_nav_failure)
    if not valid_fund_code(code):
        raise HTTPException(status_code=422, detail={
            "status": "INVALID_INPUT",
            "reason": "fund_code_must_be_6_digits",
            **_ondemand_meta()})
    fund = db.get(Quant2Fund, code)
    if fund is None:
        # No archive row: honest 404 WITHOUT touching upstream
        # (never fetch extra profile data to invent an archive).
        raise HTTPException(status_code=404, detail={
            "status": "NOT_IN_DATA_CENTER",
            "reason": "fund_archive_missing_no_upstream_call",
            **_ondemand_meta()})
    stored_records = int(db.scalar(
        select(func.count()).select_from(Quant2FundNav)
        .where(Quant2FundNav.fund_code == code)) or 0)
    ok, reason, retry_after = _ondemand_limiter.acquire()
    if not ok:
        raise HTTPException(status_code=429, detail={
            "status": "RATE_LIMITED_LOCAL", "reason": reason,
            "retry_after_seconds": retry_after,
            **_ondemand_meta()})
    try:
        try:
            # Deadline boundary: a hung upstream must not hold
            # the limiter lock (and a worker) indefinitely. The
            # fetch thread may linger, but the lock is released
            # and the daily cap bounds thread creation.
            from concurrent.futures import (
                ThreadPoolExecutor, TimeoutError as FuturesTimeout)
            pool = ThreadPoolExecutor(max_workers=1)
            try:
                records = pool.submit(
                    _ondemand_provider().get_fund_nav,
                    code).result(timeout=ONDEMAND_TIMEOUT_SECONDS)
            except FuturesTimeout:
                raise HTTPException(status_code=504, detail={
                    "status": "UPSTREAM_TIMEOUT",
                    "reason": "upstream_fetch_timed_out_"
                              "nothing_stored",
                    **_ondemand_meta()}) from None
            finally:
                pool.shutdown(wait=False)
            fetched_at = datetime.now(timezone.utc)
        except HTTPException:
            raise
        except ProviderUnavailable as exc:
            kind = classify_nav_failure(str(exc))
            if kind == FAILURE_RATE_LIMIT:
                raise HTTPException(status_code=429, detail={
                    "status": "UPSTREAM_RATE_LIMITED",
                    "reason": "upstream_rate_limit_try_later",
                    **_ondemand_meta()}) from None
            if kind == FAILURE_NO_NAV_PAGE:
                # Single-fund fetch cannot distinguish a site-
                # wide WAF/HTML response from a fund with no
                # NAV page (money/backend-load): say so instead
                # of asserting the fund-class explanation.
                raise HTTPException(status_code=422, detail={
                    "status": "UPSTREAM_HTML_OR_NO_NAV_PAGE_"
                              "UNRESOLVED",
                    "reason": "upstream_returned_html_cannot_"
                              "distinguish_waf_from_no_nav_page",
                    **_ondemand_meta()}) from None
            raise HTTPException(status_code=502, detail={
                "status": "UPSTREAM_UNAVAILABLE",
                "reason": "upstream_fetch_failed_nothing_stored",
                **_ondemand_meta()}) from None
        except Exception:
            # Provider post-processing shape errors (missing
            # columns, None frame) are upstream failures, not
            # bare 500s. Original error stays server-side only.
            raise HTTPException(status_code=502, detail={
                "status": "UPSTREAM_UNAVAILABLE",
                "reason": "upstream_response_shape_unexpected_"
                          "nothing_stored",
                **_ondemand_meta()}) from None
    finally:
        _ondemand_limiter.release()
    if not records:
        raise HTTPException(status_code=422, detail={
            "status": "NO_NAV_DATA_UPSTREAM",
            "reason": "upstream_returned_no_nav_rows_nothing_stored",
            **_ondemand_meta()})
    out = navprod.ondemand_detail(
        fund, records, series_limit=body.series_limit,
        fetched_at=fetched_at)
    return {**out, "stored_nav_records": stored_records,
            **_ondemand_meta()}


class NavAllocIn(BaseModel):
    amount: Decimal = Field(gt=0, le=Decimal("100000000000"))
    horizon_days: int = Field(default=90, gt=0, le=3650)
    risk_profile: str = "balanced"
    max_funds: int = Field(default=10, ge=1, le=100)
    cash_reserve_ratio: float = Field(default=0.05, ge=0, le=0.99)
    category: str = ""
    fund_codes: list[str] | None = Field(default=None, max_length=500)
    min_samples: int = Field(default=252, ge=0, le=10000)
    max_stale_days: int = Field(default=30, ge=0, le=3650)
    category_cap: float = Field(default=0.60, gt=0, le=1)


@router.post("/quant2/product/nav/allocation")
def product_nav_allocation(body: NavAllocIn,
                           db: Session = Depends(get_db),
                           session=Depends(require_csrf)):
    _require_nav_switches(
        db, _product_nav_switch(),
        (settings.quant2_allocation_enabled,
         "quant2_allocation_enabled"))
    try:
        out = navprod.allocation(
            db, amount=body.amount, horizon_days=body.horizon_days,
            risk_profile=body.risk_profile, max_funds=body.max_funds,
            cash_reserve_ratio=body.cash_reserve_ratio,
            category=body.category, fund_codes=body.fund_codes,
            min_samples=body.min_samples,
            max_stale_days=body.max_stale_days,
            category_cap=body.category_cap)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {**out, **_nav_meta(db)}


class NavPositionIn(BaseModel):
    fund_code: str = Field(min_length=6, max_length=6)
    weight: float


class NavSimulIn(BaseModel):
    positions: list[NavPositionIn] = Field(min_length=1, max_length=100)
    cash_weight: float = Field(default=0.0, ge=0, lt=1)
    horizons: list[int] = Field(default=[7, 30, 90, 180, 365],
                                min_length=1, max_length=10)
    n_paths: int = Field(default=2000, ge=100, le=20000)
    seed: int = 20261228
    amount: Decimal | None = Field(
        default=None, gt=0, le=Decimal("100000000000"))


@router.post("/quant2/product/nav/simulation")
def product_nav_simulation(body: NavSimulIn,
                           db: Session = Depends(get_db),
                           session=Depends(require_csrf)):
    _require_nav_switches(
        db, _product_nav_switch(),
        (settings.quant2_simulation_enabled,
         "quant2_simulation_enabled"))
    out = navprod.simulation(
        db, positions=[p.model_dump() for p in body.positions],
        cash_weight=body.cash_weight, horizons=tuple(body.horizons),
        n_paths=body.n_paths, seed=body.seed, amount=body.amount)
    return {**out, **_nav_meta(db)}


class NavRecIn(BaseModel):
    total_amount: Decimal = Field(gt=0, le=Decimal("100000000000"))
    risk_profile: str = "balanced"
    horizon_days: int = Field(default=90, gt=0, le=3650)
    max_funds: int = Field(default=10, ge=1, le=100)
    cash_reserve_ratio: float = Field(default=0.05, ge=0, le=0.99)
    category: str = ""


@router.post("/quant2/product/nav/recommendation")
def product_nav_recommendation(body: NavRecIn,
                               db: Session = Depends(get_db),
                               session=Depends(require_csrf)):
    _require_nav_switches(
        db, _product_nav_switch(),
        (settings.quant2_recommendation_enabled,
         "quant2_recommendation_enabled"))
    try:
        out = navprod.recommendation(
            db, total_amount=body.total_amount,
            risk_profile=body.risk_profile,
            horizon_days=body.horizon_days, max_funds=body.max_funds,
            cash_reserve_ratio=body.cash_reserve_ratio,
            category=body.category)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {**out, **_nav_meta(db)}


@router.post("/quant2/sim/accounts/{account_id}/confirm-from-nav")
def sim_confirm_from_nav(account_id: str, body: SimSettleIn,
                         db: Session = Depends(get_db),
                         session=Depends(require_csrf)):
    """Confirm due sim orders at REAL stored unit NAV.

    Orders whose (fund_code, nav_date) has no stored NAV row stay
    pending and are reported as missing -- never repriced at a
    later NAV, never fabricated. Needs sim + product_nav switches.
    """
    _require_nav_switches(
        db, (settings.quant2_sim_enabled, "quant2_sim_enabled"),
        _product_nav_switch())
    from zoneinfo import ZoneInfo
    if body.as_of > datetime.now(ZoneInfo("Asia/Shanghai")).date():
        raise HTTPException(status_code=422, detail={
            "status": "INVALID_INPUT",
            "reason": "as_of_must_not_be_in_future",
            **_nav_meta(db)})
    hist = _sim_guard(lambda: sim.history(
        db, account_id, owner_user_id=session.user.id))
    due = [h for h in hist if h["status"] == "pending"
           and h["confirm_date"] <= body.as_of]
    nav_map: dict[tuple[str, date], Decimal] = {}
    missing, nav_sources = [], []
    for h in due:
        # Duplicate (fund, date) rows across sources resolve the
        # same way as the product series loader: accumulated-NAV
        # complete row first, then source name. Never averaged.
        # The chosen row's source/quality/fetched_at are
        # disclosed; a row fetched after as_of is flagged as
        # late-arriving instead of silently backfilled.
        row = db.execute(select(
            Quant2FundNav.unit_nav, Quant2FundNav.source,
            Quant2FundNav.quality_status, Quant2FundNav.fetched_at)
            .where(Quant2FundNav.fund_code == h["fund_code"],
                   Quant2FundNav.nav_date == h["nav_date"])
            .order_by(Quant2FundNav.accumulated_nav.is_(None),
                      Quant2FundNav.source).limit(1)).first()
        if row is None:
            missing.append({"fund_code": h["fund_code"],
                            "nav_date": str(h["nav_date"]),
                            "reason": "no_real_nav_row_stays_pending"})
        else:
            nav_map[(h["fund_code"], h["nav_date"])] = Decimal(row[0])
            fetched = row[3]
            nav_sources.append({
                "fund_code": h["fund_code"],
                "nav_date": str(h["nav_date"]),
                "source": row[1], "quality_status": row[2],
                "fetched_at": fetched.isoformat() if fetched else None,
                "late_arriving_nav": bool(
                    fetched and fetched.date() > body.as_of),
                "available_at": "UNKNOWN"})
    orders = _sim_guard(lambda: sim.confirm_due(
        db, account_id, owner_user_id=session.user.id,
        as_of=body.as_of, nav_by_fund_date=nav_map))
    db.commit()
    return {"confirmed": [_order_out(o) for o in orders],
            "nav_sources": nav_sources,
            "missing_nav": missing,
            "due_pending": len(due),
            "ledger": "simulated_isolated_from_real_holdings",
            **_nav_meta(db)}
