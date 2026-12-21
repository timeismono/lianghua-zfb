"""D02-B-C02-R2a-R1 counterexamples (RETURN_FOR_FIX remediation).

P0-01 identity PIT at as_of_cutoff; P1-01 persistent evidence
index with restart recovery; P1-02 ASCII six-digit fullmatch and
mandatory explicit target fund_code. Formal research BLOCKED."""
import hashlib
from datetime import date, datetime, timedelta, timezone

import pytest

from app.quant2.services import calendar_governance_service as gov
from tests.test_quant2_d01_calendar import day
from tests.test_quant2_d02bc02_calendar import CUT, T0, _qualified, policy
from tests.test_quant2_d02bc02_r2a_calendar import _put

UTC = timezone.utc
DAY = date(2026, 1, 5)


def _fund(db, code="110011"):
    from app.models import Quant2Fund
    if db.get(Quant2Fund, code) is None:
        db.add(Quant2Fund(code=code, name="seed", source="test",
                          fetched_at=T0))
        db.flush()


def _profile(db, *, code="110011", valid_from=date(2025, 1, 1),
             valid_to=None, available_at=T0, basis="B",
             quality="PASS", payload="a" * 64, source="test"):
    from app.models import Quant2FundProfileVersion
    _fund(db, code)
    row = Quant2FundProfileVersion(
        fund_code=code, valid_from=valid_from, valid_to=valid_to,
        name="seed", source=source, source_record_id=code,
        raw_payload_hash=payload, fetched_at=available_at or T0,
        available_at=available_at,
        available_at_basis=("BACKFILL_FIRST_OBSERVED"
                            if available_at else "UNKNOWN"),
        basis_level=basis, quality_status=quality)
    db.add(row)
    db.commit()
    return row


def _identity(db, on=DAY, cutoff=CUT, code="110011"):
    return gov.fund_identity_status(db, fund_code=code, on=on,
                                    as_of_cutoff=cutoff)


def test_c02r2ar1_identity_future_backfill_invisible(
        db_session_factory):
    with db_session_factory() as db:
        # Historical day covered ONLY by a version collected in
        # 2027: at a 2026 cutoff it must not evidence identity,
        # however valid its business interval looks today.
        _profile(db, available_at=datetime(2027, 1, 1, tzinfo=UTC))
        out = _identity(db)
        assert out["status"] == "UNKNOWN_NOT_EVIDENCED"
        assert out["reason"] == \
            "only_future_backfill_not_visible_at_cutoff"
        assert out["fund_row_exists_current"] is True
        # After the backfill becomes visible it evidences.
        out2 = _identity(db, cutoff=datetime(2027, 6, 1, tzinfo=UTC))
        assert out2["status"] == "EVIDENCED"


def test_c02r2ar1_identity_available_equal_cutoff_excluded(
        db_session_factory):
    with db_session_factory() as db:
        _profile(db, available_at=CUT)
        out = _identity(db, cutoff=CUT)
        assert out["status"] != "EVIDENCED"
        assert out["reason"] == "available_at_equal_cutoff_excluded"
        out2 = _identity(db, cutoff=CUT + timedelta(seconds=1))
        assert out2["status"] == "EVIDENCED"
        with pytest.raises(ValueError):
            _identity(db, cutoff=datetime(2026, 6, 1))  # naive


def test_c02r2ar1_identity_null_d_quality_and_empty(
        db_session_factory):
    with db_session_factory() as db:
        # Nothing at all.
        assert _identity(db)["status"] == "UNKNOWN_NOT_EVIDENCED"
        # Current Quant2Fund row alone proves nothing.
        _fund(db)
        db.commit()
        out = _identity(db)
        assert out["status"] == "EXISTS_NO_PROFILE_VERSION_ON_DATE"
        assert out["reason"] == "no_profile_versions"
        # D-level / NULL available_at: no historical qualification.
        _profile(db, available_at=None, basis="D", quality="PASS")
        out = _identity(db)
        assert out["status"] == "UNKNOWN_NOT_EVIDENCED"
        assert out["reason"] == "available_at_unknown_or_d_level"
    with db_session_factory() as db:
        # Quality-invalid version never selected.
        _profile(db, code="000002", quality="QUARANTINED")
        assert _identity(db, code="000002")["status"] != "EVIDENCED"


