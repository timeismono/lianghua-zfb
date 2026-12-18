"""D02-B05-R2 regression tests: complete bound-record PIT
validation, corporate-action historical revisions, and B04/B05
historical-time isolation. Every case here is a defect shape the
R1 candidate allowed: secondary records outside the binding,
old-date events surviving a revision, and current B04 FAIL mixed
into historical evidence."""
from __future__ import annotations

import copy
import re
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from app.models import (Quant2CrossSourceEvidence,
                        Quant2FactorVerificationEvidence,
                        Quant2SourceLineageVersion)
from app.quant2.services import corporate_action_service as ca
from app.quant2.services import cross_source_service as xs
from tests.test_quant2_d02b05_cross_source import (
    CUTOFF, FETCH_LATE, OBSERVED, SEED_AT, SID, TD, _bar, _event,
    _evidenced_pair, _factor, _lineage)
from tests.test_quant2_d02b05_r1 import _factor_pair

UTC = timezone.utc
CORP_CUTOFF = datetime(2026, 12, 21, tzinfo=UTC)


@contextmanager
def _fresh_db():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.database import Base
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False},
        poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)
    with session() as db:
        yield db
    engine.dispose()


def _corp_pair(db, observed=SEED_AT):
    _lineage(db, "corp_a", "up_a", domain="CORPORATE_ACTION",
             evidenced=True, observed=observed)
    _lineage(db, "corp_b", "up_b", domain="CORPORATE_ACTION",
             evidenced=True, observed=observed)


def _manifest(db, evidence_id):
    row = db.get(Quant2CrossSourceEvidence, evidence_id)
    return row, row.detail["bound_record_manifest"]


def _problems_with_manifest(db, evidence_id, mutate):
    row = db.get(Quant2CrossSourceEvidence, evidence_id)
    ev = xs._evidence_dict(row)
    ev["detail"] = copy.deepcopy(ev["detail"])
    manifest = ev["detail"]["bound_record_manifest"]
    mutate(manifest["records"])
    manifest["manifest_hash"] = xs._hash(manifest["records"])
    return xs._evidence_binding_problems(db, ev, verify_hash=False)


def _entry(records, role):
    return next(r for r in records if r["role"] == role)


# --- 1. complete bound-record PIT validation -----------------------------------

def test_b05r2_factor_secondary_record_binding_fail_closed(
        db_session_factory):
    with db_session_factory() as db:
        prev, eff = _factor_pair(db)
        cmp = xs.compare_adjust_factors(
            db, SID, eff, "fac_a", "fac_b", CORP_CUTOFF,
            prev_effective_date=prev,
            observed_at=CORP_CUTOFF + timedelta(hours=1))
        assert cmp["result_status"] == "VERIFIED_CURRENT"
        row, manifest = _manifest(db, cmp["evidence_id"])
        roles = {r["role"] for r in manifest["records"]}
        assert {"LEFT_CURRENT", "LEFT_PREV", "RIGHT_CURRENT",
                "RIGHT_PREV", "LEFT_LINEAGE", "RIGHT_LINEAGE",
                "HISTORICAL_B04", "CURRENT_SAFETY_B04"} <= roles
        assert xs._evidence_binding_problems(
            db, xs._evidence_dict(row)) == []

        # Main records legal, secondary prev record later than the
        # verification cutoff: fail closed, never verified.
        def late(records):
            _entry(records, "LEFT_PREV")["available_at"] = \
                "2026-12-22T00:00:00+00:00"
        problems = _problems_with_manifest(
            db, cmp["evidence_id"], late)
        assert any("LEFT_PREV" in p for p in problems)

        # Missing secondary binding.
        def drop(records):
            records[:] = [r for r in records
                          if r["role"] != "RIGHT_PREV"]
        problems = _problems_with_manifest(
            db, cmp["evidence_id"], drop)
        assert any("RIGHT_PREV" in p for p in problems)

        # Version and hash mismatch on a secondary record.
        def version(records):
            _entry(records, "LEFT_PREV")["version"] = "vForged"
        problems = _problems_with_manifest(
            db, cmp["evidence_id"], version)
        assert any("LEFT_PREV" in p and "version" in p
                   for p in problems)

        def hash_(records):
            _entry(records, "RIGHT_PREV")["raw_payload_hash"] = \
                "0" * 64
        problems = _problems_with_manifest(
            db, cmp["evidence_id"], hash_)
        assert any("RIGHT_PREV" in p and "hash" in p
                   for p in problems)


