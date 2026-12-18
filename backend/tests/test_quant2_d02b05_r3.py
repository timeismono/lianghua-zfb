"""D02-B05-R3 regression tests: corporate-action logical identity.

The R2 weak identity rule (announcement_date + event_subtype,
union-find over all keys) merged distinct events carrying
different explicit logical_event_id values, making events
disappear and distorting dividend aggregation. R3: explicit
identity first, different explicit ids never merge, weak keys
never merge, unidentified rows never bridge explicit events,
and unprovable identity stays independent + identity-uncertain
+ never VERIFIED."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import (Quant2CorporateActionVersion,
                        Quant2CrossSourceEvidence)
from app.quant2.services import corporate_action_service as ca
from app.quant2.services import cross_source_service as xs
from tests.test_quant2_d02b05_cross_source import (
    FETCH_LATE, SID, _event, _lineage)

UTC = timezone.utc
CORP_CUTOFF = datetime(2026, 12, 21, tzinfo=UTC)
ANN = date(2026, 6, 1)
EX_A, EX_B = date(2026, 6, 26), date(2026, 7, 3)
SUBTYPE = "年度分红|2025年报"


def _corp_pair(db):
    _lineage(db, "corp_a", "up_a", domain="CORPORATE_ACTION",
             evidenced=True)
    _lineage(db, "corp_b", "up_b", domain="CORPORATE_ACTION",
             evidenced=True)


def _ev(cash, ex, logical_id=None, ann=ANN, subtype=SUBTYPE):
    ev = _event(cash, ex, subtype,
                record=ex - timedelta(days=1), ann=ann)
    if logical_id is not None:
        ev["detail"] = {"logical_event_id": logical_id}
    return ev


def _ingest(db, source, events, fetched=FETCH_LATE):
    return ca.ingest_corporate_actions(
        db, SID, events, source=source, fetched_at=fetched)


def _compare(db, ex, cutoff=CORP_CUTOFF):
    return xs.compare_corporate_actions(
        db, SID, ex, "corp_a", "corp_b", cutoff,
        observed_at=cutoff + timedelta(hours=1))


def _rows(db, source):
    return db.scalars(select(Quant2CorporateActionVersion).where(
        Quant2CorporateActionVersion.security_id == SID,
        Quant2CorporateActionVersion.source == source)).all()


def test_b05r3_distinct_explicit_ids_same_ann_subtype_diff_ex(
        db_session_factory):
    # Different explicit ids, same announcement date + subtype,
    # different ex-dates: both events survive on both sides and
    # each ex-date verifies on its own amount (no merge, no
    # disappearance, no aggregation distortion).
    with db_session_factory() as db:
        _corp_pair(db)
        for source in ("corp_a", "corp_b"):
            stats = _ingest(db, source, [
                _ev("100", EX_A, "evt-1"),
                _ev("50", EX_B, "evt-2")])
            assert stats["inserted"] == 2
            assert stats["revisions"] == 0
            assert stats["duplicates"] == 0
        cmp_a = _compare(db, EX_A)
        assert cmp_a["result_status"] == "VERIFIED_CURRENT"
        assert cmp_a["normalized"]["left"]["cash_per_share"] == "10"
        assert cmp_a["identity_uncertainty"] == {}
        cmp_b = _compare(db, EX_B)
        assert cmp_b["result_status"] == "VERIFIED_CURRENT"
        assert cmp_b["normalized"]["left"]["cash_per_share"] == "5"
        assert cmp_b["identity_uncertainty"] == {}


def test_b05r3_distinct_explicit_ids_same_ann_subtype_same_ex(
        db_session_factory):
    # Different explicit ids, same announcement date, subtype AND
    # ex-date (hence same derived source_record_id): neither
    # event may be omitted; aggregation sums both.
    with db_session_factory() as db:
        _corp_pair(db)
        for source in ("corp_a", "corp_b"):
            stats = _ingest(db, source, [
                _ev("100", EX_A, "evt-1"),
                _ev("50", EX_A, "evt-2")])
            assert stats["inserted"] == 2
            assert stats["revisions"] == 0
        cmp = _compare(db, EX_A)
        assert cmp["result_status"] == "VERIFIED_CURRENT"
        assert cmp["normalized"]["left"]["cash_per_share"] == "15"
        assert cmp["normalized"]["right"]["cash_per_share"] == "15"
        row = db.get(Quant2CrossSourceEvidence, cmp["evidence_id"])
        assert len(row.detail["left_event_ids"]) == 2
        assert len(row.detail["right_event_ids"]) == 2
        roles = [r["role"] for r in
                 row.detail["bound_record_manifest"]["records"]]
        assert "LEFT_EVENT_1" in roles and "LEFT_EVENT_2" in roles
        assert xs._evidence_binding_problems(
            db, xs._evidence_dict(row)) == []


def test_b05r3_unidentified_row_never_bridges_explicit_ids(
        db_session_factory):
    # An unidentified row sharing announcement date, subtype and
    # ex-date with two distinct explicit events must not connect
    # them (no union-find weak bridge): all three stay separate,
    # the unidentified one is identity-uncertain, and the result
    # cannot verify.
    with db_session_factory() as db:
        _corp_pair(db)
        stats = _ingest(db, "corp_a", [
            _ev("100", EX_A, "evt-1"),
            _ev("50", EX_A, "evt-2")])
        assert stats["inserted"] == 2
        stats = _ingest(db, "corp_a", [_ev("30", EX_A)])
        assert stats["inserted"] == 1
        assert stats["revisions"] == 0
        assert stats["duplicates"] == 0
        bridge = [r for r in _rows(db, "corp_a")
                  if not (r.detail or {}).get("logical_event_id")]
        assert len(bridge) == 1
        assert bridge[0].detail["identity_uncertainty"] == \
            "UNIDENTIFIED_BRIDGE_BETWEEN_EXPLICIT_IDS"
        _ingest(db, "corp_b", [
            _ev("100", EX_A, "evt-1"),
            _ev("50", EX_A, "evt-2")])
        view = xs._events_visible(db, SID, "corp_a", EX_A,
                                  CORP_CUTOFF)
        assert len(view["events"]) == 3
        assert view["identity_uncertain"] is True
        cmp = _compare(db, EX_A)
        assert cmp["result_status"] != "VERIFIED_CURRENT"
        assert "UNRESOLVED" in cmp["difference_classes"]
        assert cmp["normalized"]["left"]["cash_per_share"] == "18"
        assert cmp["identity_uncertainty"]["left"]
        row = db.get(Quant2CrossSourceEvidence, cmp["evidence_id"])
        assert len(row.detail["left_event_ids"]) == 3
        assert xs._evidence_binding_problems(
            db, xs._evidence_dict(row)) == []


def test_b05r3_same_explicit_id_revision_a_b_a(db_session_factory):
    # Explicit same event, ex-date revision A -> B -> A: every
    # historical cutoff reproduces its own state; the old date
    # stops participating once the revision is effective.
    with db_session_factory() as db:
        _lineage(db, "corp_a", "up_a", domain="CORPORATE_ACTION",
                 evidenced=True,
                 observed=datetime(2026, 1, 1, tzinfo=UTC))
        _lineage(db, "corp_b", "up_b", domain="CORPORATE_ACTION",
                 evidenced=True,
                 observed=datetime(2026, 1, 1, tzinfo=UTC))
        for source in ("corp_a", "corp_b"):
            _ingest(db, source, [_ev("100", EX_A, "evt-1")],
                    fetched=datetime(2026, 6, 10, 9, tzinfo=UTC))
            stats = _ingest(
                db, source, [_ev("100", EX_B, "evt-1")],
                fetched=datetime(2026, 6, 20, 9, tzinfo=UTC))
            assert stats["revisions"] == 1
            stats = _ingest(
                db, source, [_ev("100", EX_A, "evt-1")],
                fetched=datetime(2026, 6, 25, 9, tzinfo=UTC))
            assert stats["revisions"] == 1
            assert stats["duplicates"] == 0
        before = datetime(2026, 6, 15, tzinfo=UTC)
        mid = datetime(2026, 6, 22, tzinfo=UTC)
        late = datetime(2026, 6, 27, tzinfo=UTC)
        assert _compare(db, EX_A, before)["result_status"] == \
            "VERIFIED_CURRENT"
        cmp_mid_a = _compare(db, EX_A, mid)
        assert "MISSING_DATA" in cmp_mid_a["difference_classes"]
        assert cmp_mid_a["revision_states"]["left"][0]["state"] \
            == "DATE_CHANGED"
        assert _compare(db, EX_B, mid)["result_status"] == \
            "VERIFIED_CURRENT"
        assert _compare(db, EX_A, late)["result_status"] == \
            "VERIFIED_CURRENT"
        cmp_late_b = _compare(db, EX_B, late)
        assert "MISSING_DATA" in cmp_late_b["difference_classes"]
        assert cmp_late_b["revision_states"]["right"][0]["state"] \
            == "DATE_CHANGED"


def test_b05r3_ambiguous_identity_without_explicit_id_no_verify(
        db_session_factory):
    # No explicit identity and a weak-key collision (same
    # announcement date + subtype, different ex-dates): the
    # second record might be a revision moving the event, or a
    # distinct event; neither is provable. Records stay
    # independent, identity is marked uncertain, and matching
    # amounts still cannot produce VERIFIED.
    with db_session_factory() as db:
        _corp_pair(db)
        stats = _ingest(db, "corp_a", [_ev("100", EX_A)])
        assert stats["inserted"] == 1
        stats = _ingest(db, "corp_a", [_ev("100", EX_B)])
        assert stats["inserted"] == 1
        assert stats["revisions"] == 0
        uncertain = [r for r in _rows(db, "corp_a")
                     if (r.detail or {}).get(
                         "identity_uncertainty")]
        assert len(uncertain) == 1
        assert uncertain[0].detail["identity_uncertainty"] == \
            "WEAK_IDENTITY_AMBIGUITY"
        _ingest(db, "corp_b", [_ev("100", EX_A)])
        view = xs._events_visible(db, SID, "corp_a", EX_A,
                                  CORP_CUTOFF)
        assert len(view["events"]) == 1
        assert view["identity_uncertain"] is True
        cmp = _compare(db, EX_A)
        assert cmp["normalized"]["left"]["cash_per_share"] == "10"
        assert cmp["normalized"]["right"]["cash_per_share"] == "10"
        assert cmp["result_status"] == "UNRESOLVED"
        assert "UNRESOLVED" in cmp["difference_classes"]
        assert cmp["identity_uncertainty"]["left"]
        row = db.get(Quant2CrossSourceEvidence, cmp["evidence_id"])
        roles = [r["role"] for r in
                 row.detail["bound_record_manifest"]["records"]]
        assert any(r.startswith("LEFT_IDENTITY_UNCERTAIN_")
                   for r in roles)
        assert xs._evidence_binding_problems(
            db, xs._evidence_dict(row)) == []


def test_b05r3_invalid_logical_event_id_rejected(
        db_session_factory):
    # A present-but-invalid explicit identity is refused at
    # ingest, never silently treated as a trusted identity or
    # quietly dropped to weak matching.
    with db_session_factory() as db:
        _corp_pair(db)
        for bad in ("", "   ", 123, None):
            ev = _ev("100", EX_A)
            ev["detail"] = {"logical_event_id": bad}
            with pytest.raises(ValueError):
                _ingest(db, "corp_a", [ev])
        assert _rows(db, "corp_a") == []
