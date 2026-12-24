"""S07 recommendation engine: NO_ACTION default, fail-closed gates."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from app.config import settings
from app.quant2.services.allocation_service import (
    AllocationCandidate, AllocationRequest, allocate)
from app.quant2.services.recommendation_service import (
    CandidateSignal, CurrentHolding, RecommendationRequest, recommend)
from app.quant2.services.simulation_service import SimulationResult

CUTOFF = datetime(2026, 12, 24, tzinfo=timezone.utc)


def sig(code, **kw):
    base = dict(score=80.0, data_grade="B",
                available_at=CUTOFF - timedelta(days=1),
                source="akshare", nav_value=Decimal("1.2345"),
                nav_date=date(2026, 12, 23))
    base.update(kw)
    return CandidateSignal(fund_code=code, **base)


def feasible_allocation(codes=("100001", "100002", "100003", "100004")):
    inds = ["tech", "health", "finance", "energy"]
    cands = [AllocationCandidate(
        fund_code=c, score=90 - i, data_grade="B",
        available_at=CUTOFF - timedelta(days=1), industry=inds[i % 4],
        expected_drawdown=0.05, liquidity_score=0.9,
        annual_fee_rate=0.006) for i, c in enumerate(codes)]
    r = allocate(AllocationRequest(
        amount=Decimal("100000"), horizon_days=365,
        risk_profile="balanced", cutoff=CUTOFF), cands, enabled=True)
    assert r.status == "FEASIBLE", r.reasons
    return r


def req(**kw):
    base = dict(cutoff=CUTOFF, total_amount=Decimal("100000"),
                allocation=feasible_allocation())
    base.update(kw)
    return RecommendationRequest(**base)


def codes():
    return [p["fund_code"] for p in feasible_allocation().positions]


def test_disabled_by_default_switch():
    assert settings.quant2_recommendation_enabled is False
    r = recommend(req(), [sig(c) for c in codes()], [], enabled=False)
    assert r.status == "DISABLED" and r.recommendations == []


def test_buy_recommendations_carry_full_evidence():
    r = recommend(req(), [sig(c) for c in codes()], [], enabled=True)
    assert r.status == "OK"
    buys = [x for x in r.recommendations if x.action == "BUY"]
    assert buys and all(x.amount > 0 for x in buys)
    for x in buys:
        assert x.requires_confirmation is True
        assert x.trigger_condition and x.invalidation_condition
        assert x.data_time and x.data_source == "akshare"
        assert x.nav_basis["nav_value"] == "1.2345"
        assert x.nav_basis["nav_date"] == "2026-12-23"
        assert x.valid_from < x.valid_until
        assert "EXPERIMENTAL" in x.risk_warning
        assert x.model_version and x.basis["data_grade"] == "B"


def test_no_allocation_defaults_no_action():
    r = recommend(req(allocation=None), [sig("100001")], [], enabled=True)
    assert r.status == "NO_ACTION"
    assert [x.action for x in r.recommendations] == ["NO_ACTION"]
    assert r.recommendations[0].requires_confirmation is True


def test_d_grade_stale_future_signals_never_suggest():
    pool = [sig("100001", data_grade="D"),
            sig("100002", available_at=CUTOFF - timedelta(days=90)),
            sig("100003", available_at=CUTOFF + timedelta(hours=1)),
            sig("100004", data_grade=None)]
    r = recommend(req(), pool, [], enabled=True)
    assert r.status == "NO_ACTION"
    assert not [x for x in r.recommendations if x.action in ("BUY", "SELL")]
    reasons = {x["fund_code"]: x["reason"] for x in r.rejected}
    assert reasons["100001"] == "data_grade_not_accepted"
    assert reasons["100002"] == "signal_stale"
    assert reasons["100003"] == "available_at_not_before_cutoff"


def test_unvalidated_model_weight_zero_not_a_basis():
    pool = [sig(c, model_name="qlib", model_version="v1",
                model_validated=False, model_decision_weight=0.0)
            for c in codes()]
    r = recommend(req(), pool, [], enabled=True)
    assert r.status == "NO_ACTION"
    assert all(x["reason"] == "unvalidated_model_weight_zero"
               for x in r.rejected if x["fund_code"] in codes())


def test_validated_model_signal_admitted_with_version():
    pool = [sig(c, model_name="m", model_version="2.0",
                model_validated=True, model_decision_weight=0.5)
            for c in codes()]
    r = recommend(req(), pool, [], enabled=True)
    assert r.status == "OK"
    assert all(x.model_version == "m:2.0"
               for x in r.recommendations if x.action == "BUY")


def test_missing_nav_basis_rejected():
    pool = [sig(c, nav_value=None) for c in codes()]
    r = recommend(req(), pool, [], enabled=True)
    assert r.status == "NO_ACTION"
    assert any(x["reason"] == "nav_basis_missing_or_invalid"
               for x in r.rejected)


def test_sell_held_fund_absent_from_target():
    holdings = [CurrentHolding("200001", Decimal("1000"),
                               Decimal("20000"))]
    pool = [sig(c) for c in codes()] + [sig("200001")]
    r = recommend(req(), pool, holdings, enabled=True)
    sells = [x for x in r.recommendations if x.action == "SELL"]
    assert len(sells) == 1 and sells[0].fund_code == "200001"
    assert sells[0].amount == Decimal("20000.00")
    assert sells[0].requires_confirmation is True


def test_held_without_admissible_signal_not_sold():
    holdings = [CurrentHolding("200001", Decimal("1000"),
                               Decimal("20000"))]
    pool = [sig(c) for c in codes()] + [sig("200001", data_grade="D")]
    r = recommend(req(), pool, holdings, enabled=True)
    assert not [x for x in r.recommendations
                if x.fund_code == "200001" and x.action == "SELL"]


def test_within_band_is_hold_not_trade():
    alloc = feasible_allocation()
    holdings = [CurrentHolding(p["fund_code"], Decimal("1"),
                               Decimal(str(p["amount"])))
                for p in alloc.positions]
    r = recommend(req(allocation=alloc), [sig(c) for c in codes()],
                  holdings, enabled=True)
    assert r.status == "NO_ACTION"
    assert any(x.action == "HOLD" for x in r.recommendations)
    assert not [x for x in r.recommendations if x.action in ("BUY", "SELL")]


def test_unusable_simulation_blocks_to_no_action():
    sim = SimulationResult(status="INSUFFICIENT_SAMPLE")
    r = recommend(req(simulation=sim), [sig(c) for c in codes()], [],
                  enabled=True)
    assert r.status == "NO_ACTION"
    assert "simulation_not_usable" in r.reasons


def test_adverse_simulation_blocks_buy_not_sell():
    sim = SimulationResult(status="OK", horizons={90: {
        "status": "OK", "max_drawdown_quantiles": {"p5": -0.35}}})
    holdings = [CurrentHolding("200001", Decimal("1"), Decimal("20000"))]
    pool = [sig(c) for c in codes()] + [sig("200001")]
    r = recommend(req(simulation=sim), pool, holdings, enabled=True)
    assert not [x for x in r.recommendations if x.action == "BUY"]
    assert [x for x in r.recommendations if x.action == "SELL"]
    assert any(x.trigger_condition == "simulation_downside_beyond_limit"
               for x in r.recommendations)


def test_invalid_input_and_no_execution_surface():
    r = recommend(req(total_amount=Decimal("0")), [], [], enabled=True)
    assert r.status == "INVALID_INPUT"
    import app.quant2.services.recommendation_service as svc
    for name in ("submit", "place_order", "subscribe", "redeem",
                 "execute", "trade"):
        assert not hasattr(svc, name)
