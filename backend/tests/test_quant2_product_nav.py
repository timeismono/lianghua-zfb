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
                 "quant2_product_nav_enabled",
                 "quant2_product_nav_ondemand_enabled"):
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
        json={"as_of": str(date.today())}, headers=_csrf(client))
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
    assert "exactly 491 required" in script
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
            "test_product_nav_script_nodes_and_count",
            "test_product_nav_ondemand_single_fund_not_stored",
            "test_product_nav_ondemand_errors_and_limiter",
            "test_product_nav_audit_regressions",
            "test_product_nav_pool_cache_invalidation",
            "test_product_nav_audit_regressions_round2"):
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


class _FakeOndemandProvider:
    """In-memory provider double: records or raises, counts calls.
    The product code must never persist what this returns."""

    def __init__(self, records=None, error=None):
        self.records = records or []
        self.error = error
        self.calls = 0

    def get_fund_nav(self, code):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return list(self.records)


def _ondemand_records(days=400, acc=True, end=END):
    from app.quant2.providers.base import NavRecord
    value, out = 1.0, []
    start = end - timedelta(days=days - 1)
    for i in range(days):
        value *= 1.0 + 0.0006 + 0.01 * math.sin(i / 9.0)
        out.append(NavRecord(
            fund_code="999999", nav_date=start + timedelta(days=i),
            unit_nav=Decimal(str(round(value, 6))),
            accumulated_nav=(Decimal(str(round(value, 6)))
                             if acc else None)))
    return out


def _install_ondemand(monkeypatch, provider):
    from app.quant2.api import product_routes
    from app.quant2.services import nav_product_service as navprod
    monkeypatch.setattr(product_routes, "_ondemand_provider",
                        lambda: provider)
    monkeypatch.setattr(product_routes, "_ondemand_limiter",
                        navprod.OnDemandLimiter())


def test_product_nav_ondemand_single_fund_not_stored(
        client, on, db_session_factory, monkeypatch):
    with db_session_factory() as db:
        db.add(Quant2Fund(code="999999", name="未同步混合A",
                          fund_type="混合型", company="测试基金公司",
                          share_class="A",
                          management_fee_pct=Decimal("1.20"),
                          custody_fee_pct=Decimal("0.20"),
                          source="test_fixture"))
        db.commit()
    provider = _FakeOndemandProvider(_ondemand_records())
    _install_ondemand(monkeypatch, provider)
    # akshare_enabled stays OFF: the on-demand switch is the only
    # gate for this narrow path and opens no collection route.
    monkeypatch.setattr(settings, "akshare_enabled", False)
    login(client)
    # Own switch off -> 403 DISABLED naming it, no upstream call.
    monkeypatch.setattr(
        settings, "quant2_product_nav_ondemand_enabled", False)
    r = client.post("/api/v1/quant2/product/nav/ondemand/999999",
                    json={}, headers=_csrf(client))
    assert r.status_code == 403
    assert r.json()["detail"]["switch"] == \
        "quant2_product_nav_ondemand_enabled"
    assert provider.calls == 0
    monkeypatch.setattr(
        settings, "quant2_product_nav_ondemand_enabled", True)
    # No CSRF -> rejected before any upstream call.
    r = client.post("/api/v1/quant2/product/nav/ondemand/999999",
                    json={})
    assert r.status_code in (401, 403)
    assert provider.calls == 0
    r = client.post("/api/v1/quant2/product/nav/ondemand/999999",
                    json={"series_limit": 10}, headers=_csrf(client))
    body = r.json()
    assert r.status_code == 200, body
    assert provider.calls == 1
    assert body["status"] == "OK"
    assert body["stored"] is False
    assert body["persistence"] == "not_stored_memory_only"
    assert body["stored_nav_records"] == 0
    assert body["source"] == \
        "akshare_fund_open_fund_info_em_ondemand"
    assert body["fetched_at"]
    # Single fund: descriptive metrics yes, experimental score no.
    assert body["experimental_score"] is None
    assert body["score_unavailable_reason"] == \
        "single_fund_no_peer_pool_ondemand_not_scored"
    assert body["samples"] == 399
    assert body["return_1y"] is not None
    assert body["max_drawdown"] <= 0
    assert body["nav_basis"] == "accumulated_nav_total_return"
    assert body["series_total"] == 400
    assert body["series_returned"] == 10
    assert body["chart"][-1]["date"] == str(END)
    assert body["label"] == "EXPERIMENTAL_UNVERIFIED"
    assert body["available_at"] == "UNKNOWN"
    assert body["pit_qualified"] is False
    assert body["not_investment_advice"] is True
    assert body["model_weights"] == {"qlib": 0, "chronos": 0}
    assert body["gate"]["gate_status"] == "BLOCKED"
    # Nothing landed in the business tables.
    with db_session_factory() as db:
        assert db.query(Quant2FundNav).count() == 0
    # Status endpoint discloses the dedicated switch.
    r = client.get("/api/v1/quant2/product/status")
    assert r.json()["switches"]["product_nav_ondemand"] is True


