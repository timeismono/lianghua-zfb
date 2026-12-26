"""D02-B-C02-R2a-R1-P2.2 counterexamples (A-G).

Evidence Store field type safety and index replay
consistency: a legal API call must never poison its own
index. coverage_start/end are plain datetime.date (datetime
subclass rejected), notice_no is str|None, license_scope is
str ("" = unspecified, recorded verbatim), published_at /
claimed_first_observed_at are timezone-aware datetime|None.
Online put() and index replay share one validation contract;
illegal values are rejected before any file/index write with
the field named, leaving index and originals untouched.
Principal ids reject NUL/newline/control/format characters.
Formal research stays BLOCKED, store layer never admits,
Docker/business-DB NOT_RUN."""
import hashlib
from datetime import date, datetime, timedelta, timezone

import pytest

from app.quant2.services import calendar_governance_service as gov
from tests.test_quant2_d02bc02_r2a_calendar import (
    REVIEWER, SUBMITTER, _pinned_server_time)
from tests.test_quant2_d02bc02_r2ar1p2_calendar import (
    _put_event, _review_event, _write_index)

UTC = timezone.utc
T_PUT = datetime(2026, 12, 20, tzinfo=UTC)
T_REVIEW = datetime(2026, 12, 21, tzinfo=UTC)
SHA = hashlib.sha256(b"p22-crafted").hexdigest()


def _put22(store, data=b"p22-bytes", at=T_PUT, **kw):
    base = dict(
        evidence_type="ORIGINAL_DOCUMENT", market="BSE",
        institution="北京证券交易所",
        source_url="https://www.bse.cn/notice/2026.html",
        notice_no="北证公告〔2025〕58号",
        coverage_start=date(2026, 1, 1),
        coverage_end=date(2026, 12, 31),
        published_at=datetime(2025, 12, 22, tzinfo=UTC),
        claimed_first_observed_at=T_PUT,
        license_scope="official public notice, personal research",
        submitter_context=SUBMITTER)
    base.update(kw)
    with _pinned_server_time(at):
        return store.put(data, **base)


def _snapshot(root):
    index = root / gov.OriginalEvidenceStore.INDEX_NAME
    files = sorted(
        str(p.relative_to(root)) for p in root.rglob("*")
        if p.is_file() and p.name != ".writer.lock")
    return (index.read_bytes() if index.exists() else None,
            files)


def _assert_rejected(store, root, field, data, **kw):
    before = _snapshot(root)
    with pytest.raises(ValueError) as exc:
        _put22(store, data, **kw)
    assert field in str(exc.value), (field, exc.value)
    # No index growth, no original, no temp/orphan file.
    assert _snapshot(root) == before
    assert not list(root.rglob("*.tmp"))


def _assert_replay_rejected(tmp_path, name, field, **over):
    root = tmp_path / name
    _write_index(root, [_put_event(SHA, **over)])
    with pytest.raises(ValueError) as exc:
        gov.OriginalEvidenceStore(root)
    assert "evidence_index_quarantine" in str(exc.value), exc.value
    assert field in str(exc.value), (field, exc.value)


def test_c02r2ar1p22_a_coverage_date_type_contract(tmp_path):
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    rec, created = _put22(store, b"legal")
    assert created and type(rec.coverage_start) is date
    assert type(rec.coverage_end) is date
    bad = [datetime(2026, 1, 1, tzinfo=UTC),   # datetime subclass
           datetime(2026, 1, 1),               # naive datetime
           "2026-01-01", None, 20260101, 20260101.0, True,
           [2026, 1, 1], (2026, 1, 1), {"y": 2026}]
    for i, value in enumerate(bad):
        _assert_rejected(store, root, "coverage_start",
                         f"bad-start-{i}".encode(),
                         coverage_start=value)
        _assert_rejected(store, root, "coverage_end",
                         f"bad-end-{i}".encode(),
                         coverage_end=value)
    # Inverted range rejected, index untouched.
    _assert_rejected(store, root, "coverage",
                     b"inverted", coverage_start=date(2026, 12, 31),
                     coverage_end=date(2026, 1, 1))
    # Replay: identical contract. Datetime strings (the exact
    # pre-P2.2 self-poisoning payload), impossible calendar
    # dates, non-canonical and wrong-typed values quarantine.
    for i, value in enumerate((
            "2026-01-01T00:00:00+00:00", "2026-02-30",
            "2026-13-01", "20260101", "2026-1-1", "", None,
            20260101, 20260101.0, True, ["2026-01-01"],
            {"d": "2026-01-01"})):
        _assert_replay_rejected(
            tmp_path, f"replay-cov-{i}", "coverage_start",
            coverage_start=value)
    _assert_replay_rejected(
        tmp_path, "replay-inverted", "coverage",
        coverage_start="2026-12-31", coverage_end="2026-01-01")
    # Legal record still loads identically after all refusals.
    assert gov.OriginalEvidenceStore(root).get(
        rec.sha256) == rec


