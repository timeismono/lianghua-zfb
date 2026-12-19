"""D02-B06-R2 counterexamples: cross-source evidence validity,
PIT validity timing and rule consistency. DB/B05/rule cases are
end-to-end, never hand-built dicts alone. Docker acceptance runs
these nodes against D02B06_PG_TEST_URL PostgreSQL."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

from app.config import settings
from app.models import (Quant2CorporateActionVersion,
                        Quant2CrossSourceEvidence, Quant2StockDailyVersion)
from app.quant2.services import cross_source_service as xs
from app.quant2.services import quality_governance_service as svc
from tests.conftest import login
from tests.test_quant2_d02b05_cross_source import (
    CUTOFF as B05_CUTOFF, OBSERVED, SID, TD, _bar, _evidenced_pair)
from tests.test_quant2_d02b06_r1_quality import _script_text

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


def _b05_evidence(db, scope="HISTORICAL_PIT", close_b="1516.44", td=TD):
    _evidenced_pair(db)
    _bar(db, source="src_a", td=td)
    _bar(db, source="src_b", close=close_b, td=td)
    return xs.compare_stock_daily(db, SID, td, "src_a", "src_b",
                                  B05_CUTOFF, scope=scope,
                                  observed_at=OBSERVED)


# 4 + P0-1 positive: B05 really generated + fully validated;
# VERIFIED_CURRENT never masquerades as historical.
def test_b06r2_b05_verified_positive_current_vs_historical(
        db_session_factory):
    with db_session_factory() as db:
        cmp = _b05_evidence(db, "HISTORICAL_PIT")
        assert cmp["result_status"] == "VERIFIED_HISTORICAL_PIT"
        cov = svc.coverage_report(db, CUTOFF)["domains"][
            "cross_source_evidence"]
        assert cov["valid_at_cutoff"] == 1
        assert cov["valid_verification_historical_logical"] == 1
        assert cov["valid_verification_current_logical"] == 0
        assert cov["verified_historical_logical"] == 1
        assert cov["formal_research_eligible_logical"] == 0
    with db_session_factory() as db:
        cmp = _b05_evidence(db, "CURRENT", td=date(2026, 12, 17))
        assert cmp["result_status"] == "VERIFIED_CURRENT"
        cov = svc.coverage_report(db, CUTOFF)["domains"][
            "cross_source_evidence"]
        # cumulative: prior HISTORICAL evidence remains historical,
        # the CURRENT one is counted only as current
        assert cov["valid_verification_current_logical"] == 1
        assert cov["valid_verification_historical_logical"] == 1
        assert cov["verified_current_logical"] == 1


# 1 + 3: binding validation fails (tampered bound record / flipped
# status string) -> B06 counts zero VERIFIED coverage.
def test_b06r2_b05_binding_failure_never_counted(db_session_factory):
    with db_session_factory() as db:
        cmp = _b05_evidence(db)
        assert cmp["result_status"] == "VERIFIED_HISTORICAL_PIT"
        bound = db.scalar(select(Quant2StockDailyVersion).where(
            Quant2StockDailyVersion.source == "src_b"))
        bound.raw_payload_hash = "f" * 64  # secondary bound record
        db.commit()
        ev = db.get(Quant2CrossSourceEvidence, cmp["evidence_id"])
        val = xs.validate_evidence_at_cutoff(db, ev, CUTOFF)
        assert val["binding_valid"] is False and val["binding_problems"]
        cov = svc.coverage_report(db, CUTOFF)["domains"][
            "cross_source_evidence"]
        assert cov["valid_at_cutoff"] == 0
        assert cov["valid_verification_logical"] == 0
    with db_session_factory() as db:
        cmp = _b05_evidence(db, close_b="1517.44", td=date(2026, 12, 16))
        assert cmp["result_status"] == "CONFLICTED"
        ev = db.get(Quant2CrossSourceEvidence, cmp["evidence_id"])
        ev.result_status = "VERIFIED_HISTORICAL_PIT"  # string forgery
        db.commit()
        cov = svc.coverage_report(db, CUTOFF)["domains"][
            "cross_source_evidence"]
        assert cov["valid_at_cutoff"] == 0
        assert cov["valid_verification_historical_logical"] == 0


# 2: verification_cutoff == observed_at (and == query cutoff)
# violates strict B05 timing; never valid.
def test_b06r2_verification_cutoff_equal_observed_not_valid(
        db_session_factory):
    with db_session_factory() as db:
        cmp = _b05_evidence(db)
        ev = db.get(Quant2CrossSourceEvidence, cmp["evidence_id"])
        # at the observed instant itself the evidence is not yet
        # PIT-visible (strict <), so B06 must count zero
        cov = svc.coverage_report(db, OBSERVED)["domains"][
            "cross_source_evidence"]
        assert cov["valid_at_cutoff"] == 0
        assert ev.verification_cutoff < ev.observed_at


# 5 + 6: census with only future / only NULL available_at rows:
# raw storage counted, valid_at_cutoff zero, metrics separated.
def test_b06r2_census_future_and_null_never_valid(db_session_factory):
    future = svc.check_records(
        "stock_daily", [rec(available_at=CUTOFF + timedelta(days=1))],
        CUTOFF, mode="census")
    s = future["summary"]
    assert s["raw_rows"] == 1 and s["stored_logical"] == 1
    assert s["future_versions"] == 1 and s["valid_at_cutoff"] == 0
    assert s["pit_visible_coverage_logical"] == 0
    assert s["quality_qualified_logical"] == 0 and not s["batch_failed"]
    nullr = svc.check_records("stock_daily", [rec(available_at=None)],
                              CUTOFF, mode="census")
    s = nullr["summary"]
    assert s["null_available_versions"] == 1
    assert s["valid_at_cutoff"] == 0 and s["stored_logical"] == 1
    with db_session_factory() as db:
        seed_stock(db, available_at=CUTOFF + timedelta(days=1))
        run = svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW,
                              mode="census")
        assert run["summary"]["valid_at_cutoff"] == 0
        assert run["summary"]["stored_logical"] == 1


# 7: section leakage -> qualified zero, whole batch fails; real-ID
# audit binds actual versions (superseded / unknown IDs fail).
def test_b06r2_section_leakage_qualified_zero_and_real_ids(
        db_session_factory):
    r = svc.audit_research_section(
        "stock_daily", [rec(available_at=CUTOFF)], CUTOFF)
    assert r["summary"]["batch_failed"] and r["status"] == "FAIL"
    assert r["summary"]["qualified_logical"] == 0
    assert r["summary"]["valid_at_cutoff"] == 0
    with db_session_factory() as db:
        old = seed_stock(db)
        new = seed_stock(db, version="v2", raw_payload_hash="b" * 64,
                         available_at=AVAIL + timedelta(hours=1))
        ok = svc.audit_section_by_ids(db, "stock_daily", [new.id], CUTOFF)
        assert ok["status"] != "FAIL" or not ok["summary"]["batch_failed"]
        assert ok["summary"]["qualified_logical"] == 1
        stale_claim = svc.audit_section_by_ids(
            db, "stock_daily", [old.id], CUTOFF)
        assert stale_claim["summary"]["batch_failed"]
        assert stale_claim["summary"]["qualified_logical"] == 0
        unknown = svc.audit_section_by_ids(
            db, "stock_daily", ["no-such-id"], CUTOFF)
        assert unknown["summary"]["batch_failed"]
        assert unknown["unknown_record_ids"] == ["no-such-id"]


def _corp(db, sid="CN_SH:600519", code="600519", market="CN_SH",
          source="sina", srid="e1", eid=None, ex=date(2026, 12, 18),
          avail=AVAIL, payload="a" * 64, ann=date(2026, 12, 1),
          subtype="ANNUAL", version="v1"):
    detail = {"logical_event_id": eid} if eid else {}
    row = Quant2CorporateActionVersion(
        security_id=sid, market=market, code=code,
        event_type="CASH_DIVIDEND", event_subtype=subtype,
        event_status="IMPLEMENTED", announcement_date=ann,
        record_date=ex, ex_date=ex, implementation_date=ex,
        cash_amount=Decimal("10"), cash_unit="CNY_PER_10_SHARES",
        cash_currency="CNY", ratio_unit="PER_10_SHARES",
        source=source, source_record_id=srid,
        observed_at=avail, available_at=avail,
        available_at_basis="FIRST_OBSERVED", basis_level="B",
        evidence_class="ORIGINAL_RULE", verification_status="VERIFIED",
        quality_status="UNKNOWN", version=version,
        raw_payload_hash=payload, detail=detail)
    db.add(row)
    db.commit()
    return row


def _corp_cov(db):
    return svc.coverage_report(db, CUTOFF)["domains"]["corporate_action"]


# 8 + P0-3: identity includes domain/security/source/event.
def test_b06r2_corp_identity_scoped_by_security_and_event(
        db_session_factory):
    with db_session_factory() as db:  # same eid, different securities
        _corp(db, eid="evt-1")
        _corp(db, sid="CN_SZ:000001", code="000001", market="CN_SZ",
              srid="e2", eid="evt-1", payload="b" * 64)
        cov = _corp_cov(db)
        assert cov["logical_records"] == 2
        assert cov["valid_at_cutoff"] == 2
    with db_session_factory() as db:  # same security, distinct eids
        _corp(db, sid="CN_SH:600000", code="600000", eid="evt-1")
        _corp(db, sid="CN_SH:600000", code="600000", srid="e2",
              eid="evt-2", payload="b" * 64)
        cov = _corp_cov(db)
        # cumulative with prior scenario: 2 + 2 distinct logical
        assert cov["logical_records"] == 4
        assert cov["valid_at_cutoff"] == 4


def test_b06r2_corp_identity_revision_weak_and_bridge(
        db_session_factory):
    # Fixture DB is shared across with-blocks: each scenario uses
    # its own security and assertions are cumulative-aware.
    # Plain old version joins the single explicit identity carrying
    # its source_record_id; ex-date revision A->B->A selects latest.
    with db_session_factory() as db:
        _corp(db, srid="e1", ex=date(2026, 12, 10))
        _corp(db, srid="e1", eid="evt-1", ex=date(2026, 12, 12),
              avail=AVAIL + timedelta(hours=1), payload="b" * 64,
              version="v2")
        _corp(db, srid="e1", eid="evt-1", ex=date(2026, 12, 10),
              avail=AVAIL + timedelta(hours=2), payload="a" * 64,
              version="v3")
        cov = _corp_cov(db)
        assert cov["logical_records"] == 1
        assert cov["valid_at_cutoff"] == 1
        assert cov["raw_rows"] == 3
    # Weak identity (announcement+subtype) linking an unidentified
    # group to an explicit event: ambiguous, adds no valid coverage.
    with db_session_factory() as db:
        kw = dict(sid="CN_SH:600001", code="600001")
        _corp(db, srid="e1", eid="evt-1", **kw)
        _corp(db, srid="e2", payload="b" * 64, **kw)
        assert _corp_cov(db)["valid_at_cutoff"] == 1
    # Unidentified rows bridging two explicit ids stay separate and
    # uncertain; they add no valid coverage.
    with db_session_factory() as db:
        kw = dict(sid="CN_SH:600002", code="600002")
        _corp(db, srid="e1", eid="evt-1", **kw)
        _corp(db, srid="e1", eid="evt-2", payload="b" * 64, **kw)
        _corp(db, srid="e1", payload="c" * 64, version="v2", **kw)
        cov = _corp_cov(db)
        assert cov["valid_at_cutoff"] == 1
        assert cov["logical_records"] > cov["valid_at_cutoff"]
    # Same-instant conflict: none of the conflicting versions
    # qualifies.
    with db_session_factory() as db:
        kw = dict(sid="CN_SH:600003", code="600003")
        _corp(db, srid="e1", eid="evt-1", **kw)
        _corp(db, srid="e1", eid="evt-1", payload="b" * 64,
              version="v2", **kw)
        cov = _corp_cov(db)
        assert cov["valid_at_cutoff"] == 1
        assert cov["conflict_versions"] == 2


# 9 + P0-4: recent invalid data never refreshes valid timeliness.
def test_b06r2_recent_invalid_does_not_mask_stale(db_session_factory):
    with db_session_factory() as db:
        seed_stock(db, trade_date=date(2026, 11, 1),
                   source_record_id="old")
        seed_stock(db, trade_date=date(2026, 12, 18),
                   source_record_id="new", raw_payload_hash="b" * 64,
                   close=Decimal("0"), quality_status="INVALID")
        run = svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW)
        s = run["summary"]
        assert s["stale_subjects"] == ["CN_SH:600519"]
        assert s["valid_at_cutoff"] == 0
        assert s["latest_observed_date"]["CN_SH:600519"] == "2026-12-18"
        assert s["latest_qualified_date"]["CN_SH:600519"] == "2026-11-01"
        cov = svc.coverage_report(db, CUTOFF)["domains"]["stock_daily"]
        assert cov["valid_at_cutoff"] == 0
        assert cov["latest_qualified_date"] == s["latest_qualified_date"]


# 10 + P0-5: registered non-default rule drives run AND coverage
# identically (same statistics and input_hash); no silent defaults.
def test_b06r2_registered_rule_run_coverage_consistent(
        db_session_factory):
    with db_session_factory() as db:
        seed_stock(db)
        svc.register_rule_version(db, "stock_daily", {"stale_days": 0},
                                  "op", NOW, "b06-r2-test")
        db.commit()
        run = svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW,
                              rule_version="b06-r2-test")
        cov = svc.coverage_report(
            db, CUTOFF, rule_version="b06-r2-test")["domains"]["stock_daily"]
        assert run["summary"]["config"]["stale_days"] == 0
        assert cov["config"]["stale_days"] == 0
        assert cov["valid_at_cutoff"] == run["summary"]["valid_at_cutoff"]
        assert cov["input_hash"] == run["input_hash"]
        with pytest.raises(ValueError):  # differing caller config
            svc.coverage_report(db, CUTOFF, {"stale_days": 7},
                                "b06-r2-test")
        nope = svc.coverage_report(db, CUTOFF, rule_version="nope-v9")
        assert all(d.get("rule_not_registered")
                   for d in nope["domains"].values()
                   if d.get("status") == "BLOCKED"
                   and "rule_not_registered" in d)
        assert nope["domains"]["stock_daily"]["status"] == "BLOCKED"
        with pytest.raises(ValueError):
            svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW,
                            rule_version="nope-v9")


# 11: input order never changes input_hash, incl. weak identity.
def test_b06r2_input_hash_order_independent():
    rows = [rec(), rec("k2", source_record_id="r2",
                       raw_payload_hash="b" * 64),
            rec("k3", source_record_id=None, raw_payload_hash="c" * 64),
            rec("k4", source_record_id=None, raw_payload_hash="d" * 64)]
    a = svc.check_records("stock_daily", rows, CUTOFF)
    b = svc.check_records("stock_daily", list(reversed(rows)), CUTOFF)
    assert a["input_hash"] == b["input_hash"]
    assert a["summary"]["valid_at_cutoff"] == \
        b["summary"]["valid_at_cutoff"]


# 12: duplicate expected_keys cannot change the denominator;
# identities are normalized and validated.
def test_b06r2_duplicate_expected_keys_denominator():
    key = rec()["logical_key"]
    a = svc.check_records("stock_daily", [rec()], CUTOFF,
                          expected_keys=[key, key, f" {key} ", "x:1"])
    assert a["summary"]["expected"] == 2
    assert a["summary"]["missing"] == 1
    with pytest.raises(ValueError):
        svc.check_records("stock_daily", [rec()], CUTOFF,
                          expected_keys=[""])
    with pytest.raises(ValueError):
        svc.check_records("stock_daily", [rec()], CUTOFF,
                          expected_keys=[123])


# P1: unknown unit isolates the field; explainable missing needs
# verifiable PIT evidence.
def test_b06r2_unknown_unit_and_missing_evidence():
    r = svc.check_records("stock_daily",
                          [rec(volume_unit="UNKNOWN")], CUTOFF)
    assert r["summary"]["valid_at_cutoff"] == 0
    assert any("unknown unit isolates field volume" in i["detail"]
               for i in r["issues"])
    future_ev = svc.check_records(
        "stock_daily", [rec()], CUTOFF,
        expected_keys=[rec()["logical_key"], "x:1"],
        expected_reasons={"x:1": "SUSPENDED"},
        expected_reason_evidence={"x:1": {
            "ref": "exchange://notice",
            "available_at": CUTOFF + timedelta(days=1)}})
    assert future_ev["summary"]["missing_explainable"] == 0
    assert future_ev["summary"]["missing_unknown"] == 1


# P0-5 call chain: rule registration/selection + section audit API
# behind default-off switch, login, operator allowlist and CSRF.
def test_b06r2_api_rule_and_section_audit_chain(client, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quant2_quality_enabled", True)
    assert client.post(
        "/api/v1/quant2/quality-governance/section-audit",
        json={}).status_code in (401, 403, 422)
    login(client)
    monkeypatch.setattr(settings, "quality_operator_usernames", "owner")
    csrf = client.cookies.get("pfm_csrf") or ""
    hdr = {"X-CSRF-Token": csrf}
    r = client.post("/api/v1/quant2/quality-governance/rules",
                    json={"domain": "stock_daily",
                          "rule_version": "b06-r2-api",
                          "config": {"stale_days": 3}}, headers=hdr)
    assert r.status_code == 200, r.text
    r = client.get("/api/v1/quant2/quality-governance/rules/"
                   "stock_daily/b06-r2-api")
    assert r.status_code == 200 and r.json()["config"]["stale_days"] == 3
    r = client.post("/api/v1/quant2/quality-governance/section-audit",
                    json={"domain": "stock_daily",
                          "cutoff": CUTOFF.isoformat(),
                          "record_ids": ["missing-id"],
                          "rule_version": "b06-r2-api"}, headers=hdr)
    assert r.status_code == 200, r.text
    assert r.json()["summary"]["batch_failed"] is True
    r = client.get("/api/v1/quant2/quality-governance/coverage",
                   params={"rule_version": "nope-v9"})
    assert r.status_code == 200
    assert r.json()["domains"]["stock_daily"]["rule_not_registered"]


def test_b06r2_script_nodes_include_r2_and_count():
    script = _script_text()
    nodes = re.findall(r'"(tests/[^\"]+::\w+)"', script)
    assert len(nodes) == len(set(nodes))
    r2_nodes = [n for n in nodes if "d02b06_r2_quality" in n]
    actual = {f"tests/test_quant2_d02b06_r2_quality.py::{n}" for n in
              re.findall(r"^def (test_\w+)",
                         Path(__file__).read_text(), re.M)}
    assert set(r2_nodes) == actual
    assert (f"exactly {len(nodes)} required D02-B06 nodes" in script
            or f"exactly {len(nodes)} required D02-B-C01 nodes" in script)  # R1 stage rename, count exact
    assert "backend/tests/test_quant2_d02b06_r2_quality.py" in script
