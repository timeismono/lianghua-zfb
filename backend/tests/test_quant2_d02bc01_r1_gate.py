"""D02-B-C01-R1 residual consumer-chain counterexamples.

Historical model results, frontend consumption, validation
recomputation, worker execution, GET implicit writes and archive
service contracts. DB state is asserted, not only HTTP status.
"""
from __future__ import annotations

import os
import re
import urllib.request
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app import quant_service
from app.api import quant as quant_api
from app.config import settings
from app.models import (DailyQuote, Fund, Quant2FactorExperiment,
                        Quant2ScreeningConfig, QuantForecast, QuantJob,
                        User)
from app.quant2.services import factor_research_service as fr
from app.quant2.services import research_gate_service as gate
from tests.conftest import login
from tests.test_quant2_d02bc01_research_gate import _assert_isolated_pg_url

ROOT = Path(__file__).resolve().parents[2]
UTC = timezone.utc


def _accept_path(env_name: str, fallback: Path) -> Path:
    """R1-P1 P0-02: Docker acceptance reads ONLY the controlled
    evidence mounts named by env vars. In Docker mode a missing
    variable or missing mounted file fails immediately; falling
    back to a host/workspace default path is forbidden. Outside
    Docker (development) the repo path is used and must exist."""
    env_val = os.environ.get(env_name)
    if os.environ.get("D02BC01_DOCKER_ACCEPTANCE") == "1":
        if not env_val:
            raise AssertionError(
                f"{env_name} required in Docker acceptance; "
                "host default fallback forbidden")
        path = Path(env_val)
        if not path.exists():
            raise AssertionError(
                f"{env_name} mount missing in Docker acceptance: {path}")
        return path
    path = Path(env_val) if env_val else fallback
    if not path.exists():
        raise AssertionError(f"acceptance source missing: {path}")
    return path


def _seed_job(db, evaluation=None):
    owner = db.scalar(select(User).where(User.username == "owner"))
    db.add(Fund(id="F1", market="CN", code="000001", share_class="A",
                name="Synthetic"))
    for i in range(5):
        day = date(2024, 1, 2) + timedelta(days=i)
        db.add(DailyQuote(
            market="CN", code="000001", share_class="A", kind="nav",
            day=day, payload=dict(
                market="CN", code="000001", share_class="A", kind="nav",
                date=day.isoformat(), source="fixture", value="1.040000",
                accumulated_nav="1.040000",
                available_at=f"{day.isoformat()}T20:00:00+08:00")))
    job = QuantJob(
        owner_id=owner.id, fund_id="F1", share_class="A",
        model_key="chronos3_mini", status="succeeded", horizon=3,
        cutoff_at=datetime(2024, 1, 6, tzinfo=UTC),
        snapshot={"series": [{"nav_date": "2024-01-06",
                              "nav_basis": "total_return"}]},
        snapshot_hash="x" * 64,
        evaluation=evaluation or {"mae": 0.0286, "median_trend_pct": -0.44,
                                  "risk": {"q10_drawdown_pct": -8.7}})
    db.add(job)
    db.flush()
    for step in (1, 2, 3):  # matured actuals exist in DailyQuote above
        db.add(QuantForecast(job_id=job.id, owner_id=owner.id,
                             fund_id="F1", share_class="A", step=step,
                             point_value=Decimal("1.040"),
                             q10=Decimal("1.030"), q50=Decimal("1.040"),
                             q90=Decimal("1.050")))
    db.commit()
    return job.id


@pytest.fixture()
def quant_on(monkeypatch):
    monkeypatch.setenv("QUANT_ENABLED", "true")
    monkeypatch.setattr(settings, "quality_operator_usernames", "owner")


# P0-1: list/detail/forecasts return archive metadata only.
def test_c01r1_job_out_archive_metadata_only(
        client, db_session_factory, quant_on):
    with db_session_factory() as db:
        job_id = _seed_job(db)
    login(client)
    for body in (client.get("/api/v1/quant/jobs").json()[0],
                 client.get(f"/api/v1/quant/jobs/{job_id}").json(),
                 client.get("/api/v1/funds/F1/forecasts").json()["job"]):
        assert body["evaluation"] is None and body["result"] is None
        assert body["archive_status"] == "LEGACY_UNVERIFIED"
        assert body["gate"]["formal_research_eligible"] is False
        assert "0.0286" not in str(body) and "mae" not in str(body)
    fc = client.get("/api/v1/funds/F1/forecasts").json()
    assert fc["forecasts"] == []
    # Raw NAV browse remains available.
    stats = client.get("/api/v1/quant/funds/F1/nav-stats").json()
    assert stats["stats"]["points"] == 5 and len(stats["series"]) == 5