def test_c02r2ar1p22_b_notice_no_type_contract(tmp_path):
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    rec, _ = _put22(store, b"notice-str")
    assert rec.notice_no == "北证公告〔2025〕58号"
    rec_none, _ = _put22(store, b"notice-none", notice_no=None)
    assert rec_none.notice_no is None
    # "" is a recorded empty string, never silently None.
    rec_empty, _ = _put22(store, b"notice-empty", notice_no="")
    assert rec_empty.notice_no == ""
    for i, value in enumerate(
            (123, 1.5, True, ["x"], ("x",), {"n": "x"})):
        _assert_rejected(store, root, "notice_no",
                         f"bad-notice-{i}".encode(),
                         notice_no=value)
        _assert_replay_rejected(
            tmp_path, f"replay-notice-{i}", "notice_no",
            notice_no=value)
    again = gov.OriginalEvidenceStore(root)
    assert again.get(rec.sha256).notice_no == rec.notice_no
    assert again.get(rec_none.sha256).notice_no is None
    assert again.get(rec_empty.sha256).notice_no == ""


def test_c02r2ar1p22_c_license_scope_type_contract(tmp_path):
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    rec, _ = _put22(store, b"license-str")
    assert rec.license_scope.startswith("official public")
    # "" is the contract default: unspecified, verbatim.
    rec_empty, _ = _put22(store, b"license-empty",
                          license_scope="")
    assert rec_empty.license_scope == ""
    for i, value in enumerate(
            (123, 1.5, True, None, ["x"], ("x",), {"s": "x"})):
        _assert_rejected(store, root, "license_scope",
                         f"bad-license-{i}".encode(),
                         license_scope=value)
        _assert_replay_rejected(
            tmp_path, f"replay-license-{i}", "license_scope",
            license_scope=value)
    again = gov.OriginalEvidenceStore(root)
    assert again.get(rec.sha256).license_scope == \
        rec.license_scope
    assert again.get(rec_empty.sha256).license_scope == ""


def test_c02r2ar1p22_d_published_claimed_time_contract(tmp_path):
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    plus8 = timezone(timedelta(hours=8))
    # UTC and non-UTC timezone-aware values are legal; the
    # instant (not the wall-clock string) survives restart.
    rec, _ = _put22(
        store, b"tz-aware",
        published_at=datetime(2025, 12, 22, 8, tzinfo=plus8),
        claimed_first_observed_at=datetime(
            2026, 12, 20, 8, tzinfo=plus8))
    assert rec.published_at == datetime(2025, 12, 22, tzinfo=UTC)
    assert rec.claimed_first_observed_at == T_PUT
    # None means unknown, per contract, for both fields.
    rec_none, _ = _put22(store, b"times-none", published_at=None,
                         claimed_first_observed_at=None)
    assert rec_none.published_at is None
    assert rec_none.claimed_first_observed_at is None
    bad = [datetime(2025, 12, 22),          # naive datetime
           "",                              # empty string
           "2025-12-22T00:00:00+00:00",     # plain string
           "2025-12-22", 0, 1767225600, 1.5, True,
           ["2025-12-22"], ("2025-12-22",), {"t": "2025-12-22"}]
    for i, value in enumerate(bad):
        _assert_rejected(store, root, "published_at",
                         f"bad-pub-{i}".encode(),
                         published_at=value)
        _assert_rejected(store, root, "claimed_first_observed_at",
                         f"bad-claimed-{i}".encode(),
                         claimed_first_observed_at=value)
    # Replay: same semantics. In particular "" must quarantine,
    # never silently reload as None (pre-P2.2 _dt falsy bug).
    for i, value in enumerate(
            ("", "2025-12-22T00:00:00", "2025-12-22", "garbage",
             0, 1.5, True, ["x"], {"t": "x"})):
        _assert_replay_rejected(
            tmp_path, f"replay-pub-{i}", "published_at",
            published_at=value)
        _assert_replay_rejected(
            tmp_path, f"replay-claimed-{i}",
            "claimed_first_observed_at",
            claimed_first_observed_at=value)
    # Replay None stays None for both fields.
    root_none = tmp_path / "replay-none"
    _write_index(root_none, [_put_event(
        SHA, published_at=None, claimed_first_observed_at=None)])
    loaded = gov.OriginalEvidenceStore(root_none).get(SHA)
    assert loaded.published_at is None
    assert loaded.claimed_first_observed_at is None
    # Online records reload with identical instants/types.
    again = gov.OriginalEvidenceStore(root)
    got = again.get(rec.sha256)
    assert got == rec
    assert got.published_at == rec.published_at
    assert got.claimed_first_observed_at == \
        rec.claimed_first_observed_at
    assert again.get(rec_none.sha256) == rec_none