def test_product_nav_ondemand_errors_and_limiter(
        client, on, db_session_factory, monkeypatch):
    from app.quant2.providers.base import ProviderUnavailable
    with db_session_factory() as db:
        db.add(Quant2Fund(code="999999", name="未同步混合A",
                          fund_type="混合型", source="test_fixture"))
        db.commit()
    login(client)
    url = "/api/v1/quant2/product/nav/ondemand/999999"
    # Archive missing -> 404 and upstream never touched.
    provider = _FakeOndemandProvider(_ondemand_records())
    _install_ondemand(monkeypatch, provider)
    r = client.post("/api/v1/quant2/product/nav/ondemand/123456",
                    json={}, headers=_csrf(client))
    assert r.status_code == 404
    assert r.json()["detail"]["status"] == "NOT_IN_DATA_CENTER"
    assert provider.calls == 0
    # Malformed code -> 422, still no upstream call.
    r = client.post("/api/v1/quant2/product/nav/ondemand/abc",
                    json={}, headers=_csrf(client))
    assert r.status_code == 422
    assert provider.calls == 0
    # No-NAV-page upstream shape -> honest 422 (not "not found").
    _install_ondemand(monkeypatch, _FakeOndemandProvider(error=
        ProviderUnavailable("Data_netWorthTrend is not defined")))
    r = client.post(url, json={}, headers=_csrf(client))
    assert r.status_code == 422
    assert r.json()["detail"]["status"] == "UPSTREAM_HTML_OR_NO_NAV_PAGE_UNRESOLVED"
    # Upstream rate limit -> 429.
    _install_ondemand(monkeypatch, _FakeOndemandProvider(error=
        ProviderUnavailable("HTTP 429 too many requests")))
    r = client.post(url, json={}, headers=_csrf(client))
    assert r.status_code == 429
    assert r.json()["detail"]["status"] == "UPSTREAM_RATE_LIMITED"
    # Other upstream failure -> 502, nothing stored.
    _install_ondemand(monkeypatch, _FakeOndemandProvider(error=
        ProviderUnavailable("connection reset")))
    r = client.post(url, json={}, headers=_csrf(client))
    assert r.status_code == 502
    assert r.json()["detail"]["status"] == "UPSTREAM_UNAVAILABLE"
    # Empty upstream series -> honest 422, never demo data.
    _install_ondemand(monkeypatch, _FakeOndemandProvider([]))
    r = client.post(url, json={}, headers=_csrf(client))
    assert r.status_code == 422
    assert r.json()["detail"]["status"] == "NO_NAV_DATA_UPSTREAM"
    # Accumulated NAV missing -> WARNING basis disclosed.
    _install_ondemand(monkeypatch, _FakeOndemandProvider(
        _ondemand_records(acc=False)))
    r = client.post(url, json={}, headers=_csrf(client))
    assert r.status_code == 200, r.text
    assert r.json()["nav_basis"] == "WARNING_unit_nav_unadjusted"
    # Limiter: immediate second fetch refused locally, upstream
    # called exactly once.
    provider = _FakeOndemandProvider(_ondemand_records())
    _install_ondemand(monkeypatch, provider)
    r = client.post(url, json={}, headers=_csrf(client))
    assert r.status_code == 200
    r = client.post(url, json={}, headers=_csrf(client))
    assert r.status_code == 429
    assert r.json()["detail"]["status"] == "RATE_LIMITED_LOCAL"
    assert r.json()["detail"]["reason"] == "ondemand_cooldown"
    assert provider.calls == 1
    with db_session_factory() as db:
        assert db.query(Quant2FundNav).count() == 0


