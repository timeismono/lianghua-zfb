"""C09 coverage-expansion sample planning.

Negative core: planning never authorises collection, targets
cannot be lowered below the A02 floor, shortfalls are recorded
never padded, candidate subjects are not verified independent
subjects without subject_id evidence, denominator stays UNKNOWN
and survivorship unresolved, selection is deterministic and
performance/fee-blind, quota caps cannot be exceeded.
"""
from __future__ import annotations

import os
import subprocess
import sys
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.models import (Quant2CoverageExpansionPlan,
                        Quant2CoverageSampleMember, Quant2Fund,
                        Quant2FundNav, Quant2FundProfileVersion)
from app.quant2.services import coverage_expansion_service as svc
from app.quant2.services.calendar_governance_service import (
    AuthenticatedPrincipal)
from tests.conftest import login

UTC = timezone.utc
T0 = datetime(2026, 12, 25, 3, 0, tzinfo=UTC)
PRINCIPAL = AuthenticatedPrincipal("operator-a", True, "session")
ON = {"enabled": True, "_clock": lambda: T0}
TYPE = {"EQUITY": "股票型", "MIXED": "混合型", "BOND": "债券型",
        "INDEX": "指数型", "ETF": "指数型-股票", "QDII": "QDII-股票",
        "MONEY_MARKET": "货币型", "FOF": "FOF", "COMMODITY": "商品型",
        "OTHER": "其他型", "ETF_LINK": "指数型-股票"}


def _fund(db, code, category="EQUITY", *, status="ACTIVE",
          fees=False, company="合成基金公司", name=None):
    fund = Quant2Fund(
        code=code,
        name=name or (f"合成{category}基金{code}"
                      + ("ETF" if category == "ETF" else "")
                      + ("ETF联接" if category == "ETF_LINK" else "")),
        fund_type=TYPE[category], company=company, status=status,
        source="synthetic", fetched_at=T0, quality_status="PASS",
        management_fee_pct=Decimal("1.0") if fees else None,
        custody_fee_pct=Decimal("0.2") if fees else None,
        subscription_fee_pct=Decimal("0.1") if fees else None,
        redemption_fee_pct=Decimal("0.5") if fees else None)
    db.add(fund)
    db.flush()
    return fund


def _seed(db, category, count, start=100000, **kw):
    codes = []
    for i in range(count):
        code = f"{start + i:06d}"
        _fund(db, code, category, **kw)
        codes.append(code)
    db.commit()
    return codes


def _profile(db, code, category="EQUITY", *, status="ACTIVE",
             subject_id=None):
    db.add(Quant2FundProfileVersion(
        fund_code=code, valid_from=date(2026, 1, 1),
        name=f"合成基金{code}", fund_type_raw=TYPE[category],
        canonical_category=category, status=status,
        source="synthetic", source_record_id=f"rec-{code}",
        version="v1", raw_payload_hash="a" * 64, fetched_at=T0,
        detail={"subject_id": subject_id} if subject_id else {}))
    db.commit()


def _plan(db, **kw):
    args = dict(name="c09-plan", seed="seed-1",
                targets={"EQUITY": 50, "ETF": 20},
                principal=PRINCIPAL)
    args.update(kw)
    return svc.create_plan(db, **args, **ON)


def test_c09_switch_default_off_and_status_partial_blocked(
        db_session_factory):
    assert settings.quant2_coverage_expansion_enabled is False
    with db_session_factory() as db:
        out = svc.status(db)
        assert out["enabled"] is False
        assert out["status"] == "PARTIAL"
        assert out["denominator_status"] == "UNKNOWN"
        assert out["survivorship_status"] == \
            "SURVIVORSHIP_BIAS_UNRESOLVED"
        assert out["formal_research_status"] == "BLOCKED"
        assert out["model_weight"] == 0
        assert out["collection_authorized"] is False
        assert out["min_targets"]["EQUITY"] == 50
        assert out["min_targets"]["ETF"] == 20
        with pytest.raises(svc.C09Disabled):
            svc.create_plan(db, name="x", seed="s",
                            principal=PRINCIPAL)