def test_c02r2ar1_identity_expired_and_not_yet_valid(
        db_session_factory):
    with db_session_factory() as db:
        _profile(db, valid_from=date(2024, 1, 1),
                 valid_to=date(2025, 1, 1))
        out = _identity(db)  # DAY is after the interval ended
        assert out["status"] == "EXISTS_NO_PROFILE_VERSION_ON_DATE"
        assert out["reason"] == "visible_version_expired_before_date"
        # Inside the interval it evidences.
        assert _identity(db, on=date(2024, 6, 1))["status"] == \
            "EVIDENCED"
    with db_session_factory() as db:
        _profile(db, code="000001", valid_from=date(2026, 2, 1))
        out = _identity(db, code="000001")  # DAY before valid_from
        assert out["status"] == "EXISTS_NO_PROFILE_VERSION_ON_DATE"
        assert out["reason"].startswith("no_visible_version")


def test_c02r2ar1_identity_historical_revision_by_cutoff(
        db_session_factory):
    with db_session_factory() as db:
        v1 = _profile(db, valid_from=date(2025, 1, 1),
                      valid_to=date(2026, 1, 1), payload="a" * 64)
        v2 = _profile(db, valid_from=date(2026, 1, 1),
                      available_at=datetime(2026, 3, 1, tzinfo=UTC),
                      payload="b" * 64)
        # At Feb-2026 cutoff the successor is not yet known:
        # historical day in 2025 evidences via v1, and a 2026 day
        # is NOT evidenced (v1 interval ended, v2 invisible) --
        # the later revision must not rewrite the earlier state.
        feb = datetime(2026, 2, 1, tzinfo=UTC)
        out = _identity(db, on=date(2025, 6, 1), cutoff=feb)
        assert out["status"] == "EVIDENCED"
        assert out["profile_version_id"] == v1.id
        assert _identity(db, on=DAY, cutoff=feb)["status"] != \
            "EVIDENCED"
        # Once v2 is visible it is the selected version.
        out2 = _identity(db, on=DAY, cutoff=CUT)
        assert out2["status"] == "EVIDENCED"
        assert out2["profile_version_id"] == v2.id


def test_c02r2ar1_identity_conflict_unresolved(db_session_factory):
    with db_session_factory() as db:
        # Same valid_from + same available_at + different payload:
        # unorderable, never silently picked (defensive state;
        # migrated PG exclusion constraint also forbids overlap).
        _profile(db, valid_to=date(2026, 1, 1), payload="a" * 64)
        _profile(db, payload="b" * 64, source="other")
        out = _identity(db, on=date(2025, 6, 1))
        assert out["status"] == "CONFLICT_UNRESOLVED"
        assert out["evidenced"] is False


def test_c02r2ar1_fund_open_same_cutoff_and_mandatory_code(
        db_session_factory):
    with db_session_factory() as db:
        _qualified(db, "SSE", [day(DAY, True)], raw="sse-q")
        _qualified(db, "HKEX", [day(DAY, True)], raw="hk-q")
        # Identity only backfilled in 2027: at CUT the fund cannot
        # be judged open even with qualified markets + policy.
        _profile(db, available_at=datetime(2027, 1, 1, tzinfo=UTC))
        out = gov.fund_open_decision(db, policy=policy(), day=DAY,
                                     as_of_cutoff=CUT,
                                     fund_code="110011")
        assert out["status"] == "UNKNOWN"
        assert out["reason"] == "fund_identity_not_evidenced"
        assert out["identity"]["as_of_cutoff"] == CUT.isoformat()
        # Omitting the target fund is a hard error, never inferred
        # from the policy.
        with pytest.raises(TypeError):
            gov.fund_open_decision(db, policy=policy(), day=DAY,
                                   as_of_cutoff=CUT)
        with pytest.raises(TypeError):
            gov.fund_identity_status(db, fund_code="110011", on=DAY)


