"""D02-B06-R3 combination counterexamples: B05 evidence aggregation,
PIT/census separation, section audit closure, real explanation
evidence and determinism. DB/B05 cases are end-to-end with B05
really generated evidence, never single hand-built rows alone.
Docker acceptance runs these nodes with D02B06_PG_TEST_URL set
against the isolated PostgreSQL (see D02-B06 acceptance script)."""
from __future__ import annotations

import copy
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from app.config import settings
from app.models import (Quant2CrossSourceEvidence, Quant2Fund,
                        Quant2FundDividend, Quant2FundNavVersion,
                        Quant2TradingCalendar)
from app.quant2.services import cross_source_service as xs
from app.quant2.services import quality_governance_service as svc
from tests.conftest import login
from tests.test_quant2_d02b05_cross_source import SID, TD
from tests.test_quant2_d02b06_r1_quality import _script_text
from tests.test_quant2_d02b06_r2_quality import (
    AVAIL, CUTOFF, NOW, _b05_evidence, rec, seed_stock)

UTC = timezone.utc


def _ev_cov(db):
    return svc.coverage_report(db, CUTOFF)["domains"][
        "cross_source_evidence"]


# 1: valid historical evidence + later invalid evidence claiming to
# supersede it: invalid is partitioned out before aggregation and
# cannot cover, conflict or supersede the valid row.
def test_b06r3_valid_historical_plus_later_invalid_evidence(
        db_session_factory):
    with db_session_factory() as db:
        cmp = _b05_evidence(db, "HISTORICAL_PIT")
        assert cmp["result_status"] == "VERIFIED_HISTORICAL_PIT"
        hist = db.get(Quant2CrossSourceEvidence, cmp["evidence_id"])
        forged = Quant2CrossSourceEvidence(**{
            c.name: copy.deepcopy(getattr(hist, c.name))
            for c in Quant2CrossSourceEvidence.__table__.columns})
        forged.id = "forged-later-evidence"
        forged.supersedes_evidence_id = hist.id
        forged.evidence_hash = "f" * 64  # binding/hash invalid
        forged.available_at = hist.available_at + timedelta(hours=1)
        forged.observed_at = hist.observed_at + timedelta(hours=1)
        db.add(forged)
        db.commit()
        status = xs.status_at_cutoff(db, SID, CUTOFF, "STOCK_DAILY")
        assert status["by_result"] == {"VERIFIED_HISTORICAL_PIT": 1}
        assert status["invalid_evidence_excluded"] == 1
        cov = _ev_cov(db)
        assert cov["valid_at_cutoff"] == 1
        assert cov["valid_verification_historical_logical"] == 1
        assert cov["invalid_evidence_excluded"] == 1
        assert cov["evidence_superseded_versions"] == 0
        assert cov["conflict_versions"] == 0


# 2: same business identity, CURRENT + HISTORICAL_PIT evidence:
# neither scope overwrites the other (no generic latest selection).
def test_b06r3_same_identity_current_and_historical_coexist(
        db_session_factory):
    with db_session_factory() as db:
        hist = _b05_evidence(db, "HISTORICAL_PIT")
        cur = xs.compare_stock_daily(
            db, SID, TD, "src_a", "src_b",
            datetime(2026, 12, 19, tzinfo=UTC), scope="CURRENT",
            observed_at=datetime(2026, 12, 19, 1, tzinfo=UTC))
        assert hist["result_status"] == "VERIFIED_HISTORICAL_PIT"
        assert cur["result_status"] == "VERIFIED_CURRENT"
        status = xs.status_at_cutoff(db, SID, CUTOFF, "STOCK_DAILY")
        assert status["by_result"] == {"VERIFIED_HISTORICAL_PIT": 1,
                                       "VERIFIED_CURRENT": 1}
        cov = _ev_cov(db)
        assert cov["qualified_versions"] == 2
        assert cov["valid_at_cutoff"] == 1  # one logical identity
        assert cov["valid_verification_current_logical"] == 1
        assert cov["valid_verification_historical_logical"] == 1


