"""C11 calendar announcement reviewer/submitter separation.

review_announcement must fail closed at the service layer: the
reviewer may never be the submitter (normalised identity, so case /
surrounding-whitespace variants cannot self-review), and a missing
or invalid submitted_by / reviewer blocks the review because
separation cannot be proven. Every block leaves the announcement
PENDING and writes no review row. Owner approved BSE admission
only; 0033 stays deferred -- this file changes no market/schema.
"""
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from app.models import (Quant2CalendarAnnouncement,
                        Quant2CalendarAnnouncementReview)
from app.quant2.services import calendar_service as cal

UTC = timezone.utc
T0 = datetime(2025, 12, 20, 2, 0, tzinfo=UTC)


def _submit(db, announcement_id, submitted_by):
    ann = cal.submit_announcement(
        db, market="BSE", announcement_id=announcement_id,
        source_url="https://www.bse.cn/notice",
        document_content=f"doc-{announcement_id}",
        submitted_by=submitted_by, observed_at=T0)
    db.commit()
    return ann.id


def _review(db, ann_pk, reviewer, decision="VERIFIED"):
    return cal.review_announcement(
        db, announcement_pk=ann_pk, decision=decision,
        reviewer=reviewer, reviewer_authorized=True, reviewed_at=T0)


def _assert_blocked_pending(db, ann_pk, reviewer, decision="VERIFIED"):
    with pytest.raises(PermissionError):
        _review(db, ann_pk, reviewer, decision=decision)
    db.rollback()
    ann = db.get(Quant2CalendarAnnouncement, ann_pk)
    assert ann.verification_status == "PENDING"
    assert ann.verified_by is None and ann.verified_at is None
    assert ann.reviewed_by is None and ann.reviewed_at is None
    assert db.scalar(select(func.count()).select_from(
        Quant2CalendarAnnouncementReview).where(
            Quant2CalendarAnnouncementReview.announcement_pk
            == ann_pk)) == 0


def test_c11_self_review_blocked_pending_no_review_row(
        db_session_factory):
    with db_session_factory() as db:
        ann_pk = _submit(db, "BSE-SELF", "owner")
        _assert_blocked_pending(db, ann_pk, "owner")
        # Self-rejection is self-review too.
        _assert_blocked_pending(db, ann_pk, "owner", decision="REJECTED")


def test_c11_case_and_whitespace_variants_blocked(db_session_factory):
    with db_session_factory() as db:
        ann_pk = _submit(db, "BSE-VARIANT-1", "claude-dev-agent")
        _assert_blocked_pending(db, ann_pk, " Claude-Dev-Agent ")
        ann_pk = _submit(db, "BSE-VARIANT-2", " Owner ")
        _assert_blocked_pending(db, ann_pk, "OWNER")


def test_c11_missing_or_invalid_submitted_by_blocked(
        db_session_factory):
    with db_session_factory() as db:
        for i, submitted_by in enumerate(
                (None, "", "   ", "bad id", "bad\x00id")):
            ann_pk = _submit(db, f"BSE-NOSUB-{i}", submitted_by)
            _assert_blocked_pending(db, ann_pk, "owner")


def test_c11_invalid_reviewer_blocked(db_session_factory):
    with db_session_factory() as db:
        ann_pk = _submit(db, "BSE-BADREV", "claude-dev-agent")
        for reviewer in (None, "", "   ", "bad id", "bad\x00id"):
            _assert_blocked_pending(db, ann_pk, reviewer)


def test_c11_distinct_reviewer_may_decide(db_session_factory):
    with db_session_factory() as db:
        ann_pk = _submit(db, "BSE-OK-VERIFY", "claude-dev-agent")
        ann = _review(db, ann_pk, "owner")
        db.commit()
        assert ann.verification_status == "VERIFIED"
        assert ann.reviewed_by == "owner"
        assert db.scalar(select(func.count()).select_from(
            Quant2CalendarAnnouncementReview).where(
                Quant2CalendarAnnouncementReview.announcement_pk
                == ann_pk)) == 1

        ann_pk = _submit(db, "BSE-OK-REJECT", "claude-dev-agent")
        ann = _review(db, ann_pk, "owner", decision="REJECTED")
        db.commit()
        assert ann.verification_status == "REJECTED"
        assert db.scalar(select(func.count()).select_from(
            Quant2CalendarAnnouncementReview).where(
                Quant2CalendarAnnouncementReview.announcement_pk
                == ann_pk)) == 1