# P0-1: frontend consumes the gate; no demo/legacy metric fallbacks.
def test_c01r1_frontend_gate_consumption_static():
    q = _accept_path("D02BC01_FRONTEND_QUANT_DIR",
                     ROOT / "frontend/src/modules/quant")
    lab = (q / "QuantLab.vue").read_text()
    assert "isFormalBlocked(researchGate.value" in lab
    assert "gatedForecastRows(formalBlocked.value" in lab
    assert "archiveRunState(j.status)" in lab
    assert "latest?.evaluation" not in lab
    assert "DEMO_RUN_ROWS" not in lab and "demo:1" not in lab
    views = "".join((q / "views" / f).read_text() for f in (
        "OverviewView.vue", "ForecastView.vue", "ModelsView.vue",
        "ValidationView.vue", "HistoryView.vue", "FundView.vue",
        "RiskView.vue"))
    for token in ("0.0286", "0.0273", "−0.44", "−8.7", "演示占位",
                  "示意曲线", "演示曲线"):
        assert token not in views, token
    assert views.count("LEGACY_UNVERIFIED") >= 5
    assert "FORMAL_RESEARCH BLOCKED" in views
    runtime = _accept_path(
        "D02BC01_FRONTEND_TESTS_DIR", ROOT / "frontend/tests") \
        / "quant-gate.runtime.test.mjs"
    assert runtime.is_file() and "gatedForecastRows(true" in \
        runtime.read_text()


# P0-2: validation never invokes scoring, even with matured actuals.
def test_c01r1_validation_scoring_never_called(
        client, db_session_factory, quant_on, monkeypatch):
    calls = {"pinball": 0, "nav": 0}
    real_pinball, real_nav = quant_api._pinball, quant_api._nav_points

    def counting_pinball(*a):
        calls["pinball"] += 1
        return real_pinball(*a)

    def counting_nav(*a):
        calls["nav"] += 1
        return real_nav(*a)

    monkeypatch.setattr(quant_api, "_pinball", counting_pinball)
    monkeypatch.setattr(quant_api, "_nav_points", counting_nav)
    with db_session_factory() as db:
        _seed_job(db)
    login(client)
    body = client.get("/api/v1/quant/validation").json()
    assert calls == {"pinball": 0, "nav": 0}  # actual executions
    row = body["jobs"][0]
    assert row["state"] == "ARCHIVED" and row["scoring"] is None
    assert row["evaluation"] is None and row["result"] is None
    assert row["archive_status"] == "LEGACY_UNVERIFIED"


# P0-3: direct _call_worker refuses before any HTTP/model execution.
def test_c01r1_call_worker_gate_before_http(monkeypatch):
    monkeypatch.setenv("QUANT_ENABLED", "true")
    monkeypatch.setattr(settings, "quality_operator_usernames", "owner")
    http_calls = []
    monkeypatch.setattr(
        urllib.request, "urlopen",
        lambda *a, **k: http_calls.append(a))
    monkeypatch.setattr(
        quant_service, "_worker_url",
        lambda key: http_calls.append(("url", key)) or "http://x/infer")
    with pytest.raises(gate.ResearchGateBlocked):
        quant_service._call_worker(
            "chronos3_mini", {"model_key": "chronos3_mini",
                              "series": [{"value": 1.0}]})
    assert http_calls == []  # request construction/network: 0


# P0-3: private worker /infer boundary + compose deployment state.
def test_c01r1_worker_infer_boundary_blocked(monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "quant_worker_server",
        _accept_path("D02BC01_WORKER_SERVER", ROOT / "quant/server.py"))
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    monkeypatch.delenv("QUANT_FORMAL_RESEARCH_ENABLED", raising=False)
    monkeypatch.setattr(server, "MODEL", "chronos")
    with pytest.raises(PermissionError):
        server.infer({"series": [1.0]})
    compose = _accept_path("D02BC01_COMPOSE_QUANT",
                           ROOT / "compose.quant.yml").read_text()
    assert 'QUANT_FORMAL_RESEARCH_ENABLED: "false"' in compose


