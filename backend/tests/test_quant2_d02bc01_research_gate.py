"""D02-B-C01 research-chain gate enforcement counterexamples.

16 forced counterexamples + contract/PG nodes. Every formal attempt
is checked in the DB (no new formal completed result), not only HTTP.
Docker acceptance runs these nodes with D02BC01_PG_TEST_URL set
against isolated PostgreSQL; embedded pgserver never substitutes.
"""
from __future__ import annotations

import hashlib
import os
import re
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app import quant_service
from app.config import settings
from app.models import (Quant2FactorExperiment, Quant2FactorStabilityRun,
                        Quant2Fund, Quant2FundConfidenceSnapshot,
                        Quant2FundFactorSnapshot, Quant2FundNav,
                        Quant2FundNavVersion, Quant2FundScreeningResult,
                        Quant2ScreeningRun, Quant2ValidationRun, QuantForecast,
                        QuantJob, User)
from app.quant2.services import factor_research_service as fr
from app.quant2.services import research_gate_service as gate
from app.quant2.services import screener_service as svc
from app.quant2.services import validation_service as vsvc
from tests.conftest import login

UTC = timezone.utc
CUTOFF = datetime(2026, 12, 19, 15, 0, tzinfo=UTC)
AVAIL = datetime(2026, 12, 18, 16, 0, tzinfo=UTC)


def _legacy_fund(db, code="110011", n=800):
    db.add(Quant2Fund(code=code, name="legacy", fund_type="混合型",
                      company="c", share_class="A", source="akshare",
                      management_fee_pct=Decimal("1.2"),
                      custody_fee_pct=Decimal("0.2")))
    d, v, i = date(2023, 6, 1), 1.0, 0
    last = d
    while i < n:
        if d.weekday() < 5:
            v *= 1.0005
            db.add(Quant2FundNav(
                fund_code=code, nav_date=d,
                unit_nav=Decimal(str(round(v, 6))),
                accumulated_nav=Decimal(str(round(v, 6))),
                source="akshare", quality_status="PASS"))
            last, i = d, i + 1
        d += timedelta(days=1)
    db.commit()
    return last


def _version(db, code="110011", **kw):
    if db.get(Quant2Fund, code) is None:
        db.add(Quant2Fund(code=code, name="t", source="test"))
        db.commit()
    base = dict(fund_code=code, nav_date=date(2026, 12, 18),
                unit_nav=Decimal("2.0"), accumulated_nav=Decimal("2.0"),
                source="efunds", source_record_id="n1", version="v1",
                raw_payload_hash="a" * 64, fetched_at=AVAIL,
                available_at=AVAIL, basis_level="B",
                quality_status="PASS")
    base.update(kw)
    row = Quant2FundNavVersion(**base)
    db.add(row)
    db.commit()
    return row


def _counts(db):
    models = (Quant2ScreeningRun, Quant2FundScreeningResult,
              Quant2FundFactorSnapshot, Quant2FundConfidenceSnapshot,
              Quant2FactorStabilityRun, Quant2ValidationRun,
              Quant2FactorExperiment, QuantJob, QuantForecast)
    return {m.__tablename__: db.scalar(
        select(func.count()).select_from(m)) or 0 for m in models}


def _csrf(client):
    return {"X-CSRF-Token": client.cookies.get("pfm_csrf") or ""}


def _operator(monkeypatch, name="owner"):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quality_operator_usernames", name)


# 1: complete legacy history without PIT never grounds formal use.
def test_c01_01_legacy_complete_history_no_pit_blocked(db_session_factory):
    with db_session_factory() as db:
        last = _legacy_fund(db)
        before = _counts(db)
        with pytest.raises(gate.ResearchGateBlocked) as exc:
            svc.run_screening(db, {}, as_of=last + timedelta(days=1))
        assert exc.value.gate["gate_status"] == "BLOCKED"
        assert exc.value.gate["formal_research_eligible"] is False
        assert _counts(db) == before


