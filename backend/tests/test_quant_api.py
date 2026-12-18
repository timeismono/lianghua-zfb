"""Quant API + scheduler lifecycle. Synthetic NAV only; worker is stubbed."""
from datetime import date, datetime, timedelta, timezone

import pytest

from app import quant_service
from app.models import DailyQuote, Fund, QuantJob
from tests.conftest import login

START = date(2024, 1, 2)
CUTOFF = "2024-02-15T00:00:00+00:00"


def seed_fund(db, fund_id="F1", days=40, base=1.0):
    db.add(Fund(id=fund_id, market="CN", code="000001", share_class="A", name="Synthetic"))
    for i in range(days):
        day = START + timedelta(days=i)
        value = f"{base * (1 + 0.001 * i):.6f}"
        db.add(DailyQuote(market="CN", code="000001", share_class="A", kind="nav", day=day,
                          payload=dict(market="CN", code="000001", share_class="A", kind="nav",
                                       date=day.isoformat(), source="fixture", value=value,
                                       accumulated_nav=value,
                                       available_at=f"{day.isoformat()}T20:00:00+08:00")))
    db.commit()


@pytest.fixture()
def enabled(monkeypatch):
    monkeypatch.setenv("QUANT_ENABLED", "true")
    monkeypatch.setenv("QUANT_FUNDS", "F1")
    monkeypatch.setenv("QUANT_SOURCES", "fixture")


def _headers(client):
    return {"X-CSRF-Token": client.cookies.get("pfm_csrf")}


def _payload(**overrides):
    payload = dict(model_key="chronos3_mini", fund_id="F1", cutoff_at=CUTOFF)
    payload.update(overrides)
    return payload


def test_default_off_is_404(client, db_session_factory, monkeypatch):
    monkeypatch.delenv("QUANT_ENABLED", raising=False)
    with db_session_factory() as db:
        seed_fund(db)
    login(client)
    assert client.get("/api/v1/quant/models").status_code == 404
    assert client.post("/api/v1/quant/jobs", headers=_headers(client),
                       json=_payload()).status_code == 404
    assert client.get("/api/v1/funds/F1/forecasts").status_code == 404
    assert client.get("/api/v1/quant/jobs").status_code == 404


def test_auth_csrf_and_validation(client, db_session_factory, enabled):
    with db_session_factory() as db:
        seed_fund(db)
    assert client.get("/api/v1/quant/models").status_code == 401
    login(client)
    models = client.get("/api/v1/quant/models").json()
    assert {m["model_key"] for m in models} == {"qlib_lgbm", "chronos3_mini"}
    assert all(m["default_horizon"] == 20 for m in models)
    assert client.post("/api/v1/quant/jobs", json=_payload()).status_code == 403  # CSRF
    headers = _headers(client)
    for bad in (_payload(horizon=0), _payload(horizon=61), _payload(model_key="gpt"),
                _payload(url="http://evil.example"), _payload(fund_id="NOPE"),
                _payload(cutoff_at="2024-03-01T00:00:00")):  # naive cutoff
        assert client.post("/api/v1/quant/jobs", headers=headers, json=bad).status_code in (404, 422)
    # Baseline needs >=120 disclosures; 40 must fail fast, not queue a doomed job.
    response = client.post("/api/v1/quant/jobs", headers=headers,
                           json=_payload(model_key="qlib_lgbm"))
    assert response.status_code == 422 and "insufficient_history" in response.json()["detail"]