# 3: historical valid version + future revision + NULL version:
# census and PIT agree on the historical qualified set; future/NULL
# affect storage counts only, never coverage/missing/timeliness.
def test_b06r3_census_pit_agree_future_revision_ignored(
        db_session_factory):
    with db_session_factory() as db:
        seed_stock(db)
        seed_stock(db, version="v2", raw_payload_hash="b" * 64,
                   close=Decimal("1600"),
                   available_at=CUTOFF + timedelta(days=1))
        seed_stock(db, version="v3", raw_payload_hash="c" * 64,
                   close=Decimal("1700"), available_at=None,
                   basis_level="D")
        key = "CN_SH:600519:2026-12-18:NONE"
        census = svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW,
                                 mode="census", expected_keys=[key])
        pit = svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW,
                              mode="pit", expected_keys=[key])
        for run in (census, pit):
            s = run["summary"]
            assert s["valid_at_cutoff"] == 1
            assert s["qualified_logical"] == 1
            assert s["missing"] == 0 and s["stale_subjects"] == []
            assert s["latest_qualified_date"]["CN_SH:600519"] == \
                "2026-12-18"
        s = census["summary"]
        assert s["raw_rows"] == 3 and s["stored_logical"] == 1
        assert s["future_versions"] == 1
        assert s["null_available_versions"] == 1
        assert s["pit_visible_versions"] == 1
        cov = svc.coverage_report(db, CUTOFF)["domains"]["stock_daily"]
        assert cov["valid_at_cutoff"] == 1


# 4: BACKFILL_UNVERIFIED claimed into a historical section fails
# the batch and never counts qualified / research-eligible.
def test_b06r3_backfill_section_rejected(db_session_factory):
    with db_session_factory() as db:
        row = seed_stock(db, evidence_class="BACKFILL_UNVERIFIED")
        audit = svc.audit_section_by_ids(db, "stock_daily", [row.id],
                                         CUTOFF)
        s = audit["summary"]
        assert s["batch_failed"] and audit["status"] == "FAIL"
        assert s["qualified_logical"] == 0 and s["valid_at_cutoff"] == 0
        assert s["backfill_claimed"] == 1
        assert s["research_input_eligible"] is False
        assert s["research_input_record_ids"] == []
        cls = [c for c in audit["classifications"]
               if c["record_id"] == row.id][0]
        assert cls["qualified"] is False
        assert any("BACKFILL" in r for r in cls["rejection_reasons"])


# 5: CURRENT evidence cannot satisfy a historical section;
# HISTORICAL_PIT evidence can.
def test_b06r3_current_evidence_section_rejected_historical_ok(
        db_session_factory):
    with db_session_factory() as db:
        cur = _b05_evidence(db, "CURRENT")
        assert cur["result_status"] == "VERIFIED_CURRENT"
        audit = svc.audit_section_by_ids(
            db, "cross_source_evidence", [cur["evidence_id"]], CUTOFF)
        s = audit["summary"]
        assert s["batch_failed"] and s["qualified_logical"] == 0
        assert s["research_input_eligible"] is False
        assert any("VERIFIED_CURRENT" in i["detail"]
                   for i in audit["issues"])
    with db_session_factory() as db:
        hist = _b05_evidence(db, "HISTORICAL_PIT",
                             td=date(2026, 12, 17))
        assert hist["result_status"] == "VERIFIED_HISTORICAL_PIT"
        audit = svc.audit_section_by_ids(
            db, "cross_source_evidence", [hist["evidence_id"]], CUTOFF)
        assert not audit["summary"]["batch_failed"]
        assert audit["summary"]["qualified_logical"] == 1
        assert audit["summary"]["research_input_eligible"] is True


# 6: duplicate + unknown claimed IDs are rejected, carry reasons,
# and enter the audit input hash.
def test_b06r3_duplicate_unknown_ids_rejected_and_hashed(
        db_session_factory):
    with db_session_factory() as db:
        row = seed_stock(db)
        dup = svc.audit_section_by_ids(db, "stock_daily",
                                       [row.id, row.id], CUTOFF)
        assert dup["summary"]["batch_failed"]
        assert dup["summary"]["qualified_logical"] == 0
        assert dup["duplicate_record_ids"] == [row.id]
        assert dup["summary"]["research_input_eligible"] is False
        unk_a = svc.audit_section_by_ids(db, "stock_daily",
                                         [row.id, "unknown-a"], CUTOFF)
        unk_b = svc.audit_section_by_ids(db, "stock_daily",
                                         [row.id, "unknown-b"], CUTOFF)
        clean = svc.audit_section_by_ids(db, "stock_daily", [row.id],
                                         CUTOFF)
        assert unk_a["summary"]["batch_failed"]
        assert unk_a["summary"]["qualified_logical"] == 0
        assert unk_a["input_hash"] != unk_b["input_hash"]
        assert unk_a["input_hash"] != clean["input_hash"]
        cls = [c for c in unk_a["classifications"]
               if c["record_id"] == "unknown-a"][0]
        assert cls["qualified"] is False
        assert cls["rejection_reasons"] == ["claimed record ID not found"]
        assert clean["summary"]["research_input_record_ids"] == [row.id]