def test_c09_deterministic_selection_targets_candidate_not_formal(
        db_session_factory):
    with db_session_factory() as db:
        _seed(db, "EQUITY", 80)
        _seed(db, "ETF", 30, start=510000)
        out = _plan(db)
        assert out["created"] is True
        assert out["status"] == "TARGET_SELECTED_CANDIDATE"
        assert out["coverage_status"] == "PARTIAL"
        assert out["member_count"] == 70
        assert out["collection_authorized"] is False
        assert out["formal_research_eligible"] is False
        assert out["formal_research_status"] == "BLOCKED"
        assert out["denominator_status"] == "UNKNOWN"
        assert out["integrity_status"] == "VALID"
        assert out["first_observed_at"] == T0.isoformat()
        counts = Counter(m["category"] for m in out["members"])
        assert counts == {"EQUITY": 50, "ETF": 20}
        # no subject_id evidence: nobody is verified independent
        assert out["gap"]["EQUITY"]["selected_verified_independent"] == 0
        assert out["gap"]["EQUITY"]["verified_shortfall"] == 50
        again = _plan(db)
        assert again["created"] is False
        assert [m["subject_key"] for m in again["members"]] == \
            [m["subject_key"] for m in out["members"]]
        other = _plan(db, name="c09-plan-2", seed="seed-2")
        assert [m["subject_key"] for m in other["members"]] != \
            [m["subject_key"] for m in out["members"]]


def test_c09_insufficient_universe_shortfall_never_padded(
        db_session_factory):
    with db_session_factory() as db:
        _seed(db, "EQUITY", 10)
        _seed(db, "BOND", 60, start=200000)
        out = _plan(db, targets={"EQUITY": 50})
        assert out["status"] == "INSUFFICIENT_UNIVERSE"
        assert out["member_count"] == 10  # bond funds never pad equity
        assert out["gap"]["EQUITY"]["shortfall"] == 40
        assert out["gap"]["EQUITY"]["archive_candidate_subjects"] == 10
        assert all(m["category"] == "EQUITY" for m in out["members"])


def test_c09_targets_floor_and_type_contracts(db_session_factory):
    with db_session_factory() as db:
        _seed(db, "EQUITY", 5)
        for targets in ({"EQUITY": 49}, {"ETF": 19},
                        {"UNKNOWN": 50}, {"EQUITY": True},
                        {"EQUITY": 501}, {}, "EQUITY"):
            with pytest.raises(ValueError):
                _plan(db, targets=targets)
        with pytest.raises(ValueError, match="control"):
            _plan(db, name="bad\x00name")
        with pytest.raises(ValueError):
            _plan(db, principal="operator-a")  # bare string refused


def test_c09_quota_caps_and_source_authorisation(db_session_factory):
    with db_session_factory() as db:
        _seed(db, "EQUITY", 5)
        for kw in ({"batch_size": 21}, {"batch_size": 0},
                   {"batch_size": True},
                   {"daily_quota_subjects": 201},
                   {"batch_size": 20, "daily_quota_subjects": 10},
                   {"min_interval_seconds": Decimal("0.5")},
                   {"min_interval_seconds": True},
                   {"min_nav_points": 251},
                   {"source": "tushare"}, {"source": "alipay"}):
            with pytest.raises(ValueError):
                _plan(db, targets={"EQUITY": 50}, **kw)


def test_c09_lifecycle_stratified_proportional(db_session_factory):
    with db_session_factory() as db:
        _seed(db, "EQUITY", 80, status="ACTIVE")
        _seed(db, "EQUITY", 20, start=300000, status="LIQUIDATED")
        out = _plan(db, targets={"EQUITY": 50})
        by = out["gap"]["EQUITY"]["selected_by_lifecycle"]
        assert by == {"ACTIVE": 40, "LIQUIDATED": 10}
        assert out["survivorship_status"] == \
            "SURVIVORSHIP_BIAS_UNRESOLVED"  # retained != resolved
        assert out["scope_complete"] is False  # subset plan labelled


def test_c09_rare_lifecycle_stratum_not_rounded_out(
        db_session_factory):
    with db_session_factory() as db:
        _seed(db, "EQUITY", 200, status="ACTIVE")
        _seed(db, "EQUITY", 1, start=300000, status="LIQUIDATED")
        out = _plan(db, targets={"EQUITY": 50})
        by = out["gap"]["EQUITY"]["selected_by_lifecycle"]
        assert by == {"ACTIVE": 49, "LIQUIDATED": 1}


def test_c09_subject_id_evidence_only_verified(db_session_factory):
    with db_session_factory() as db:
        # A/C share classes with subject_id evidence: one subject.
        _fund(db, "100001", "EQUITY", name="合成混合基金A")
        _fund(db, "100002", "EQUITY", name="合成混合基金C")
        _profile(db, "100001", subject_id="subj-1")
        _profile(db, "100002", subject_id="subj-1")
        # Same-looking names without evidence: never merged.
        _fund(db, "100003", "EQUITY", name="合成混合基金A")
        _fund(db, "100004", "EQUITY", name="合成混合基金C")
        _seed(db, "EQUITY", 60, start=400000)
        out = _plan(db, targets={"EQUITY": 50})
        keys = [m["subject_key"] for m in out["members"]]
        assert len(keys) == len(set(keys)) == 50
        verified = [m for m in out["members"]
                    if m["verified_independent"]]
        assert all(m["subject_key"].startswith("subject:")
                   for m in verified)
        census = svc.status(db)
        # 64 codes but 63 candidate subjects (one evidence merge)
        assert census["archive_candidate_subjects"]["EQUITY"] == 63