# 2: available_at exactly == cutoff is not PIT-visible (strict <).
def test_c01_02_available_equal_cutoff_excluded(db_session_factory):
    with db_session_factory() as db:
        row = _version(db, available_at=CUTOFF, fetched_at=CUTOFF)
        out = gate.evaluate_section_evidence(db, "fund_nav", [row.id], CUTOFF)
        assert out["research_input_eligible"] is False
        assert out["formal_research_eligible"] is False
        assert out["section_audit"]["status"] == "FAIL"


# 3: post-cutoff revision cannot be claimed; claiming the pre-cutoff
# version is at most local research-input, never formal.
def test_c01_03_post_cutoff_revision_not_claimable(db_session_factory):
    with db_session_factory() as db:
        v1 = _version(db)
        v2 = _version(db, version="v2", source_record_id="n1",
                      raw_payload_hash="b" * 64,
                      unit_nav=Decimal("2.1"),
                      available_at=CUTOFF + timedelta(hours=1),
                      fetched_at=CUTOFF + timedelta(hours=1),
                      is_revision=True)
        out = gate.evaluate_section_evidence(db, "fund_nav", [v2.id], CUTOFF)
        assert out["research_input_eligible"] is False
        assert out["section_audit"]["status"] == "FAIL"
        out1 = gate.evaluate_section_evidence(db, "fund_nav", [v1.id], CUTOFF)
        assert out1["formal_research_eligible"] is False
        assert out1["gate_status"] == "BLOCKED"


# 4: D-level / NULL available_at never qualifies.
def test_c01_04_d_level_null_available_blocked(db_session_factory):
    with db_session_factory() as db:
        row = _version(db, available_at=None, basis_level="D")
        out = gate.evaluate_section_evidence(db, "fund_nav", [row.id], CUTOFF)
        assert out["research_input_eligible"] is False
        assert out["section_audit"]["status"] == "FAIL"


# 5: quarantined row and same-instant conflict never qualify.
def test_c01_05_quarantine_and_conflict_blocked(db_session_factory):
    with db_session_factory() as db:
        row = _version(db, quality_status="QUARANTINED")
        out = gate.evaluate_section_evidence(db, "fund_nav", [row.id], CUTOFF)
        assert out["research_input_eligible"] is False
    with db_session_factory() as db:
        a = _version(db, code="000001")
        _version(db, code="000001", unit_nav=Decimal("3.0"),
                 raw_payload_hash="c" * 64)
        out = gate.evaluate_section_evidence(db, "fund_nav", [a.id], CUTOFF)
        assert out["research_input_eligible"] is False
        assert out["formal_research_eligible"] is False


# 6: B06 local PASS does not release the global formal gate.
def test_c01_06_local_pass_global_still_blocked(db_session_factory):
    with db_session_factory() as db:
        row = _version(db)
        out = gate.evaluate_section_evidence(db, "fund_nav", [row.id], CUTOFF)
        assert out["research_input_eligible"] is True, out["section_audit"]
        assert out["formal_research_eligible"] is False
        assert out["eligible"] is False
        assert out["gate_status"] == "BLOCKED"
        assert "FORMAL_RESEARCH_BLOCKED" in out["reason_codes"]
        assert out["data_snapshot_hash"]
        with pytest.raises(gate.ResearchGateBlocked):
            svc.run_screening(db, {})


# 7: direct service-function calls are blocked (not only routes).
def test_c01_07_direct_service_calls_blocked(db_session_factory):
    with db_session_factory() as db:
        _legacy_fund(db)
        before = _counts(db)
        calls = [
            lambda: svc.run_screening(db, {}),
            lambda: svc.compare_funds(db, ["110011", "000001"]),
            lambda: svc.walk_forward_validation(db),
            lambda: vsvc.stability_analysis(db),
            lambda: vsvc.validation_v2(db),
            lambda: vsvc.run_stability(db),
            lambda: vsvc.run_validation(db, {}),
            lambda: fr.research_universe(db),
            lambda: fr.build_panel(db),
            lambda: fr.run_factor_research(db, {}),
            lambda: fr.factor_ic_table({"rows": []}),
            lambda: fr.factor_correlation({"rows": []}),
            lambda: fr.run_ablation({"rows": []}, {}),
            lambda: fr.nested_validation(db, {"cutoffs": []}, {}, {}, {}),
        ]
        for call in calls:
            with pytest.raises(gate.ResearchGateBlocked):
                call()
        assert _counts(db) == before


