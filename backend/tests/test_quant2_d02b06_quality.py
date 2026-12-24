"""D02-B06 quality governance tests + permanent contract gates."""
from __future__ import annotations

import hashlib
import os
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

from app.config import settings
from app.models import (Quant2DataQuality, Quant2QualityAdjudication,
                        Quant2QualityRun, Quant2StockDailyVersion)
from app.quant2.services import quality_governance_service as svc
from tests.conftest import login

UTC = timezone.utc
CUTOFF = datetime(2026, 12, 19, 15, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 19, 16, 0, tzinfo=UTC)


def rec(key="CN_SH:600519:2026-12-18", **kw):
    d = {"entity_key": key, "subject": "CN_SH:600519",
         "business_date": date(2026, 12, 18), "close": Decimal("1500"),
         "open": Decimal("1490"), "high": Decimal("1510"),
         "low": Decimal("1480"), "volume": Decimal("100"),
         "volume_unit": "SHARE", "currency": "CNY",
         "source": "sina", "source_record_id": "r1", "version": "v1",
         "raw_payload_hash": "a" * 64,
         "available_at": datetime(2026, 12, 18, 16, 0, tzinfo=UTC),
         "basis_level": "B", "evidence_class": "BACKFILL_UNVERIFIED",
         "quality_status": "UNKNOWN"}
    d.update(kw)
    return d


def cats(result):
    return {i["category"] for i in result["issues"]}


# --- missing ---
def test_b06_missing_expected_explainable_vs_unknown():
    # R2 correction: an explainable reason needs verifiable PIT
    # evidence (ref + available_at < cutoff); the bare reason is
    # retained below as the negative sample.
    r = svc.check_records(
        "stock_daily", [rec()], CUTOFF,
        expected_keys=[rec()["entity_key"],
                       "CN_SZ:000001:2026-12-18:NONE", "y:2"],
        expected_reasons={"CN_SZ:000001:2026-12-18:NONE":
                          "SUSPENDED"},
        # R3: structured identity-bound evidence; a bare ref is
        # retained as the fictitious negative in R3 tests.
        expected_reason_evidence={
            "CN_SZ:000001:2026-12-18:NONE": {
            "kind": "SUSPENSION",
            "entity_key": "CN_SZ:000001:2026-12-18:NONE",
            "subject": "CN_SZ:000001",
            "business_date": date(2026, 12, 18),
            "reason": "SUSPENDED", "record_id": "susp-1",
            "source": "szse", "source_record_id": "susp-1",
            "version": "v1", "quality_status": "PASS",
            "selection_basis": "structured suspension evidence",
            "raw_payload_hash": "e" * 64, "basis_level": "B",
            "verification_status": "VERIFIED",
            "available_at": CUTOFF - timedelta(days=1)}})
    assert r["summary"]["missing"] == 2
    assert r["summary"]["missing_explainable"] == 1
    assert r["summary"]["missing_unknown"] == 1
    bare = svc.check_records("stock_daily", [rec()], CUTOFF,
                             expected_keys=[rec()["entity_key"], "x:1"],
                             expected_reasons={"x:1": "SUSPENDED"})
    assert bare["summary"]["missing_explainable"] == 0
    assert bare["summary"]["missing_unknown"] == 1
    assert r["summary"]["expected"] == 3 and r["summary"]["actual"] == 1


def test_b06_missing_denominator_unknown_calendar_not_zero_filled():
    r = svc.check_records("stock_daily", [rec(close=None)], CUTOFF)
    assert r["summary"]["expected"] is None
    assert r["summary"]["denominator_basis"] == \
        "UNKNOWN_AUTHORITATIVE_CALENDAR"
    assert any(i["category"] == "missing" and "null" in i["detail"]
               for i in r["issues"])


def test_b06_missing_clean_pass():
    r = svc.check_records("stock_daily",
                          [rec(evidence_class="ORIGINAL_RULE")], CUTOFF,
                          expected_keys=[rec()["entity_key"]])
    assert r["status"] == "PASS" and not r["issues"]