# 7: fund >20% with only an explanation boolean stays pending;
# a real matching PIT-visible dividend row explains it. Identity /
# date / future mismatches do not.
def test_b06r3_fund_anomaly_boolean_vs_real_dividend(
        db_session_factory):
    with db_session_factory() as db:
        db.add(Quant2Fund(code="110011", name="t", source="test"))
        # R3-P2 independent PIT prior NAV 2.0 (real record, never
        # back-derived from daily_growth_pct)
        db.add(Quant2FundNavVersion(
            fund_code="110011", nav_date=date(2026, 12, 17),
            unit_nav=Decimal("2.0"), daily_growth_pct=Decimal("0"),
            source="efunds", source_record_id="n0", version="v1",
            raw_payload_hash="c" * 64, fetched_at=AVAIL,
            available_at=AVAIL, basis_level="B",
            quality_status="PASS"))
        db.add(Quant2FundNavVersion(
            fund_code="110011", nav_date=date(2026, 12, 18),
            # cash 0.5/share vs prior 2.0 => theoretical -25%.
            unit_nav=Decimal("1.5"), daily_growth_pct=Decimal("-25"),
            source="efunds", source_record_id="n1", version="v1",
            raw_payload_hash="a" * 64, fetched_at=AVAIL,
            available_at=AVAIL, basis_level="B",
            detail={"corporate_action_explained": True,
                    "dividend_split_explained": True,
                    "explanation": "dividend, trust me"}))
        db.commit()
        cov = svc.coverage_report(db, CUTOFF)["domains"]["fund_nav"]
        assert cov["valid_at_cutoff"] == 1  # prior NAV only
        assert cov["pending_adjudication_logical"] == 1
        # wrong-date and future dividends do not explain
        for ex, avail, srid in (
                (date(2026, 12, 17), AVAIL, "d-wrong-date"),
                (date(2026, 12, 18), CUTOFF + timedelta(days=1),
                 "d-future")):
            db.add(Quant2FundDividend(
                fund_code="110011", ex_date=ex,
                cash_per_share=Decimal("0.5"), source="efunds",
                source_record_id=srid, version="v1",
                raw_payload_hash="d" * 64, fetched_at=AVAIL,
                available_at=avail, basis_level="B",
                quality_status="PASS"))
        db.commit()
        cov = svc.coverage_report(db, CUTOFF)["domains"]["fund_nav"]
        assert cov["valid_at_cutoff"] == 1
        assert cov["pending_adjudication_logical"] == 1
        db.add(Quant2FundDividend(
            fund_code="110011", ex_date=date(2026, 12, 18),
            cash_per_share=Decimal("0.5"), source="efunds",
            source_record_id="d-real", version="v1",
            raw_payload_hash="e" * 64, fetched_at=AVAIL,
            available_at=AVAIL, basis_level="B",
            quality_status="PASS"))
        db.commit()
        cov = svc.coverage_report(db, CUTOFF)["domains"]["fund_nav"]
        assert cov["valid_at_cutoff"] == 2  # prior + explained
        assert cov["pending_adjudication_logical"] == 0


# 8: fictitious missing-reason citation fails at the DB entry point;
# a real identity-bound calendar row explains.
def test_b06r3_missing_reason_fictitious_vs_real_calendar(
        db_session_factory):
    key = "SSE:2026-12-18"
    with db_session_factory() as db:
        seed_stock(db)
        fake = svc.run_quality(
            db, "stock_daily", CUTOFF, "op", NOW, expected_keys=[key],
            expected_reasons={key: "NON_TRADING_DAY"},
            expected_reason_evidence={key: {
                "ref": "exchange://holiday-notice",
                "available_at": (CUTOFF - timedelta(days=1)).isoformat()}})
        assert fake["summary"]["missing_explainable"] == 0
        assert fake["summary"]["missing_unknown"] == 1
        db.add(Quant2TradingCalendar(
            id="cal-sse-1218", market="SSE",
            trade_date=date(2026, 12, 18), is_open=False,
            session_type="CLOSED", day_type="HOLIDAY", source="sse",
            source_record_id="cal-1", version="v1",
            fetched_at=AVAIL, available_at=AVAIL, basis_level="B",
            calendar_basis="official_announcement",
            quality_status="PASS", verification_status="VERIFIED",
            raw_payload_hash="e" * 64))
        db.commit()
        real = svc.run_quality(
            db, "stock_daily", CUTOFF, "op", NOW, expected_keys=[key],
            expected_reasons={key: "NON_TRADING_DAY"},
            expected_reason_evidence={key: {
                "kind": "TRADING_CALENDAR", "entity_key": key,
                "subject": "SSE", "business_date": "2026-12-18",
                "reason": "NON_TRADING_DAY",
                "record_id": "cal-sse-1218", "source": "sse",
                "source_record_id": "cal-1", "version": "v1",
                "quality_status": "PASS",
                "selection_basis": "calendar pit_query",
                "raw_payload_hash": "e" * 64, "basis_level": "B",
                "verification_status": "VERIFIED",
                "available_at": AVAIL.isoformat()}})
        assert real["summary"]["missing_explainable"] == 1
        assert real["summary"]["missing_unknown"] == 0
        assert real["input_hash"] != fake["input_hash"]