def test_job_lifecycle_idempotency_and_owner_isolation(client, db_session_factory, enabled):
    with db_session_factory() as db:
        seed_fund(db)
    login(client)
    headers = _headers(client)
    created = client.post("/api/v1/quant/jobs", headers=headers,
                          json=_payload(idempotency_key="job-1"))
    assert created.status_code == 201
    job = created.json()
    assert job["status"] == "pending" and job["horizon"] == 20
    assert job["snapshot_points"] == 40 and len(job["snapshot_hash"]) == 64
    replay = client.post("/api/v1/quant/jobs", headers=headers,
                         json=_payload(idempotency_key="job-1"))
    assert replay.status_code == 200 and replay.json()["id"] == job["id"]

    def stub_worker(model_key, payload):
        assert model_key == "chronos3_mini" and len(payload["series"]) == 40
        assert "url" not in payload and "path" not in payload
        return {
            "model_version": "chronos-3-mini@5cb6b99",
            "forecasts": [{"step": s, "q10": 1.0, "q50": 1.1, "q90": 1.25}
                          for s in range(1, payload["horizon"] + 1)],
            "evaluation": {"note": "stub"},
            "risk": {"quantile_width_last": 0.25},
            "elapsed_ms": 12.5,
        }

    with db_session_factory() as db:
        done = quant_service.run_once(db, worker_client=stub_worker)
        assert done.status == "succeeded" and done.attempts == 1
        assert done.evaluation["risk"]["quantile_width_last"] == 0.25
    fetched = client.get(f"/api/v1/quant/jobs/{job['id']}").json()
    assert fetched["status"] == "succeeded"
    listed = client.get("/api/v1/quant/jobs").json()
    assert [row["id"] for row in listed] == [job["id"]]
    assert listed[0]["snapshot_points"] == 40
    forecasts = client.get("/api/v1/funds/F1/forecasts").json()
    assert len(forecasts["forecasts"]) == 20
    assert forecasts["forecasts"][0]["quantile_width"] == "0.25000000"

    # Another user cannot see the job or its forecasts.
    client.post("/api/v1/auth/logout", headers=headers)
    assert client.post("/api/v1/auth/login", json={
        "username": "other", "password": "OtherPassword!2026"}).status_code == 200
    assert client.get(f"/api/v1/quant/jobs/{job['id']}").status_code == 404
    assert client.get("/api/v1/quant/jobs").json() == []
    assert client.get("/api/v1/funds/F1/forecasts").json()["forecasts"] == []


def test_worker_failure_is_isolated_and_backtest_type(client, db_session_factory, enabled):
    with db_session_factory() as db:
        seed_fund(db)
    login(client)
    headers = _headers(client)
    created = client.post("/api/v1/quant/backtests", headers=headers, json=_payload())
    assert created.status_code == 201 and created.json()["job_type"] == "backtest"

    def failing_worker(model_key, payload):
        raise RuntimeError("inference_unavailable: worker unreachable (URLError)")

    with db_session_factory() as db:
        done = quant_service.run_once(db, worker_client=failing_worker)
        assert done.status == "failed"
        assert done.failure_reason.startswith("inference_unavailable")
    # Main API is unaffected by the quant failure.
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/api/v1/quant/models").status_code == 200
    assert client.get("/api/v1/funds").status_code == 200


def test_stale_claim_recovery(db_session_factory, enabled):
    with db_session_factory() as db:
        seed_fund(db)
        owner_id = db.query(Fund).first()  # placeholder to keep session warm
        from app.models import User
        owner = db.query(User).filter_by(username="owner").one()
        job = QuantJob(owner_id=owner.id, fund_id="F1", share_class="A",
                       model_key="chronos3_mini", status="running", horizon=20,
                       cadence="daily", cutoff_at=datetime(2024, 3, 1, tzinfo=timezone.utc),
                       params={}, snapshot={"series": [], "benchmark_series": []},
                       attempts=1,
                       claimed_at=datetime.now(timezone.utc) - timedelta(hours=2))
        db.add(job)
        db.commit()
        claimed = quant_service.claim_next_job(db)
        assert claimed is not None and claimed.id == job.id and claimed.attempts == 2


def _bench_obs(day_offset=0, **overrides):
    day = START + timedelta(days=day_offset)
    obs = dict(index_code="CSI300", obs_date=day.isoformat(),
               available_at=f"{day.isoformat()}T20:00:00+08:00",
               value="3500.5", source="fixture")
    obs.update(overrides)
    return obs


def test_benchmark_import_gates_and_duplicate_409(client, db_session_factory, enabled, monkeypatch):
    login(client)
    headers = _headers(client)
    # CSRF required.
    assert client.post("/api/v1/quant/benchmarks",
                       json={"observations": [_bench_obs()]}).status_code == 403
    created = client.post("/api/v1/quant/benchmarks", headers=headers,
                          json={"observations": [_bench_obs(0), _bench_obs(1)]})
    assert created.status_code == 201 and created.json()["created"] == 2
    # Duplicate (same owner/index/date/source) -> 409, batch rolled back.
    dup = client.post("/api/v1/quant/benchmarks", headers=headers,
                      json={"observations": [_bench_obs(2), _bench_obs(0)]})
    assert dup.status_code == 409
    # available_at before obs_date, naive time, unauthorised source, extra field.
    for bad in (_bench_obs(3, available_at="2024-01-04T20:00:00+08:00"),
                _bench_obs(3, available_at="2024-01-05T20:00:00"),
                _bench_obs(3, source="scraped"),
                _bench_obs(3, url="http://evil.example"),
                _bench_obs(3, value="-1")):
        assert client.post("/api/v1/quant/benchmarks", headers=headers,
                           json={"observations": [bad]}).status_code == 422
    # Default-off hides the route entirely.
    monkeypatch.delenv("QUANT_ENABLED", raising=False)
    assert client.post("/api/v1/quant/benchmarks", headers=headers,
                       json={"observations": [_bench_obs(9)]}).status_code == 404