# --- anomaly ---
def test_b06_anomaly_ohlc_negative_volume_currency_unit():
    r = svc.check_records("stock_daily", [rec(
        open=Decimal("2000"), volume=Decimal("-1"), currency="CN",
        volume_unit="UNKNOWN")], CUTOFF)
    details = " ".join(i["detail"] for i in r["issues"])
    assert "OHLC" in details and "negative volume" in details
    assert "currency" in details and "UNKNOWN" in details


def test_b06_anomaly_jump_and_scale_unexplained_vs_corp_explained():
    rows = [rec(), rec("k2", business_date=date(2026, 12, 19),
                       close=Decimal("100"), open=Decimal("100"),
                       high=Decimal("110"), low=Decimal("90"),
                       source_record_id="r2", raw_payload_hash="b" * 64,
                       change_pct=Decimal("-93.3333"))]
    r = svc.check_records("stock_daily", rows, CUTOFF)
    assert any("change_pct" in i["detail"] for i in r["issues"])
    assert any("scale jump" in i["detail"] for i in r["issues"])
    # R3 correction: the boolean claim alone no longer explains
    # (retained as negative); bound verified evidence does.
    rows[1]["corporate_action_explained"] = True
    r2 = svc.check_records("stock_daily", rows, CUTOFF)
    assert any("unexplained" in i["detail"] for i in r2["issues"])
    rows[1]["anomaly_explanation"] = {
        "kind": "CORPORATE_ACTION", "subject": "CN_SH:600519",
        "business_date": date(2026, 12, 19), "record_id": "act-1",
        "source": "sina", "source_record_id": "act-1",
        "raw_payload_hash": "e" * 64,
        "available_at": datetime(2026, 12, 18, 16, 0, tzinfo=UTC),
        "basis_level": "B", "verification_status": "VERIFIED",
        "quality_status": "PASS", "event_status": "IMPLEMENTED",
        "version": "v1", "actual_change_pct": Decimal("-93.3333"),
        "theoretical_change_pct": Decimal("-93.3333"),
        # R3-P2 independent prior baseline (never back-derived)
        "cash_per_share": Decimal("1400"), "share_ratio": Decimal(0),
        "rights_ratio": None, "rights_price": None,
        "current_price": Decimal("100"), "prior_price": Decimal("1500"),
        "prior_business_date": date(2026, 12, 18),
        "prior_record_id": "r1", "prior_source": "sina",
        "prior_source_record_id": "r1", "prior_version": "v1",
        "prior_raw_payload_hash": "a" * 64,
        "prior_available_at": datetime(2026, 12, 18, 16, 0, tzinfo=UTC),
        "prior_basis_level": "B", "prior_quality_status": "PASS",
        "price_basis": "close NONE vs prior PIT close; percent",
        "selection_basis": "events_pit effective version"}
    r3 = svc.check_records("stock_daily", rows, CUTOFF)
    assert not any("unexplained" in i["detail"] for i in r3["issues"])


def test_b06_anomaly_nonpositive_price():
    r = svc.check_records("fund_nav", [rec(unit_nav=Decimal("0"),
                                           close=None)], CUTOFF)
    assert any("non-positive" in i["detail"] for i in r["issues"])


# --- stale (historical cutoff, not now) ---
def test_b06_stale_at_historical_cutoff():
    old = rec(business_date=date(2026, 11, 1))
    r = svc.check_records("stock_daily", [old], CUTOFF)
    assert r["summary"]["stale_subjects"] == ["CN_SH:600519"]
    # same data evaluated at an earlier cutoff was not stale then
    early = svc.check_records(
        "stock_daily", [old], datetime(2026, 11, 5, 15, tzinfo=UTC))
    assert early["summary"]["stale_subjects"] == []


def test_b06_stale_boundary_exact_threshold_not_stale():
    edge = rec(business_date=CUTOFF.date() - timedelta(days=7))
    r = svc.check_records("stock_daily", [edge], CUTOFF)
    assert r["summary"]["stale_subjects"] == []


# --- duplicate vs revision ---
def test_b06_duplicate_payload_vs_revision_vs_weak_identity():
    rows = [rec(), rec(), rec(raw_payload_hash="c" * 64),
            rec("k9", source_record_id=None)]
    r = svc.check_records("stock_daily", rows, CUTOFF)
    assert r["summary"]["duplicate_payloads"] == 1
    assert r["summary"]["revisions"] == 1
    assert any("weak identity" in i["detail"] for i in r["issues"])