def test_c02r2ar1_fund_code_ascii_fullmatch_unified(
        db_session_factory):
    from app.quant2.providers.base import valid_fund_code
    from app.quant2.security_identity import \
        classify_legacy_stored_code
    bad = [" 110011", "110011 ", "110011\n", "\t110011",
           "１１００１１", "11001", "1100111", "11001a", "",
           None, 110011]
    for code in bad:
        assert gov.is_valid_fund_code(code) is False, repr(code)
        assert valid_fund_code(code) is False, repr(code)
    assert gov.is_valid_fund_code("110011") is True
    assert valid_fund_code("110011") is True
    # Full-width digits must not classify as a mainland fund.
    ident = classify_legacy_stored_code("１１００１１")
    assert ident is None or ident.market == "UNKNOWN"
    # Target-code validation at every decision entry point.
    assert "target_fund_code_invalid" in gov.policy_problems(
        policy(), on=DAY, as_of_cutoff=CUT, fund_code="110011\n")
    assert gov.select_fund_policy(
        [policy()], fund_code=" 110011", on=DAY,
        as_of_cutoff=CUT) is None
    with db_session_factory() as db:
        for code in ("110011 ", "１１００１１"):
            out = gov.fund_open_decision(
                db, policy=policy(), day=DAY, as_of_cutoff=CUT,
                fund_code=code)
            assert out["status"] == "UNKNOWN"
            assert out["reason"] == "target_fund_code_invalid"
        # Nonexistent fund + policy bound to another fund.
        out = gov.fund_open_decision(
            db, policy=policy(), day=DAY, as_of_cutoff=CUT,
            fund_code="000001")
        assert out["status"] == "UNKNOWN"
        assert "policy_fund_code_mismatch" in out["policy_problems"]
        assert _identity(db, code="999999")["status"] == \
            "UNKNOWN_NOT_EVIDENCED"


def test_c02r2ar1_store_restart_recovers_records_chain_review(
        tmp_path):
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    a, _ = _put(store, b"v1-bytes")
    b, _ = _put(store, b"v2-bytes", revision_of=a.sha256)
    reviewed_at = datetime(2026, 12, 21, tzinfo=UTC)
    rec, created = store.review(b.sha256, decision="VERIFIED",
                                reviewed_by="owner",
                                reviewed_at=reviewed_at)
    assert created and rec.available_at == reviewed_at
    # Restart: brand-new instance, same root.
    store2 = gov.OriginalEvidenceStore(root)
    assert store2.recovery_report["events_replayed"] == 3
    assert store2.get(a.sha256) == a
    got = store2.get(b.sha256)
    assert got.review_status == "VERIFIED"
    assert got.reviewed_by == "owner"
    assert got.available_at == reviewed_at
    assert store2.version_chain(b.sha256) == [b.sha256, a.sha256]
    v = store2.verify(b.sha256)
    assert v["status"] == "INTACT" and v["admissible"] is True
    assert v["reviewed_by"] == "owner"
    # Unreviewed predecessor stays inadmissible after restart.
    assert store2.verify(a.sha256)["admissible"] is False


def test_c02r2ar1_store_idempotent_identity_and_review_binding(
        tmp_path):
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    rec, _ = _put(store)
    again, created = _put(store)
    assert not created and again == rec
    # Same bytes, different identity: rejected in every field.
    for kw in ({"market": "SSE"}, {"notice_no": "other"},
               {"institution": "other"},
               {"coverage_end": date(2026, 6, 30)},
               {"license_scope": "other"}):
        with pytest.raises(ValueError):
            _put(store, **kw)
    # Repeat claiming an earlier first observation: no backdating.
    with pytest.raises(ValueError):
        _put(store, first_observed_at=datetime(2026, 1, 1,
                                               tzinfo=UTC))
    # Revision predecessor must exist.
    with pytest.raises(ValueError):
        _put(store, b"orphan-rev", revision_of="f" * 64)
    # Review binding: identity/time required, idempotent repeat,
    # conflicting second decision refused, survives restart.
    at = datetime(2026, 12, 21, tzinfo=UTC)
    with pytest.raises(ValueError):
        store.review(rec.sha256, decision="VERIFIED",
                     reviewed_by="  ", reviewed_at=at)
    with pytest.raises(ValueError):
        store.review(rec.sha256, decision="VERIFIED",
                     reviewed_by="owner",
                     reviewed_at=datetime(2026, 1, 1, tzinfo=UTC))
    store.review(rec.sha256, decision="VERIFIED",
                 reviewed_by="owner", reviewed_at=at)
    _, created2 = store.review(rec.sha256, decision="VERIFIED",
                               reviewed_by="owner", reviewed_at=at)
    assert created2 is False
    with pytest.raises(ValueError):
        store.review(rec.sha256, decision="REJECTED",
                     reviewed_by="owner", reviewed_at=at)
    store2 = gov.OriginalEvidenceStore(root)
    assert store2.get(rec.sha256).reviewed_by == "owner"
    # Idempotent put after restart still dedupes.
    _, created3 = _put(store2)
    assert created3 is False