def test_b05r2_corp_aggregate_every_event_bound(db_session_factory):
    with db_session_factory() as db:
        _corp_pair(db)
        ex = date(2026, 6, 26)
        for source in ("corp_a", "corp_b"):
            ca.ingest_corporate_actions(db, SID, [
                _event("100", ex, "年度分红|2025年报",
                       record=date(2026, 6, 25),
                       ann=date(2026, 6, 1)),
                _event("50", ex, "特别分红|2025年报",
                       record=date(2026, 6, 25),
                       ann=date(2026, 6, 2))],
                source=source, fetched_at=FETCH_LATE)
        cmp = xs.compare_corporate_actions(
            db, SID, ex, "corp_a", "corp_b", CORP_CUTOFF,
            observed_at=CORP_CUTOFF + timedelta(hours=1))
        assert cmp["result_status"] == "VERIFIED_CURRENT"
        row, manifest = _manifest(db, cmp["evidence_id"])
        roles = [r["role"] for r in manifest["records"]]
        assert roles.count("LEFT_EVENT_1") == 1
        assert roles.count("LEFT_EVENT_2") == 1
        assert roles.count("RIGHT_EVENT_2") == 1
        assert len(row.evidence_refs) == 4
        assert xs._evidence_binding_problems(
            db, xs._evidence_dict(row)) == []

        def late(records):
            _entry(records, "LEFT_EVENT_2")["available_at"] = \
                "2026-12-22T00:00:00+00:00"
        assert any("LEFT_EVENT_2" in p for p in
                   _problems_with_manifest(
                       db, cmp["evidence_id"], late))

        def drop(records):
            records[:] = [r for r in records
                          if r["role"] != "RIGHT_EVENT_2"]
        assert _problems_with_manifest(db, cmp["evidence_id"], drop)

        def hash_(records):
            _entry(records, "LEFT_EVENT_2")["raw_payload_hash"] = \
                "f" * 64
        assert any("LEFT_EVENT_2" in p for p in
                   _problems_with_manifest(
                       db, cmp["evidence_id"], hash_))


