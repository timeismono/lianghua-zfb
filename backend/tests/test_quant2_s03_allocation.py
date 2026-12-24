"""S03 allocation engine: feasibility, caps, PIT/grade admission."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.quant2.services.allocation_service import (
    AllocationCandidate, AllocationRequest, allocate)

CUTOFF = datetime(2026, 12, 24, tzinfo=timezone.utc)


def cand(code, score=80.0, grade="B", days_ago=1, industry="tech",
         dd=0.05, liq=0.9, fee=0.006):
    return AllocationCandidate(
        fund_code=code, score=score, data_grade=grade,
        available_at=CUTOFF - timedelta(days=days_ago), industry=industry,
        expected_drawdown=dd, liquidity_score=liq, annual_fee_rate=fee)


def req(**kw):
    base = dict(amount=Decimal("100000"), horizon_days=365,
                risk_profile="balanced", cutoff=CUTOFF)
    base.update(kw)
    return AllocationRequest(**base)


def many(n=8):
    inds = ["tech", "health", "finance", "energy"]
    return [cand(f"10000{i}", score=90 - i, industry=inds[i % 4])
            for i in range(n)]


def test_feasible_weights_sum_to_one_with_cash():
    r = allocate(req(), many(), enabled=True)
    assert r.status == "FEASIBLE"
    total = sum(p["weight"] for p in r.positions) + r.cash_weight
    assert abs(total - 1.0) < 1e-9
    assert sum(p["amount"] for p in r.positions) + r.cash_amount == Decimal("100000")
    assert all(0.03 - 1e-9 <= p["weight"] <= 0.30 + 1e-9 for p in r.positions)
    assert all(w <= 0.40 + 1e-9 for w in r.industry_weights.values())


def test_disabled_by_default_switch():
    r = allocate(req(), many(), enabled=False)
    assert r.status == "DISABLED" and r.positions == []


def test_d_grade_and_stale_and_future_rejected():
    pool = [cand("100001", grade="D"), cand("100002", days_ago=90),
            cand("100003", days_ago=-1), cand("100004", grade=None)]
    r = allocate(req(), pool, enabled=True)
    assert r.status == "INFEASIBLE"
    reasons = {x["fund_code"]: x["reason"] for x in r.rejected}
    assert reasons["100001"] == "data_grade_not_accepted"
    assert reasons["100002"] == "score_stale"
    assert reasons["100003"] == "available_at_not_before_cutoff"
    assert reasons["100004"] == "data_grade_not_accepted"


def test_industry_cap_infeasible_not_forced():
    pool = [cand(f"10000{i}", industry="tech") for i in range(6)]
    r = allocate(req(industry_cap=0.30, cash_reserve_ratio=0.05),
                 pool, enabled=True)
    assert r.status == "INFEASIBLE" and r.positions == []


def test_drawdown_limit_infeasible():
    pool = [cand(f"10000{i}", dd=0.30, industry=f"ind{i}") for i in range(6)]
    r = allocate(req(risk_profile="conservative"), pool, enabled=True)
    assert r.status == "INFEASIBLE"
    assert "drawdown_or_fee_limit_unachievable" in r.reasons


def test_amount_boundaries():
    for bad in (Decimal("0"), Decimal("-100")):
        r = allocate(req(amount=bad), many(), enabled=True)
        assert r.status == "INFEASIBLE"
        assert "amount_must_be_positive" in r.reasons
    r = allocate(req(amount=Decimal("0.01")), many(), enabled=True)
    assert r.status == "FEASIBLE"
    assert sum(p["amount"] for p in r.positions) + r.cash_amount == Decimal("0.01")


def test_max_funds_and_min_weight_conflict():
    r = allocate(req(max_funds=2, min_weight=0.60), many(), enabled=True)
    assert r.status == "INFEASIBLE"
    r = allocate(req(max_funds=3), many(), enabled=True)
    if r.status == "FEASIBLE":
        assert len(r.positions) <= 3


def test_fee_budget_enforced():
    pool = [cand(f"10000{i}", fee=0.02, industry=f"ind{i}") for i in range(6)]
    r = allocate(req(fee_budget_rate=0.005), pool, enabled=True)
    assert r.status == "INFEASIBLE"


def test_deterministic_same_input_same_output():
    a = allocate(req(), many(), enabled=True)
    b = allocate(req(), list(reversed(many())), enabled=True)
    assert [(p["fund_code"], p["weight"]) for p in a.positions] == \
           [(p["fund_code"], p["weight"]) for p in b.positions]