# --- leakage ---
def test_b06_leakage_equal_cutoff_batch_fails():
    # R1: leakage is a property of a claimed research section, not of
    # mere storage; the same row in PIT mode is simply not visible.
    r = svc.check_records("stock_daily",
                          [rec(available_at=CUTOFF,
                               in_research_section=True)], CUTOFF,
                          mode="section")
    assert r["status"] == "FAIL" and r["summary"]["batch_failed"]
    assert r["summary"]["leakage"] == 1


def test_b06_leakage_null_d_quarantined_in_research_section():
    for kw in ({"available_at": None}, {"basis_level": "D"},
               {"quality_status": "QUARANTINED"},
               {"quality_status": "INVALID"}):
        r = svc.check_records("stock_daily",
                              [rec(in_research_section=True, **kw)], CUTOFF,
                              mode="section")
        assert r["summary"]["batch_failed"], kw


def test_b06_leakage_future_evidence_invisible():
    r = svc.check_records("stock_daily", [rec(
        in_research_section=True,
        evidence_available_at=CUTOFF + timedelta(hours=1))], CUTOFF,
        mode="section")
    assert r["summary"]["batch_failed"]


def test_b06_valid_before_cutoff_counts():
    r = svc.check_records("stock_daily", [rec()], CUTOFF)
    assert r["summary"]["valid_at_cutoff"] == 1
    assert not r["summary"]["batch_failed"]


# --- backfill ---
def test_b06_backfill_claimed_fails_unclaimed_warns_ratio():
    claimed = svc.check_records(
        "stock_daily", [rec(in_research_section=True)], CUTOFF,
        mode="section")
    assert claimed["status"] == "FAIL"
    plain = svc.check_records("stock_daily", [rec()], CUTOFF)
    assert plain["summary"]["backfill_ratio"] == 1.0
    assert "backfill" in cats(plain)


def test_b06_backfill_basis_distribution():
    rows = [rec(), rec("k2", source_record_id="r2", basis_level="A",
                       evidence_class="ORIGINAL_RULE",
                       raw_payload_hash="b" * 64)]
    r = svc.check_records("stock_daily", rows, CUTOFF)
    assert r["summary"]["basis_distribution"] == {"B": 1, "A": 1}


# --- config / rules ---
def test_b06_config_invalid_rejected():
    for bad in ({"nope": 1}, {"stale_days": -1},
                {"backfill_ratio_limit": "2"},
                {"change_pct_limit": "0"}):
        with pytest.raises(ValueError):
            svc.validate_config(bad)


def test_b06_rule_version_immutable_config(db_session_factory):
    with db_session_factory() as db:
        svc.register_rule_version(db, "stock_daily", {}, "op", NOW)
        db.commit()
        svc.register_rule_version(db, "stock_daily", {}, "op", NOW)
        with pytest.raises(ValueError):
            svc.register_rule_version(db, "stock_daily",
                                      {"stale_days": 3}, "op", NOW)
        db.rollback()


def _seed_stock(db):
    db.add(Quant2StockDailyVersion(
        security_id="CN_SH:600519", market="CN_SH", code="600519",
        trade_date=date(2026, 12, 18), close=Decimal("1500"),
        open=Decimal("1490"), high=Decimal("1510"), low=Decimal("1480"),
        volume=Decimal("100"), volume_unit="SHARE", currency="CNY",
        adjustment="NONE", source="sina", source_record_id="r1",
        version="v1", raw_payload_hash="a" * 64,
        available_at=datetime(2026, 12, 18, 16, tzinfo=UTC),
        basis_level="B", evidence_class="BACKFILL_UNVERIFIED"))
    db.commit()


def test_b06_run_persists_issues_idempotent(db_session_factory):
    with db_session_factory() as db:
        _seed_stock(db)
        first = svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW)
        again = svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW)
        assert again["idempotent_replay"] and again["run_id"] == first["run_id"]
        assert db.scalar(select(Quant2QualityRun)) is not None
        issues = db.scalars(select(Quant2DataQuality).where(
            Quant2DataQuality.check_name.like("b06:%"))).all()
        assert issues and all(i.entity_type == "stock_daily" for i in issues)