def _seed_legacy_results(db):
    run = Quant2ScreeningRun(status="COMPLETED", criteria={},
                             as_of_date=date(2026, 12, 18), scored=1,
                             total_funds=1, excluded=0)
    db.add(run)
    db.flush()
    db.add(Quant2FundScreeningResult(
        run_id=run.id, fund_code="110011", category="混合型",
        coverage_grade="A", eligible=True,
        composite_score=Decimal("99"), category_rank=1, category_size=1,
        confidence="HIGH"))
    db.add(Quant2FundConfidenceSnapshot(
        fund_code="110011", as_of_date=date(2026, 12, 18), level="HIGH"))
    stab = Quant2FactorStabilityRun(status="COMPLETED",
                                    result={"scenarios": [1]})
    val = Quant2ValidationRun(status="COMPLETED",
                              result={"summary": {"mean_rank_ic": 0.5}})
    exp = Quant2FactorExperiment(
        kind="research", status="COMPLETED", result_status="COMPLETED",
        result={"run_id": "x", "ic": {"results": [
            {"factor_id": "sharpe", "mean_rank_ic": 0.5}]},
            "correlation": {"spearman_pooled": {}},
            "nested": {}, "factor_status": {"factors": {}}})
    db.add_all([stab, val, exp])
    db.commit()
    return run, exp