# P1-1: GET configs never implicitly writes governance data.
def test_c01r1_get_configs_no_implicit_write(
        client, db_session_factory, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quality_operator_usernames", "")
    login(client)
    with db_session_factory() as db:
        before = db.scalar(select(func.count()).select_from(
            Quant2ScreeningConfig)) or 0
    assert before == 0
    body = client.get("/api/v1/quant2/screener/configs").json()
    assert body["items"][0]["id"] is None
    assert body["items"][0]["persisted"] is False
    assert body["items"][0]["weights"]  # read-only default definition
    with db_session_factory() as db:
        after = db.scalar(select(func.count()).select_from(
            Quant2ScreeningConfig)) or 0
    assert after == before


# P1-2: latest_experiment is a gated metadata projection only.
def test_c01r1_latest_experiment_projection(db_session_factory):
    with db_session_factory() as db:
        exp = Quant2FactorExperiment(
            kind="research", status="COMPLETED",
            result_status="COMPLETED",
            result={"ic": {"results": [{"mean_rank_ic": 0.5}]}})
        db.add(exp)
        db.commit()
        exp_id = exp.id
        out = fr.latest_experiment(db)
        assert out["id"] == exp_id and out["result"] is None
        assert out["archive_status"] == "LEGACY_UNVERIFIED"
        assert out["gate"]["formal_research_eligible"] is False
        assert "mean_rank_ic" not in str(out)
        # Original historical record preserved untouched.
        raw = db.get(Quant2FactorExperiment, exp_id)
        assert raw.result["ic"]["results"][0]["mean_rank_ic"] == 0.5


# Acceptance: PG cleanup refuses unknown database addresses.
def test_c01r1_pg_url_guard_refuses_unknown():
    for bad in ("postgresql+psycopg://u:p@prod-host/business_db",
                "postgresql+psycopg://u:p@localhost/postgres",
                "sqlite:///tmp/x.db"):
        with pytest.raises(AssertionError):
            _assert_isolated_pg_url(bad)
    ok = ("postgresql+psycopg://accept_admin:p@"
          "d02bc01-pg-20261219190000-123456:5432/"
          "d02bc01_accept_123456_tests")
    assert _assert_isolated_pg_url(ok) == ok
    src = Path(__file__).with_name(
        "test_quant2_d02bc01_research_gate.py").read_text()
    assert "drop_all" not in src  # controlled schema cleanup only


# Acceptance script: stage naming, B06 92 + C01 20 + R1 nodes exact.
def test_c01r1_script_nodes_and_stage_naming():
    env_path = os.environ.get("D02BC01_ACCEPTANCE_SCRIPT")
    if env_path:
        path = Path(env_path)
        if not path.is_file():
            raise AssertionError("D02BC01_ACCEPTANCE_SCRIPT unreadable")
        s = path.read_text(encoding="ascii")
    elif os.environ.get("D02BC01_DOCKER_ACCEPTANCE") == "1":
        raise AssertionError("script mount required; fallback forbidden")
    else:
        s = (ROOT / "docs/quant/d02/"
             "D02-B-C01-Docker-PG-Acceptance.ps1").read_text(
                 encoding="ascii")
    assert s.startswith("# D02-B-C01 / D02-B-C01-R1")
    assert '"lianghua-d02bc01"' in s and '"d02bc01_accept_"' in s
    assert "D02B06_PG_TEST_URL" in s  # B06 compatibility retained
    nodes = re.findall(r'"(tests/[^"]+::\w+)"', s)
    assert len(nodes) == len(set(nodes))
    assert len([n for n in nodes if "d02b06" in n]) == 92
    assert len([n for n in nodes if "d02bc01_research" in n]) == 20
    mine = [n for n in nodes if "d02bc01_r1_gate" in n]
    actual = {f"tests/test_quant2_d02bc01_r1_gate.py::{n}"
              for n in re.findall(r"^def (test_\w+)",
                                  Path(__file__).read_text(), re.M)}
    assert set(mine) == actual
    assert f"exactly {len(nodes)} required D02-B-C01 nodes" in s
    assert "0025_quant2_d02b06_quality" in s