def test_c09_fee_and_legacy_nav_recorded_selection_blind(
        db_session_factory):
    with db_session_factory() as db:
        codes = _seed(db, "EQUITY", 60, fees=True)
        for i in range(3):
            db.add(Quant2FundNav(
                fund_code=codes[0], nav_date=date(2026, 1, 5 + i),
                unit_nav=Decimal("1.0"), source="synthetic",
                fetched_at=T0))
        db.commit()
        out = _plan(db, targets={"EQUITY": 50})
        assert out["gap"]["EQUITY"]["fee_complete_selected"] == 50
        member = {m["fund_code"]: m for m in out["members"]}
        if codes[0] in member:
            assert member[codes[0]]["legacy_nav_points"] == 3
            assert member[codes[0]]["legacy_nav_basis"] == \
                "LEGACY_UNVERIFIED"
        # Changing fees afterwards cannot change the selection:
        # identical parameters + snapshot stay idempotent.
        for fund in db.query(Quant2Fund).all():
            fund.management_fee_pct = None
        db.commit()
        again = _plan(db, targets={"EQUITY": 50})
        assert again["created"] is False
        assert again["id"] == out["id"]


def test_c09_batch_day_quota_and_category_interleave(
        db_session_factory):
    with db_session_factory() as db:
        _seed(db, "EQUITY", 80)
        _seed(db, "ETF", 30, start=510000)
        out = _plan(db, batch_size=20, daily_quota_subjects=30)
        members = out["members"]
        assert out["estimated_days"] == 3  # ceil(70/30)
        assert out["estimated_request_units"] == 210
        per_day = Counter(m["day_offset"] for m in members)
        per_batch = Counter(m["batch_no"] for m in members)
        assert max(per_day.values()) <= 30
        assert max(per_batch.values()) <= 20
        # first batch already spans both categories (interleaved)
        first = {m["category"] for m in members if m["batch_no"] == 0}
        assert first == {"EQUITY", "ETF"}
        assert all(m["status"] == "PLANNED_NOT_AUTHORIZED"
                   for m in members)


def test_c09_idempotent_revision_chain_aba(db_session_factory):
    with db_session_factory() as db:
        _seed(db, "EQUITY", 80)
        a = _plan(db, targets={"EQUITY": 50})
        with pytest.raises(ValueError, match="revision_of"):
            _plan(db, targets={"EQUITY": 60})
        b = _plan(db, targets={"EQUITY": 60}, revision_of_id=a["id"])
        assert b["version_seq"] == 2
        assert b["revision_of_id"] == a["id"]
        a2 = _plan(db, targets={"EQUITY": 50}, revision_of_id=b["id"])
        assert a2["created"] is True and a2["version_seq"] == 3
        assert a2["payload_hash"] == a["payload_hash"]
        assert db.query(Quant2CoverageExpansionPlan).count() == 3


def test_c09_execute_always_blocked_no_provider_wiring(
        db_session_factory):
    with db_session_factory() as db:
        _seed(db, "EQUITY", 60)
        out = _plan(db, targets={"EQUITY": 50})
        with pytest.raises(svc.CollectionNotAuthorized):
            svc.assert_collection_authorized(db, out["id"])
        with pytest.raises(ValueError, match="not_found"):
            svc.assert_collection_authorized(db, "missing")
    source = Path(svc.__file__).read_text(encoding="utf-8")
    imports = [line for line in source.splitlines()
               if line.startswith(("import ", "from "))]
    for forbidden in ("akshare_provider", "AkshareProvider",
                      "nav_batch", "sync_service", "providers"):
        assert all(forbidden not in line for line in imports)


