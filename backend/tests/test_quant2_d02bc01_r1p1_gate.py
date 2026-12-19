"""D02-B-C01-R1-P1 independent re-audit defect regressions.

P0-01 manifest whitelist vs required-files consistency, P0-02
Docker evidence mounts/env fail-closed, P0-03 frontend forecast
chart gate, P1-01 isolated PG identity, P1-02 matured-history
scoring/prediction never invoked while formal research BLOCKED.
"""
from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app import quant_service
from app.api import quant as quant_api
from app.config import settings
from app.models import DailyQuote, Fund, QuantForecast, QuantJob, User
from tests.conftest import login
from tests.test_quant2_d02bc01_r1_gate import _accept_path
from tests.test_quant2_d02bc01_research_gate import (
    _assert_isolated_pg_url, _verify_isolated_pg_identity)

ROOT = Path(__file__).resolve().parents[2]
UTC = timezone.utc
SCRIPT_REL = "docs/quant/d02/D02-B-C01-Docker-PG-Acceptance.ps1"
B06_SCRIPT_REL = "docs/quant/d02/D02-B06-Docker-PG-Acceptance.ps1"


def _script_text() -> str:
    path = _accept_path("D02BC01_ACCEPTANCE_SCRIPT", ROOT / SCRIPT_REL)
    return path.read_text(encoding="ascii")


def _quant_dir() -> Path:
    return _accept_path("D02BC01_FRONTEND_QUANT_DIR",
                        ROOT / "frontend/src/modules/quant")


# P0-01: every Build-Manifest required file must pass the
# Test-CandidatePath whitelist (B06 + C01 scripts included); the
# required list must not be shrunk to evade the conflict.
def test_c01r1p1_manifest_whitelist_covers_required():
    s = _script_text()
    body = s[s.index("function Test-CandidatePath"):
             s.index("function Copy-LfNormalized")]
    patterns = re.findall(r"-match '([^']+)'", body)
    exact = set(re.findall(r'"([^"]+)"', body))
    frozen = set(re.findall(
        r'"[^"]+\|(docs/quant/s02-4/[^"|]+)\|[0-9a-f]{64}"', s))
    assert len(frozen) == 6
    must_block = s[s.index("foreach ($must in @("):]
    must_block = must_block[:must_block.index(")) {")]
    must = re.findall(r'"([^"]+)"', must_block)
    # Anti-shrink anchors: required set stays at least this large
    # and keeps both acceptance scripts + frozen + gate sources.
    assert len(set(must)) >= 38, sorted(set(must))
    for anchor in (B06_SCRIPT_REL, SCRIPT_REL,
                   "frontend/src/modules/quant/gate.ts",
                   "frontend/src/modules/quant/QuantLab.vue",
                   "backend/tests/test_quant2_d02bc01_r1p1_gate.py",
                   "quant/server.py", "compose.quant.yml"):
        assert anchor in must, anchor
    assert B06_SCRIPT_REL in exact and SCRIPT_REL in exact
    uncovered = [m for m in set(must)
                 if m not in exact and m not in frozen
                 and not any(re.search(p, m) for p in patterns)]
    assert uncovered == [], uncovered
    if os.environ.get("D02BC01_DOCKER_ACCEPTANCE") != "1":
        missing = [m for m in set(must) if not (ROOT / m).is_file()]
        assert missing == [], missing


