"""S04 joint-bootstrap simulation: correlation, fees, PIT/grade,
insufficient sample, determinism."""
import math
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from app.quant2.services.simulation_service import (
    FundReturnSeries, SimulationRequest, simulate)

CUTOFF = datetime(2026, 12, 24, tzinfo=timezone.utc)
START = date(2025, 1, 1)


def series(code, weight, returns, grade="B", fee=0.0, days_ago=1):
    return FundReturnSeries(
        fund_code=code, weight=weight, data_grade=grade,
        available_at=CUTOFF - timedelta(days=days_ago),
        daily_returns=tuple((START + timedelta(days=i), r)
                            for i, r in enumerate(returns)),
        annual_fee_rate=fee)


def wave(n=400, amp=0.02, phase=0):
    return [amp * math.sin(i / 7.0 + phase) + 0.0004 for i in range(n)]


def req(**kw):
    base = dict(cutoff=CUTOFF, n_paths=500, seed=42)
    base.update(kw)
    return SimulationRequest(**base)


def test_ok_all_horizons_quantiles_ordered_and_scenarios():
    pool = [series("100001", 0.6, wave(), fee=0.006),
            series("100002", 0.35, wave(phase=2.0), fee=0.003)]
    r = simulate(req(cash_weight=0.05, amount=Decimal("100000")),
                 pool, enabled=True)
    assert r.status == "OK" and r.common_days == 400
    assert r.annualised_volatility > 0
    for h in (7, 30, 90, 180, 365):
        e = r.horizons[h]
        assert e["status"] == "OK"
        qs = [e["net_return_quantiles"][k]
              for k in ("p5", "p25", "p50", "p75", "p95")]
        assert qs == sorted(qs)
        assert len(e["scenarios"]) == 5
        assert Decimal(e["scenarios"][2]["terminal_amount"]) > 0
        assert all(v <= 0 for v in e["max_drawdown_quantiles"].values())
    assert "not a return promise" in r.note


def test_correlation_preserved_joint_rows():
    # Identical series (corr +1) must be far more volatile than
    # mirror series (corr -1, hedged to ~zero). Independent per-fund
    # sampling would destroy this difference.
    base = [0.02 if i % 2 == 0 else -0.02 for i in range(400)]
    mirror = [-x for x in base]
    same = simulate(req(horizons=(30,)),
                    [series("100001", 0.5, base),
                     series("100002", 0.5, base)], enabled=True)
    hedged = simulate(req(horizons=(30,)),
                      [series("100001", 0.5, base),
                       series("100002", 0.5, mirror)], enabled=True)
    s = same.horizons[30]["net_return_quantiles"]
    hd = hedged.horizons[30]["net_return_quantiles"]
    assert s["p95"] - s["p5"] > 0.1
    assert abs(hd["p95"]) < 1e-9 and abs(hd["p5"]) < 1e-9
    assert same.annualised_volatility > 0.2
    assert hedged.annualised_volatility == 0.0


def test_net_below_gross_with_fees():
    pool = [series("100001", 1.0, wave(), fee=0.02)]
    r = simulate(req(horizons=(365,)), pool, enabled=True)
    e = r.horizons[365]
    for k in ("p5", "p50", "p95"):
        assert e["net_return_quantiles"][k] < e["gross_return_quantiles"][k]


def test_insufficient_sample_no_numbers():
    pool = [series("100001", 1.0, wave(n=40))]
    r = simulate(req(), pool, enabled=True)
    assert r.status == "INSUFFICIENT_SAMPLE"
    assert all(e["status"] == "INSUFFICIENT_SAMPLE"
               and "net_return_quantiles" not in e
               for e in r.horizons.values())
    # Partial: 100 common days covers 7/30/90 only.
    pool = [series("100001", 1.0, wave(n=100))]
    r = simulate(req(), pool, enabled=True)
    assert r.status == "PARTIAL"
    assert r.horizons[90]["status"] == "OK"
    assert r.horizons[365]["status"] == "INSUFFICIENT_SAMPLE"


def test_d_grade_and_future_rejected_wholesale():
    pool = [series("100001", 0.5, wave(), grade="D"),
            series("100002", 0.5, wave())]
    r = simulate(req(), pool, enabled=True)
    assert r.status == "INVALID_INPUT" and r.horizons == {}
    assert r.rejected[0]["reason"] == "data_grade_not_accepted"
    pool = [series("100001", 1.0, wave(), days_ago=0)]
    r = simulate(req(), pool, enabled=True)
    assert r.status == "INVALID_INPUT"
    assert r.rejected[0]["reason"] == "available_at_not_before_cutoff"


def test_deterministic_seed():
    pool = [series("100001", 0.7, wave(), fee=0.005),
            series("100002", 0.3, wave(phase=1.0))]
    a = simulate(req(), pool, enabled=True)
    b = simulate(req(), pool, enabled=True)
    assert a.horizons == b.horizons
    c = simulate(req(seed=43), pool, enabled=True)
    assert c.horizons[365]["net_return_quantiles"] != \
        a.horizons[365]["net_return_quantiles"]


def test_disabled_and_weight_sum_and_bad_returns():
    pool = [series("100001", 1.0, wave())]
    assert simulate(req(), pool, enabled=False).status == "DISABLED"
    r = simulate(req(cash_weight=0.1), pool, enabled=True)
    assert r.status == "INVALID_INPUT"
    assert "weights_plus_cash_must_sum_to_one" in r.reasons
    bad = [series("100001", 1.0, [0.01] * 399 + [-1.5])]
    r = simulate(req(), bad, enabled=True)
    assert r.status == "INVALID_INPUT"
    assert r.rejected[0]["reason"] == \
        "return_non_finite_or_below_minus_one"