def test_c02r2ar1p22_e_restart_recovery_no_drift(tmp_path):
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    rec, created = _put22(store, b"restart-legal-bytes")
    assert created
    with _pinned_server_time(T_REVIEW):
        reviewed, review_created = store.review(
            rec.sha256, decision="VERIFIED",
            reviewer_context=REVIEWER)
    assert review_created
    # A second, still-pending record exercising the None/""
    # corners of the contract.
    pending, _ = _put22(store, b"restart-pending", notice_no=None,
                        published_at=None,
                        claimed_first_observed_at=None,
                        license_scope="")
    before_index, _files = _snapshot(root)
    before_verify = store.verify(rec.sha256)
    before_fields = {
        name: getattr(reviewed, name) for name in (
            "sha256", "evidence_type", "market", "institution",
            "source_url", "notice_no", "coverage_start",
            "coverage_end", "published_at", "first_observed_at",
            "review_status", "reviewed_by", "reviewed_at",
            "revision_of", "parser_version", "license_scope",
            "submitted_by", "claimed_first_observed_at",
            "time_proof_status")}
    assert reviewed.available_at == T_REVIEW
    assert hashlib.sha256(b"restart-legal-bytes").hexdigest() \
        == rec.sha256
    # Restart: reconstruct the store from disk only.
    reopened = gov.OriginalEvidenceStore(root)
    got = reopened.get(rec.sha256)
    assert got == reviewed
    for name, value in before_fields.items():
        assert getattr(got, name) == value, name
        assert type(getattr(got, name)) is type(value), name
    assert type(got.coverage_start) is date
    assert type(got.coverage_end) is date
    assert isinstance(got.published_at, datetime)
    assert got.published_at.tzinfo is not None
    assert got.review_status == "VERIFIED"
    assert got.available_at == T_REVIEW
    assert got.time_proof_status == "SERVER_OBSERVED"
    # No admission upgrade across restart, ever.
    after_verify = reopened.verify(rec.sha256)
    assert after_verify == before_verify
    assert after_verify["admissible"] is False
    assert after_verify["qualification"][
        "AUTHORITY_ADMITTED"] is False
    assert after_verify["qualification"][
        "FORMAL_RESEARCH_ELIGIBLE"] is False
    # Pending None/"" record also recovers exactly, unreviewed.
    got_pending = reopened.get(pending.sha256)
    assert got_pending == pending
    assert got_pending.notice_no is None
    assert got_pending.published_at is None
    assert got_pending.claimed_first_observed_at is None
    assert got_pending.license_scope == ""
    assert got_pending.review_status == "PENDING"
    assert got_pending.available_at is None
    # Reload itself writes nothing.
    assert _snapshot(root)[0] == before_index
    # A second restart is equally identical (no drift cycle).
    assert gov.OriginalEvidenceStore(root).get(
        rec.sha256) == reviewed


