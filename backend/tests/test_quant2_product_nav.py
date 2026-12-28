"""Product-layer real-NAV analytics: screening / experimental
score / allocation / simulation / NO_ACTION recommendation /
sim confirm-from-nav over stored quant2_fund_nav rows.

Seeded rows are synthetic test fixtures in an isolated test DB;
the product code itself never fabricates NAV, grades or
available_at. FORMAL_RESEARCH must stay BLOCKED throughout.
"""
import math
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.config import settings
from app.models import Quant2Fund, Quant2FundNav
from tests.conftest import login

END = date(2026, 12, 24)


@pytest.fixture()
def on(monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    for name in ("quant2_allocation_enabled", "quant2_simulation_enabled",
                 "quant2_recommendation_enabled", "quant2_sim_enabled",
                 "quant2_product_nav_enabled"):
        monkeypatch.setattr(settings, name, True)


def _csrf(client):
    return {"X-CSRF-Token": client.cookies.get("pfm_csrf")}


def _seed_fund(db, code, name, fund_type, days=400, drift=0.0006,
               amp=0.01, acc=True, end=END):
    db.add(Quant2Fund(code=code, name=name, fund_type=fund_type,
                      company="测试基金公司", share_class="A",
                      management_fee_pct=Decimal("1.20"),
                      custody_fee_pct=Decimal("0.20"),
                      source="test_fixture"))
    value = 1.0
    start = end - timedelta(days=days - 1)
    for i in range(days):
        value *= 1.0 + drift + amp * math.sin(i / 9.0)
        db.add(Quant2FundNav(
            fund_code=code, nav_date=start + timedelta(days=i),
            unit_nav=Decimal(str(round(value, 6))),
            accumulated_nav=(Decimal(str(round(value, 6)))
                             if acc else None),
            source="test_fixture", available_at=None,
            available_at_basis="unknown"))
    db.commit()


def _seed_pool(factory):
    with factory() as db:
        # Low-vol bond-like + higher-vol equity-like + no-NAV fund.
        _seed_fund(db, "110011", "稳健债券A", "债券型", drift=0.0002,
                   amp=0.001)
        _seed_fund(db, "110020", "成长混合A", "混合型", drift=0.0008,
                   amp=0.012)
        _seed_fund(db, "160119", "价值股票A", "股票型", drift=0.0005,
                   amp=0.015)
        _seed_fund(db, "270042", "均衡混合A", "混合型", drift=0.0006,
                   amp=0.008)
        _seed_fund(db, "510500", "中证500ETF", "指数型-股票",
                   drift=0.0007, amp=0.011)
        _seed_fund(db, "000001", "短历史混合A", "混合型", days=30)
        db.add(Quant2Fund(code="999999", name="无净值基金",
                          fund_type="混合型", source="test_fixture"))
        db.commit()


def test_product_nav_switch_off_403_and_status(client, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quant2_product_nav_enabled", False)
    login(client)
    r = client.get("/api/v1/quant2/product/status")
    assert r.status_code == 200
    assert r.json()["switches"]["product_nav"] is False
    assert r.json()["label"] == "EXPERIMENTAL_UNVERIFIED"
    assert r.json()["formal_research_eligible"] is False
    for path in ("/api/v1/quant2/product/nav/coverage",
                 "/api/v1/quant2/product/nav/funds"):
        r = client.get(path)
        assert r.status_code == 403, path
        detail = r.json()["detail"]
        assert detail["status"] == "DISABLED"
        assert detail["switch"] == "quant2_product_nav_enabled"
        assert detail["gate"]["gate_status"] == "BLOCKED"
    # Feature switch off also blocks its real-NAV endpoint.
    monkeypatch.setattr(settings, "quant2_product_nav_enabled", True)
    monkeypatch.setattr(settings, "quant2_allocation_enabled", False)
    r = client.post("/api/v1/quant2/product/nav/allocation",
                    json={"amount": "100000"}, headers=_csrf(client))
    assert r.status_code == 403
    assert r.json()["detail"]["switch"] == \
        "quant2_allocation_enabled"


def test_product_nav_empty_db_honest(client, on):
    login(client)
    r = client.get("/api/v1/quant2/product/nav/coverage")
    assert r.status_code == 200
    cov = r.json()["coverage"]
    assert cov["nav_rows"] == 0 and cov["funds_with_nav"] == 0
    assert cov["latest_nav_date"] is None
    r = client.get("/api/v1/quant2/product/nav/funds")
    body = r.json()
    assert body["status"] == "EMPTY" and body["items"] == []
    assert body["total"] == 0
    r = client.post("/api/v1/quant2/product/nav/allocation",
                    json={"amount": "100000"}, headers=_csrf(client))
    assert r.json()["status"] == "INFEASIBLE"
    assert r.json()["positions"] == []


def test_product_nav_coverage_counts(client, on, db_session_factory):
    _seed_pool(db_session_factory)
    login(client)
    r = client.get("/api/v1/quant2/product/nav/coverage")
    body = r.json()
    cov = body["coverage"]
    assert cov["total_funds"] == 7
    assert cov["funds_with_nav"] == 6
    assert cov["funds_without_nav"] == 1
    assert cov["nav_rows"] == 5 * 400 + 30
    assert cov["latest_nav_date"] == str(END)
    # available_at never fabricated: every seeded row is unknown.
    assert cov["available_at_unknown_rows"] == cov["nav_rows"]
    assert cov["available_at_known_rows"] == 0
    assert body["available_at"] == "UNKNOWN"
    assert body["pit_qualified"] is False
    assert body["not_investment_advice"] is True
    assert body["model_weights"] == {"qlib": 0, "chronos": 0}
    assert body["gate"]["gate_status"] == "BLOCKED"
    assert body["gate"]["formal_research_eligible"] is False


def test_product_nav_screening_metrics_and_score(
        client, on, db_session_factory):
    _seed_pool(db_session_factory)
    login(client)
    r = client.get("/api/v1/quant2/product/nav/funds",
                   params={"min_samples": 252, "limit": 50})
    body = r.json()
    assert body["status"] == "OK" and body["total"] == 5
    assert body["accounting"]["no_nav"] == 1
    assert body["accounting"]["below_min_samples"] == 1
    codes = [it["fund_code"] for it in body["items"]]
    assert "999999" not in codes and "000001" not in codes
    for it in body["items"]:
        assert it["score_label"] == "EXPERIMENTAL_UNVERIFIED"
        assert it["experimental_score"] is not None
        assert 0 <= it["experimental_score"] <= 100
        assert it["available_at"] == "UNKNOWN"
        assert it["pit_qualified"] is False
        assert it["nav_basis"] == "accumulated_nav_total_return"
        assert it["samples"] == 399
        assert it["latest_nav_date"] == str(END)
        assert it["annualized_volatility"] is not None
        assert it["max_drawdown"] <= 0
        assert it["return_1y"] is not None
    scores = [it["experimental_score"] for it in body["items"]]
    assert scores == sorted(scores, reverse=True)
    # Category filter + volatility sort stay descriptive.
    r = client.get("/api/v1/quant2/product/nav/funds",
                   params={"category": "混合型", "min_samples": 252,
                           "sort": "volatility"})
    items = r.json()["items"]
    assert {it["fund_code"] for it in items} == {"110020", "270042"}
    vols = [it["annualized_volatility"] for it in items]
    assert vols == sorted(vols)


def test_product_nav_fund_detail_and_missing(
        client, on, db_session_factory):
    _seed_pool(db_session_factory)
    login(client)
    r = client.get("/api/v1/quant2/product/nav/funds/110011",
                   params={"series_limit": 10})
    body = r.json()
    assert body["status"] == "OK"
    assert body["series_total"] == 400
    assert body["series_returned"] == 10
    assert body["series"][-1]["date"] == str(END)
    assert body["label"] == "EXPERIMENTAL_UNVERIFIED"
    r = client.get("/api/v1/quant2/product/nav/funds/999999")
    assert r.json()["status"] == "NO_NAV_DATA"
    assert r.json()["series"] == []
    r = client.get("/api/v1/quant2/product/nav/funds/123456")
    assert r.status_code == 404


def test_product_nav_allocation_from_real_nav(
        client, on, db_session_factory):
    _seed_pool(db_session_factory)
    login(client)
    r = client.post("/api/v1/quant2/product/nav/allocation",
                    json={"amount": "100000", "horizon_days": 365,
                          "risk_profile": "aggressive",
                          "max_funds": 5, "cash_reserve_ratio": 0.05,
                          "min_samples": 252, "max_stale_days": 3650},
                    headers=_csrf(client))
    body = r.json()
    assert body["status"] == "FEASIBLE_EXPERIMENTAL", body
    weights = [p["weight"] for p in body["positions"]]
    assert abs(sum(weights) + body["cash_weight"] - 1.0) < 1e-6
    amounts = sum(Decimal(p["amount"]) for p in body["positions"])
    assert amounts + Decimal(body["cash_amount"]) == Decimal("100000")
    for p in body["positions"]:
        assert p["score_label"] == "EXPERIMENTAL_UNVERIFIED"
        assert p["available_at"] == "UNKNOWN"
        assert p["pit_qualified"] is False
        assert p["latest_nav_date"] == str(END)
    assert body["weighted_historical_drawdown"] <= \
        body["drawdown_limit"] + 1e-9
    assert body["gate"]["gate_status"] == "BLOCKED"


def test_product_nav_simulation_from_real_nav(
        client, on, db_session_factory):
    _seed_pool(db_session_factory)
    login(client)
    r = client.post("/api/v1/quant2/product/nav/simulation",
                    json={"positions": [
                              {"fund_code": "110011", "weight": 0.5},
                              {"fund_code": "110020", "weight": 0.45}],
                          "cash_weight": 0.05,
                          "horizons": [30, 90, 365], "n_paths": 500,
                          "amount": "100000"},
                    headers=_csrf(client))
    body = r.json()
    assert body["status"] == "OK", body
    assert body["common_days"] == 399
    assert body["sample_end"] == str(END)
    h90 = body["horizons"]["90"]
    assert h90["status"] == "OK"
    assert h90["return_quantiles"]["p5"] <= \
        h90["return_quantiles"]["p50"] <= h90["return_quantiles"]["p95"]
    assert 0 <= h90["prob_loss"] <= 1
    assert h90["terminal_amounts"]["p50"]
    # Missing NAV fund and bad weights are rejected, never filled.
    r = client.post("/api/v1/quant2/product/nav/simulation",
                    json={"positions": [
                        {"fund_code": "999999", "weight": 1.0}]},
                    headers=_csrf(client))
    assert r.json()["status"] == "INVALID_INPUT"
    assert r.json()["rejected"][0]["reason"] == "no_real_nav_rows"
    r = client.post("/api/v1/quant2/product/nav/simulation",
                    json={"positions": [
                        {"fund_code": "110011", "weight": 0.5}]},
                    headers=_csrf(client))
    assert r.json()["status"] == "INVALID_INPUT"
    assert "weights_plus_cash_must_sum_to_one" in r.json()["reasons"]
    # Horizon beyond common sample: honest insufficient.
    r = client.post("/api/v1/quant2/product/nav/simulation",
                    json={"positions": [
                        {"fund_code": "000001", "weight": 1.0}],
                          "horizons": [90], "n_paths": 200},
                    headers=_csrf(client))
    assert r.json()["status"] == "INSUFFICIENT_SAMPLE"
    assert r.json()["horizons"]["90"]["status"] == \
        "INSUFFICIENT_SAMPLE"


def test_product_nav_recommendation_always_no_action(
        client, on, db_session_factory):
    _seed_pool(db_session_factory)
    login(client)
    r = client.post("/api/v1/quant2/product/nav/recommendation",
                    json={"total_amount": "100000",
                          "risk_profile": "aggressive"},
                    headers=_csrf(client))
    body = r.json()
    assert body["status"] == "NO_ACTION"
    assert body["recommendations"][0]["action"] == "NO_ACTION"
    assert body["recommendations"][0]["requires_confirmation"] is True
    assert "experimental_score_unverified" in body["reasons"]
    assert "formal_research_blocked" in body["reasons"]
    hypo = body["hypothetical_allocation"]
    assert hypo["is_action_suggestion"] is False
    assert hypo["label"] == "EXPERIMENTAL_UNVERIFIED"
    # Formal screener ranking archive stays empty/blocked.
    r = client.get("/api/v1/quant2/screener/rankings")
    assert r.json()["items"] == []
    assert r.json()["archive_status"] == "LEGACY_UNVERIFIED"
    assert r.json()["gate"]["formal_use"] == "PROHIBITED"
    assert r.json()["gate"]["formal_research_eligible"] is False


def test_sim_confirm_from_real_nav(client, on, db_session_factory):
    _seed_pool(db_session_factory)
    login(client)
    r = client.post("/api/v1/quant2/sim/accounts",
                    json={"name": "sim-nav",
                          "initial_cash_cny": "100000"},
                    headers=_csrf(client))
    acct = r.json()["id"]
    orders = {}
    for code in ("110011", "999999"):
        r = client.post(
            f"/api/v1/quant2/sim/accounts/{acct}/subscribe",
            json={"fund_code": code, "amount_cny": "10000",
                  "submitted_at": "2026-12-21T10:00:00+08:00"},
            headers=_csrf(client))
        assert r.status_code == 200, r.text
        orders[code] = r.json()
    # 110011 has a stored NAV row on its nav_date only if the
    # fixture covers it (400 days ending 2026-12-24: yes);
    # 999999 has none and must stay pending.
    r = client.post(
        f"/api/v1/quant2/sim/accounts/{acct}/confirm-from-nav",
        json={"as_of": "2026-12-31"}, headers=_csrf(client))
    body = r.json()
    assert r.status_code == 200, body
    confirmed = {o["fund_code"] for o in body["confirmed"]}
    assert confirmed == {"110011"}
    assert body["confirmed"][0]["nav_date"] == \
        orders["110011"]["nav_date"]
    assert body["missing_nav"][0]["fund_code"] == "999999"
    assert body["missing_nav"][0]["reason"] == \
        "no_real_nav_row_stays_pending"
    r = client.get(f"/api/v1/quant2/sim/accounts/{acct}")
    state = r.json()
    assert "110011" in state["positions"]
    assert "999999" not in state["positions"]


def test_product_nav_script_nodes_and_count():
    from tests.test_quant2_d02bc02_r1_calendar import _script_text
    script = _script_text()
    assert "exactly 486 required" in script
    for node in (
            "test_product_nav_switch_off_403_and_status",
            "test_product_nav_empty_db_honest",
            "test_product_nav_coverage_counts",
            "test_product_nav_screening_metrics_and_score",
            "test_product_nav_fund_detail_and_missing",
            "test_product_nav_allocation_from_real_nav",
            "test_product_nav_simulation_from_real_nav",
            "test_product_nav_recommendation_always_no_action",
            "test_sim_confirm_from_real_nav",
            "test_product_nav_screening_filters_facets_pagination",
            "test_product_nav_detail_chart_drawdown_downsample",
            "test_product_nav_basket_allocation_restricted",
            "test_product_nav_script_nodes_and_count"):
        assert f"tests/test_quant2_product_nav.py::{node}" in script


def test_product_nav_screening_filters_facets_pagination(
        client, on, db_session_factory):
    _seed_pool(db_session_factory)
    login(client)
    cov = client.get("/api/v1/quant2/product/nav/coverage").json()
    cats = {c["category"]: c for c in cov["coverage"]["categories"]}
    assert cats["混合型"]["funds_with_nav"] == 3
    assert cats["混合型"]["funds_with_252_samples"] == 2
    assert cov["coverage"]["funds_with_252_samples"] == 5
    assert 0 < cov["coverage"]["coverage_pct"] < 1
    # Pagination meta + disjoint pages covering the pool.
    r1 = client.get("/api/v1/quant2/product/nav/funds", params={
        "min_samples": 252, "limit": 2, "offset": 0}).json()
    r2 = client.get("/api/v1/quant2/product/nav/funds", params={
        "min_samples": 252, "limit": 2, "offset": 4}).json()
    assert r1["total"] == 5 and r1["has_more"] is True
    assert r1["page"] == 1 and r1["pages"] == 3
    assert r2["has_more"] is False and len(r2["items"]) == 1
    codes = [i["fund_code"] for i in r1["items"] + r2["items"]]
    assert len(set(codes)) == 3
    # Metric filters: impossible volatility cap -> honest EMPTY,
    # accounting names the metric filter, score not re-based.
    r = client.get("/api/v1/quant2/product/nav/funds", params={
        "min_samples": 252, "max_volatility": 0.0001}).json()
    assert r["status"] == "EMPTY" and r["items"] == []
    assert r["accounting"]["metric_filtered_out"] == 5
    assert r["accounting"]["filters_applied"] == {
        "max_volatility": 0.0001}
    # Fee filter uses percent points (seeded fee = 1.40).
    r = client.get("/api/v1/quant2/product/nav/funds", params={
        "min_samples": 252, "max_fee_pct": 1.0}).json()
    assert r["total"] == 0
    r = client.get("/api/v1/quant2/product/nav/funds", params={
        "min_samples": 252, "max_fee_pct": 2.0,
        "sort": "fee"}).json()
    assert r["total"] == 5
    # Out-of-range filter rejected by validation, not clamped.
    r = client.get("/api/v1/quant2/product/nav/funds", params={
        "min_score": 101})
    assert r.status_code == 422


def test_product_nav_detail_chart_drawdown_downsample(
        client, on, db_session_factory):
    with db_session_factory() as db:
        _seed_fund(db, "110011", "长历史混合A", "混合型", days=2000,
                   drift=0.0004, amp=0.01)
    login(client)
    body = client.get("/api/v1/quant2/product/nav/funds/110011",
                      params={"series_limit": 5}).json()
    assert body["status"] == "OK"
    assert body["chart_total_points"] == 2000
    assert body["chart_downsample_step"] == 3
    assert 0 < len(body["chart"]) <= 751
    assert body["chart"][-1]["date"] == str(END)
    assert all(p["drawdown"] <= 0 for p in body["chart"])
    assert min(p["drawdown"] for p in body["chart"]) < 0
    assert body["label"] == "EXPERIMENTAL_UNVERIFIED"
    assert body["available_at"] == "UNKNOWN"
    # NO_NAV detail carries an empty chart contract for the UI.
    with db_session_factory() as db:
        db.add(Quant2Fund(code="999999", name="无净值基金",
                          fund_type="混合型", source="test_fixture"))
        db.commit()
    body = client.get("/api/v1/quant2/product/nav/funds/999999").json()
    assert body["status"] == "NO_NAV_DATA" and body["chart"] == []


def test_product_nav_basket_allocation_restricted(
        client, on, db_session_factory):
    _seed_pool(db_session_factory)
    login(client)
    # Basket flow: allocation restricted to the picked codes only.
    r = client.post("/api/v1/quant2/product/nav/allocation",
                    json={"amount": "50000", "horizon_days": 365,
                          "risk_profile": "aggressive",
                          "max_funds": 2, "cash_reserve_ratio": 0.05,
                          "min_samples": 60, "max_stale_days": 3650,
                          "fund_codes": ["110011", "110020"]},
                    headers=_csrf(client))
    body = r.json()
    assert body["status"] == "FEASIBLE_EXPERIMENTAL", body
    assert {p["fund_code"] for p in body["positions"]} <= \
        {"110011", "110020"}
    assert body["label"] == "EXPERIMENTAL_UNVERIFIED"
    assert body["explicit_basket"] is True
    assert body["cap_widened_for_explicit_basket"] is True
    assert body["per_fund_cap_effective"] > \
        body["per_fund_cap_profile"]
    # Unknown basket code is accounted, never silently substituted.
    r = client.post("/api/v1/quant2/product/nav/allocation",
                    json={"amount": "50000", "risk_profile": "balanced",
                          "fund_codes": ["123456"],
                          "max_stale_days": 3650},
                    headers=_csrf(client))
    body = r.json()
    assert body["status"] == "INFEASIBLE"
    assert body["positions"] == []
    assert body["accounting"]["missing_requested_codes"] == ["123456"]
