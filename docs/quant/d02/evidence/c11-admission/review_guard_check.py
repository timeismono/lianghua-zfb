"""Rehearsal-only guard check: unauthorized review must fail closed.

Attempts review with reviewer_authorized=False (empty
CALENDAR_REVIEWER_USERNAMES) on the rehearsal PENDING row and rolls
back. Never grants VERIFIED anywhere.
"""
import sys

sys.path.insert(0, "/app")
from sqlalchemy import select  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models import Quant2CalendarAnnouncement  # noqa: E402
from app.quant2.services import calendar_service as cal  # noqa: E402

db = SessionLocal()
try:
    ann = db.scalar(select(Quant2CalendarAnnouncement).where(
        Quant2CalendarAnnouncement.market == "BSE"))
    assert ann is not None and ann.verification_status == "PENDING", ann
    try:
        cal.review_announcement(
            db, announcement_pk=ann.id, decision="VERIFIED",
            reviewer="claude-dev-agent", reviewer_authorized=False)
    except PermissionError as exc:
        print("REVIEW_GUARD_OK unauthorized review blocked:", exc)
    else:
        raise SystemExit("REVIEW_GUARD_FAIL unauthorized review allowed")
    db.rollback()
    ann2 = db.get(Quant2CalendarAnnouncement, ann.id)
    assert ann2.verification_status == "PENDING"
    assert ann2.verified_by is None and ann2.verified_at is None
    assert ann2.source_document_sha256 is None
    print("REVIEW_GUARD_OK still PENDING, verified fields null, "
          "source_document_sha256 null")
finally:
    db.rollback()
    db.close()