def test_c02r2ar1_store_crash_tamper_missing_recovery(tmp_path):
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    rec, _ = _put(store)
    index = root / gov.OriginalEvidenceStore.INDEX_NAME
    # Interrupted append: torn final line is ignored on recovery,
    # completed events survive.
    with open(index, "ab") as fh:
        fh.write(b'{"event":"PUT","sha256":"abc')
    store2 = gov.OriginalEvidenceStore(root)
    assert store2.recovery_report["torn_tail_lines_ignored"] == 1
    assert store2.get(rec.sha256) == rec
    # Appends after torn-tail recovery stay well-formed.
    extra, _ = _put(store2, b"after-crash", revision_of=rec.sha256)
    assert gov.OriginalEvidenceStore(root).get(
        extra.sha256) == extra
    # Orphan original (crash after bytes, before index): present
    # on disk, no record, never admissible; re-put adopts it.
    orphan = b"orphan-bytes"
    osha = hashlib.sha256(orphan).hexdigest()
    opath = root / osha[:2] / osha
    opath.parent.mkdir(parents=True, exist_ok=True)
    opath.write_bytes(orphan)
    store3 = gov.OriginalEvidenceStore(root)
    assert osha in store3.recovery_report["orphan_originals"]
    assert store3.verify(osha)["status"] == "MISSING_RECORD"
    adopted, created = _put(store3, orphan)
    assert created and adopted.sha256 == osha
    # Missing / tampered original after restart: refused.
    path = store3._path(rec.sha256)
    path.chmod(0o644)
    path.write_bytes(b"evil")
    store4 = gov.OriginalEvidenceStore(root)
    assert store4.verify(rec.sha256)["status"] == "TAMPERED"
    with pytest.raises(ValueError):
        store4.review(rec.sha256, decision="VERIFIED",
                      reviewed_by="owner",
                      reviewed_at=datetime(2026, 12, 21, tzinfo=UTC))
    path.unlink()
    assert store4.verify(rec.sha256)["status"] == \
        "MISSING_ORIGINAL"
    # Tampered index metadata (non-final line): load refused.
    root2 = tmp_path / "ctx2"
    s = gov.OriginalEvidenceStore(root2)
    r1, _ = _put(s, b"one")
    _put(s, b"two", revision_of=r1.sha256)
    idx = root2 / gov.OriginalEvidenceStore.INDEX_NAME
    lines = idx.read_text(encoding="utf-8").splitlines()
    lines[0] = lines[0].replace("BSE", "SSE")
    idx.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        gov.OriginalEvidenceStore(root2)
    # Deleting a non-final line breaks the hash chain.
    root3 = tmp_path / "ctx3"
    s3 = gov.OriginalEvidenceStore(root3)
    q1, _ = _put(s3, b"one")
    _put(s3, b"two", revision_of=q1.sha256)
    s3.review(q1.sha256, decision="VERIFIED", reviewed_by="owner",
              reviewed_at=datetime(2026, 12, 21, tzinfo=UTC))
    idx3 = root3 / gov.OriginalEvidenceStore.INDEX_NAME
    kept = idx3.read_text(encoding="utf-8").splitlines()
    idx3.write_text("\n".join([kept[0], kept[2]]) + "\n",
                    encoding="utf-8")
    with pytest.raises(ValueError):
        gov.OriginalEvidenceStore(root3)


def test_c02r2ar1_script_nodes_contract():
    from tests.test_quant2_d02bc02_r1_calendar import _script_text
    s = _script_text()
    assert "test_quant2_d02bc02_r2ar1_calendar.py" in s
    assert "exactly 187 required" in s