def test_b06_run_rollback_on_failure(db_session_factory, monkeypatch):
    with db_session_factory() as db:
        _seed_stock(db)
        orig = svc.register_rule_version
        monkeypatch.setattr(svc, "register_rule_version",
                            lambda *a, **k: (_ for _ in ()).throw(
                                RuntimeError("boom")))
        with pytest.raises(RuntimeError):
            svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW)
        monkeypatch.setattr(svc, "register_rule_version", orig)
        assert db.scalar(select(Quant2QualityRun)) is None


def test_b06_coverage_report_domains_and_unbuilt(db_session_factory):
    with db_session_factory() as db:
        _seed_stock(db)
        rep = svc.coverage_report(db, CUTOFF)
        sd = rep["domains"]["stock_daily"]
        assert sd["actual"] == 1 and sd["subjects"] == 1
        assert sd["expected"] is None and sd["status"] == "PARTIAL"
        assert sd["historical_visible"] == 1
        assert rep["domains"]["commodity_contract"]["status"] == "MISSING"
        assert rep["domains"]["industry_index"]["status"] == "BLOCKED"
        assert rep["domains"]["fund_nav"]["status"] == "MISSING"
        assert rep["formal_research_gate"] == "BLOCKED"


def test_b06_adjudication_never_grants_formal(db_session_factory):
    with db_session_factory() as db:
        _seed_stock(db)
        svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW)
        issue = db.scalar(select(Quant2DataQuality))
        with pytest.raises(ValueError):
            svc.adjudicate(db, issue.id, "ACKNOWLEDGED", "x", "op", NOW,
                           grant_formal=True)
        row = svc.adjudicate(db, issue.id, "QUARANTINE_CONFIRMED",
                             "basis", "op", NOW)
        assert row.formal_research_eligible is False
        # raw row untouched
        assert db.scalar(select(Quant2StockDailyVersion)).close == \
            Decimal("1500")


def test_b06_historical_quality_strict_visibility(db_session_factory):
    with db_session_factory() as db:
        _seed_stock(db)
        svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW)
        before = svc.historical_quality(db, NOW)  # equal: not visible
        after = svc.historical_quality(db, NOW + timedelta(seconds=1))
        assert before["runs"] == [] and len(after["runs"]) == 1


def test_b06_switches_default_off():
    assert settings.quant2_quality_enabled is False
    assert settings.quality_operator_usernames == ""