def test_b05r2_missing_manifest_version_hash_fail_closed(
        db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a")
        _bar(db, source="src_b")
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert cmp["result_status"] == "VERIFIED_CURRENT"
        row = db.get(Quant2CrossSourceEvidence, cmp["evidence_id"])
        ev = xs._evidence_dict(row)
        ev["detail"] = {}
        problems = xs._evidence_binding_problems(
            db, ev, verify_hash=False)
        assert any("manifest missing" in p for p in problems)

        def version(records):
            _entry(records, "LEFT_MAIN")["version"] = "vForged"
        assert any("LEFT_MAIN" in p for p in
                   _problems_with_manifest(
                       db, cmp["evidence_id"], version))

        def basis(records):
            _entry(records, "RIGHT_MAIN")["basis_level"] = "D"
        assert any("RIGHT_MAIN" in p for p in
                   _problems_with_manifest(
                       db, cmp["evidence_id"], basis))

        def quality(records):
            _entry(records, "RIGHT_MAIN")["quality_status"] = \
                "QUARANTINED"
        assert any("RIGHT_MAIN" in p for p in
                   _problems_with_manifest(
                       db, cmp["evidence_id"], quality))


def test_b05r2_forged_supersedes_incomplete_binding_no_effect(
        db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", close="1516.44")
        _bar(db, source="src_b", close="1517.44")
        old = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert old["result_status"] == "CONFLICTED"
        later = datetime(2026, 12, 21, tzinfo=UTC)
        new = xs.compare_stock_daily(
            db, SID, TD, "src_a", "src_b", later,
            observed_at=later + timedelta(hours=1),
            supersedes_evidence_id=old["evidence_id"])
        # Tamper the superseding evidence: delete a bound record.
        row = db.get(Quant2CrossSourceEvidence, new["evidence_id"])
        detail = copy.deepcopy(row.detail)
        detail["bound_record_manifest"]["records"] = [
            r for r in detail["bound_record_manifest"]["records"]
            if r["role"] != "RIGHT_MAIN"]
        row.detail = detail
        flag_modified(row, "detail")
        db.commit()
        query = later + timedelta(days=1)
        status = xs.status_at_cutoff(db, SID, query)
        by_id = {i["id"]: i for i in status["items"]}
        assert by_id[old["evidence_id"]]["result_status"] == \
            "CONFLICTED"
        assert new["evidence_id"] not in by_id
        assert status["invalid_evidence_excluded"] == 1
        conflicts = xs.list_conflicts(db, query, SID)
        assert conflicts["count"] == 1
        assert conflicts["invalid_evidence_excluded"] == 1


def test_b05r2_lineage_proof_bound_and_conflict_records(
        db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a")
        _bar(db, source="src_b")
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        _row, manifest = _manifest(db, cmp["evidence_id"])
        lineage = [r for r in manifest["records"]
                   if r["record_kind"] == "SOURCE_LINEAGE"]
        assert {r["role"] for r in lineage} == {
            "LEFT_LINEAGE", "RIGHT_LINEAGE"}
        assert all(r["raw_payload_hash"] and r["available_at"]
                   and r["version"] for r in lineage)

        def drop(records):
            records[:] = [r for r in records
                          if r["role"] != "LEFT_LINEAGE"]
        assert any("LEFT_LINEAGE" in p for p in
                   _problems_with_manifest(
                       db, cmp["evidence_id"], drop))

        def hash_(records):
            _entry(records, "RIGHT_LINEAGE")["raw_payload_hash"] = \
                "a" * 64
        assert any("RIGHT_LINEAGE" in p for p in
                   _problems_with_manifest(
                       db, cmp["evidence_id"], hash_))
    with _fresh_db() as db:
        _evidenced_pair(db)
        db.add(Quant2SourceLineageVersion(
            provider_id="src_a", upstream_source_id="upstream_evil",
            source_family="evil", data_domain="STOCK_DAILY",
            interface="src_a_iface", source_role="AGGREGATOR",
            authorization_status="UNVERIFIED",
            independence_status="INDEPENDENT_EVIDENCED",
            independence_evidence_ref="evidence://evil",
            observed_at=SEED_AT, available_at=SEED_AT,
            available_at_basis="FIRST_OBSERVED", basis_level="B",
            version="vX", raw_payload_hash="d" * 64, detail={}))
        db.commit()
        _bar(db, source="src_a")
        _bar(db, source="src_b")
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert cmp["independence"]["status"] == "UNKNOWN"
        assert cmp["result_status"] != "VERIFIED_CURRENT"
        _row, manifest = _manifest(db, cmp["evidence_id"])
        conflict_roles = [r["role"] for r in manifest["records"]
                          if "LINEAGE_CONFLICT" in r["role"]]
        assert len(conflict_roles) == 2
        row = db.get(Quant2CrossSourceEvidence, cmp["evidence_id"])
        assert xs._evidence_binding_problems(
            db, xs._evidence_dict(row)) == []


def test_b05r2_governance_coverage_exclude_invalid(
        db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", close="1516.44")
        _bar(db, source="src_b", close="1517.44")
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        row = db.get(Quant2CrossSourceEvidence, cmp["evidence_id"])
        detail = copy.deepcopy(row.detail)
        _entry(detail["bound_record_manifest"]["records"],
               "LEFT_MAIN")["raw_payload_hash"] = "0" * 64
        row.detail = detail
        flag_modified(row, "detail")
        db.commit()
        with pytest.raises(ValueError):
            xs.record_governance_action(
                db, cmp["evidence_id"], "ACKNOWLEDGED",
                actor="owner", basis="review", scope="CURRENT",
                observed_at=OBSERVED + timedelta(hours=1))
        query = OBSERVED + timedelta(days=1)
        coverage = xs.coverage_report(db, query)
        assert coverage["evidence_visible"] == 0
        assert coverage["invalid_evidence_excluded"] == 1
        assert coverage["conflicted"] == 0
        assert coverage["verified_current"] == 0


def test_b05r2_legacy_v2_reconstruction_and_mixed_b04(
        db_session_factory):
    # Legacy stock evidence (columns-only binding) still validates
    # through reconstruction; legacy factor evidence that mixed a
    # later B04 FAIL into a historical conclusion fails closed.
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a")
        _bar(db, source="src_b")
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        row = db.get(Quant2CrossSourceEvidence, cmp["evidence_id"])
        ev = xs._evidence_dict(row)
        ev["rule_version"] = "cross-source-v2"
        ev["detail"] = {}
        ev["evidence_refs"] = []
        assert xs._evidence_binding_problems(
            db, ev, verify_hash=False) == []
    with _fresh_db() as db:
        prev, eff = _a_level_factor_pair(db)
        _add_b04(db, eff, verified_at=datetime(2026, 6, 28, tzinfo=UTC),
                 cutoff=datetime(2026, 6, 28, tzinfo=UTC),
                 numeric="FAIL")
        cutoff = datetime(2026, 6, 27, tzinfo=UTC)
        cmp = xs.compare_adjust_factors(
            db, SID, eff, "fac_a", "fac_b", cutoff,
            prev_effective_date=prev, scope="HISTORICAL_PIT",
            observed_at=datetime(2026, 6, 29, tzinfo=UTC))
        assert cmp["result_status"] == "VERIFIED_HISTORICAL_PIT"
        row = db.get(Quant2CrossSourceEvidence, cmp["evidence_id"])
        ev = xs._evidence_dict(row)
        b04_id = cmp["current_safety_gate"]["b04"]["evidence_id"]
        ev["rule_version"] = "cross-source-v2"
        ev["detail"] = {
            "bound_records": ev["detail"]["bound_records"],
            "prev_effective_date": str(prev),
            "b04_status": "B04_EVIDENCE",
            "b04_evidence_id": b04_id}
        problems = xs._evidence_binding_problems(
            db, ev, verify_hash=False)
        assert any("current safety" in p for p in problems)


# --- 2. corporate-action historical revisions ----------------------------------

def _revision_event(cash, ex, ann, record=None):
    # R3: an ex-date revision must carry an explicit, auditable
    # logical event identity; announcement_date + subtype alone
    # no longer proves the revision relation.
    ev = _event(cash, ex, "年度分红|2025年报",
                record=record or ex - timedelta(days=1), ann=ann)
    ev["detail"] = {"logical_event_id": "evt-600519-2025-annual"}
    return ev


def _corp_revision_db(db):
    _corp_pair(db, observed=datetime(2026, 1, 1, tzinfo=UTC))
    ann = date(2026, 6, 1)
    ex_a, ex_b = date(2026, 6, 26), date(2026, 7, 3)
    for source in ("corp_a", "corp_b"):
        ca.ingest_corporate_actions(
            db, SID, [_revision_event("100", ex_a, ann,
                                      record=date(2026, 6, 25))],
            source=source,
            fetched_at=datetime(2026, 6, 10, 9, tzinfo=UTC))
    return ann, ex_a, ex_b


def _revise_ex(db, ann, ex, fetched):
    for source in ("corp_a", "corp_b"):
        ca.ingest_corporate_actions(
            db, SID, [_revision_event("100", ex, ann)],
            source=source, fetched_at=fetched)


def test_b05r2_corp_ex_date_revision_a_to_b(db_session_factory):
    with db_session_factory() as db:
        ann, ex_a, ex_b = _corp_revision_db(db)
        before = datetime(2026, 6, 15, tzinfo=UTC)
        cmp = xs.compare_corporate_actions(
            db, SID, ex_a, "corp_a", "corp_b", before,
            observed_at=before + timedelta(hours=1))
        assert cmp["result_status"] == "VERIFIED_CURRENT"
        assert cmp["normalized"]["left"]["cash_per_share"] == "10"
        # Revision A -> B becomes effective 2026-06-20.
        _revise_ex(db, ann, ex_b,
                   datetime(2026, 6, 20, 9, tzinfo=UTC))
        after = datetime(2026, 6, 22, tzinfo=UTC)
        old = xs.compare_corporate_actions(
            db, SID, ex_a, "corp_a", "corp_b", after,
            observed_at=after + timedelta(hours=1))
        assert "MISSING_DATA" in old["difference_classes"]
        assert "TEMPORAL_MISMATCH" in old["difference_classes"]
        assert "SOURCE_LAG" not in old["difference_classes"]
        assert old["result_status"] == "UNRESOLVED"
        states = old["revision_states"]["left"]
        assert states and states[0]["state"] == "DATE_CHANGED"
        assert states[0]["prior_ex_date"] == str(ex_a)
        assert states[0]["current_ex_date"] == str(ex_b)
        _row, manifest = _manifest(db, old["evidence_id"])
        roles = {r["role"] for r in manifest["records"]}
        assert "LEFT_REVISION_PRIOR_1" in roles
        assert "LEFT_REVISION_CURRENT_1" in roles
        assert "LEFT_ABSENT" in roles
        new = xs.compare_corporate_actions(
            db, SID, ex_b, "corp_a", "corp_b", after,
            observed_at=after + timedelta(hours=2))
        assert new["result_status"] == "VERIFIED_CURRENT"
        assert new["normalized"]["left"]["cash_per_share"] == "10"
        # The historical cutoff still reproduces the old state.
        hist = xs.compare_corporate_actions(
            db, SID, ex_a, "corp_a", "corp_b", before,
            observed_at=after + timedelta(hours=3), persist=False)
        assert hist["result_status"] == "VERIFIED_CURRENT"


def test_b05r2_corp_ex_date_revision_b_to_a(db_session_factory):
    with db_session_factory() as db:
        ann, ex_a, ex_b = _corp_revision_db(db)
        _revise_ex(db, ann, ex_b,
                   datetime(2026, 6, 20, 9, tzinfo=UTC))
        _revise_ex(db, ann, ex_a,
                   datetime(2026, 6, 25, 9, tzinfo=UTC))
        mid = datetime(2026, 6, 22, tzinfo=UTC)
        cmp_b = xs.compare_corporate_actions(
            db, SID, ex_b, "corp_a", "corp_b", mid,
            observed_at=mid + timedelta(hours=1), persist=False)
        assert cmp_b["result_status"] == "VERIFIED_CURRENT"
        cmp_a_mid = xs.compare_corporate_actions(
            db, SID, ex_a, "corp_a", "corp_b", mid,
            observed_at=mid + timedelta(hours=1), persist=False)
        assert "MISSING_DATA" in cmp_a_mid["difference_classes"]
        late = datetime(2026, 6, 27, tzinfo=UTC)
        cmp_a = xs.compare_corporate_actions(
            db, SID, ex_a, "corp_a", "corp_b", late,
            observed_at=late + timedelta(hours=1))
        assert cmp_a["result_status"] == "VERIFIED_CURRENT"
        cmp_b_late = xs.compare_corporate_actions(
            db, SID, ex_b, "corp_a", "corp_b", late,
            observed_at=late + timedelta(hours=2))
        assert "MISSING_DATA" in cmp_b_late["difference_classes"]
        assert "TEMPORAL_MISMATCH" in \
            cmp_b_late["difference_classes"]
        assert cmp_b_late["revision_states"]["right"][0]["state"] \
            == "DATE_CHANGED"


def test_b05r2_corp_cancellation_revision(db_session_factory):
    with db_session_factory() as db:
        ann, ex_a, _ex_b = _corp_revision_db(db)
        cancelled = _revision_event("100", ex_a, ann,
                                    record=date(2026, 6, 25))
        cancelled["event_status"] = "CANCELLED"
        ca.ingest_corporate_actions(
            db, SID, [cancelled], source="corp_a",
            fetched_at=datetime(2026, 6, 20, 9, tzinfo=UTC))
        after = datetime(2026, 6, 22, tzinfo=UTC)
        cmp = xs.compare_corporate_actions(
            db, SID, ex_a, "corp_a", "corp_b", after,
            observed_at=after + timedelta(hours=1))
        assert cmp["comparability_status"] == "NOT_COMPARABLE"
        assert "SEMANTIC_MISMATCH" in cmp["difference_classes"]
        assert cmp["result_status"] == "UNRESOLVED"
        assert cmp["revision_states"]["left"][0]["state"] == \
            "CANCELLED"
        before = datetime(2026, 6, 15, tzinfo=UTC)
        hist = xs.compare_corporate_actions(
            db, SID, ex_a, "corp_a", "corp_b", before,
            observed_at=after + timedelta(hours=2), persist=False)
        assert hist["result_status"] == "VERIFIED_CURRENT"


def test_b05r2_corp_same_instant_conflict_bound(db_session_factory):
    with db_session_factory() as db:
        _corp_pair(db)
        ex = date(2026, 6, 26)
        ann = date(2026, 6, 1)
        ca.ingest_corporate_actions(
            db, SID, [_event("100", ex, "年度分红|2025年报",
                             record=date(2026, 6, 25), ann=ann)],
            source="corp_a", fetched_at=FETCH_LATE)
        ca.ingest_corporate_actions(
            db, SID, [_event("110", ex, "年度分红|2025年报",
                             record=date(2026, 6, 25), ann=ann)],
            source="corp_a", fetched_at=FETCH_LATE)
        ca.ingest_corporate_actions(
            db, SID, [_event("100", ex, "年度分红|2025年报",
                             record=date(2026, 6, 25), ann=ann)],
            source="corp_b", fetched_at=FETCH_LATE)
        cmp = xs.compare_corporate_actions(
            db, SID, ex, "corp_a", "corp_b", CORP_CUTOFF,
            observed_at=CORP_CUTOFF + timedelta(hours=1))
        assert "VERSION_CONFLICT" in cmp["difference_classes"]
        assert cmp["result_status"] == "CONFLICTED"
        _row, manifest = _manifest(db, cmp["evidence_id"])
        roles = [r["role"] for r in manifest["records"]]
        assert "LEFT_ABSENT" in roles
        assert roles.count("LEFT_VERSION_CONFLICT_1") == 1
        assert roles.count("LEFT_VERSION_CONFLICT_2") == 1
        row = db.get(Quant2CrossSourceEvidence, cmp["evidence_id"])
        assert xs._evidence_binding_problems(
            db, xs._evidence_dict(row)) == []


def test_b05r2_corp_subtype_currency_announcement_caliber(
        db_session_factory):
    ex = date(2026, 6, 26)

    def run(left_ev, right_ev):
        with _fresh_db() as db:
            _corp_pair(db)
            ca.ingest_corporate_actions(
                db, SID, [left_ev], source="corp_a",
                fetched_at=FETCH_LATE)
            ca.ingest_corporate_actions(
                db, SID, [right_ev], source="corp_b",
                fetched_at=FETCH_LATE)
            return xs.compare_corporate_actions(
                db, SID, ex, "corp_a", "corp_b", CORP_CUTOFF,
                observed_at=CORP_CUTOFF + timedelta(hours=1))

    # Known subtype mismatch at same granularity: not comparable.
    cmp = run(_event("100", ex, "年度分红|2025年报",
                     record=date(2026, 6, 25), ann=date(2026, 6, 1)),
              _event("100", ex, "特别分红|2025年报",
                     record=date(2026, 6, 25), ann=date(2026, 6, 1)))
    assert cmp["comparability_status"] == "NOT_COMPARABLE"
    assert "SEMANTIC_MISMATCH" in cmp["difference_classes"]
    # Both sides HKD: outside the CNY dividend profile.
    left = _event("100", ex, "年度分红|2025年报",
                  record=date(2026, 6, 25), ann=date(2026, 6, 1))
    right = _event("100", ex, "年度分红|2025年报",
                   record=date(2026, 6, 25), ann=date(2026, 6, 1))
    left["cash_currency"] = right["cash_currency"] = "HKD"
    cmp = run(left, right)
    assert cmp["comparability_status"] == "NOT_COMPARABLE"
    assert "SEMANTIC_MISMATCH" in cmp["difference_classes"]
    # Differing announcement semantics: announcement dates are not
    # comparable and do not block the ex-date cash comparison.
    left = _event("100", ex, "年度分红|2025年报",
                  record=date(2026, 6, 25), ann=date(2026, 6, 1))
    left["detail"] = {"announcement_semantics": "IMPLEMENTATION"}
    right = _event("100", ex, "年度分红|2025年报",
                   record=date(2026, 6, 25), ann=date(2026, 5, 20))
    right["detail"] = {"announcement_semantics": "BOARD_PLAN"}
    cmp = run(left, right)
    assert cmp["comparability_status"] == "COMPARABLE"
    assert "TEMPORAL_MISMATCH" not in cmp["difference_classes"]
    # Same known semantics, different announcement dates: temporal.
    right["detail"] = {"announcement_semantics": "IMPLEMENTATION"}
    cmp = run(left, right)
    assert "TEMPORAL_MISMATCH" in cmp["difference_classes"]


# --- 3. B04/B05 historical-time isolation --------------------------------------

def _a_level_factor_pair(db):
    _lineage(db, "fac_a", "up_a", domain="ADJUST_FACTOR",
             evidenced=True, observed=datetime(2026, 6, 1, tzinfo=UTC))
    _lineage(db, "fac_b", "up_b", domain="ADJUST_FACTOR",
             evidenced=True, observed=datetime(2026, 6, 1, tzinfo=UTC))
    prev, eff = date(2026, 6, 24), date(2026, 6, 26)
    for source, base, pv, cv in (
            ("fac_a", date(2020, 1, 1), "2.0", "2.2"),
            ("fac_b", date(2015, 1, 1), "5.0", "5.5")):
        _factor(db, SID, source, prev, pv, base=base,
                fetched=datetime(2026, 6, 25, 9, tzinfo=UTC))
        _factor(db, SID, source, eff, cv, base=base,
                fetched=datetime(2026, 6, 26, 9, tzinfo=UTC))
    return prev, eff


def _add_b04(db, eff, *, verified_at, cutoff, numeric="FAIL",
             sid=SID, rel="0.0000234"):
    market, code = sid.split(":")
    row = Quant2FactorVerificationEvidence(
        security_id=sid, market=market, code=code,
        factor_effective_date=eff, verification_cutoff=cutoff,
        verified_at=verified_at, dim_convention="PASS",
        dim_effective_date="PASS", dim_event_mapping="PASS",
        dim_numeric=numeric, dim_source_authenticity="UNKNOWN",
        dim_historical_availability="BLOCKED",
        dim_revision_completeness="UNKNOWN",
        formal_research_eligible=False,
        tolerance=Decimal("0.000001"),
        numeric_rel_diff=Decimal(rel),
        evidence_hash="b" * 64, detail={})
    db.add(row)
    db.commit()
    return row


def test_b05r2_b04_current_fail_never_rewrites_historical(
        db_session_factory):
    with db_session_factory() as db:
        prev, eff = _a_level_factor_pair(db)
        _add_b04(db, eff,
                 verified_at=datetime(2026, 6, 28, 1, tzinfo=UTC),
                 cutoff=datetime(2026, 6, 28, tzinfo=UTC))
        cutoff = datetime(2026, 6, 27, tzinfo=UTC)
        cmp = xs.compare_adjust_factors(
            db, SID, eff, "fac_a", "fac_b", cutoff,
            prev_effective_date=prev, scope="HISTORICAL_PIT",
            observed_at=datetime(2026, 6, 29, tzinfo=UTC))
        # Historical conclusion uses only the historical cutoff.
        assert cmp["result_status"] == "VERIFIED_HISTORICAL_PIT"
        assert cmp["historical_b04"]["status"] == \
            "NO_B04_EVIDENCE_VISIBLE_AT_CUTOFF"
        assert cmp["b04_status"] == \
            "NO_B04_EVIDENCE_VISIBLE_AT_CUTOFF"
        # Current FAIL is a separate safety gate only.
        assert cmp["current_safety_gate"]["status"] == "BLOCKED"
        row = db.get(Quant2CrossSourceEvidence, cmp["evidence_id"])
        assert "current_safety_gate" not in row.detail
        assert xs._evidence_binding_problems(
            db, xs._evidence_dict(row)) == []
        # Reading later: stored conclusion unchanged, query-time
        # safety gate reported separately.
        status = xs.status_at_cutoff(
            db, SID, datetime(2026, 6, 30, tzinfo=UTC))
        item = status["items"][0]
        assert item["result_status"] == "VERIFIED_HISTORICAL_PIT"
        gate = item["current_safety_gate_at_query_cutoff"]
        assert gate["status"] == "BLOCKED"
        assert item["formal_research_eligible"] is False


def test_b05r2_b04_historical_and_current_fail_block(
        db_session_factory):
    # Historical B04 FAIL visible at the verification cutoff.
    with _fresh_db() as db:
        prev, eff = _a_level_factor_pair(db)
        _add_b04(db, eff,
                 verified_at=datetime(2026, 6, 26, 12, tzinfo=UTC),
                 cutoff=datetime(2026, 6, 26, 10, tzinfo=UTC))
        cutoff = datetime(2026, 6, 27, tzinfo=UTC)
        cmp = xs.compare_adjust_factors(
            db, SID, eff, "fac_a", "fac_b", cutoff,
            prev_effective_date=prev, scope="HISTORICAL_PIT",
            observed_at=cutoff + timedelta(hours=1))
        assert cmp["result_status"] == "PENDING_VERIFICATION"
        assert cmp["historical_b04"]["status"] == "B04_EVIDENCE"
        assert cmp["historical_b04"]["dimensions"]["numeric"] == \
            "FAIL"
    # Current scope: FAIL after cutoff but before observed blocks
    # VERIFIED_CURRENT through the current safety gate.
    with _fresh_db() as db:
        prev, eff = _a_level_factor_pair(db)
        _add_b04(db, eff,
                 verified_at=datetime(2026, 6, 28, 1, tzinfo=UTC),
                 cutoff=datetime(2026, 6, 28, tzinfo=UTC))
        cutoff = datetime(2026, 6, 27, tzinfo=UTC)
        cmp = xs.compare_adjust_factors(
            db, SID, eff, "fac_a", "fac_b", cutoff,
            prev_effective_date=prev, scope="CURRENT",
            observed_at=datetime(2026, 6, 29, tzinfo=UTC))
        assert cmp["result_status"] == "PENDING_VERIFICATION"
        assert cmp["current_safety_gate"]["status"] == "BLOCKED"
        row = db.get(Quant2CrossSourceEvidence, cmp["evidence_id"])
        assert row.detail["current_safety_gate"]["status"] == \
            "BLOCKED"
        _row, manifest = _manifest(db, cmp["evidence_id"])
        roles = {r["role"] for r in manifest["records"]}
        assert "HISTORICAL_B04" in roles
        assert "CURRENT_SAFETY_B04" in roles
        assert xs._evidence_binding_problems(
            db, xs._evidence_dict(row)) == []


def test_b05r2_b04_300750_fail_and_tolerance_retained(
        db_session_factory):
    with db_session_factory() as db:
        sid, ex = "CN_SZ:300750", date(2026, 8, 10)
        ca.ingest_corporate_actions(
            db, sid, [_event("14.11", ex, "中期分红|2026半年报",
                             record=date(2026, 8, 7),
                             ann=date(2026, 8, 4))],
            source="akshare_cninfo_dividend", fetched_at=FETCH_LATE)
        from app.quant2.services import stock_adjustment_service as st
        st.ingest_adjust_factors(
            db, sid,
            [{"effective_date": date(2026, 4, 22),
              "factor": Decimal("1.9497770648934000")},
             {"effective_date": ex,
              "factor": Decimal("1.9568463393274000")}],
            source="akshare_sina_factor", fetched_at=FETCH_LATE,
            factor_convention="CUMULATIVE",
            verification_status="UNVERIFIED")
        cutoff = datetime(2026, 12, 21, tzinfo=UTC)
        out = ca.verify_factor_step(
            db, sid, ex, cutoff, prev_close=Decimal("388.07"),
            prev_close_date=date(2026, 8, 7))
        assert out["dimensions"]["numeric"] == "FAIL"
        status = xs.factor_b04_status(
            db, sid, ex, cutoff + timedelta(days=1))
        assert status["dimensions"]["numeric"] == "FAIL"
        gate = xs._current_safety_gate(
            status, cutoff + timedelta(days=1))
        assert gate["status"] == "BLOCKED"
        assert xs.TOLERANCE_PROFILES["factor-ratio-v2"]["ratio_rel"] \
            == "0.000001"
        assert status["formal_research_eligible"] is False


def test_b05r2_b04_same_instant_conflict_fail_closed(
        db_session_factory):
    with db_session_factory() as db:
        prev, eff = _a_level_factor_pair(db)
        _add_b04(db, eff,
                 verified_at=datetime(2026, 6, 26, 12, tzinfo=UTC),
                 cutoff=datetime(2026, 6, 26, 10, tzinfo=UTC),
                 numeric="PASS")
        row = _add_b04(
            db, eff,
            verified_at=datetime(2026, 6, 26, 12, tzinfo=UTC),
            cutoff=datetime(2026, 6, 26, 10, tzinfo=UTC),
            numeric="FAIL")
        row.evidence_hash = "c" * 64
        db.commit()
        cutoff = datetime(2026, 6, 27, tzinfo=UTC)
        status = xs.factor_b04_status(db, SID, eff, cutoff)
        assert status["status"] == "B04_EVIDENCE_CONFLICT"
        assert len(status["evidence_ids"]) == 2
        cmp = xs.compare_adjust_factors(
            db, SID, eff, "fac_a", "fac_b", cutoff,
            prev_effective_date=prev, scope="HISTORICAL_PIT",
            observed_at=cutoff + timedelta(hours=1))
        assert cmp["result_status"] == "PENDING_VERIFICATION"
        _row, manifest = _manifest(db, cmp["evidence_id"])
        roles = {r["role"] for r in manifest["records"]}
        assert "HISTORICAL_B04_1" in roles
        assert "HISTORICAL_B04_2" in roles


# --- 4. acceptance infrastructure ----------------------------------------------

def test_b05r2_script_nodes_contract_and_manifest_refs():
    script = Path(__file__).resolve().parents[2] / "docs" / "quant" / \
        "d02" / "D02-B05-Docker-PG-Acceptance.ps1"
    s = script.read_text(encoding="ascii")
    nodes = re.findall(r'"(tests/test_quant2_d02b05[^"]+::[^"]+)"', s)
    assert len(nodes) == len(set(nodes))
    here = Path(__file__).parent
    actual = []
    for fname in ("test_quant2_d02b05_cross_source.py",
                  "test_quant2_d02b05_contracts.py",
                  "test_quant2_d02b05_r1.py",
                  "test_quant2_d02b05_r2.py",
                  "test_quant2_d02b05_r3.py"):
        text = (here / fname).read_text()
        for fn in re.findall(r"^def (test_b05\w+)\(", text, re.M):
            actual.append(f"tests/{fname}::{fn}")
    assert sorted(nodes) == sorted(actual)
    # 86 R2 nodes retained, R3 nodes added on top.
    assert len(actual) > 86
    m = re.search(r"exactly (\d+) required", s)
    assert m and int(m.group(1)) == len(nodes)
    contract = re.findall(
        r'"((?:TABLE|PK|INDEX|CHECK|FKCOUNT|UNIQUECOUNT)\|[^"]+)"', s)
    assert len(contract) == 60
    assert "test_quant2_d02b05_r2.py" in s
    assert "test_quant2_d02b05_r1.py" in s
    assert "test_quant2_d02b05_r3.py" in s
