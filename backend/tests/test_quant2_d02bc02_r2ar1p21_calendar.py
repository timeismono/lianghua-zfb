"""D02-B-C02-R2a-R1-P2.1 counterexamples.

REVIEW replay must strictly validate auth_method: missing /
None / wrong type / untrusted values quarantine the index load
(fail-closed), so a legacy or hand-written review without
trusted authentication proof never acquires reviewed status or
PIT availability on restart. Existing replay semantics
(separation, decision whitelist, time order, official binding,
revision predecessor, duplicate idempotence, illegal
transitions) must not weaken. Docker/business-DB NOT_RUN;
formal research stays BLOCKED."""
import hashlib
from datetime import datetime, timezone

import pytest

from app.quant2.services import calendar_governance_service as gov
from tests.test_quant2_d02bc02_r2ar1p2_calendar import (
    _put_event, _review_event, _write_index)

UTC = timezone.utc
SHA = hashlib.sha256(b"p21-crafted").hexdigest()


def test_c02r2ar1p21_review_auth_method_strict_replay(tmp_path):
    missing = _review_event(SHA)
    del missing["auth_method"]
    bad_reviews = [
        missing,                                        # absent
        _review_event(SHA, auth_method=None),           # None
        _review_event(SHA, auth_method=123),            # int
        _review_event(SHA, auth_method=True),           # bool
        _review_event(SHA, auth_method=["session"]),    # list
        _review_event(SHA, auth_method={"m": "session"}),
        _review_event(SHA, auth_method=""),             # blank
        _review_event(SHA, auth_method="password"),     # untrusted
        _review_event(SHA, auth_method=" session"),     # padded
        _review_event(SHA, auth_method="SESSION"),      # case
    ]
    for i, review in enumerate(bad_reviews):
        root = tmp_path / f"bad{i}"
        _write_index(root, [_put_event(SHA), review])
        with pytest.raises(ValueError) as exc:
            gov.OriginalEvidenceStore(root)
        assert "review_auth_method_missing_or_untrusted" \
            in str(exc.value), (i, exc.value)
    # Every trusted method replays; duplicate identical REVIEW
    # stays idempotent and semantics survive restart.
    for i, method in enumerate(gov.TRUSTED_AUTH_METHODS):
        root = tmp_path / f"good{i}"
        review = _review_event(SHA, auth_method=method)
        _write_index(root, [_put_event(SHA), review, review])
        store = gov.OriginalEvidenceStore(root)
        rec = store.get(SHA)
        assert rec.review_status == "VERIFIED"
        assert rec.available_at == datetime(
            2026, 12, 21, tzinfo=UTC)
        assert gov.OriginalEvidenceStore(root).get(SHA) == rec
        # Store layer still never grants admission.
        v = store.verify(SHA)
        assert v["admissible"] is False
        assert v["qualification"]["AUTHORITY_ADMITTED"] is False
        assert v["qualification"][
            "FORMAL_RESEARCH_ELIGIBLE"] is False


def test_c02r2ar1p21_legacy_review_without_auth_not_upgraded(
        tmp_path):
    legacy_put = _put_event(SHA)
    del legacy_put["claimed_first_observed_at"]
    del legacy_put["time_proof_status"]
    # Legacy PUT + REVIEW with no auth proof: refuse the load
    # rather than upgrading the historical review.
    review = _review_event(SHA)
    del review["auth_method"]
    root = tmp_path / "legacy-no-auth"
    _write_index(root, [legacy_put, review])
    with pytest.raises(ValueError):
        gov.OriginalEvidenceStore(root)
    # Legacy PUT + trusted-auth REVIEW loads quarantined from
    # PIT availability: LEGACY_UNPROVEN, no available_at, never
    # admissible, identical after restart.
    root2 = tmp_path / "legacy-auth"
    _write_index(root2, [legacy_put, _review_event(SHA)])
    store = gov.OriginalEvidenceStore(root2)
    rec = store.get(SHA)
    assert rec.time_proof_status == "LEGACY_UNPROVEN"
    assert rec.available_at is None
    assert rec.available_before(
        datetime(2030, 1, 1, tzinfo=UTC)) is False
    assert store.verify(SHA)["admissible"] is False
    assert gov.OriginalEvidenceStore(root2).get(SHA) == rec


def test_c02r2ar1p21_replay_semantics_not_weakened(tmp_path):
    pred_sha = hashlib.sha256(b"p21-pred").hexdigest()
    bad_cases = [
        # Reviewer/submitter separation (normalised variant).
        [_put_event(SHA),
         _review_event(SHA, reviewed_by="COLLECTOR-1")],
        # Decision outside the whitelist.
        [_put_event(SHA), _review_event(SHA, decision="PENDING")],
        # Review before trusted first observation.
        [_put_event(SHA), _review_event(
            SHA, reviewed_at="2020-01-02T00:00:00+00:00")],
        # Official type on a non-official domain.
        [_put_event(SHA,
                    source_url="https://evil.example.com/x.pdf")],
        # Revision predecessor in a different market.
        [_put_event(pred_sha),
         _put_event(SHA, market="SSE",
                    institution="上海证券交易所",
                    source_url="https://www.sse.com.cn/x.html",
                    revision_of=pred_sha)],
        # Revision predecessor missing entirely.
        [_put_event(SHA, revision_of="f" * 64)],
        # Illegal transition: second, conflicting decision.
        [_put_event(SHA), _review_event(SHA),
         _review_event(SHA, decision="REJECTED",
                       reviewed_by="other-owner")],
        # Review without a known submitter.
        [_put_event(SHA, submitted_by=None), _review_event(SHA)],
    ]
    for i, events in enumerate(bad_cases):
        root = tmp_path / f"sem{i}"
        _write_index(root, events)
        with pytest.raises(ValueError):
            gov.OriginalEvidenceStore(root)
    # Duplicate identical PUT + REVIEW remains idempotent.
    root = tmp_path / "idem"
    _write_index(root, [_put_event(SHA), _review_event(SHA),
                        _put_event(SHA), _review_event(SHA)])
    rec = gov.OriginalEvidenceStore(root).get(SHA)
    assert rec.review_status == "VERIFIED"
    assert gov.OriginalEvidenceStore(root).get(SHA) == rec


def test_c02r2ar1p21_script_nodes_contract():
    from tests.test_quant2_d02bc02_r1_calendar import _script_text
    s = _script_text()
    assert "test_quant2_d02bc02_r2ar1p21_calendar.py" in s
    assert "exactly 209 required" in s
    for name in (
            "test_c02r2ar1p21_review_auth_method_strict_replay",
            "test_c02r2ar1p21_legacy_review_without_auth_"
            "not_upgraded",
            "test_c02r2ar1p21_replay_semantics_not_weakened",
            "test_c02r2ar1p21_script_nodes_contract"):
        assert name in s, name