def test_c02r2ar1p22_f_illegal_put_isolation(tmp_path):
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    legal, _ = _put22(store, b"legal-first")
    illegal = [
        ("coverage_start", dict(
            coverage_start=datetime(2026, 1, 1, tzinfo=UTC))),
        ("coverage_end", dict(coverage_end="2026-12-31")),
        ("notice_no", dict(notice_no=123)),
        ("license_scope", dict(license_scope=None)),
        ("published_at", dict(published_at="")),
        ("claimed_first_observed_at", dict(
            claimed_first_observed_at="")),
        ("published_at", dict(
            published_at=datetime(2025, 12, 22))),
    ]
    for i, (field, kw) in enumerate(illegal):
        _assert_rejected(store, root, field,
                         f"illegal-{i}".encode(), **kw)
    # The legal record is intact and the store still works.
    assert store.verify(legal.sha256)["status"] == "INTACT"
    second, created = _put22(store, b"legal-second")
    assert created
    reopened = gov.OriginalEvidenceStore(root)
    assert reopened.get(legal.sha256) == legal
    assert reopened.get(second.sha256) == second
    assert reopened.recovery_report["orphan_originals"] == []


def test_c02r2ar1p22_g_principal_control_characters(tmp_path):
    bad_ids = ["a\x00b", "a\nb", "a\rb", "a\tb", "a\x01b",
               "a\x1fb", "a\x7fb", "a\x85b", "owner\n",
               "\towner", "a\u200bb", "\ufeffowner",
               "two words", "   ", "", 123, 1.5, True, None,
               ["owner"], ("owner",), {"id": "owner"}]
    for value in bad_ids:
        with pytest.raises(ValueError):
            gov.normalize_principal_id(value)
        with pytest.raises(ValueError):
            gov.AuthenticatedPrincipal(
                principal_id=value, authenticated=True,
                auth_method="session",
                roles=frozenset({gov.REVIEWER_ROLE}))
    # Normalisation itself is preserved.
    assert gov.normalize_principal_id("  Owner-1 ") == "owner-1"
    # Separation cannot be bypassed by case/space variants,
    # and a control-character variant cannot even be built.
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    rec, _ = _put22(store, b"separation")
    assert rec.submitted_by == "collector-1"
    for variant in ("collector-1 ", "COLLECTOR-1",
                    " Collector-1"):
        ctx = gov.AuthenticatedPrincipal(
            principal_id=variant, authenticated=True,
            auth_method="session",
            roles=frozenset({gov.REVIEWER_ROLE}))
        with _pinned_server_time(T_REVIEW):
            with pytest.raises(ValueError):
                store.review(rec.sha256, decision="VERIFIED",
                             reviewer_context=ctx)
    with _pinned_server_time(T_REVIEW):
        updated, created = store.review(
            rec.sha256, decision="VERIFIED",
            reviewer_context=REVIEWER)
    assert created and updated.reviewed_by == "owner"
    # Replay: control characters in submitted_by / reviewed_by
    # quarantine the load (normalised-form check).
    for i, over in enumerate((
            dict(submitted_by="collector\x00-1"),
            dict(submitted_by="collector\n-1"))):
        _assert_replay_rejected(
            tmp_path, f"replay-sub-{i}", "submitted_by", **over)
    root_bad_review = tmp_path / "replay-reviewer-ctl"
    _write_index(root_bad_review, [
        _put_event(SHA),
        _review_event(SHA, reviewed_by="own\x00er")])
    with pytest.raises(ValueError):
        gov.OriginalEvidenceStore(root_bad_review)


def test_c02r2ar1p22_script_nodes_contract():
    from tests.test_quant2_d02bc02_r1_calendar import _script_text
    s = _script_text()
    assert "test_quant2_d02bc02_r2ar1p22_calendar.py" in s
    assert "exactly 384 required" in s
    for name in (
            "test_c02r2ar1p22_a_coverage_date_type_contract",
            "test_c02r2ar1p22_b_notice_no_type_contract",
            "test_c02r2ar1p22_c_license_scope_type_contract",
            "test_c02r2ar1p22_d_published_claimed_time_contract",
            "test_c02r2ar1p22_e_restart_recovery_no_drift",
            "test_c02r2ar1p22_f_illegal_put_isolation",
            "test_c02r2ar1p22_g_principal_control_characters",
            "test_c02r2ar1p22_script_nodes_contract"):
        assert name in s, name
