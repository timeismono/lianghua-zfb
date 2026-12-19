"""D02-B06-R1 counterexample regression tests.

Every forced counterexample from the independent audit is executed
for real; ORM/coverage/run/history/idempotency scenarios go through
the database, not hand-built dicts alone.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

from app.models import (Quant2CrossSourceEvidence, Quant2DataQuality,
                        Quant2Fund, Quant2FundNavVersion,
                        Quant2QualityRun, Quant2StockDailyVersion)
from app.quant2.services import quality_governance_service as svc

UTC = timezone.utc
CUTOFF = datetime(2026, 12, 19, 15, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 19, 16, 0, tzinfo=UTC)
AVAIL = datetime(2026, 12, 18, 16, 0, tzinfo=UTC)


def rec(key="CN_SH:600519:2026-12-18:NONE", **kw):
    d = {"entity_key": key, "logical_key": key,
         "subject": "CN_SH:600519", "business_date": date(2026, 12, 18),
         "close": Decimal("1500"), "open": Decimal("1490"),
         "high": Decimal("1510"), "low": Decimal("1480"),
         "volume": Decimal("100"), "volume_unit": "SHARE",
         "currency": "CNY", "source": "sina", "source_record_id": "r1",
         "version": "v1", "raw_payload_hash": "a" * 64,
         "available_at": AVAIL, "basis_level": "B",
         "evidence_class": "ORIGINAL_RULE", "quality_status": "UNKNOWN"}
    d.update(kw)
    return d


def seed_stock(db, **kw):
    base = dict(security_id="CN_SH:600519", market="CN_SH", code="600519",
                trade_date=date(2026, 12, 18), close=Decimal("1500"),
                open=Decimal("1490"), high=Decimal("1510"),
                low=Decimal("1480"), volume=Decimal("100"),
                volume_unit="SHARE", currency="CNY", adjustment="NONE",
                source="sina", source_record_id="r1", version="v1",
                raw_payload_hash="a" * 64, available_at=AVAIL,
                basis_level="B", evidence_class="ORIGINAL_RULE")
    base.update(kw)
    row = Quant2StockDailyVersion(**base)
    db.add(row)
    db.commit()
    return row


# 1 empty domain + unknown denominator never PASS
def test_b06r1_empty_domain_unknown_denominator_not_pass(db_session_factory):
    r = svc.check_records("stock_daily", [], CUTOFF)
    assert r["status"] == "BLOCKED" and r["summary"]["valid_at_cutoff"] == 0
    with db_session_factory() as db:
        rep = svc.coverage_report(db, CUTOFF)
        assert rep["domains"]["stock_daily"]["status"] == "MISSING"
        run = svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW)
        assert run["status"] == "BLOCKED"


# 2 zero close never counted valid (dict + DB coverage)
def test_b06r1_zero_close_not_valid(db_session_factory):
    r = svc.check_records("stock_daily", [rec(close=Decimal("0"))], CUTOFF,
                          expected_keys=[rec()["logical_key"]])
    assert r["summary"]["valid_at_cutoff"] == 0 and r["status"] == "FAIL"
    with db_session_factory() as db:
        seed_stock(db, close=Decimal("0"))
        cov = svc.coverage_report(db, CUTOFF)["domains"]["stock_daily"]
        assert cov["valid_at_cutoff"] == 0 and cov["actual"] == 1


# 3 consecutive 10 -> 0 anomaly without crash; NaN/Inf/negative safe
def test_b06r1_price_10_to_0_and_illegal_numerics_no_crash():
    rows = [rec(close=Decimal("10"), open=Decimal("10"),
                high=Decimal("11"), low=Decimal("9")),
            rec("k2", business_date=date(2026, 12, 19),
                close=Decimal("0"), open=Decimal("0"),
                high=Decimal("0"), low=Decimal("0"),
                source_record_id="r2", raw_payload_hash="b" * 64)]
    r = svc.check_records("stock_daily", rows, CUTOFF)
    assert r["status"] == "FAIL"
    assert any("non-positive" in i["detail"] for i in r["issues"])
    for bad in (Decimal("NaN"), Decimal("Infinity"), float("nan"),
                float("inf"), Decimal("-5"), "not-a-number", True):
        rr = svc.check_records("stock_daily", [rec(close=bad)], CUTOFF)
        assert rr["summary"]["valid_at_cutoff"] == 0, bad
        assert rr["status"] == "FAIL", bad


# 4/5 case H: same payload diff version + same record repeated
def test_b06r1_case_h_same_payload_versions_counted_once(db_session_factory):
    rows = [rec(), rec(version="v2", record_id="row-b",
                       available_at=AVAIL + timedelta(hours=1))]
    r = svc.check_records("stock_daily", rows, CUTOFF)
    assert r["summary"]["raw_rows"] == 2
    assert r["summary"]["valid_at_cutoff"] == 1
    assert r["summary"]["duplicate_payloads"] == 1
    repeated = svc.check_records("stock_daily", [rec(), rec()], CUTOFF)
    assert repeated["summary"]["valid_at_cutoff"] == 1
    assert repeated["summary"]["duplicate_payloads"] == 1
    # different business identity, same payload: never merged
    other = rec("CN_SZ:000001:2026-12-18:NONE", subject="CN_SZ:000001",
                source_record_id="r9")
    both = svc.check_records("stock_daily", [rec(), other], CUTOFF)
    assert both["summary"]["valid_at_cutoff"] == 2
    with db_session_factory() as db:
        seed_stock(db)
        seed_stock(db, version="v2",
                   available_at=AVAIL + timedelta(hours=1))
        cov = svc.coverage_report(db, CUTOFF)["domains"]["stock_daily"]
        assert cov["raw_rows"] == 2 and cov["valid_at_cutoff"] == 1
        assert cov["duplicate_payload_rows"] == 1


# 6 true revision A->B->A
def test_b06r1_revision_a_b_a(db_session_factory):
    rows = [rec(),
            rec(version="v2", raw_payload_hash="b" * 64,
                close=Decimal("1400"), open=Decimal("1390"),
                high=Decimal("1410"), low=Decimal("1380"),
                available_at=AVAIL + timedelta(hours=1)),
            rec(version="v3", available_at=AVAIL + timedelta(hours=2))]
    r = svc.check_records("stock_daily", rows, CUTOFF)
    assert r["summary"]["valid_at_cutoff"] == 1
    assert r["summary"]["revisions"] == 2
    assert r["summary"]["duplicate_payloads"] == 0
    assert r["summary"]["superseded_versions"] == 2
    with db_session_factory() as db:
        seed_stock(db)
        seed_stock(db, version="v2", raw_payload_hash="b" * 64,
                   close=Decimal("1400"),
                   available_at=AVAIL + timedelta(hours=1))
        seed_stock(db, version="v3",
                   available_at=AVAIL + timedelta(hours=2))
        cov = svc.coverage_report(db, CUTOFF)["domains"]["stock_daily"]
        assert cov["raw_rows"] == 3 and cov["valid_at_cutoff"] == 1
        assert cov["logical_records"] == 1


# 7/8 future version existence vs claimed into section
def test_b06r1_future_version_existence_vs_section_claim(db_session_factory):
    future = rec(version="v2", raw_payload_hash="b" * 64,
                 close=Decimal("1"), open=Decimal("1"),
                 high=Decimal("2"), low=Decimal("1"),
                 available_at=CUTOFF + timedelta(days=1))
    pit = svc.check_records("stock_daily", [rec(), future], CUTOFF)
    assert not pit["summary"]["batch_failed"]
    assert pit["summary"]["valid_at_cutoff"] == 1
    assert pit["summary"]["future_versions"] == 1
    census = svc.check_records("stock_daily", [rec(), future], CUTOFF,
                               mode="census")
    assert census["summary"]["raw_rows"] == 2
    assert not census["summary"]["batch_failed"]
    section = svc.audit_research_section("stock_daily", [future], CUTOFF)
    assert section["status"] == "FAIL" and section["summary"]["batch_failed"]
    with db_session_factory() as db:
        seed_stock(db)
        seed_stock(db, version="v2", raw_payload_hash="b" * 64,
                   close=Decimal("1"),
                   available_at=CUTOFF + timedelta(days=1))
        run = svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW)
        assert run["summary"]["valid_at_cutoff"] == 1
        assert not run["summary"]["batch_failed"]


# 9 future version must not mask historical staleness
def test_b06r1_future_version_does_not_mask_stale(db_session_factory):
    old = rec(business_date=date(2026, 11, 1),
              logical_key="CN_SH:600519:2026-11-01:NONE",
              available_at=datetime(2026, 11, 2, 16, tzinfo=UTC))
    future = rec(business_date=date(2026, 12, 18), version="v2",
                 source_record_id="r2", raw_payload_hash="b" * 64,
                 available_at=CUTOFF + timedelta(days=1))
    r = svc.check_records("stock_daily", [old, future], CUTOFF)
    assert r["summary"]["stale_subjects"] == ["CN_SH:600519"]
    assert r["summary"]["valid_at_cutoff"] == 0
    with db_session_factory() as db:
        seed_stock(db, trade_date=date(2026, 11, 1),
                   available_at=datetime(2026, 11, 2, 16, tzinfo=UTC))
        seed_stock(db, version="v2", source_record_id="r2",
                   raw_payload_hash="b" * 64,
                   available_at=CUTOFF + timedelta(days=1))
        cov = svc.coverage_report(db, CUTOFF)["domains"]["stock_daily"]
        assert cov["stale_subjects"] == ["CN_SH:600519"]
        assert cov["valid_at_cutoff"] == 0


# 10 post-cutoff record cannot fill historical missing
def test_b06r1_post_cutoff_cannot_fill_missing(db_session_factory):
    future = rec(available_at=CUTOFF + timedelta(hours=1))
    r = svc.check_records("stock_daily", [future], CUTOFF,
                          expected_keys=[rec()["logical_key"]])
    assert r["summary"]["missing"] == 1
    assert r["summary"]["missing_unknown"] == 1
    assert r["summary"]["valid_at_cutoff"] == 0
    with db_session_factory() as db:
        seed_stock(db, available_at=CUTOFF + timedelta(hours=1))
        run = svc.run_quality(
            db, "stock_daily", CUTOFF, "op", NOW,
            expected_keys=["CN_SH:600519:2026-12-18:NONE"])
        assert run["summary"]["missing_unknown"] == 1


# 11/12 input_hash sensitivity + DB idempotency separation
def test_b06r1_input_hash_sensitivity_and_db_idempotency(db_session_factory):
    base = svc.check_records("stock_daily", [rec()], CUTOFF,
                             expected_keys=[rec()["logical_key"]])
    changed_expected = svc.check_records(
        "stock_daily", [rec()], CUTOFF,
        expected_keys=[rec()["logical_key"], "x:1"])
    assert changed_expected["input_hash"] != base["input_hash"]
    changed_avail = svc.check_records(
        "stock_daily",
        [rec(available_at=AVAIL + timedelta(minutes=1))], CUTOFF,
        expected_keys=[rec()["logical_key"]])
    assert changed_avail["input_hash"] != base["input_hash"]
    changed_basis = svc.check_records(
        "stock_daily", [rec(basis_level="A")], CUTOFF,
        expected_keys=[rec()["logical_key"]])
    assert changed_basis["input_hash"] != base["input_hash"]
    same = svc.check_records("stock_daily", [rec()], CUTOFF,
                             expected_keys=[rec()["logical_key"]])
    assert same["input_hash"] == base["input_hash"]
    with db_session_factory() as db:
        seed_stock(db)
        first = svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW,
                                expected_keys=["a:1"])
        second = svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW,
                                 expected_keys=["a:1", "b:2"])
        assert second["run_id"] != first["run_id"]
        assert not second["idempotent_replay"]
        replay = svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW,
                                 expected_keys=["a:1"])
        assert replay["idempotent_replay"]
        assert replay["run_id"] == first["run_id"]


# 13 CONFLICTED etc never valid verification (dict + DB)
def _evidence(db, status, **kw):
    base = dict(security_id="CN_SH:600519", market="CN_SH", code="600519",
                data_domain="STOCK_DAILY", logical_key="lk1",
                comparison_scope="HISTORICAL_PIT",
                verification_cutoff=AVAIL, observed_at=AVAIL,
                available_at=AVAIL, left_source="sina",
                left_source_record_id="r1", left_version="v1",
                left_raw_payload_hash="a" * 64, left_available_at=AVAIL,
                right_source="eastmoney", right_source_record_id="r1",
                right_version="v1", right_raw_payload_hash="a" * 64,
                right_available_at=AVAIL,
                independence_status="INDEPENDENT_EVIDENCED",
                comparability_status="COMPARABLE", result_status=status,
                rule_version="b05-v1", tolerance_profile="default",
                evidence_hash=hashlib.sha256(status.encode()).hexdigest())
    base.update(kw)
    row = Quant2CrossSourceEvidence(**base)
    db.add(row)
    db.commit()
    return row


def test_b06r1_conflicted_evidence_not_valid(db_session_factory):
    for status in ("CONFLICTED", "UNRESOLVED", "PENDING_VERIFICATION",
                   "SUPERSEDED"):
        with db_session_factory() as db:
            _evidence(db, status, logical_key=f"lk-{status}")
            cov = svc.coverage_report(
                db, CUTOFF)["domains"]["cross_source_evidence"]
            assert cov["valid_at_cutoff"] == 0, status
            assert cov["valid_verification_logical"] == 0, status
    # R2 correction (audit P0-1): the former "positive" sample had
    # verification_cutoff == observed_at and no complete B05
    # binding, so it violated B05 strict timing; B06 granted it
    # validity from status strings alone. It is retained here as a
    # NEGATIVE regression: B05-invalid evidence counts zero. The
    # correct positive (B05 really generated + fully validated)
    # lives in test_quant2_d02b06_r2_quality.py.
    with db_session_factory() as db:
        _evidence(db, "VERIFIED_HISTORICAL_PIT", logical_key="lk-verified")
        cov = svc.coverage_report(
            db, CUTOFF)["domains"]["cross_source_evidence"]
        assert cov["valid_at_cutoff"] == 0
        assert cov["valid_verification_historical_logical"] == 0
    with db_session_factory() as db:
        _evidence(db, "VERIFIED_HISTORICAL_PIT", logical_key="lk-bound",
                  right_available_at=CUTOFF + timedelta(hours=1))
        cov = svc.coverage_report(
            db, CUTOFF)["domains"]["cross_source_evidence"]
        assert cov["valid_at_cutoff"] == 0
        # R3: binding-invalid evidence is excluded BEFORE
        # aggregation (B05 partition), so it is never selected.
        assert cov["invalid_evidence_excluded"] >= 1
        assert cov["selected_versions"] == 0


# 14 fund daily_growth_pct real ORM adaptation, >20% frozen rule
def test_b06r1_fund_daily_growth_orm_adaptation(db_session_factory):
    with db_session_factory() as db:
        db.add(Quant2Fund(code="110011", name="test", source="test"))
        db.add(Quant2FundNavVersion(
            fund_code="110011", nav_date=date(2026, 12, 18),
            unit_nav=Decimal("2"), daily_growth_pct=Decimal("25"),
            source="efunds", source_record_id="n1", version="v1",
            raw_payload_hash="a" * 64, fetched_at=AVAIL,
            available_at=AVAIL, basis_level="B"))
        db.commit()
        run = svc.run_quality(db, "fund_nav", CUTOFF, "op", NOW)
        assert any("daily_growth_pct" in i["detail"]
                   and "20%" in i["detail"] for i in run["issues"])
        cov = svc.coverage_report(db, CUTOFF)["domains"]["fund_nav"]
        # R2 correction: >20% with unverified corporate action is
        # pending adjudication, not fully qualified coverage.
        assert cov["actual"] == 1 and cov["valid_at_cutoff"] == 0
        assert cov["pending_adjudication_logical"] == 1


# 15 config strictness: Infinity/NaN/negative/type errors
def test_b06r1_config_strict_types():
    for bad in ({"missing_ratio_limit": "Infinity"},
                {"missing_ratio_limit": float("inf")},
                {"missing_ratio_limit": "NaN"},
                {"change_pct_limit": Decimal("NaN")},
                {"scale_jump_ratio": "-1"},
                {"missing_ratio_limit": "-0.1"},
                {"missing_ratio_limit": "1.5"},
                {"stale_days": 1.5}, {"stale_days": "7"},
                {"stale_days": True}, {"missing_ratio_limit": True},
                {"change_pct_limit": None}):
        with pytest.raises(ValueError):
            svc.validate_config(bad)
    assert svc.validate_config({"missing_ratio_limit": "0.20"}) == \
        svc.validate_config({"missing_ratio_limit": "0.2"})


# P1-1 missing_ratio_limit actually gates
def test_b06r1_missing_ratio_limit_gates():
    r = svc.check_records(
        "stock_daily", [rec()], CUTOFF,
        expected_keys=[rec()["logical_key"], "x:1"],
        config={"missing_ratio_limit": "0.2"})
    assert r["summary"]["missing_ratio_exceeded"] is True
    assert r["status"] == "FAIL"
    ok = svc.check_records(
        "stock_daily", [rec()], CUTOFF,
        expected_keys=[rec()["logical_key"],
                       "CN_SZ:000001:2026-12-18:NONE"],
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
            "available_at": CUTOFF - timedelta(days=1)}},
        config={"missing_ratio_limit": "0.2"})
    assert ok["summary"]["missing_ratio_exceeded"] is False


# P0-2 unified validity: invalid/quarantined/D/dup/stale excluded
# identically from check summary and coverage report
def test_b06r1_unified_validity_check_equals_coverage(db_session_factory):
    with db_session_factory() as db:
        seed_stock(db)
        seed_stock(db, security_id="CN_SZ:000001", market="CN_SZ",
                   code="000001", source_record_id="r2",
                   raw_payload_hash="b" * 64, close=Decimal("0"))
        seed_stock(db, security_id="CN_SZ:000002", market="CN_SZ",
                   code="000002", source_record_id="r3",
                   raw_payload_hash="c" * 64,
                   quality_status="QUARANTINED")
        run = svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW)
        cov = svc.coverage_report(db, CUTOFF)["domains"]["stock_daily"]
        assert run["summary"]["valid_at_cutoff"] == 1
        assert cov["valid_at_cutoff"] == \
            run["summary"]["valid_at_cutoff"]
        assert cov["input_hash"] == run["input_hash"]
        assert cov["raw_rows"] == 3 and cov["logical_records"] == 3
        assert cov["qualified_versions"] == 1


# P1-6/7/8 rule registry, adjudication binding, historical detail
def test_b06r1_rule_registry_and_adjudication_binding(db_session_factory):
    with db_session_factory() as db:
        seed_stock(db, close=Decimal("0"))
        with pytest.raises(ValueError):
            svc.select_rule_version(db, "stock_daily", "nope-v9")
        run = svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW)
        rule = svc.select_rule_version(db, "stock_daily")
        assert rule.rule_version == svc.RULE_VERSION
        with pytest.raises(ValueError):
            svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW,
                            config={"stale_days": 3})
        issue = db.scalar(select(Quant2DataQuality).where(
            Quant2DataQuality.check_name.like("b06:%")))
        with pytest.raises(ValueError):
            svc.adjudicate(db, issue.id, "ACKNOWLEDGED", "basis", "op",
                           NOW, run_id="nonexistent-run")
        with pytest.raises(ValueError):
            svc.adjudicate(db, issue.id, "ACKNOWLEDGED", "  ", "op", NOW)
        adj = svc.adjudicate(db, issue.id, "CONFIRMED_ISSUE",
                             "verified zero close in source", "op", NOW)
        assert adj.run_id == run["run_id"]
        assert adj.formal_research_eligible is False
        hist = svc.historical_quality(db, NOW + timedelta(seconds=1))
        assert hist["runs"] and hist["issues"]
        assert hist["adjudications"][0]["run_id"] == run["run_id"]
        assert hist["runs"][0]["input_hash"] == run["input_hash"]


# ------------------------------------------------------------------
# script contract gates (P0-1, P1-9/10/11)
# ------------------------------------------------------------------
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


def _repo_root() -> Path | None:
    env_root = os.environ.get("D02B06_REPO_ROOT")
    if env_root:
        return Path(env_root)
    if os.environ.get("D02B06_DOCKER_ACCEPTANCE") == "1":
        return None  # manifest mount is the authority in Docker mode
    return Path(__file__).resolve().parents[2]


def _script_required_paths(script: str) -> set[str]:
    paths = set(re.findall(r'"((?:backend|docs)/[^"]+\.(?:py|ps1|md|toml|txt|ini|mako))"',
                           script))
    paths |= {f"backend/{n.split('::')[0]}" for n in
              re.findall(r'"(tests/[^"]+::\w+)"', script)}
    return paths


def test_b06r1_script_paths_exist_in_locked_tree():
    script = _script_text()
    required = _script_required_paths(script)
    assert "backend/tests/test_quant2_d02b06_quality.py" in required
    assert "backend/tests/test_quant2_d02b06_r1_quality.py" in required
    # B05 regression dependencies retained under their real names
    assert "backend/tests/test_quant2_d02b05_cross_source.py" in required
    assert "backend/alembic/versions/0024_quant2_d02b05_cross_source.py" \
        in required
    for bogus in ("test_quant2_d02b06_contracts.py",
                  "test_quant2_d02b06_cross_source.py",
                  "test_quant2_d02b06_r1.py", "test_quant2_d02b06_r2.py",
                  "test_quant2_d02b06_r3.py",
                  "0024_quant2_d02b05_xsrc.py"):
        assert bogus not in script, bogus
    root = _repo_root()
    if root is not None and (root / ".git").exists():
        tree = subprocess.run(
            ["git", "-C", str(root), "ls-tree", "-r", "--name-only",
             "HEAD"], capture_output=True, text=True, check=True).stdout
        tracked = set(tree.splitlines())
        # working tree may add this very file before commit; every
        # other required path must already be tracked
        missing = {p for p in required if p not in tracked
                   and not (root / p).is_file()}
        assert not missing, missing
    elif root is not None:
        missing = {p for p in required if not (root / p).is_file()}
        assert not missing, missing
    else:
        manifest = os.environ.get("D02B06_MANIFEST")
        if not manifest or not Path(manifest).is_file():
            raise AssertionError("D02B06_MANIFEST required in Docker "
                                 "acceptance; fallback forbidden")
        listed = {ln.split("  ", 1)[1] for ln in
                  Path(manifest).read_text().splitlines() if "  " in ln}
        assert required <= listed, required - listed


def test_b06r1_script_preflight_missing_file_negative():
    # 16: a preflight list referencing a nonexistent file must fail
    script = _script_text()
    doctored = script.replace(
        "backend/tests/test_quant2_d02b06_quality.py",
        "backend/tests/test_quant2_d02b06_nope.py")
    required = _script_required_paths(doctored)
    root = _repo_root()
    if root is not None:
        assert any(not (root / p).is_file() for p in required)
    assert "test_quant2_d02b06_nope.py" in doctored


def test_b06r1_script_nodes_include_r1_and_count():
    script = _script_text()
    nodes = re.findall(r'"(tests/[^"]+::\w+)"', script)
    assert len(nodes) == len(set(nodes))
    r1_nodes = [n for n in nodes if "d02b06_r1_quality" in n]
    actual_r1 = {f"tests/test_quant2_d02b06_r1_quality.py::{n}" for n in
                 re.findall(r"^def (test_\w+)",
                            Path(__file__).read_text(), re.M)}
    assert set(r1_nodes) == actual_r1
    assert (f"exactly {len(nodes)} required D02-B06 nodes" in script
            or f"exactly {len(nodes)} required D02-B-C01 nodes" in script)  # R1 stage rename, count exact
    assert "0025_quant2_d02b06_quality" in script
    assert "0024_quant2_d02b05_xsrc" in script  # downgrade revision id


def test_b06r1_docker_layout_missing_mount_fails(monkeypatch):
    monkeypatch.setenv("D02B06_DOCKER_ACCEPTANCE", "1")
    monkeypatch.delenv("D02B06_ACCEPTANCE_SCRIPT", raising=False)
    with pytest.raises(AssertionError):
        _script_text()
    monkeypatch.setenv("D02B06_ACCEPTANCE_SCRIPT", "/nonexistent/x.ps1")
    with pytest.raises(AssertionError):
        _script_text()


def test_b06r1_script_sql_templates_execute_on_real_pg():
    """P1-10: extract the PowerShell SQL templates verbatim and run
    them on a real PostgreSQL, comparing expected outputs."""
    from sqlalchemy import create_engine, text
    script = _script_text()
    block = script[script.index("$script:SqlTemplates"):]
    block = block[:block.index("\n}\n")]
    templates = dict(re.findall(r'"(\w+)"\s*=\s*"([^"]+)"', block))
    assert {"server_version", "table_exists", "index_exact",
            "constraint_exact", "pk_columns", "constraint_count",
            "idle_in_transaction", "table_count_in"} <= set(templates)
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
        server = pgserver.get_server("/tmp/b06r1-pg")
        url = server.get_uri().replace("postgresql://",
                                       "postgresql+psycopg://", 1)
    try:
        from app.database import Base
        from app.models import (Quant2QualityAdjudication as Adj,
                                Quant2QualityRuleVersion as Rule,
                                Quant2QualityRun as Run)
        eng = create_engine(url)
        Base.metadata.create_all(eng, tables=[Rule.__table__,
                                              Run.__table__,
                                              Adj.__table__])
        contract = [tuple(e.split("|")) for e in re.findall(
            r'"((?:TABLE|PK|INDEX|CHECK|FKCOUNT|UNIQUECOUNT)\|[^"]+)"',
            script)]
        assert len(contract) == 29
        with eng.connect() as c:
            def run_sql(name, **repl):
                sql = templates[name]
                for k, v in repl.items():
                    sql = sql.replace(f"__{k}__", str(v))
                assert "__" not in sql
                return c.execute(text(sql)).scalar()
            assert run_sql("server_version")
            assert run_sql("idle_in_transaction") == 0
            tables = ("('quant2_quality_rule_versions',"
                      "'quant2_quality_runs',"
                      "'quant2_quality_adjudications')")
            assert run_sql("table_count_in", TABLES=tables) == 3
            for e in contract:
                kind = e[0]
                if kind == "TABLE":
                    assert run_sql("table_exists", SCHEMA=e[1],
                                   TABLE=e[2]) == 1, e
                elif kind == "PK":
                    assert run_sql("pk_columns", OBJECT=e[3]) == e[4], e
                elif kind == "INDEX":
                    assert run_sql("index_exact", OBJECT=e[3]) == \
                        "|".join(e[1:]), e
                elif kind == "CHECK":
                    assert run_sql("constraint_exact", OBJECT=e[3],
                                   CTYPE="c") == "|".join(e[1:]), e
                elif kind == "FKCOUNT":
                    assert run_sql("constraint_count", SCHEMA=e[1],
                                   TABLE=e[2], CTYPE="f") == int(e[3]), e
                elif kind == "UNIQUECOUNT":
                    assert run_sql("constraint_count", SCHEMA=e[1],
                                   TABLE=e[2], CTYPE="u") == int(e[3]), e
        eng.dispose()
    finally:
        if server is not None:
            server.cleanup()