def test_product_nav_audit_regressions(client, on, db_session_factory):
    """2026-12-29 adversarial audit fixes, each reproduced first:
    future-dated NAV treated as extra-fresh, unbounded simulation
    work, cent-rounding negative cash, silent basket drops /
    category-cap widening, duplicate-source confirm pricing."""
    _seed_pool(db_session_factory)
    with db_session_factory() as db:
        _seed_fund(db, "888888", "未来净值混合A", "混合型",
                   end=date(2027, 6, 1))
    login(client)
    # Future latest NAV: flagged, failed by the stale filter,
    # rejected by allocation even with a wide stale allowance.
    body = client.get("/api/v1/quant2/product/nav/funds", params={
        "min_samples": 60, "limit": 50}).json()
    fut = [i for i in body["items"] if i["fund_code"] == "888888"]
    assert fut and fut[0]["latest_nav_in_future"] is True
    assert fut[0]["stale_days"] < 0
    body = client.get("/api/v1/quant2/product/nav/funds", params={
        "min_samples": 60, "limit": 50,
        "max_stale_days": 3650}).json()
    assert "888888" not in [i["fund_code"] for i in body["items"]]
    r = client.post("/api/v1/quant2/product/nav/allocation", json={
        "amount": "50000", "risk_profile": "aggressive",
        "max_funds": 2, "min_samples": 60, "max_stale_days": 3650,
        "fund_codes": ["888888", "110011"]}, headers=_csrf(client))
    body = r.json()
    assert {"fund_code": "888888",
            "reason": "latest_nav_in_future",
            "latest_nav_date": "2027-06-01"} in body["rejected"]
    assert "888888" not in [p["fund_code"]
                            for p in body["positions"]]
    # Simulation work bound + horizon cap.
    for payload, reason in (
            ({"positions": [{"fund_code": "110011", "weight": 1.0}],
              "horizons": [3650], "n_paths": 20000},
             "simulation_work_too_large_reduce_paths_or_horizon"),
            ({"positions": [{"fund_code": "110011", "weight": 1.0}],
              "horizons": [3651], "n_paths": 100},
             "simulation_parameters_out_of_range")):
        r = client.post("/api/v1/quant2/product/nav/simulation",
                        json=payload, headers=_csrf(client))
        assert r.json()["status"] == "INVALID_INPUT"
        assert reason in r.json()["reasons"]
    # Tiny amount: cent rounding must never make cash negative.
    r = client.post("/api/v1/quant2/product/nav/allocation", json={
        "amount": "0.02", "risk_profile": "aggressive",
        "max_funds": 3, "cash_reserve_ratio": 0.05,
        "min_samples": 60, "max_stale_days": 3650,
        "fund_codes": ["110011", "110020", "270042"]},
        headers=_csrf(client))
    body = r.json()
    assert body["status"] == "FEASIBLE_EXPERIMENTAL", body
    assert Decimal(body["cash_amount"]) >= 0
    assert sum(Decimal(p["amount"]) for p in body["positions"]) \
        + Decimal(body["cash_amount"]) == Decimal("0.02")
    # Auto allocation: category cap disclosed, drops named.
    r = client.post("/api/v1/quant2/product/nav/allocation", json={
        "amount": "100000", "risk_profile": "aggressive",
        "max_funds": 3, "min_samples": 252,
        "max_stale_days": 3650}, headers=_csrf(client))
    body = r.json()
    assert body["status"] == "FEASIBLE_EXPERIMENTAL", body
    assert body["category_cap_effective"] == 0.60
    assert body["cap_widened_for_explicit_basket"] is False
    assert body["not_selected_fund_codes"]
    assert not set(body["not_selected_fund_codes"]) & {
        p["fund_code"] for p in body["positions"]}
    # Explicit same-category basket: category-cap widening to
    # 1.0 is disclosed even though it is not the per-fund cap.
    r = client.post("/api/v1/quant2/product/nav/allocation", json={
        "amount": "50000", "risk_profile": "aggressive",
        "max_funds": 2, "min_samples": 60, "max_stale_days": 3650,
        "fund_codes": ["110020", "270042"]}, headers=_csrf(client))
    body = r.json()
    assert body["status"] == "FEASIBLE_EXPERIMENTAL", body
    assert body["category_cap_effective"] == 1.0
    assert body["cap_widened_for_explicit_basket"] is True
    # Sim confirm duplicate (fund, date): accumulated-complete
    # row wins over an alphabetically-earlier incomplete source.
    r = client.post("/api/v1/quant2/sim/accounts", json={
        "name": "sim-dup", "initial_cash_cny": "100000"},
        headers=_csrf(client))
    acct = r.json()["id"]
    r = client.post(f"/api/v1/quant2/sim/accounts/{acct}/subscribe",
                    json={"fund_code": "110011",
                          "amount_cny": "10000",
                          "submitted_at": "2026-12-21T10:00:00+08:00"},
                    headers=_csrf(client))
    nav_date = date.fromisoformat(r.json()["nav_date"])
    with db_session_factory() as db:
        db.add(Quant2FundNav(
            fund_code="110011", nav_date=nav_date,
            unit_nav=Decimal("9.999999"), accumulated_nav=None,
            source="aaa_incomplete", available_at=None,
            available_at_basis="unknown"))
        db.commit()
    r = client.post(
        f"/api/v1/quant2/sim/accounts/{acct}/confirm-from-nav",
        json={"as_of": str(date.today())}, headers=_csrf(client))
    confirmed = r.json()["confirmed"]
    assert len(confirmed) == 1
    assert Decimal(confirmed[0]["nav"]) != Decimal("9.999999")
    # Score basis is the eligible pool: searching one fund must
    # not re-base its score, and basket scores match screening.
    full = client.get("/api/v1/quant2/product/nav/funds", params={
        "min_samples": 252, "limit": 50}).json()
    full_score = [i for i in full["items"]
                  if i["fund_code"] == "110020"][0][
                      "experimental_score"]
    searched = client.get("/api/v1/quant2/product/nav/funds",
                          params={"min_samples": 252,
                                  "q": "110020"}).json()
    assert searched["total"] == 1
    assert searched["items"][0]["experimental_score"] == full_score
    assert searched["accounting"]["score_pool_size"] == \
        full["accounting"]["score_pool_size"]
    # Thin fund (30 samples) gets no score even at min_samples=0:
    # fee alone must never manufacture a high rank.
    body = client.get("/api/v1/quant2/product/nav/funds", params={
        "min_samples": 0, "limit": 50}).json()
    thin = [i for i in body["items"]
            if i["fund_code"] == "000001"][0]
    assert thin["experimental_score"] is None
    assert thin["score_unavailable_reason"] == \
        "insufficient_samples_or_factors_for_score"
    # Simulation returns span consecutive common dates: deleting
    # a stretch of one fund's rows shrinks common_days instead
    # of silently stretching its daily returns.
    with db_session_factory() as db:
        _seed_fund(db, "777777", "缺口混合A", "混合型", days=400,
                   drift=0.0006, amp=0.01)
        gap = [r for r in db.query(Quant2FundNav).filter_by(
            fund_code="777777").all()
            if END - timedelta(days=200) <= r.nav_date
            < END - timedelta(days=100)]
        for row in gap:
            db.delete(row)
        db.commit()
    r = client.post("/api/v1/quant2/product/nav/simulation", json={
        "positions": [{"fund_code": "110011", "weight": 0.5},
                      {"fund_code": "777777", "weight": 0.5}],
        "horizons": [30], "n_paths": 200}, headers=_csrf(client))
    assert r.json()["common_days"] == 399 - 100 - 1
    assert r.json()["excluded_gap_intervals"] == 1
    # Water-filling has no ordering bias: equal scores, equal
    # weights.
    from app.quant2.services.nav_product_service import _distribute
    equal = [{"fund_code": f"{i:06d}", "category": f"c{i}",
              "experimental_score": 50.0} for i in range(10)]
    weights = _distribute(equal, 0.95, 0.03, 1.0, 1.0)
    assert weights is not None
    assert max(weights.values()) - min(weights.values()) < 1e-9
    # Basket shrunk by drawdown removal re-widens caps:
    # conservative 4-fund basket losing its crash fund stays
    # feasible with 3 (cap 0.20 profile -> widened per size).
    with db_session_factory() as db:
        _seed_fund(db, "666666", "崩盘股票A", "股票型",
                   drift=-0.002, amp=0.02)
    r = client.post("/api/v1/quant2/product/nav/allocation", json={
        "amount": "50000", "risk_profile": "conservative",
        "max_funds": 4, "min_samples": 60, "max_stale_days": 3650,
        "fund_codes": ["110011", "110020", "270042", "666666"]},
        headers=_csrf(client))
    body = r.json()
    assert body["status"] == "FEASIBLE_EXPERIMENTAL", body
    assert "666666" not in [p["fund_code"]
                            for p in body["positions"]]
    assert "666666" in body["not_selected_fund_codes"]
    # Basket funds excluded for no-NAV / thin samples are named
    # with reasons, never silently dropped.
    r = client.post("/api/v1/quant2/product/nav/allocation", json={
        "amount": "50000", "risk_profile": "aggressive",
        "max_funds": 3, "min_samples": 60, "max_stale_days": 3650,
        "fund_codes": ["110011", "000001", "999999"]},
        headers=_csrf(client))
    excluded = {e["fund_code"]: e["reason"] for e in
                r.json()["accounting"]["excluded_requested"]}
    assert excluded == {"000001": "below_min_samples",
                        "999999": "no_stored_nav"}