def test_b06_api_default_off_login_csrf_operator(client, monkeypatch):
    assert client.get(
        "/api/v1/quant2/quality-governance/coverage").status_code == 404
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quant2_quality_enabled", True)
    assert client.get(
        "/api/v1/quant2/quality-governance/coverage").status_code == 401
    login(client)
    assert client.get(
        "/api/v1/quant2/quality-governance/coverage").status_code == 200
    body = {"domain": "stock_daily", "cutoff": CUTOFF.isoformat()}
    # no CSRF / not operator
    assert client.post("/api/v1/quant2/quality-governance/run",
                       json=body).status_code in (403, 422)
    monkeypatch.setattr(settings, "quality_operator_usernames", "owner")
    csrf = client.cookies.get("pfm_csrf") or ""
    r = client.post("/api/v1/quant2/quality-governance/run", json=body,
                    headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200, r.text


# --- permanent contract gates (script / schema / frozen / migration) ---
def _script_text() -> str:
    env_path = os.environ.get("D02B06_ACCEPTANCE_SCRIPT")
    if env_path:
        path = Path(env_path)
        if not path.is_file():
            raise AssertionError(
                f"D02B06_ACCEPTANCE_SCRIPT unreadable: {env_path}")
        return path.read_text(encoding="ascii")
    if os.environ.get("D02B06_DOCKER_ACCEPTANCE") == "1":
        raise AssertionError("D02B06_ACCEPTANCE_SCRIPT required in "
                             "Docker acceptance; fallback forbidden")
    return (Path(__file__).resolve().parents[2] / "docs" / "quant" /
            "d02" / "D02-B06-Docker-PG-Acceptance.ps1").read_text(
                encoding="ascii")


def _frozen_dir() -> Path:
    env_dir = os.environ.get("D02B06_FROZEN_DIR")
    if env_dir:
        path = Path(env_dir)
        if not path.is_dir():
            raise AssertionError(f"D02B06_FROZEN_DIR unreadable: {env_dir}")
        return path
    if os.environ.get("D02B06_DOCKER_ACCEPTANCE") == "1":
        raise AssertionError("D02B06_FROZEN_DIR required in Docker "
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
TABLES = ("quant2_quality_rule_versions", "quant2_quality_runs",
          "quant2_quality_adjudications")


def _contract():
    entries = re.findall(
        r'"((?:TABLE|PK|INDEX|CHECK|FKCOUNT|UNIQUECOUNT)\|[^"]+)"',
        _script_text())
    assert entries
    return [tuple(e.split("|")) for e in entries]


def _orm_objects():
    from app.models import (Quant2QualityAdjudication, Quant2QualityRuleVersion,
                            Quant2QualityRun)
    tables, pks, indexes, checks, uniques = set(), {}, {}, {}, {}
    for model in (Quant2QualityRuleVersion, Quant2QualityRun,
                  Quant2QualityAdjudication):
        t = model.__table__
        tables.add(t.name)
        pks[t.name] = [c.name for c in t.primary_key.columns]
        for idx in t.indexes:
            indexes[idx.name] = (t.name, [c.name for c in idx.columns],
                                 bool(idx.unique))
        for con in t.constraints:
            if type(con).__name__ == "CheckConstraint":
                checks[con.name] = t.name
            if type(con).__name__ == "UniqueConstraint":
                uniques[con.name] = (t.name,
                                     [c.name for c in con.columns])
        assert not list(t.foreign_keys), t.name
    return tables, pks, indexes, checks, uniques


def test_b06c_contract_matches_orm():
    tables, pks, indexes, checks, uniques = _orm_objects()
    seen = {"TABLE": set(), "INDEX": set(), "CHECK": set()}
    for e in _contract():
        kind = e[0]
        assert e[1] == "public"
        if kind == "TABLE":
            assert e[2] in tables; seen["TABLE"].add(e[2])
        elif kind == "PK":
            assert pks[e[2]] == e[4].split(",")
            assert e[3] == e[2] + "_pkey"
        elif kind == "INDEX":
            table, cols, uniq = indexes[e[3]]
            assert table == e[2] and cols == e[4].split(",")
            assert e[5] == ("unique" if uniq else "nonunique")
            assert e[6] == "btree"
            seen["INDEX"].add(e[3])
        elif kind == "CHECK":
            assert checks[e[3]] == e[2]; seen["CHECK"].add(e[3])
        elif kind == "FKCOUNT":
            assert e[3] == "0"
        elif kind == "UNIQUECOUNT":
            assert int(e[3]) == sum(1 for u in uniques.values()
                                    if u[0] == e[2])
    assert seen["TABLE"] == tables
    assert seen["INDEX"] == set(indexes)
    assert seen["CHECK"] == set(checks)


def test_b06c_wrong_object_name_detected():
    tables, *_ = _orm_objects()
    assert "ix_q2_quality_nope" not in _script_text()
    assert "quant2_quality_nope" not in tables


def test_b06_frozen_spec_unchanged():
    d = _frozen_dir()
    for name, sha in FROZEN.items():
        data = (d / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == sha, name


def test_b06_script_nodes_and_head():
    s = _script_text()
    assert "0025_quant2_d02b06_quality" in s
    assert "0024_quant2_d02b05_xsrc" in s  # downgrade target
    nodes = re.findall(r'"(tests/test_quant2_d02b06_quality\.py::\w+)"', s)
    actual = {f"tests/test_quant2_d02b06_quality.py::{n}" for n in
              re.findall(r"^def (test_\w+)", Path(__file__).read_text(),
                         re.M)}
    assert set(nodes) == actual and len(nodes) == len(actual)


def test_b06_script_sql_templates_and_env_gates():
    s = _script_text()
    assert "$script:SqlTemplates" in s
    assert "D02B06_ACCEPTANCE_SCRIPT" in s and "D02B06_FROZEN_DIR" in s
    assert "D02B06_DOCKER_ACCEPTANCE=1" in s
    templates = s[s.index("$script:SqlTemplates"):]
    assert "group by 1" not in templates.lower().split("# fixed required")[0]


def test_b06_migration_roundtrip_nonempty_blocked(tmp_path):
    import subprocess
    import sys
    backend = Path(__file__).resolve().parent.parent
    db_path = tmp_path / "b06_mig.db"
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{db_path}")

    def run(*args):
        return subprocess.run([sys.executable, "-m", "alembic", *args],
                              cwd=backend, env=env, capture_output=True,
                              text=True)
    assert run("upgrade", "head").returncode == 0
    assert "0030_quant2_c07_c08_industry_commodity" in run("current").stdout
    assert run("check").returncode == 0
    assert run("heads").stdout.count("0030") == 1
    assert run("downgrade", "0024_quant2_d02b05_xsrc").returncode == 0
    assert run("upgrade", "head").returncode == 0
    from sqlalchemy import create_engine, text
    eng = create_engine(f"sqlite:///{db_path}")
    with eng.begin() as c:
        c.execute(text(
            "INSERT INTO quant2_quality_runs VALUES ('1','stock_daily',"
            "'b06-v1','2026-12-19','" + "a" * 64 + "','PASS','{}','op',"
            "'2026-12-19','2026-12-19','2026-12-19')"))
        c.execute(text(
            "INSERT INTO quant2_observation_log VALUES ('o1','fund_nav',"
            "'110011','" + "b" * 64 + "','akshare','2026-12-24',NULL,"
            "NULL,NULL,'NEW','{}','2026-12-24')"))
    eng.dispose()
    # 0027 nonempty: downgrade past it must be blocked too.
    assert run("downgrade",
               "0026_quant2_c02_r5_fund_policy").returncode != 0
    eng = create_engine(f"sqlite:///{db_path}")
    with eng.begin() as c:
        c.execute(text("DELETE FROM quant2_observation_log"))
    eng.dispose()
    assert run("downgrade", "0024_quant2_d02b05_xsrc").returncode != 0


def test_b06_pg_constraints_real():
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import IntegrityError as SAIntegrityError
    from app.database import Base
    from app.models import (Quant2QualityAdjudication as Adj,
                            Quant2QualityRuleVersion as Rule,
                            Quant2QualityRun as Run)
    env_url = os.environ.get("D02B06_PG_TEST_URL")
    if os.environ.get("D02B06_DOCKER_ACCEPTANCE") == "1" and not env_url:
        raise AssertionError("D02B06_PG_TEST_URL required in Docker "
                             "acceptance; embedded fallback forbidden")
    server = None
    if env_url:
        url = env_url
    else:
        pgserver = pytest.importorskip(
            "pgserver", reason="BLOCKED: embedded PostgreSQL unavailable")
        server = pgserver.get_server("/tmp/b06-pg")
        url = server.get_uri().replace("postgresql://",
                                       "postgresql+psycopg://", 1)
    try:
        eng = create_engine(url)
        Base.metadata.create_all(eng, tables=[Rule.__table__,
                                              Run.__table__,
                                              Adj.__table__])
        with eng.begin() as c:
            rows = c.execute(text(
                "select conname from pg_constraint where conrelid in "
                "('quant2_quality_runs'::regclass,"
                "'quant2_quality_adjudications'::regclass,"
                "'quant2_quality_rule_versions'::regclass)")).scalars().all()
            assert "ck_q2_quality_adj_never_formal" in rows
            assert "uq_q2_quality_run_idempotent" in rows
        with pytest.raises(SAIntegrityError):
            with eng.begin() as c:
                c.execute(text(
                    "INSERT INTO quant2_quality_adjudications VALUES "
                    "('1','i',NULL,'ACKNOWLEDGED','b','op',true,now(),"
                    "now(),NULL,'" + "a" * 64 + "','{}',now())"))
        eng.dispose()
    finally:
        if server is not None:
            server.cleanup()
