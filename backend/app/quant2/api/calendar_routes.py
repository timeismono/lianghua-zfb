"""D01 trading-calendar API under existing /api/v1 prefix:
GET  /api/v1/quant2/calendar/{market}?start&end&as_of   (PIT query)
GET  /api/v1/quant2/calendar/{market}/quality?start&end&as_of
POST /api/v1/quant2/calendar/sync/sina                  (AKShare, gated)
POST /api/v1/quant2/calendar/ingest/official-notice     (structured payload)
QUANT2_ENABLED=false (default) -> every route 404. Reads require login;
writes additionally require CSRF. as_of omitted = latest known calendar
(labelled mode=latest); as_of given = historical information set.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf
from app.config import settings
from app.database import get_db
from app.models import User

from ..providers.calendar_providers import (CalendarSourceBlocked,
                                            OfficialNoticeAdapter,
                                            SinaCalendarAdapter)
from ..services import calendar_service as cal


def require_quant2_enabled():
    if not settings.quant2_enabled:
        raise HTTPException(status_code=404, detail="Not found")


router = APIRouter(tags=["quant2-calendar"],
                   dependencies=[Depends(require_quant2_enabled)])


def _check_market(market: str) -> str:
    market = market.upper()
    if market not in cal.MARKETS:
        raise HTTPException(status_code=422,
                            detail=f"market must be one of {sorted(cal.MARKETS)}")
    return market


def _parse_as_of(as_of: str | None, market: str) -> tuple[datetime, str]:
    """Datetime as_of must carry tz; date-only = A02 cutoff 15:00 market tz."""
    if not as_of:
        return datetime.now(timezone.utc), "latest"
    try:
        return cal.parse_as_of(as_of, market=market)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


def _day_out(d: cal.PitDay) -> dict:
    return {
        "trade_date": d.trade_date.isoformat(), "status": d.status,
        "is_open": d.is_open, "session_type": d.session_type,
        "day_type": d.day_type, "holiday_name": d.holiday_name,
        "source": d.source, "version": d.version,
        "available_at": d.available_at.isoformat() if d.available_at else None,
        "available_at_basis": d.available_at_basis,
        "basis_level": d.basis_level, "calendar_basis": d.calendar_basis,
        "quality_status": d.quality_status,
        "authority_level": d.authority_level,
        "verification_status": d.verification_status,
        "formal_use_allowed": d.formal_use_allowed,
        "snapshot_id": d.snapshot_id, "version_row_id": d.version_row_id,
        "authority_admitted": d.authority_admitted,
        "admission_reasons": d.admission_reasons,
        "participating_sources": d.participating_sources,
        "disagreements": d.disagreements,
    }


@router.get("/quant2/calendar/{market}")
def get_calendar(market: str, start: date, end: date,
                 as_of: str | None = None,
                 max_basis_level: str = Query("B", pattern="^[ABCD]$"),
                 authoritative_only: bool = False,
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    market = _check_market(market)
    if end < start or (end - start).days > 3662:
        raise HTTPException(status_code=422, detail="invalid or oversized range")
    cutoff, mode = _parse_as_of(as_of, market)
    days = cal.pit_query(db, market=market, start=start, end=end,
                         as_of_cutoff=cutoff, max_basis_level=max_basis_level,
                         authoritative_only=authoritative_only)
    return {"market": market, "mode": mode,
            "as_of_cutoff": cutoff.isoformat(),
            "source_priority_version": cal.SOURCE_PRIORITY_VERSION,
            "days": [_day_out(d) for d in days]}


@router.get("/quant2/calendar/{market}/quality")
def get_quality(market: str, start: date, end: date,
                as_of: str | None = None,
                db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    market = _check_market(market)
    if end < start or (end - start).days > 3662:
        raise HTTPException(status_code=422, detail="invalid or oversized range")
    cutoff, mode = _parse_as_of(as_of, market)
    report = cal.quality_report(db, market=market, start=start, end=end,
                                as_of_cutoff=cutoff)
    report["mode"] = mode
    return report


class SinaSyncIn(BaseModel):
    market: str = "SSE"


@router.post("/quant2/calendar/sync/sina")
def sync_sina(body: SinaSyncIn, db: Session = Depends(get_db),
              user: User = Depends(get_current_user),
              csrf: None = Depends(require_csrf)):
    if not settings.akshare_enabled:
        raise HTTPException(status_code=409,
                            detail="AKSHARE_ENABLED=false; sync disabled")
    market = _check_market(body.market)
    try:
        fetch = SinaCalendarAdapter().fetch(market)
    except CalendarSourceBlocked as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    result = cal.ingest_snapshot(
        db, market=fetch.market, source=fetch.source,
        source_tier=fetch.source_tier, calendar_basis=fetch.calendar_basis,
        days=fetch.days, fetched_at=fetch.fetched_at,
        raw_payload=fetch.raw_payload, version=fetch.version,
        published_at=fetch.published_at, source_url=fetch.source_url,
        quality_status=fetch.quality_status, detail=fetch.detail,
        request_started_at=fetch.request_started_at,
        response_received_at=fetch.response_received_at,
        validated_at=fetch.validated_at)
    db.commit()
    return {"snapshot_id": result.snapshot_id, "inserted": result.inserted,
            "skipped_identical": result.skipped_identical,
            "quarantined": result.quarantined,
            "duplicate_snapshot": result.duplicate_snapshot,
            "authority_level": cal.AUTHORITY_THIRD_PARTY_UNVERIFIED,
            "formal_use_allowed": False}


@router.post("/quant2/calendar/ingest/official-notice")
def ingest_official_notice(payload: dict, db: Session = Depends(get_db),
                           user: User = Depends(get_current_user),
                           csrf: None = Depends(require_csrf)):
    """R4-03: an official-named payload is only a PENDING candidate.
    It enters the formal calendar only after a designated reviewer
    verifies the announcement evidence (review endpoint below)."""
    try:
        fetch = OfficialNoticeAdapter().parse(payload)
        _check_market(fetch.market)
        ann = cal.submit_announcement(
            db, market=fetch.market,
            announcement_id=payload.get("notice_no"),
            source_url=fetch.source_url,
            document_content=fetch.raw_payload,
            published_at=fetch.published_at, submitted_by=user.username,
            client_document_hash=payload.get("document_hash"))
    except (KeyError, ValueError) as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=f"invalid payload: {exc}")
    # R4.1: REJECTED evidence is isolated (never re-ingested, not even
    # as a research candidate); VERIFIED evidence ingests formally;
    # PENDING ingests as a linked candidate so a later REJECTED
    # decision isolates exactly these rows from every query layer.
    if ann.verification_status == "REJECTED":
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail="announcement was REJECTED; its data is isolated "
                   "and cannot enter the calendar")
    verified = ann.verification_status == "VERIFIED"
    try:
        result = cal.ingest_snapshot(
            db, market=fetch.market, source=fetch.source,
            source_tier=fetch.source_tier,
            calendar_basis=fetch.calendar_basis,
            days=fetch.days, fetched_at=fetch.fetched_at,
            raw_payload=fetch.raw_payload, version=fetch.version,
            published_at=fetch.published_at, source_url=fetch.source_url,
            quality_status="PASS" if verified else fetch.quality_status,
            detail=fetch.detail,
            notice_no=payload.get("notice_no"),
            request_started_at=fetch.request_started_at,
            response_received_at=fetch.response_received_at,
            validated_at=fetch.validated_at,
            verified_announcement_pk=ann.id if verified else None,
            announcement_pk=None if verified else ann.id)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc))
    _admitted, _reasons = cal.authority_admission(
        market=fetch.market, source_id=fetch.source,
        authority_level=(cal.AUTHORITY_OFFICIAL_VERIFIED if verified
                         else cal.AUTHORITY_UNKNOWN),
        verification_status=ann.verification_status, announcement=ann,
        available_at=ann.verified_at, basis_level="A",
        evidence_hash=ann.structured_payload_sha256)
    db.commit()
    return {"snapshot_id": result.snapshot_id, "inserted": result.inserted,
            "skipped_identical": result.skipped_identical,
            "quarantined": result.quarantined,
            "duplicate_snapshot": result.duplicate_snapshot,
            "announcement_pk": ann.id,
            "verification_status": ann.verification_status,
            "evidence_type": ann.evidence_type,
            "structured_payload_sha256": ann.structured_payload_sha256,
            "source_document_sha256": ann.source_document_sha256,
            "authority_level": (cal.AUTHORITY_OFFICIAL_VERIFIED
                                if _admitted else cal.AUTHORITY_UNKNOWN),
            "formal_use_allowed": _admitted,
            "admission_reasons": _reasons}


class ReviewIn(BaseModel):
    decision: str  # VERIFIED / REJECTED
    note: str | None = None


@router.post("/quant2/calendar/announcements/{announcement_pk}/review")
def review_announcement(announcement_pk: str, body: ReviewIn,
                        db: Session = Depends(get_db),
                        user: User = Depends(get_current_user),
                        csrf: None = Depends(require_csrf)):
    """Only usernames in CALENDAR_REVIEWER_USERNAMES may verify; the
    default empty list means nobody can (fail-closed). On VERIFIED the
    stored payload is ingested as OFFICIAL_VERIFIED with availability
    no earlier than the review decision."""
    reviewers = {u.strip() for u in
                 settings.calendar_reviewer_usernames.split(",") if u.strip()}
    try:
        ann = cal.review_announcement(
            db, announcement_pk=announcement_pk, decision=body.decision,
            reviewer=user.username,
            reviewer_authorized=user.username in reviewers,
            note=body.note)
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc))
    out = {"announcement_pk": ann.id,
           "verification_status": ann.verification_status,
           "evidence_type": ann.evidence_type,
           "structured_payload_sha256": ann.structured_payload_sha256,
           "source_document_sha256": ann.source_document_sha256,
           "verification_method": ann.verification_method,
           "verified_by": ann.verified_by,
           "verified_at": ann.verified_at.isoformat() if ann.verified_at else None,
           "formal_use_allowed": False}  # set below after ingest/admission
    if ann.verification_status == "VERIFIED":
        import json as _json
        payload = _json.loads(ann.document_content)
        fetch = OfficialNoticeAdapter().parse(
            payload, fetched_at=ann.verified_at)
        result = cal.ingest_snapshot(
            db, market=fetch.market, source=fetch.source,
            source_tier=fetch.source_tier,
            calendar_basis=fetch.calendar_basis, days=fetch.days,
            fetched_at=fetch.fetched_at, raw_payload=fetch.raw_payload,
            version=fetch.version, published_at=fetch.published_at,
            source_url=fetch.source_url, quality_status="PASS",
            detail=fetch.detail, notice_no=ann.announcement_id,
            verified_announcement_pk=ann.id)
        _admitted, _reasons = cal.authority_admission(
            market=fetch.market, source_id=fetch.source,
            authority_level=cal.AUTHORITY_OFFICIAL_VERIFIED,
            verification_status=ann.verification_status, announcement=ann,
            available_at=ann.verified_at, basis_level="A",
            evidence_hash=ann.structured_payload_sha256)
        out.update({"snapshot_id": result.snapshot_id,
                    "inserted": result.inserted,
                    "authority_level": (cal.AUTHORITY_OFFICIAL_VERIFIED
                                        if _admitted
                                        else cal.AUTHORITY_UNKNOWN),
                    "formal_use_allowed": _admitted,
                    "admission_reasons": _reasons})
    db.commit()
    return out


@router.get("/quant2/calendar/announcements/{announcement_pk}")
def get_announcement_audit(announcement_pk: str,
                           db: Session = Depends(get_db),
                           user: User = Depends(get_current_user)):
    """R4.1 reviewer-only audit entry: PENDING/REJECTED records are
    visible here explicitly labelled, never as valid calendar data.
    Ordinary users cannot read review-management information."""
    reviewers = {u.strip() for u in
                 settings.calendar_reviewer_usernames.split(",") if u.strip()}
    if user.username not in reviewers:
        raise HTTPException(
            status_code=403,
            detail="BLOCKED: announcement audit is reviewer-only")
    try:
        return cal.announcement_audit(db, announcement_pk=announcement_pk)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