def test_product_nav_pool_cache_invalidation(
        client, on, db_session_factory):
    """Metrics cache: repeat screening is identical, and a new
    NAV row (fingerprint change) recomputes instead of serving
    stale samples. Pool cap must not cliff at 2000 funds."""
    from app.quant2.services import nav_product_service as navprod
    assert navprod.MAX_COMPUTE_POOL >= 10000
    _seed_pool(db_session_factory)
    login(client)
    params = {"min_samples": 252, "limit": 50}
    first = client.get("/api/v1/quant2/product/nav/funds",
                       params=params).json()
    second = client.get("/api/v1/quant2/product/nav/funds",
                        params=params).json()
    assert [(i["fund_code"], i["experimental_score"], i["samples"])
            for i in first["items"]] == \
        [(i["fund_code"], i["experimental_score"], i["samples"])
         for i in second["items"]]
    with db_session_factory() as db:
        db.add(Quant2FundNav(
            fund_code="110011", nav_date=END + timedelta(days=1),
            unit_nav=Decimal("1.500000"),
            accumulated_nav=Decimal("1.500000"),
            source="test_fixture", available_at=None,
            available_at_basis="unknown"))
        db.commit()
    third = client.get("/api/v1/quant2/product/nav/funds",
                       params=params).json()
    item = [i for i in third["items"]
            if i["fund_code"] == "110011"][0]
    assert item["samples"] == 400
    assert item["latest_nav_date"] == str(END + timedelta(days=1))