def test_c09_db_checks_lock_authorisation_and_status(
        db_session_factory):
    with db_session_factory() as db:
        _seed(db, "EQUITY", 60)
        out = _plan(db, targets={"EQUITY": 50})
        plan = db.get(Quant2CoverageExpansionPlan, out["id"])
        plan.collection_authorized = True
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        plan = db.get(Quant2CoverageExpansionPlan, out["id"])
        plan.denominator_status = "KNOWN"
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        member = db.query(Quant2CoverageSampleMember).first()
        member.status = "COLLECTED"
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        member = db.query(Quant2CoverageSampleMember).first()
        member.verified_independent = True  # code: key, no evidence
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_c09_tampered_member_reads_back_invalid(db_session_factory):
    with db_session_factory() as db:
        _seed(db, "EQUITY", 60)
        out = _plan(db, targets={"EQUITY": 50})
        member = db.query(Quant2CoverageSampleMember).first()
        member.category = "BOND"  # direct-SQL style tamper
        db.commit()
        reread = svc.get_plan(db, out["id"], enabled=True)
        assert reread["integrity_status"] == "INVALID"
        assert reread["collection_authorized"] is False
        assert reread["formal_research_status"] == "BLOCKED"


def test_c09_migration_roundtrip_and_nonempty_downgrade_blocked(
        tmp_path):
    backend = Path(__file__).resolve().parents[1]
    env = dict(os.environ,
               DATABASE_URL=f"sqlite:///{tmp_path}/c09.db")

    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "alembic", *args], cwd=backend,
            env=env, capture_output=True, text=True)

    assert run("upgrade", "head").returncode == 0
    out = run("current")
    assert "0032_quant2_c09_cov" in out.stdout
    assert len("0032_quant2_c09_cov") <= 32
    assert run("downgrade", "0031_quant2_c06_corp_ev").returncode == 0
    assert run("upgrade", "head").returncode == 0
    import sqlite3
    con = sqlite3.connect(tmp_path / "c09.db")
    con.execute(
        "INSERT INTO quant2_coverage_expansion_plans (id,plan_key,"
        "version_seq,name,source,selection_rule_version,seed,targets,"
        "batch_size,daily_quota_subjects,min_interval_seconds,"
        "min_nav_points,status,denominator_status,"
        "survivorship_status,archive_snapshot_hash,member_count,"
        "collection_authorized,formal_research_eligible,created_by,"
        "first_observed_at,payload_hash,detail,created_at) VALUES "
        "('p1',?,1,'synthetic','akshare','v1','s','{}',20,200,1,252,"
        "'INSUFFICIENT_UNIVERSE','UNKNOWN',"
        "'SURVIVORSHIP_BIAS_UNRESOLVED',?,0,0,0,'operator-a',"
        "'2026-12-25 03:00:00',?,'{}','2026-12-25 03:00:00')",
        ("a" * 64, "b" * 64, "c" * 64))
    con.commit(); con.close()
    assert run("downgrade", "0031_quant2_c06_corp_ev").returncode != 0


def test_c09_api_gates(client, monkeypatch, db_session_factory):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(
        settings, "quant2_coverage_expansion_enabled", False)
    assert client.get(
        "/api/v1/quant2/coverage/c09/status").status_code == 401
    login(client)
    r = client.get("/api/v1/quant2/coverage/c09/status")
    assert r.status_code == 200
    assert r.json()["status"] == "PARTIAL"
    assert r.json()["collection_authorized"] is False
    with db_session_factory() as db:
        _seed(db, "EQUITY", 60)
    body = {"name": "api-plan", "seed": "s1",
            "targets": {"EQUITY": 50}}
    csrf = {"X-CSRF-Token": client.cookies.get("pfm_csrf")}
    # switch off -> 403 DISABLED
    r = client.post("/api/v1/quant2/coverage/c09/plans",
                    json=body, headers=csrf)
    assert r.status_code == 403
    monkeypatch.setattr(
        settings, "quant2_coverage_expansion_enabled", True)
    # operator allowlist empty = nobody (fail-closed)
    monkeypatch.setattr(settings, "cross_source_operator_usernames", "")
    monkeypatch.setattr(settings, "quality_operator_usernames", "")
    r = client.post("/api/v1/quant2/coverage/c09/plans",
                    json=body, headers=csrf)
    assert r.status_code == 403
    monkeypatch.setattr(
        settings, "cross_source_operator_usernames", "owner")
    r = client.post("/api/v1/quant2/coverage/c09/plans", json=body)
    assert r.status_code in (401, 403)  # no CSRF
    r = client.post("/api/v1/quant2/coverage/c09/plans",
                    json=body, headers=csrf)
    assert r.status_code == 200, r.text
    plan_id = r.json()["id"]
    assert r.json()["collection_authorized"] is False
    # execute is always refused, even for an operator with switch on
    r = client.post(
        f"/api/v1/quant2/coverage/c09/plans/{plan_id}/execute",
        headers=csrf)
    assert r.status_code == 403
    assert r.json()["detail"]["status"] == "BLOCKED"
    assert r.json()["detail"]["collection_authorized"] is False