# P0-02: Docker env vars, read-only controlled evidence mounts and
# the paths tests actually read are one consistent contract; in
# Docker mode missing var/file fails, never host-default fallback.
def test_c01r1p1_docker_env_mount_consistency(monkeypatch, tmp_path):
    s = _script_text()
    for env_line in (
            '"D02BC01_FRONTEND_QUANT_DIR=/accept-frontend-quant"',
            '"D02BC01_FRONTEND_TESTS_DIR=/accept-frontend-tests"',
            '"D02BC01_WORKER_SERVER=/accept-worker/server.py"',
            '"D02BC01_COMPOSE_QUANT=/accept-compose.yml"'):
        assert env_line in s, env_line
    for mount in (":/accept-frontend-quant:ro",
                  ":/accept-frontend-tests:ro",
                  ":/accept-worker/server.py:ro",
                  ":/accept-compose.yml:ro",
                  ":/accept-script/D02-B-C01-Docker-PG-Acceptance.ps1:ro",
                  ":/accept-script/D02-B06-Docker-PG-Acceptance.ps1:ro"):
        assert mount in s, mount
    # Controlled evidence context: manifest-sourced, hash-verified,
    # outside work tree, cleaned up and verified absent.
    assert '"evidence-ctx"' in s
    assert "evidence context hash matches manifest" in s
    assert "evidence context file set exactly equals" in s
    assert "$script:EvidenceCtx" in s.split("foreach ($d in @(")[-1]
    # No direct working-tree mounts for evidence sources.
    assert not re.search(
        r'Join-Path \$ProjectDir "(frontend|quant|compose\.quant)',
        s)
    assert 'Join-Path $ProjectDir "docs/quant/d02/D02-B-C01' not in s
    # Tests read exactly the env-named paths.
    r1_src = Path(__file__).with_name(
        "test_quant2_d02bc01_r1_gate.py").read_text()
    for env_name in ("D02BC01_FRONTEND_QUANT_DIR",
                     "D02BC01_FRONTEND_TESTS_DIR",
                     "D02BC01_WORKER_SERVER", "D02BC01_COMPOSE_QUANT"):
        assert re.search(r'_accept_path\(\s*"' + env_name + '"',
                         r1_src), env_name
    # Fail-closed behaviour (real executions of the helper).
    monkeypatch.setenv("D02BC01_DOCKER_ACCEPTANCE", "1")
    monkeypatch.delenv("D02BC01_FRONTEND_QUANT_DIR", raising=False)
    with pytest.raises(AssertionError):
        _accept_path("D02BC01_FRONTEND_QUANT_DIR", tmp_path)
    monkeypatch.setenv("D02BC01_FRONTEND_QUANT_DIR",
                       str(tmp_path / "missing-mount"))
    with pytest.raises(AssertionError):
        _accept_path("D02BC01_FRONTEND_QUANT_DIR", tmp_path)
    monkeypatch.setenv("D02BC01_FRONTEND_QUANT_DIR", str(tmp_path))
    assert _accept_path("D02BC01_FRONTEND_QUANT_DIR",
                        Path("/nonexistent")) == tmp_path
    monkeypatch.delenv("D02BC01_DOCKER_ACCEPTANCE")
    monkeypatch.delenv("D02BC01_FRONTEND_QUANT_DIR")
    assert _accept_path("D02BC01_FRONTEND_QUANT_DIR",
                        tmp_path) == tmp_path


# P0-03: forecastNums chart gate. BLOCKED + non-empty historical
# forecast response => no median/bounds/band, no forecast in the
# coordinate range, no stale ALLOWED; historical NAV retained.
def test_c01r1p1_frontend_forecast_chart_gate_blocked():
    q = _quant_dir()
    lab = (q / "QuantLab.vue").read_text()
    gate_ts = (q / "gate.ts").read_text()
    assert "gatedForecastNums(\n  formalBlocked.value, apiForecasts.value" \
        in lab
    assert "forecastChartSeries(\n  formalBlocked.value" in lab
    assert "chartScaleValues(" in lab
    for path_name in ("medianPath", "lowPath", "highPath", "bandPath"):
        assert path_name in lab
    assert "forecastSeries.value.median" in lab
    assert "forecastSeries.value.bandUp" in lab
    # No stale ALLOWED: gate captured from current response only
    # (R1-P2: via the async ForecastGateSession, which resets to
    # unknown/BLOCKED and clears forecasts on every begin()).
    assert "captureGate(" in gate_ts
    assert "forecastSession.begin(" in lab
    assert "?? researchGate.value" not in lab
    assert "researchGate.value = forecastSession.state.gate" in lab
    # Chart computeds never read raw forecasts directly.
    chart_block = lab[lab.index("const forecastNums"):
                      lab.index("const forecastRows")]
    # Only gated inputs: forecastNums + hasRealForecasts length check
    # (itself gated by !formalBlocked); no chart path reads raw rows.
    assert chart_block.count("apiForecasts.value") == 2
    assert "!formalBlocked.value" in chart_block
    assert "historyPath" in chart_block  # historical NAV retained
    # Pure gate contract: blocked => empty nums/series.
    assert "if (blocked) return []" in gate_ts
    assert "if (blocked || !nums.length)" in gate_ts
    assert "export function captureGate" in gate_ts
    # Runtime regression simulates BLOCKED + non-empty history.
    runtime = _accept_path(
        "D02BC01_FRONTEND_TESTS_DIR", ROOT / "frontend/tests") \
        / "quant-gate.runtime.test.mjs"
    rt = runtime.read_text()
    assert "historicalForecasts" in rt
    assert "gatedForecastNums(true, historicalForecasts" in rt
    assert "chartScaleValues(history, blockedNums)" in rt
    assert "captureGate(undefined)" in rt