def test_product_nav_audit_regressions_round2(
        client, on, db_session_factory, monkeypatch):
    """Full-audit P1s: amount bounds, confirm as_of/source
    disclosure, ondemand timeout/shape errors, auto-allocation
    category-concentration false INFEASIBLE."""
    _seed_pool(db_session_factory)
    login(client)
    # Oversized amount is a 422, never a quantize 500.
    r = client.post("/api/v1/quant2/product/nav/allocation", json={
        "amount": "1e30", "risk_profile": "balanced"},
        headers=_csrf(client))
    assert r.status_code == 422
    r = client.post("/api/v1/quant2/product/nav/simulation", json={
        "positions": [{"fund_code": "110011", "weight": 1.0}],
        "amount": "1e30"}, headers=_csrf(client))
    assert r.status_code == 422
    # Confirm-from-nav: future as_of rejected; source disclosed.
    r = client.post("/api/v1/quant2/sim/accounts", json={
        "name": "sim-src", "initial_cash_cny": "100000"},
        headers=_csrf(client))
    acct = r.json()["id"]
    client.post(f"/api/v1/quant2/sim/accounts/{acct}/subscribe",
                json={"fund_code": "110011", "amount_cny": "10000",
                      "submitted_at": "2026-12-21T10:00:00+08:00"},
                headers=_csrf(client))
    r = client.post(
        f"/api/v1/quant2/sim/accounts/{acct}/confirm-from-nav",
        json={"as_of": "2999-01-01"}, headers=_csrf(client))
    assert r.status_code == 422
    r = client.post(
        f"/api/v1/quant2/sim/accounts/{acct}/confirm-from-nav",
        json={"as_of": str(date.today())}, headers=_csrf(client))
    body = r.json()
    assert len(body["confirmed"]) == 1
    assert body["nav_sources"][0]["source"] == "test_fixture"
    assert body["nav_sources"][0]["available_at"] == "UNKNOWN"
    assert "late_arriving_nav" in body["nav_sources"][0]
    # Ondemand: provider shape error -> 502, hang -> 504.
    # (999999 archive row already seeded by _seed_pool.)
    url = "/api/v1/quant2/product/nav/ondemand/999999"
    _install_ondemand(monkeypatch, _FakeOndemandProvider(
        error=KeyError("净值日期")))
    r = client.post(url, json={}, headers=_csrf(client))
    assert r.status_code == 502
    assert r.json()["detail"]["status"] == "UPSTREAM_UNAVAILABLE"

    class _SlowProvider:
        def get_fund_nav(self, code):
            import time as _time
            _time.sleep(2)
            return []
    from app.quant2.api import product_routes
    _install_ondemand(monkeypatch, _SlowProvider())
    monkeypatch.setattr(product_routes, "ONDEMAND_TIMEOUT_SECONDS",
                        0.2)
    r = client.post(url, json={}, headers=_csrf(client))
    assert r.status_code == 504
    assert r.json()["detail"]["status"] == "UPSTREAM_TIMEOUT"
    # Auto allocation, category-concentrated pool: shrink/swap
    # must find a feasible subset, not false INFEASIBLE.
    with db_session_factory() as db:
        for i in range(8):
            _seed_fund(db, f"20000{i}", f"集中混合{i}A", "混合型",
                       drift=0.0009, amp=0.006)
        _seed_fund(db, "200100", "分散债券A", "债券型",
                   drift=0.0003, amp=0.001)
        _seed_fund(db, "200101", "分散债券B", "债券型",
                   drift=0.0003, amp=0.001)
    r = client.post("/api/v1/quant2/product/nav/allocation", json={
        "amount": "100000", "risk_profile": "balanced",
        "max_funds": 10, "min_samples": 252,
        "max_stale_days": 3650}, headers=_csrf(client))
    body = r.json()
    assert body["status"] == "FEASIBLE_EXPERIMENTAL", body
    assert abs(sum(p["weight"] for p in body["positions"])
               + body["cash_weight"] - 1.0) < 1e-6