def test_nav_stats_real_series_and_empty_state(client, db_session_factory, enabled, monkeypatch):
    with db_session_factory() as db:
        seed_fund(db, days=40)  # value grows 0.1%/day from 1.0
        db.add(Fund(id="F2", market="CN", code="000002", share_class="A", name="Empty"))
        db.commit()
    login(client)
    body = client.get("/api/v1/quant/funds/F1/nav-stats?limit=10").json()
    assert body["stats"]["points"] == 40
    assert body["stats"]["nav_basis"] == "total_return"
    assert len(body["series"]) == 10
    assert body["series"][-1]["date"] == body["stats"]["latest_date"]
    # 30 calendar days before latest (day 39) is day 9: 1.039/1.009-1.
    assert abs(body["stats"]["return_30d_pct"] - (1.039 / 1.009 - 1) * 100) < 0.01
    assert body["stats"]["max_drawdown_pct"] == 0.0  # monotonic series
    assert body["stats"]["volatility_annual_pct"] is not None
    empty = client.get("/api/v1/quant/funds/F2/nav-stats").json()
    assert empty["stats"]["points"] == 0 and empty["series"] == []
    assert empty["stats"]["return_30d_pct"] is None
    assert client.get("/api/v1/quant/funds/NOPE/nav-stats").status_code == 404
    monkeypatch.delenv("QUANT_ENABLED", raising=False)
    assert client.get("/api/v1/quant/funds/F1/nav-stats").status_code == 404
    assert client.get("/api/v1/quant/validation").status_code == 404


def test_validation_pending_then_partial_scoring(client, db_session_factory, enabled):
    from app.models import QuantForecast
    with db_session_factory() as db:
        seed_fund(db, days=40)
        owner_id = db.query(__import__("app.models", fromlist=["User"]).User.id).filter_by(username="owner").one()[0]
        job = QuantJob(owner_id=owner_id, fund_id="F1", share_class="A",
                       model_key="chronos3_mini", status="succeeded", horizon=3,
                       cutoff_at=datetime(2024, 2, 10, tzinfo=timezone.utc),
                       snapshot={"series": [{"nav_date": "2024-02-10", "nav_basis": "total_return"}]},
                       snapshot_hash="x")
        db.add(job)
        db.flush()
        for step in (1, 2, 3):
            db.add(QuantForecast(job_id=job.id, owner_id=owner_id, fund_id="F1",
                                 share_class="A", step=step, point_value="1.040",
                                 q10="1.030", q50="1.040", q90="1.050"))
        db.commit()
        job_id = job.id
    login(client)
    # No disclosures after snapshot last date yet -> pending, unscored.
    body = client.get("/api/v1/quant/validation").json()
    assert body["jobs"][0]["state"] == "pending"
    assert body["jobs"][0]["matured_steps"] == 0
    assert body["jobs"][0]["scoring"] is None
    # Add one disclosed actual after the snapshot (day 40 value 1.040).
    with db_session_factory() as db:
        day = START + timedelta(days=40)
        db.add(DailyQuote(market="CN", code="000001", share_class="A", kind="nav", day=day,
                          payload=dict(market="CN", code="000001", share_class="A", kind="nav",
                                       date=day.isoformat(), source="fixture", value="1.040000",
                                       accumulated_nav="1.040000",
                                       available_at=f"{day.isoformat()}T20:00:00+08:00")))
        db.commit()
    body = client.get("/api/v1/quant/validation").json()
    row = body["jobs"][0]
    assert row["job_id"] == job_id and row["state"] == "partial"
    assert row["matured_steps"] == 1
    assert row["scoring"]["mae_q50"] == 0.0
    assert row["scoring"]["coverage_q10_q90"] == 1.0
    assert row["scoring"]["crps_approx"] > 0