# P1-01: isolated PG identity: host/db/user/port all verified,
# actual connection identity (db/user/server instance) checked
# before DDL, business DB refused, no whole-DB destructive ops.
def test_c01r1p1_pg_isolation_identity_guard():
    ok = ("postgresql+psycopg://accept_admin:p@"
          "d02bc01-pg-20261219190000-123456:5432/"
          "d02bc01_accept_123456_tests")
    assert _assert_isolated_pg_url(
        ok, expected_host="d02bc01-pg-20261219190000-123456",
        expected_db="d02bc01_accept_123456_tests",
        expected_user="accept_admin") == ok
    for bad in (
            "postgresql+psycopg://accept_admin:p@prod-host:5432/business",
            "postgresql+psycopg://accept_admin:p@localhost:5432/"
            "d02bc01_accept_123456_tests",
            "postgresql+psycopg://business_user:p@"
            "d02bc01-pg-20261219190000-123456:5432/"
            "d02bc01_accept_123456_tests",
            "postgresql+psycopg://accept_admin:p@"
            "d02bc01-pg-20261219190000-123456:5433/"
            "d02bc01_accept_123456_tests",
            "postgresql+psycopg://accept_admin:p@"
            "d02bc01-pg-20261219190000-123456:5432/postgres",
            ok + "?host=prod-host"):
        with pytest.raises(AssertionError):
            _assert_isolated_pg_url(bad)
    with pytest.raises(AssertionError):  # other run's instance
        _assert_isolated_pg_url(
            ok, expected_host="d02bc01-pg-20261219190000-999999")
    with pytest.raises(AssertionError):
        _assert_isolated_pg_url(ok, expected_db="d02bc01_accept_999999_tests")
    # Actual-connection identity verification is wired in.
    import inspect
    src = inspect.getsource(_verify_isolated_pg_identity)
    for token in ("current_database()", "current_user", "session_user",
                  "inet_server_addr()", "pg_control_system()",
                  "system_identifier"):
        assert token in src, token
    s = _script_text()
    for token in ('"instance_identity"', "D02BC01_PG_EXPECTED_HOST",
                  "D02BC01_PG_EXPECTED_DB", "D02BC01_PG_EXPECTED_USER",
                  "D02BC01_PG_EXPECTED_SYSTEM_ID",
                  "identity D02BC01_PG_TEST_URL"):
        assert token in s, token
    # No whole-database destructive operation anywhere in the chain.
    here = Path(__file__).parent
    chain = s + "".join(
        (here / f).read_text() for f in (
            "test_quant2_d02bc01_research_gate.py",
            "test_quant2_d02bc01_r1_gate.py",
            "test_quant2_d02bc01_r1p1_gate.py"))
    for pattern in (r"(?i)\bDROP\s+DATABASE\b", r"\.drop_all\s*\(",
                    r"(?i)\bTRUNCATE\b", r"(?i)\bDROP\s+TABLE\b"):
        assert not re.search(pattern, chain), pattern