# 8: old run_id ranking is archive metadata only.
def test_c01_08_old_run_id_ranking_archive_only(
        client, db_session_factory, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    with db_session_factory() as db:
        _legacy_fund(db, n=10)
        run, _exp = _seed_legacy_results(db)
        run_id = run.id
    login(client)
    body = client.get(
        f"/api/v1/quant2/screener/rankings?run_id={run_id}").json()
    assert body["items"] == [] and body["total"] == 0
    assert body["archive_status"] == "LEGACY_UNVERIFIED"
    assert body["gate"]["formal_research_eligible"] is False
    assert "composite_score" not in str(body)


# 9: latest-completed / cache paths never re-serve legacy payloads.
def test_c01_09_latest_cache_paths_archive_only(
        client, db_session_factory, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    with db_session_factory() as db:
        _legacy_fund(db, n=10)
        _seed_legacy_results(db)
    login(client)
    for path in ("/api/v1/quant2/screener/rankings",
                 "/api/v1/quant2/screener/exclusions",
                 "/api/v1/quant2/screener/confidence",
                 "/api/v1/quant2/screener/stability",
                 "/api/v1/quant2/screener/validation",
                 "/api/v1/quant2/factors/correlation",
                 "/api/v1/quant2/factors/validation",
                 "/api/v1/quant2/factors/sharpe/ic"):
        body = client.get(path).json()
        assert body.get("items", []) == [], path
        assert body.get("result") is None, path
        assert "mean_rank_ic" not in str(body), path
        assert "composite_score" not in str(body), path


# 10: persisted factor experiment cannot be re-consumed.
def test_c01_10_factor_experiment_reconsumption_blocked(
        client, db_session_factory, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    with db_session_factory() as db:
        _legacy_fund(db, n=10)
        _run, exp = _seed_legacy_results(db)
        exp_id = exp.id
    login(client)
    detail = client.get(
        f"/api/v1/quant2/factors/experiments/{exp_id}").json()
    assert detail["result"] is None
    assert detail["archive_status"] == "LEGACY_UNVERIFIED"
    with pytest.raises(gate.ResearchGateBlocked):
        fr.judge_factors({}, {}, {})
    with pytest.raises(gate.ResearchGateBlocked):
        fr.select_slim_factors({}, {})


# 11: forged eligible/gate parameters never bypass.
def test_c01_11_forged_eligible_params_blocked(
        client, db_session_factory, monkeypatch):
    _operator(monkeypatch)
    with db_session_factory() as db:
        _legacy_fund(db, n=10)
        before = _counts(db)
    login(client)
    r = client.post("/api/v1/quant2/screener/run", headers=_csrf(client),
                    json={"criteria": {"eligible": True,
                                       "formal_research_eligible": True,
                                       "gate_status": "ALLOWED"},
                          "eligible": True, "admin": True})
    assert r.status_code == 403, r.text
    assert "FORMAL_RESEARCH_BLOCKED" in r.text
    r = client.get("/api/v1/quant2/screener/rankings?eligible=true")
    assert r.json()["items"] == []
    with db_session_factory() as db:
        assert _counts(db) == before


# 12: ordinary user cannot perform governance/research writes;
# empty allowlist authorises nobody.
def test_c01_12_ordinary_user_governance_write_denied(
        client, db_session_factory, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quality_operator_usernames", "")
    monkeypatch.setattr(settings, "cross_source_operator_usernames", "")
    login(client)
    for path, body in (
            ("/api/v1/quant2/index-foundation/seed", {}),
            ("/api/v1/quant2/foundation/sync/enrich", {"codes": ["110011"]}),
            ("/api/v1/quant2/etf-foundation/collect", {}),
            ("/api/v1/quant2/stock-adjustment/collect", {}),
            ("/api/v1/quant2/corporate-action/collect", {}),
            ("/api/v1/quant2/data/sync/funds", {}),
            ("/api/v1/quant2/screener/run", {"criteria": {}}),
            ("/api/v1/quant2/factors/research/run", {})):
        r = client.post(path, headers=_csrf(client), json=body)
        assert r.status_code == 403, (path, r.text)
        assert "OPERATOR_PERMISSION_REQUIRED" in r.text, path


# 13: operator/administrator identity + all switches on still cannot
# bypass the data gate.
def test_c01_13_operator_admin_cannot_bypass_data_gate(
        client, db_session_factory, monkeypatch):
    _operator(monkeypatch)
    for name in ("quant2_scheduler_enabled", "akshare_enabled",
                 "quant2_cross_source_enabled", "quant2_quality_enabled"):
        monkeypatch.setattr(settings, name, True)
    monkeypatch.setenv("QUANT_ENABLED", "true")
    with db_session_factory() as db:
        _legacy_fund(db, n=10)
        before = _counts(db)
    login(client)
    for path, body in (
            ("/api/v1/quant2/screener/run", {"criteria": {}}),
            ("/api/v1/quant2/screener/stability/run", {}),
            ("/api/v1/quant2/screener/validation/run", {}),
            ("/api/v1/quant2/factors/research/run", {}),
            ("/api/v1/quant2/factors/ablation/run", {})):
        r = client.post(path, headers=_csrf(client), json=body)
        assert r.status_code == 403, (path, r.text)
        assert "FORMAL_RESEARCH_BLOCKED" in r.text, path
    with db_session_factory() as db:
        assert _counts(db) == before


# 14: queued/background model jobs never execute.
def test_c01_14_queued_background_job_never_executes(db_session_factory):
    with db_session_factory() as db:
        owner = db.scalar(select(User).where(User.username == "owner"))
        job = QuantJob(owner_id=owner.id, fund_id="F1", share_class="A",
                       model_key="chronos3_mini", status="pending",
                       horizon=20, cadence="daily",
                       cutoff_at=CUTOFF, params={},
                       snapshot={"series": [], "benchmark_series": []},
                       snapshot_hash="x" * 64)
        db.add(job)
        db.commit()
        called = []
        assert quant_service.run_once(
            db, worker_client=lambda *a: called.append(a)) is None
        assert called == []
        db.refresh(job)
        assert job.status == "pending"
        assert db.scalar(select(func.count()).select_from(
            QuantForecast)) == 0
        with pytest.raises(gate.ResearchGateBlocked):
            quant_service.claim_next_job(db)
        with pytest.raises(gate.ResearchGateBlocked):
            quant_service.process_job(db, job)
        with pytest.raises(gate.ResearchGateBlocked):
            quant_service.create_job(db, owner.id, type("P", (), {
                "idempotency_key": "k", "cutoff_at": CUTOFF})())


# 15: BLOCKED attempts create no new formal completed result (DB).
def test_c01_15_blocked_creates_no_formal_result(db_session_factory):
    with db_session_factory() as db:
        _legacy_fund(db)
        before = _counts(db)
        for call in (lambda: svc.run_screening(db, {}),
                     lambda: vsvc.run_stability(db),
                     lambda: vsvc.run_validation(db, {}),
                     lambda: fr.run_factor_research(db, {})):
            with pytest.raises(gate.ResearchGateBlocked):
                call()
        db.rollback()
        assert _counts(db) == before
        completed = db.scalar(select(func.count()).select_from(
            Quant2ScreeningRun).where(
                Quant2ScreeningRun.status == "COMPLETED")) or 0
        assert completed == 0


# 16: legitimate raw browse / diagnostic / personal paths still work.
def test_c01_16_raw_browse_and_personal_paths_ok(
        client, db_session_factory, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    with db_session_factory() as db:
        _legacy_fund(db, n=60)
    login(client)
    funds = client.get("/api/v1/quant2/data/funds").json()
    assert funds["total"] == 1
    nav = client.get("/api/v1/quant2/data/funds/110011/nav").json()
    assert len(nav["items"]) == 60
    cov = client.get("/api/v1/quant2/screener/coverage").json()
    assert cov["eligible_for_scoring"] == 0
    assert cov["gate"]["formal_research_eligible"] is False
    ana = client.get("/api/v1/quant2/screener/funds/110011/analysis").json()
    assert ana["factors"] is None and ana["nav_curve"]
    assert ana["gate"]["gate_status"] == "ALLOWED_NON_FORMAL"
    assert client.get("/api/v1/funds").status_code == 200
    assert client.get("/api/v1/portfolio").status_code == 200
    assert client.get("/api/v1/accounts").status_code == 200


# --- contract / permanent gates --------------------------------------
def _script_text() -> str:
    env_path = os.environ.get("D02BC01_ACCEPTANCE_SCRIPT")
    if env_path:
        path = Path(env_path)
        if not path.is_file():
            raise AssertionError(
                f"D02BC01_ACCEPTANCE_SCRIPT unreadable: {env_path}")
        return path.read_text(encoding="ascii")
    if os.environ.get("D02BC01_DOCKER_ACCEPTANCE") == "1":
        raise AssertionError("D02BC01_ACCEPTANCE_SCRIPT required in "
                             "Docker acceptance; fallback forbidden")
    return (Path(__file__).resolve().parents[2] / "docs" / "quant" /
            "d02" / "D02-B-C01-Docker-PG-Acceptance.ps1").read_text(
                encoding="ascii")


def _frozen_dir() -> Path:
    env_dir = os.environ.get("D02BC01_FROZEN_DIR") or os.environ.get(
        "D02B06_FROZEN_DIR")
    if env_dir:
        path = Path(env_dir)
        if not path.is_dir():
            raise AssertionError(f"frozen dir unreadable: {env_dir}")
        return path
    if os.environ.get("D02BC01_DOCKER_ACCEPTANCE") == "1":
        raise AssertionError("D02BC01_FROZEN_DIR required in Docker "
                             "acceptance; fallback forbidden")
    return Path(__file__).resolve().parents[2] / "docs" / "quant" / "s02-4"


FROZEN = {
    "A02-PIT-DATA-SPEC.md":
        "79a76a1cda571c252e7f7e4772f7d214c7b3469b150c88f0cf473a732f97a671",
    "A02-DATA-DICTIONARY.md":
        "a8de94a41814b451e92a7cfa32cf5f5bdd3975b3879a95c68b54aae88f4268b9",
    "A02-DATA-FOUNDATION-DESIGN.md":
        "8e6ffd7434692b734c594ff2d5ea5e46f05e7756f3c9e1dd7baa23c74f3e4edd",
    "A02-ACCEPTANCE-CRITERIA.md":
        "39004e4f3361cfcd5fdae789d129968451cf4652b3196e2247cca9d0377ae80c",
    "A02-DATA-SOURCE-MATRIX.md":
        "f02f5213d801e6cbfa36e9634679e3273d1a12ae0fc31bd0064153a2b5be3627",
    "A02-FINAL-REVIEW-R1.2.md":
        "18fc1ee81c89cb24c123977aa9ed4ce29d2616042c54ed72474364d1b43cd6a3",
}


def test_c01_gate_contract_fields_and_global_state():
    payload = gate.gate_payload(
        gate.FORMAL_BACKTEST_MODEL, cutoff=CUTOFF,
        data_snapshot_hash="h" * 64, evidence={"run_id": "r"})
    for key in ("gate_status", "eligible", "reason_codes",
                "data_snapshot_hash", "cutoff", "evidence",
                "rule_version", "formal_research_eligible",
                "research_input_eligible"):
        assert key in payload
    assert payload["global_gates"]["FORMAL_RESEARCH"] == "BLOCKED"
    assert payload["global_gates"]["AUTHORITATIVE_CALENDAR"] == "UNKNOWN"
    assert payload["global_gates"]["DATA_COVERAGE"] == "PARTIAL"
    assert settings.quant2_enabled is False
    assert settings.quant_enabled is False


def test_c01_frozen_spec_unchanged():
    d = _frozen_dir()
    for name, sha in FROZEN.items():
        assert hashlib.sha256((d / name).read_bytes()).hexdigest() == sha


def test_c01_script_nodes_head_and_env_gates():
    s = _script_text()
    assert "0025_quant2_d02b06_quality" in s
    assert "D02BC01_ACCEPTANCE_SCRIPT" in s
    assert "D02BC01_FROZEN_DIR" in s
    assert "D02BC01_DOCKER_ACCEPTANCE=1" in s
    assert "D02B06_PG_TEST_URL" in s  # B06 92 nodes retained
    nodes = re.findall(r'"(tests/[^"]+::\w+)"', s)
    assert len(nodes) == len(set(nodes))
    mine = [n for n in nodes if "d02bc01_research_gate" in n]
    actual = {f"tests/test_quant2_d02bc01_research_gate.py::{n}"
              for n in re.findall(r"^def (test_\w+)",
                                  Path(__file__).read_text(), re.M)}
    assert set(mine) == actual
    b06 = [n for n in nodes if "d02b06" in n]
    assert len(b06) == 92
    assert f"exactly {len(nodes)} required D02-B-C01 nodes" in s


def _assert_isolated_pg_url(url: str, *, embedded: bool = False,
                            expected_host: str | None = None,
                            expected_db: str | None = None,
                            expected_user: str | None = None) -> str:
    """R1-P1 P1-01: only this run's isolated acceptance instance.

    Host, database, user and port must ALL match the acceptance
    script's per-run instance (d02bc01-pg-<stamp>-<rand> /
    d02bc01_accept_<rand>_tests / accept_admin / 5432; legacy
    d02b06 names retained for the B06 regression nodes). A business
    database address, an unknown host, a different user, or any
    query/fragment override is refused before any connection or
    cleanup. Embedded pgserver (development only) must be local.
    """
    from sqlalchemy.engine import make_url
    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql"):
        raise AssertionError(f"not a PostgreSQL URL: {parsed.drivername}")
    if embedded:
        if parsed.host not in (None, "", "localhost", "127.0.0.1") \
                and not str(parsed.host).startswith("/"):
            raise AssertionError("embedded PG URL must be local")
        # pgserver encodes its local socket dir as ?host=/path only.
        if set(parsed.query) - {"host"} or (
                "host" in parsed.query
                and not str(parsed.query["host"]).startswith("/")):
            raise AssertionError("embedded PG URL must be local")
        return url
    if parsed.query:
        raise AssertionError("isolated PG URL must not carry query options")
    # C02-R1 controlled stage whitelist: c02 joins c01/b06 with the
    # SAME full identity checks (host/db/user/port/system_identifier);
    # no other stage or name shape is admitted.
    if not re.fullmatch(r"d02b(c01|c02|06)-pg-\d{14}-\d{6}",
                        parsed.host or ""):
        raise AssertionError(
            f"refusing non-isolated PG host: {parsed.host!r}")
    if not re.fullmatch(r"d02b(c01|c02|06)_accept_\d+_tests",
                        parsed.database or ""):
        raise AssertionError(
            "refusing cleanup on non-isolated database: "
            f"{parsed.database!r}")
    if parsed.username != "accept_admin":
        raise AssertionError(
            f"refusing non-acceptance PG user: {parsed.username!r}")
    if parsed.port != 5432:
        raise AssertionError(
            f"refusing non-acceptance PG port: {parsed.port!r}")
    for label, got, want in (("host", parsed.host, expected_host),
                             ("database", parsed.database, expected_db),
                             ("user", parsed.username, expected_user)):
        if want is not None and got != want:
            raise AssertionError(
                f"isolated PG {label} mismatch: got {got!r} "
                f"expected this run's {want!r}")
    return url


def _verify_isolated_pg_identity(conn, url: str, *,
                                 expected_system_id=None) -> dict:
    """R1-P1 P1-01: prove the ACTUAL connection landed on this
    run's isolated instance before any schema is created or
    dropped: current_database/current_user/session_user must equal
    the guarded URL, the connection must be TCP (inet_server_addr
    present), and the server system_identifier must equal the one
    the acceptance script read from its own isolated container."""
    from sqlalchemy import text
    from sqlalchemy.engine import make_url
    parsed = make_url(url)
    row = conn.execute(text(
        "select current_database(), current_user, session_user, "
        "inet_server_addr()::text, "
        "(select system_identifier::text from pg_control_system())"
    )).one()
    ident = {"database": row[0], "user": row[1], "session_user": row[2],
             "server_addr": row[3], "system_identifier": row[4]}
    if ident["database"] != parsed.database:
        raise AssertionError(f"connected database mismatch: {ident}")
    if ident["user"] != parsed.username \
            or ident["session_user"] != parsed.username:
        raise AssertionError(f"connected user mismatch: {ident}")
    if expected_system_id is not None:
        if not ident["server_addr"]:
            raise AssertionError(
                f"not a TCP connection to isolated instance: {ident}")
        if str(ident["system_identifier"]) != str(expected_system_id):
            raise AssertionError(
                "connected server is not this run's isolated "
                f"instance: {ident}")
    return ident

def _external_pg_credentials(env):
    """R1-P2: an EXTERNAL PostgreSQL URL is usable only with the
    complete per-run isolated-instance identity credentials
    (expected host/db/user/system_identifier). A URL that merely
    matches the isolated name pattern is refused before any
    connection is opened. Returns (url, expected) or (None, {})."""
    url = env.get("D02BC01_PG_TEST_URL") or env.get(
        "D02B06_PG_TEST_URL")
    if not url:
        return None, {}
    exp = {k: env.get("D02BC01_PG_EXPECTED_" + k)
           for k in ("HOST", "DB", "USER", "SYSTEM_ID")}
    if not all(exp.values()):
        raise AssertionError(
            "external PG requires complete D02BC01_PG_EXPECTED_"
            "HOST/DB/USER/SYSTEM_ID isolated-instance credentials; "
            "name-pattern-only identity is refused")
    return url, exp


@contextmanager
def _isolated_pg_schema(url, *, schema, expected_system_id=None,
                        engine_factory=None):
    """R1-P2 failure-path-safe unique-schema lifecycle.

    - Identity is verified on the SAME connection that then runs
      CREATE SCHEMA; no DDL of any kind before verification passes.
    - The schema counts as created only after CREATE SCHEMA has
      been committed successfully; cleanup is allowed only then,
      and only for this run's unique schema name.
    - Cleanup re-verifies the connected identity on its own
      connection before DROP; if re-verification fails, no DROP
      is issued.
    - The engine (connection pool) is disposed on every path:
      identity failure, create failure, body failure, cleanup
      failure, and success.
    """
    from sqlalchemy import create_engine, text
    if not re.fullmatch(r"c01r1_[0-9a-f]{12}", schema or ""):
        raise AssertionError(f"refusing non-unique schema: {schema!r}")
    eng = (engine_factory or create_engine)(url)
    schema_created = False
    try:
        with eng.connect() as conn:
            _verify_isolated_pg_identity(
                conn, url, expected_system_id=expected_system_id)
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
            conn.commit()
        schema_created = True  # only after CREATE committed
        yield eng.execution_options(
            schema_translate_map={None: schema})
    finally:
        try:
            if schema_created:
                with eng.connect() as conn:
                    # Re-verify before any cleanup DDL.
                    _verify_isolated_pg_identity(
                        conn, url,
                        expected_system_id=expected_system_id)
                    conn.execute(text(
                        f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
                    conn.commit()
        finally:
            eng.dispose()


def test_c01_pg_gate_real():
    """Real PG in a unique controlled schema (never bulk-drop on an
    unverified database): legacy seed, formal attempt blocked, DB
    counts unchanged. Docker: D02BC01_PG_TEST_URL required and must
    name the script's isolated per-run test database."""
    import secrets
    from sqlalchemy.orm import sessionmaker
    from app.database import Base
    if os.environ.get("D02BC01_DOCKER_ACCEPTANCE") == "1" and not (
            os.environ.get("D02BC01_PG_TEST_URL")
            or os.environ.get("D02B06_PG_TEST_URL")):
        raise AssertionError("D02BC01_PG_TEST_URL required in Docker "
                             "acceptance; embedded fallback forbidden")
    # External PG: complete identity credentials or refusal,
    # regardless of the Docker-acceptance flag (R1-P2).
    env_url, exp = _external_pg_credentials(os.environ)
    server = None
    expected_system_id = None
    try:
        if env_url:
            url = _assert_isolated_pg_url(
                env_url, expected_host=exp["HOST"],
                expected_db=exp["DB"], expected_user=exp["USER"])
            expected_system_id = exp["SYSTEM_ID"]
        else:
            # Private runtime/temp dirs under home (space + 0700):
            # the 512MB /tmp tmpfs and group-writable runtime dirs
            # caused the earlier embedded-PG failures.
            base = Path.home() / "tmp-c01r1"
            for sub in ("tmp", "pg"):
                d = base / sub
                d.mkdir(parents=True, exist_ok=True)
                d.chmod(0o700)
            os.environ["TMPDIR"] = str(base / "tmp")
            if not os.environ.get("XDG_RUNTIME_DIR"):
                # platformdirs rejects runtime dirs below the
                # group-writable home; a private /tmp subdir works.
                runtime = Path("/tmp") / f"c01r1-runtime-{os.getuid()}"
                runtime.mkdir(parents=True, exist_ok=True)
                runtime.chmod(0o700)
                os.environ["XDG_RUNTIME_DIR"] = str(runtime)
            import tempfile
            tempfile.tempdir = str(base / "tmp")
            pgserver = pytest.importorskip(
                "pgserver",
                reason="BLOCKED: embedded PostgreSQL unavailable")
            server = pgserver.get_server(str(base / "pg" / "c01-pg"))
            url = _assert_isolated_pg_url(
                server.get_uri().replace("postgresql://",
                                         "postgresql+psycopg://", 1),
                embedded=True)
        schema = "c01r1_" + secrets.token_hex(6)
        with _isolated_pg_schema(
                url, schema=schema,
                expected_system_id=expected_system_id) as scoped:
            Base.metadata.create_all(scoped)
            factory = sessionmaker(bind=scoped, expire_on_commit=False)
            with factory() as db:
                _legacy_fund(db, code="110012", n=60)
                before = _counts(db)
                with pytest.raises(gate.ResearchGateBlocked):
                    svc.run_screening(db, {})
                db.rollback()
                assert _counts(db) == before
                row = _version(db, code="110012")
                out = gate.evaluate_section_evidence(
                    db, "fund_nav", [row.id], CUTOFF)
                assert out["formal_research_eligible"] is False
    finally:
        if server is not None:
            server.cleanup()