# 9: same identity/version/time/payload, conflicting quality
# metadata: order swap changes neither hash nor conclusion.
def test_b06r3_metadata_conflict_order_independent():
    a = rec(record_id="same-id", quality_status="UNKNOWN")
    b = rec(record_id="same-id", quality_status="INVALID")
    r1 = svc.check_records("stock_daily", [a, b], CUTOFF)
    r2 = svc.check_records("stock_daily", [b, a], CUTOFF)
    assert r1["input_hash"] == r2["input_hash"]
    assert r1["status"] == r2["status"] == "FAIL"
    assert r1["summary"] == r2["summary"]
    assert r1["issues"] == r2["issues"]
    assert r1["summary"]["valid_at_cutoff"] == 0
    assert r1["summary"]["conflict_versions"] == 2
    assert [c["qualified"] for c in r1["classifications"]] == \
        [c["qualified"] for c in r2["classifications"]] == [False, False]


# 10: API, service, coverage and persisted audit agree.
def test_b06r3_api_service_coverage_persisted_consistent(
        client, db_session_factory, monkeypatch):
    with db_session_factory() as db:
        row = seed_stock(db)
        seed_stock(db, version="v2", raw_payload_hash="b" * 64,
                   available_at=CUTOFF + timedelta(days=1))
        run = svc.run_quality(db, "stock_daily", CUTOFF, "op", NOW,
                              mode="census")
        cov = svc.coverage_report(db, CUTOFF)["domains"]["stock_daily"]
        assert run["summary"]["valid_at_cutoff"] == \
            cov["valid_at_cutoff"] == 1
        hist = svc.historical_quality(
            db, NOW + timedelta(days=1), "stock_daily")
        persisted = [r for r in hist["runs"] if r["id"] == run["run_id"]]
        assert persisted and persisted[0]["input_hash"] == \
            run["input_hash"]
        assert persisted[0]["summary"]["valid_at_cutoff"] == 1
        row_id = row.id
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quant2_quality_enabled", True)
    monkeypatch.setattr(settings, "quality_operator_usernames", "owner")
    login(client)
    csrf = client.cookies.get("pfm_csrf") or ""
    hdr = {"X-CSRF-Token": csrf}
    r = client.get("/api/v1/quant2/quality-governance/coverage",
                   params={"cutoff": CUTOFF.isoformat()})
    assert r.status_code == 200, r.text
    assert r.json()["domains"]["stock_daily"]["valid_at_cutoff"] == 1
    r = client.post("/api/v1/quant2/quality-governance/section-audit",
                    json={"domain": "stock_daily",
                          "cutoff": CUTOFF.isoformat(),
                          "record_ids": [row_id, row_id]}, headers=hdr)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["summary"]["batch_failed"] is True
    assert body["summary"]["qualified_logical"] == 0
    assert body["summary"]["research_input_eligible"] is False
    assert body["duplicate_record_ids"] == [row_id]


def test_b06r3_script_nodes_include_r3_and_count():
    script = _script_text()
    nodes = re.findall(r'"(tests/[^\"]+::\w+)"', script)
    assert len(nodes) == len(set(nodes))
    r3_nodes = [n for n in nodes if "d02b06_r3_quality" in n]
    actual = {f"tests/test_quant2_d02b06_r3_quality.py::{n}" for n in
              re.findall(r"^def (test_\w+)",
                         Path(__file__).read_text(), re.M)}
    assert set(r3_nodes) == actual
    assert (f"exactly {len(nodes)} required D02-B06 nodes" in script
            or f"exactly {len(nodes)} required D02-B-C01 nodes" in script)  # R1 stage rename, count exact
    assert "backend/tests/test_quant2_d02b06_r3_quality.py" in script