# P1-02: matured historical forecast with later disclosed real
# NAV: preconditions explicitly asserted, then scoring AND
# prediction-calculation executions must both be exactly 0.
def test_c01r1p1_validation_matured_scoring_never_called(
        client, db_session_factory, monkeypatch):
    monkeypatch.setenv("QUANT_ENABLED", "true")
    monkeypatch.setattr(settings, "quality_operator_usernames", "owner")
    calls = {"pinball": 0, "nav_points": 0, "call_worker": 0,
             "run_once": 0}
    real = {"pinball": quant_api._pinball,
            "nav_points": quant_api._nav_points,
            "call_worker": quant_service._call_worker,
            "run_once": quant_service.run_once}

    def counting(name):
        def wrapper(*a, **k):
            calls[name] += 1
            return real[name](*a, **k)
        return wrapper

    monkeypatch.setattr(quant_api, "_pinball", counting("pinball"))
    monkeypatch.setattr(quant_api, "_nav_points", counting("nav_points"))
    monkeypatch.setattr(quant_service, "_call_worker",
                        counting("call_worker"))
    monkeypatch.setattr(quant_service, "run_once", counting("run_once"))
    cutoff_day = date(2024, 1, 6)
    with db_session_factory() as db:
        owner = db.scalar(select(User).where(User.username == "owner"))
        db.add(Fund(id="F1", market="CN", code="000001",
                    share_class="A", name="Synthetic"))
        # History up to cutoff + later DISCLOSED real NAV actuals.
        for i in range(11):
            day = date(2024, 1, 2) + timedelta(days=i)
            value = f"{1.0 + i * 0.01:.6f}"
            db.add(DailyQuote(
                market="CN", code="000001", share_class="A", kind="nav",
                day=day, payload=dict(
                    market="CN", code="000001", share_class="A",
                    kind="nav", date=day.isoformat(), source="fixture",
                    value=value, accumulated_nav=value,
                    available_at=f"{day.isoformat()}T20:00:00+08:00")))
        job = QuantJob(
            owner_id=owner.id, fund_id="F1", share_class="A",
            model_key="chronos3_mini", status="succeeded", horizon=3,
            cutoff_at=datetime(2024, 1, 6, tzinfo=UTC),
            snapshot={"series": [{"nav_date": "2024-01-06",
                                  "nav_basis": "total_return"}]},
            snapshot_hash="y" * 64,
            evaluation={"mae": 0.01})
        db.add(job)
        db.flush()
        for step in (1, 2, 3):
            db.add(QuantForecast(
                job_id=job.id, owner_id=owner.id, fund_id="F1",
                share_class="A", step=step,
                target_date=cutoff_day + timedelta(days=step),
                point_value=Decimal("1.050"), q10=Decimal("1.040"),
                q50=Decimal("1.050"), q90=Decimal("1.060")))
        db.commit()
        job_id = job.id
        # --- evaluation preconditions explicitly hold ---
        forecasts = db.scalars(select(QuantForecast).where(
            QuantForecast.job_id == job_id)).all()
        assert len(forecasts) == 3
        assert all(f.q50 is not None and f.target_date > cutoff_day
                   for f in forecasts)
        matured = db.scalars(select(DailyQuote).where(
            DailyQuote.code == "000001", DailyQuote.kind == "nav",
            DailyQuote.day > cutoff_day)).all()
        assert len(matured) >= 3  # every horizon step has an actual
        assert all((q.payload or {}).get("available_at")
                   for q in matured)  # disclosed, not future-hidden
        assert {q.day for q in matured} >= {
            f.target_date for f in forecasts}
        assert db.scalar(select(func.count()).select_from(
            QuantForecast)) == 3
    login(client)
    body = client.get("/api/v1/quant/validation").json()
    fc = client.get("/api/v1/funds/F1/forecasts").json()
    # Real execution counts: scoring and prediction both untouched.
    assert calls == {"pinball": 0, "nav_points": 0,
                     "call_worker": 0, "run_once": 0}, calls
    row = body["jobs"][0]
    assert row["state"] == "ARCHIVED" and row["scoring"] is None
    assert row["evaluation"] is None and row["result"] is None
    assert fc["forecasts"] == []
    assert body["gate"]["formal_research_eligible"] is False


# Acceptance script: R1-P2 stage, 92+20+9+6+7=134 required nodes
# (R1-P1's 127 retained, R1-P2 regressions added, none removed).
def test_c01r1p1_script_nodes_and_stage():
    s = _script_text()
    assert s.startswith("# D02-B-C01 / D02-B-C01-R1-P2")
    nodes = re.findall(r'"(tests/[^"]+::\w+)"', s)
    assert len(nodes) == len(set(nodes)) == 134
    assert len([n for n in nodes if "d02b06" in n]) == 92
    assert len([n for n in nodes if "d02bc01_research" in n]) == 20
    assert len([n for n in nodes if "d02bc01_r1_gate" in n]) == 9
    mine = [n for n in nodes if "d02bc01_r1p1" in n]
    actual = {f"tests/test_quant2_d02bc01_r1p1_gate.py::{n}"
              for n in re.findall(r"^def (test_\w+)",
                                  Path(__file__).read_text(), re.M)}
    assert set(mine) == actual and len(mine) == 6
    assert len([n for n in nodes if "d02bc01_r1p2" in n]) == 7
    assert "exactly 134 required D02-B-C01 nodes" in s
    assert "0025_quant2_d02b06_quality" in s
