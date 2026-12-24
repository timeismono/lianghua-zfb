"""S08 product API: switch-off 403 DISABLED, unauthenticated 401,
normal compute, D-grade rejection passthrough, sim ledger flow."""
from datetime import date, timedelta

import pytest

from app.config import settings
from tests.conftest import login

CUTOFF = "2026-12-24T00:00:00+00:00"
AVAIL = "2026-12-23T00:00:00+00:00"


@pytest.fixture()
def on(monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    for name in ("quant2_allocation_enabled", "quant2_simulation_enabled",
                 "quant2_recommendation_enabled", "quant2_sim_enabled"):
        monkeypatch.setattr(settings, name, True)


def _csrf(client):
    return {"X-CSRF-Token": client.cookies.get("pfm_csrf")}


def _alloc_body(grade="B"):
    return {
        "amount": "100000", "horizon_days": 365,
        "risk_profile": "balanced", "cutoff": CUTOFF,
        "candidates": [
            {"fund_code": "110011", "score": 80, "data_grade": grade,
             "available_at": AVAIL, "industry": "tech",
             "expected_drawdown": 0.10, "liquidity_score": 0.9},
            {"fund_code": "110020", "score": 70, "data_grade": "A",
             "available_at": AVAIL, "industry": "bank",
             "expected_drawdown": 0.08, "liquidity_score": 0.9},
            {"fund_code": "160119", "score": 60, "data_grade": "C",
             "available_at": AVAIL, "industry": "health",
             "expected_drawdown": 0.09, "liquidity_score": 0.9},
            {"fund_code": "270042", "score": 50, "data_grade": "B",
             "available_at": AVAIL, "industry": "energy",
             "expected_drawdown": 0.07, "liquidity_score": 0.9},
        ],
    }


def test_master_switch_off_404(client, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", False)
    login(client)
    r = client.get("/api/v1/quant2/product/status")
    assert r.status_code == 404


def test_unauthenticated_401(client, on):
    assert client.get("/api/v1/quant2/product/status").status_code == 401
    r = client.post("/api/v1/quant2/allocation/compute",
                    json=_alloc_body())
    assert r.status_code == 401


def test_feature_switch_off_403_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quant2_allocation_enabled", False)
    login(client)
    r = client.post("/api/v1/quant2/allocation/compute",
                    json=_alloc_body(), headers=_csrf(client))
    assert r.status_code == 403
    assert r.json()["detail"]["status"] == "DISABLED"
    assert r.json()["detail"]["gate"]


def test_allocation_compute_and_d_grade_rejected(client, on):
    login(client)
    r = client.post("/api/v1/quant2/allocation/compute",
                    json=_alloc_body(), headers=_csrf(client))
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "FEASIBLE"
    assert body["data_time"] == CUTOFF
    assert body["accepted_data_grades"] == ["A", "B", "C"]
    assert body["model_weights"] == {"qlib": 0, "chronos": 0}
    assert body["gate"]
    # D-grade candidate is rejected, never upgraded into positions.
    r2 = client.post("/api/v1/quant2/allocation/compute",
                     json=_alloc_body(grade="D"), headers=_csrf(client))
    assert r2.status_code == 200
    rejected = {x["fund_code"]: x["reason"]
                for x in r2.json()["rejected"]}
    assert rejected["110011"] == "data_grade_not_accepted"
    assert "110011" not in {p["fund_code"]
                            for p in r2.json()["positions"]}


def test_simulation_compute_and_d_grade_rejected(client, on):
    login(client)
    start = date(2026, 1, 1)
    points = [{"date": str(start + timedelta(days=i)),
               "daily_return": 0.001 if i % 2 else -0.0005}
              for i in range(120)]

    def body(grade):
        return {"cutoff": CUTOFF, "horizons": [7, 30], "n_paths": 200,
                "series": [{"fund_code": "110011", "weight": 1.0,
                            "data_grade": grade, "available_at": AVAIL,
                            "daily_returns": points}]}
    r = client.post("/api/v1/quant2/simulation/compute", json=body("B"),
                    headers=_csrf(client))
    assert r.status_code == 200
    assert r.json()["status"] == "OK"
    assert r.json()["horizons"]["30"]["status"] == "OK"
    r2 = client.post("/api/v1/quant2/simulation/compute", json=body("D"),
                     headers=_csrf(client))
    assert r2.json()["status"] == "INVALID_INPUT"
    assert r2.json()["rejected"][0]["reason"] == "data_grade_not_accepted"


def test_recommendation_no_action_default(client, on):
    login(client)
    r = client.post("/api/v1/quant2/recommendation/compute",
                    json={"cutoff": CUTOFF, "total_amount": "100000"},
                    headers=_csrf(client))
    assert r.status_code == 200
    assert r.json()["status"] == "NO_ACTION"
    assert r.json()["recommendations"][0]["action"] == "NO_ACTION"
    assert r.json()["recommendations"][0]["requires_confirmation"] is True


def test_sim_ledger_flow(client, on):
    login(client)
    r = client.post("/api/v1/quant2/sim/accounts",
                    json={"name": "sim1", "initial_cash_cny": "100000"},
                    headers=_csrf(client))
    assert r.status_code == 200
    acct = r.json()["id"]
    r = client.post(f"/api/v1/quant2/sim/accounts/{acct}/subscribe",
                    json={"fund_code": "110011", "amount_cny": "10000",
                          "submitted_at": "2026-12-21T10:00:00+08:00"},
                    headers=_csrf(client))
    assert r.status_code == 200
    order = r.json()
    assert order["status"] == "pending"
    r = client.post(f"/api/v1/quant2/sim/accounts/{acct}/confirm",
                    json={"as_of": "2026-12-31",
                          "navs": [{"fund_code": "110011",
                                    "nav_date": order["nav_date"],
                                    "nav": "2.0"}]},
                    headers=_csrf(client))
    assert r.status_code == 200
    assert len(r.json()["confirmed"]) == 1
    r = client.get(f"/api/v1/quant2/sim/accounts/{acct}")
    assert r.status_code == 200
    assert r.json()["positions"]["110011"] == "5000.00"
    assert r.json()["cash"]["cash_cny"] == "90000.00"


def test_sim_switch_off_403(client, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quant2_sim_enabled", False)
    login(client)
    r = client.post("/api/v1/quant2/sim/accounts",
                    json={"name": "x", "initial_cash_cny": "1000"},
                    headers=_csrf(client))
    assert r.status_code == 403
    assert r.json()["detail"]["status"] == "DISABLED"


def test_sim_cross_user_access_404(client, on):
    login(client)  # owner
    r = client.post("/api/v1/quant2/sim/accounts",
                    json={"name": "mine", "initial_cash_cny": "50000"},
                    headers=_csrf(client))
    assert r.status_code == 200
    acct = r.json()["id"]
    assert client.get(f"/api/v1/quant2/sim/accounts/{acct}").status_code == 200
    client.post("/api/v1/auth/logout", headers=_csrf(client))
    r = client.post("/api/v1/auth/login",
                    json={"username": "other",
                          "password": "OtherPassword!2026"})
    assert r.status_code == 200
    # other user: GET/subscribe/redeem/confirm/settle all 404,
    # indistinguishable from a nonexistent account
    assert client.get(
        f"/api/v1/quant2/sim/accounts/{acct}").status_code == 404
    assert client.get(
        "/api/v1/quant2/sim/accounts/nonexistent").status_code == 404
    for path, body in (
        ("subscribe", {"fund_code": "110011", "amount_cny": "100",
                       "submitted_at": "2026-12-21T10:00:00+08:00"}),
        ("redeem", {"fund_code": "110011", "shares": "1",
                    "submitted_at": "2026-12-21T10:00:00+08:00"}),
        ("confirm", {"as_of": "2026-12-31",
                     "navs": [{"fund_code": "110011",
                               "nav_date": "2026-12-21", "nav": "2.0"}]}),
        ("settle-cash", {"as_of": "2026-12-31"}),
    ):
        r = client.post(f"/api/v1/quant2/sim/accounts/{acct}/{path}",
                        json=body, headers=_csrf(client))
        assert r.status_code == 404, (path, r.status_code)
