"""D01.2-R4 Evidence Integrity & PIT Safety Repair tests.

R4-01 first-observation timing, R4-02 authority isolation,
R4-03 announcement review, R4-04 version-regression dedup.
Isolated test DB only.
"""
import hashlib
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from app.models import (Quant2CalendarAnnouncement,
                        Quant2CalendarAnnouncementReview,
                        Quant2CalendarSnapshot, Quant2TradingCalendar)
from app.quant2.providers.calendar_providers import SinaCalendarAdapter
from app.quant2.services import calendar_service as cal
from tests.test_quant2_d011_calendar import verified_ingest

UTC = timezone.utc
SH = ZoneInfo("Asia/Shanghai")
T0 = datetime(2025, 12, 20, 2, 0, tzinfo=UTC)
CUTOFF = datetime(2026, 6, 1, tzinfo=UTC)
D1 = date(2026, 1, 2)


def day(d=D1, is_open=True):
    return cal.CalendarDayInput(
        trade_date=d, is_open=is_open,
        session_type="FULL" if is_open else "CLOSED",
        day_type="TRADING" if is_open else "HOLIDAY")


def ingest(db, *, tier="THIRD_PARTY", source="akshare_sina_calendar",
           market="SSE", days=None, fetched=T0, raw="raw", version="v1",
           quality="WARNING", **kw):
    r = cal.ingest_snapshot(
        db, market=market, source=source, source_tier=tier,
        calendar_basis="basis", days=days or [day()], fetched_at=fetched,
        raw_payload=raw, version=version, quality_status=quality, **kw)
    db.commit()
    return r


# --- R4-01 timing -------------------------------------------------------

def test_r401_request_spanning_1500_not_available_before_response(
        db_session_factory):
    start = datetime(2026, 1, 2, 14, 59, 59, tzinfo=SH)
    received = datetime(2026, 1, 2, 15, 0, 2, tzinfo=SH)
    with db_session_factory() as db:
        ingest(db, fetched=start, request_started_at=start,
               response_received_at=received, validated_at=received)
        snap = db.scalar(select(Quant2CalendarSnapshot))
        assert snap.available_at.replace(tzinfo=UTC) == received.astimezone(UTC)
        assert snap.observed_at.replace(tzinfo=UTC) == received.astimezone(UTC)
        # PIT at 15:00 Shanghai: not yet visible (strict <).
        got = cal.pit_query(db, market="SSE", start=D1, end=D1,
                            as_of_cutoff=datetime(2026, 1, 2, 15, 0,
                                                  tzinfo=SH))[0]
        assert got.status == "MISSING"


def test_r401_sina_adapter_stamps_after_response():
    class FakeFrame:
        columns = ["trade_date"]
        def __getitem__(self, col):
            return ["2026-01-02", "2026-01-05"]
    class FakeAk:
        def calendar_trade_date_hist_sina(self):
            return FakeFrame()
    fetch = SinaCalendarAdapter(ak_module=FakeAk()).fetch("SSE")
    assert fetch.request_started_at <= fetch.response_received_at
    assert fetch.response_received_at <= fetch.validated_at
    assert fetch.fetched_at == fetch.validated_at


def test_r401_request_failure_no_record(db_session_factory):
    class BoomAk:
        def calendar_trade_date_hist_sina(self):
            raise RuntimeError("upstream down")
    with pytest.raises(RuntimeError):
        SinaCalendarAdapter(ak_module=BoomAk()).fetch("SSE")
    with db_session_factory() as db:
        assert db.scalar(select(func.count()).select_from(
            Quant2CalendarSnapshot)) == 0


def test_r401_parse_failure_no_record():
    class BadFrame:
        columns = ["trade_date"]
        def __getitem__(self, col):
            return ["not-a-date"]
    class FakeAk:
        def calendar_trade_date_hist_sina(self):
            return BadFrame()
    with pytest.raises(ValueError):
        SinaCalendarAdapter(ak_module=FakeAk()).fetch("SSE")


def test_r401_validation_failure_no_observation(db_session_factory):
    with db_session_factory() as db:
        with pytest.raises(ValueError):
            ingest(db, days=[day(), day()])  # duplicate trade_date
        db.rollback()
        assert db.scalar(select(func.count()).select_from(
            Quant2CalendarSnapshot)) == 0
        assert db.scalar(select(func.count()).select_from(
            Quant2TradingCalendar)) == 0


def test_r401_repeat_observation_preserves_first(db_session_factory):
    with db_session_factory() as db:
        ingest(db, raw="same")
        again = ingest(db, raw="same", fetched=T0 + timedelta(days=5),
                       version="v2")
        assert again.duplicate_snapshot is True
        snap = db.scalar(select(Quant2CalendarSnapshot))
        assert snap.observed_at.replace(tzinfo=UTC) == T0  # not overwritten
        # Same payload, new batch later: latest-dedup skip, first kept.
        third = ingest(db, raw="other-batch", fetched=T0 + timedelta(days=6),
                       version="v3")
        assert third.skipped_identical == 1 and third.inserted == 0
        got = cal.pit_query(db, market="SSE", start=D1, end=D1,
                            as_of_cutoff=CUTOFF)[0]
        assert got.available_at == T0


def test_r401_timezone_conversion_and_available_not_before_observed(
        db_session_factory):
    fetched_sh = datetime(2025, 12, 20, 10, 0, tzinfo=SH)  # = T0 UTC
    with db_session_factory() as db:
        ingest(db, fetched=fetched_sh)
        snap = db.scalar(select(Quant2CalendarSnapshot))
        assert snap.available_at.replace(tzinfo=UTC) == T0
        assert snap.available_at.replace(tzinfo=UTC) >= \
            snap.observed_at.replace(tzinfo=UTC)
        with pytest.raises(ValueError):
            ingest(db, raw="naive", fetched=datetime(2025, 12, 20, 2, 0))


# --- R4-02 authority ----------------------------------------------------

def test_r402_sina_warning_complete_not_formal(db_session_factory):
    with db_session_factory() as db:
        ingest(db, days=[day(date(2026, 1, d), True) for d in (2, 5, 6)])
        auth = cal.pit_query(db, market="SSE", start=D1, end=D1,
                             as_of_cutoff=CUTOFF, authoritative_only=True)[0]
        assert auth.status == "MISSING"
        shown = cal.pit_query(db, market="SSE", start=D1, end=D1,
                              as_of_cutoff=CUTOFF)[0]
        assert shown.status == "OK"  # candidate display allowed
        assert shown.authority_level == "THIRD_PARTY_UNVERIFIED"
        assert shown.formal_use_allowed is False
        calendar = cal.build_trading_calendar(
            db, product="etf_sse", start=D1, end=D1, as_of_cutoff=CUTOFF,
            authoritative_only=False)
        assert calendar.formal_use_allowed is False
        assert calendar.research_only is True
        assert calendar.status == "CONDITIONAL"


def test_r402_third_party_pass_cross_verified_still_not_formal(
        db_session_factory):
    with db_session_factory() as db:
        ingest(db, quality="PASS", cross_verified=True)
        shown = cal.pit_query(db, market="SSE", start=D1, end=D1,
                              as_of_cutoff=CUTOFF)[0]
        assert shown.authority_level == "THIRD_PARTY_VERIFIED"
        assert shown.formal_use_allowed is False
        auth = cal.pit_query(db, market="SSE", start=D1, end=D1,
                             as_of_cutoff=CUTOFF, authoritative_only=True)[0]
        assert auth.status == "MISSING"


def test_r402_unverified_mixed_with_official_not_upgraded(db_session_factory):
    with db_session_factory() as db:
        verified_ingest(db, market="SSE", source="sse_official_notice",
                        days=[day()], fetched=T0, version="v1", raw="off")
        ingest(db, days=[day(date(2026, 1, 5))], raw="sina2")
        calendar = cal.build_trading_calendar(
            db, product="etf_sse", start=D1, end=date(2026, 1, 5),
            as_of_cutoff=CUTOFF, authoritative_only=False)
        # One official date does not upgrade the third-party date.
        assert calendar.authority_level != "OFFICIAL_VERIFIED"
        assert calendar.formal_use_allowed is False


def test_r402_unknown_source_not_formal(db_session_factory):
    with db_session_factory() as db:
        ingest(db, tier="OFFICIAL", source="sse_official_notice",
               quality="PASS", raw="named-official")
        shown = cal.pit_query(db, market="SSE", start=D1, end=D1,
                              as_of_cutoff=CUTOFF)[0]
        assert shown.authority_level == "UNKNOWN"
        assert shown.verification_status == "PENDING"
        assert shown.quality_status == "WARNING"  # name alone never PASS
        assert shown.formal_use_allowed is False


def test_r402_official_verified_complete_formal_and_consistency(
        db_session_factory):
    with db_session_factory() as db:
        verified_ingest(db, market="SSE", source="sse_official_notice",
                        days=[day()], fetched=T0, version="v1", raw="off")
        auth = cal.pit_query(db, market="SSE", start=D1, end=D1,
                             as_of_cutoff=CUTOFF, authoritative_only=True)[0]
        assert auth.status == "OK" and auth.formal_use_allowed is True
        calendar = cal.build_trading_calendar(
            db, product="etf_sse", start=D1, end=D1, as_of_cutoff=CUTOFF)
        assert calendar.strict_evidence is True
        assert calendar.authority_level == "OFFICIAL_VERIFIED"
        assert calendar.formal_use_allowed is True
        assert calendar.research_only is False


# --- R4-03 announcement review ------------------------------------------

def submit(db, **over):
    kw = dict(market="SSE", announcement_id="SSE-2026-001",
              source_url="https://www.sse.com.cn/disclosure/notice",
              document_content="official-document",
              submitted_by="claude-dev-agent")
    kw.update(over)
    return cal.submit_announcement(db, **kw)


def test_r403_non_official_and_lookalike_and_http_and_userinfo(
        db_session_factory):
    with db_session_factory() as db:
        for url in ("https://example.com/notice",
                    "https://www.sse.com.cn.evil.com/notice",
                    "https://evil-sse.com.cn/notice",
                    "http://www.sse.com.cn/notice",
                    "https://www.sse.com.cn@evil.com/notice",
                    "https://user:pass@www.sse.com.cn/notice"):
            with pytest.raises(ValueError):
                submit(db, source_url=url)
            db.rollback()


def test_r403_missing_announcement_id_and_hash_mismatch(db_session_factory):
    with db_session_factory() as db:
        with pytest.raises(ValueError):
            submit(db, announcement_id="")
        with pytest.raises(ValueError):
            submit(db, client_document_hash="0" * 64)
        ann = submit(db, client_document_hash=hashlib.sha256(
            b"official-document").hexdigest())
        assert ann.document_hash == hashlib.sha256(
            b"official-document").hexdigest()  # server-computed
        assert ann.verification_status == "PENDING"


def test_r403_ordinary_user_cannot_review(db_session_factory):
    with db_session_factory() as db:
        ann = submit(db); db.commit()
        with pytest.raises(PermissionError):
            cal.review_announcement(db, announcement_pk=ann.id,
                                    decision="VERIFIED", reviewer="other",
                                    reviewer_authorized=False)
        db.rollback()
        assert db.get(Quant2CalendarAnnouncement,
                      ann.id).verification_status == "PENDING"


def test_r403_pending_cannot_enter_formal(db_session_factory):
    with db_session_factory() as db:
        ann = submit(db, document_content="raw")
        with pytest.raises(ValueError):
            ingest(db, tier="OFFICIAL", source="sse_official_notice",
                   raw="raw", verified_announcement_pk=ann.id)
        db.rollback()


def test_r403_review_pass_and_history_immutable(db_session_factory):
    with db_session_factory() as db:
        ann = submit(db, document_content="raw")
        cal.review_announcement(db, announcement_pk=ann.id,
                                decision="VERIFIED", reviewer="owner",
                                reviewer_authorized=True, reviewed_at=T0)
        db.commit()
        r = ingest(db, tier="OFFICIAL", source="sse_official_notice",
                   raw="raw", quality="PASS",
                   verified_announcement_pk=ann.id)
        assert r.inserted == 1
        got = cal.pit_query(db, market="SSE", start=D1, end=D1,
                            as_of_cutoff=CUTOFF, authoritative_only=True)[0]
        assert got.formal_use_allowed is True
        # Re-decision forbidden; review history append-only.
        with pytest.raises(ValueError):
            cal.review_announcement(db, announcement_pk=ann.id,
                                    decision="REJECTED", reviewer="owner",
                                    reviewer_authorized=True)
        db.rollback()
        assert db.scalar(select(func.count()).select_from(
            Quant2CalendarAnnouncementReview)) == 1
        # Same number, different content: conflict, never overwrite.
        with pytest.raises(ValueError):
            submit(db, document_content="tampered")


# --- R4-04 version regression -------------------------------------------

def test_r404_open_closed_open_three_versions_pit(db_session_factory):
    t1, t2, t3 = T0, T0 + timedelta(days=1), T0 + timedelta(days=2)
    with db_session_factory() as db:
        ingest(db, days=[day(is_open=True)], fetched=t1, raw="v1", version="v1")
        ingest(db, days=[day(is_open=False)], fetched=t2, raw="v2", version="v2")
        # V3 payload identical to V1: must NOT be deduped by full history.
        r3 = ingest(db, days=[day(is_open=True)], fetched=t3, raw="v3",
                    version="v3")
        assert r3.inserted == 1
        assert db.scalar(select(func.count()).select_from(
            Quant2TradingCalendar)) == 3
        def at(cutoff):
            return cal.pit_query(db, market="SSE", start=D1, end=D1,
                                 as_of_cutoff=cutoff)[0]
        assert at(t1 + timedelta(hours=1)).is_open is True
        assert at(t2 - timedelta(seconds=1)).is_open is True
        assert at(t2 + timedelta(hours=1)).is_open is False
        assert at(t3 - timedelta(seconds=1)).is_open is False
        assert at(t3 + timedelta(hours=1)).is_open is True
        # T3 does not rewrite history.
        assert at(t1 + timedelta(hours=1)).version == "v1"
        # Resubmitting current latest (V3 payload): idempotent skip.
        r4 = ingest(db, days=[day(is_open=True)],
                    fetched=t3 + timedelta(days=1), raw="v4", version="v4")
        assert r4.inserted == 0 and r4.skipped_identical == 1
        assert db.scalar(select(func.count()).select_from(
            Quant2TradingCalendar)) == 3


def test_r404_transaction_boundary_rollback_keeps_history(db_session_factory):
    with db_session_factory() as db:
        ingest(db, days=[day(is_open=True)], raw="v1", version="v1")
        # Second session writes a revision but rolls back: no partial
        # version, original history intact and still selected.
    with db_session_factory() as db2:
        cal.ingest_snapshot(
            db2, market="SSE", source="akshare_sina_calendar",
            source_tier="THIRD_PARTY", calendar_basis="basis",
            days=[day(is_open=False)], fetched_at=T0 + timedelta(days=1),
            raw_payload="v2", version="v2", quality_status="WARNING")
        db2.rollback()
    with db_session_factory() as db:
        assert db.scalar(select(func.count()).select_from(
            Quant2TradingCalendar)) == 1
        got = cal.pit_query(db, market="SSE", start=D1, end=D1,
                            as_of_cutoff=CUTOFF)[0]
        assert got.is_open is True and got.version == "v1"
        # Concurrent identical submissions in two sessions: unique
        # constraint + latest-dedup keep a single current version row
        # per payload state after both commit sequentially.
        ingest(db, days=[day(is_open=False)], fetched=T0 + timedelta(days=1),
               raw="v2", version="v2")
    with db_session_factory() as db:
        r = ingest(db, days=[day(is_open=False)],
                   fetched=T0 + timedelta(days=2), raw="v2b", version="v2b")
        assert r.skipped_identical == 1
        assert db.scalar(select(func.count()).select_from(
            Quant2TradingCalendar)) == 2


# --- R4.1 P0 snapshot chain dedup (A->B->A) ------------------------------

import json as _json
import threading


def _payload_bytes(is_open: bool) -> bytes:
    """Complete raw payload bytes (not a bare label string)."""
    return _json.dumps(
        {"market": "SSE", "source": "akshare_sina_calendar",
         "days": [{"trade_date": D1.isoformat(), "is_open": is_open,
                   "session_type": "FULL" if is_open else "CLOSED",
                   "day_type": "TRADING" if is_open else "HOLIDAY"}]},
        ensure_ascii=False, sort_keys=True).encode("utf-8")


def _days_from_payload(raw: bytes):
    doc = _json.loads(raw.decode("utf-8"))
    return [cal.CalendarDayInput(
        trade_date=date.fromisoformat(d["trade_date"]),
        is_open=d["is_open"], session_type=d["session_type"],
        day_type=d["day_type"]) for d in doc["days"]]


def test_r41_a_full_payload_a_b_a_restores_state(db_session_factory):
    raw_a, raw_b = _payload_bytes(True), _payload_bytes(False)
    t1, t2, t3 = T0, T0 + timedelta(days=1), T0 + timedelta(days=2)
    with db_session_factory() as db:
        r1 = ingest(db, days=_days_from_payload(raw_a), fetched=t1,
                    raw=raw_a.decode(), version="v1")
        r2 = ingest(db, days=_days_from_payload(raw_b), fetched=t2,
                    raw=raw_b.decode(), version="v2")
        # V3 raw bytes identical to V1: full-history hash dedup must
        # NOT skip it; current latest is B, so A is a new version.
        r3 = ingest(db, days=_days_from_payload(raw_a), fetched=t3,
                    raw=raw_a.decode(), version="v3")
        assert not r3.duplicate_snapshot and r3.inserted == 1
        snaps = db.scalars(select(Quant2CalendarSnapshot).order_by(
            Quant2CalendarSnapshot.observed_at)).all()
        assert len(snaps) == 3
        assert snaps[0].raw_payload_hash == snaps[2].raw_payload_hash
        assert snaps[1].raw_payload_hash != snaps[0].raw_payload_hash
        assert snaps[0].raw_payload_hash == hashlib.sha256(raw_a).hexdigest()
        assert snaps[2].observed_at.replace(tzinfo=UTC) == t3
        assert snaps[2].predecessor_key == snaps[1].id
        assert snaps[1].predecessor_key == snaps[0].id
        assert db.scalar(select(func.count()).select_from(
            Quant2TradingCalendar)) == 3
        def at(cutoff):
            return cal.pit_query(db, market="SSE", start=D1, end=D1,
                                 as_of_cutoff=cutoff)[0]
        assert at(t1 + timedelta(hours=1)).is_open is True
        assert at(t2 + timedelta(hours=1)).is_open is False
        assert at(t3 - timedelta(seconds=1)).is_open is False
        assert at(t3 + timedelta(hours=1)).is_open is True
        # History before T3 is not polluted by the restoration.
        assert at(t1 + timedelta(hours=1)).version == "v1"
        assert at(t2 + timedelta(hours=1)).version == "v2"


def test_r41_b_consecutive_identical_payload_idempotent(db_session_factory):
    raw = _payload_bytes(True)
    with db_session_factory() as db:
        ingest(db, days=_days_from_payload(raw), raw=raw.decode(),
               version="v1")
        again = ingest(db, days=_days_from_payload(raw),
                       fetched=T0 + timedelta(days=3), raw=raw.decode(),
                       version="v2")
        assert again.duplicate_snapshot is True
        assert db.scalar(select(func.count()).select_from(
            Quant2CalendarSnapshot)) == 1
        assert db.scalar(select(func.count()).select_from(
            Quant2TradingCalendar)) == 1


def test_r41_c_same_payload_different_authority_not_reused(
        db_session_factory):
    raw = _payload_bytes(True).decode()
    with db_session_factory() as db:
        ingest(db, days=[day()], raw=raw, version="v1",
               source="sse_official_notice")  # third-party tier, same chain
        ann = cal.submit_announcement(
            db, market="SSE", announcement_id="SSE-R41-C",
            source_url="https://www.sse.com.cn/notice",
            document_content=raw, submitted_by="claude-dev-agent", observed_at=T0)
        cal.review_announcement(db, announcement_pk=ann.id,
                                decision="VERIFIED", reviewer="owner",
                                reviewer_authorized=True, reviewed_at=T0)
        r = cal.ingest_snapshot(
            db, market="SSE", source="sse_official_notice",
            source_tier="OFFICIAL", calendar_basis="basis", days=[day()],
            fetched_at=T0 + timedelta(days=1), raw_payload=raw,
            version="v2", quality_status="PASS",
            verified_announcement_pk=ann.id)
        db.commit()
        assert not r.duplicate_snapshot and r.inserted == 1
        snaps = db.scalars(select(Quant2CalendarSnapshot)).all()
        assert len(snaps) == 2
        assert {s.authority_level for s in snaps} == {
            "THIRD_PARTY_UNVERIFIED", "OFFICIAL_VERIFIED"}


def test_r41_d_snapshot_and_rows_rollback_together(db_session_factory):
    with db_session_factory() as db:
        bad = day()
        bad.detail = {"unserializable": object()}
        with pytest.raises(Exception):
            cal.ingest_snapshot(
                db, market="SSE", source="akshare_sina_calendar",
                source_tier="THIRD_PARTY", calendar_basis="basis",
                days=[bad], fetched_at=T0, raw_payload="boom",
                version="v1", quality_status="WARNING")
        db.rollback()
        assert db.scalar(select(func.count()).select_from(
            Quant2CalendarSnapshot)) == 0
        assert db.scalar(select(func.count()).select_from(
            Quant2TradingCalendar)) == 0


# --- R4.1 evidence typing -------------------------------------------------

def test_r41_evidence_structured_vs_original(db_session_factory):
    content = _json.dumps({"market": "SSE", "year": 2026},
                          sort_keys=True)
    with db_session_factory() as db:
        ann = submit(db, document_content=content)
        db.commit()
        assert ann.evidence_type == "STRUCTURED_TRANSCRIPTION"
        assert ann.structured_payload_sha256 == \
            cal.structured_payload_sha256(content)
        # No original bytes: original-document hash stays NULL, never
        # inferred from URL or client hash.
        assert ann.source_document_sha256 is None
        assert ann.announcement_number == "SSE-2026-001"
        with pytest.raises(ValueError):
            submit(db, announcement_id="SSE-2026-002",
                   document_content=content,
                   evidence_type="ORIGINAL_DOCUMENT",
                   client_document_hash="a" * 64)
        db.rollback()
        pdf = b"%PDF-1.7 fake-but-real-bytes-for-hash"
        ann2 = submit(db, announcement_id="SSE-2026-003",
                      document_content=content,
                      evidence_type="ORIGINAL_DOCUMENT",
                      original_document_bytes=pdf)
        db.commit()
        assert ann2.source_document_sha256 == hashlib.sha256(pdf).hexdigest()
        assert ann2.source_document_sha256 != ann2.structured_payload_sha256
        cal.review_announcement(db, announcement_pk=ann.id,
                                decision="VERIFIED", reviewer="owner",
                                reviewer_authorized=True, reviewed_at=T0)
        db.commit()
        db.refresh(ann)
        # Manual transcription review is labelled as such, never as
        # byte-level original-document verification.
        assert ann.verification_method == \
            "MANUAL_STRUCTURED_TRANSCRIPTION_REVIEW"
        assert ann.reviewed_by == "owner"
        assert ann.source_document_sha256 is None


# --- R4.1 REJECTED isolation ----------------------------------------------

def test_r41_rejected_isolated_everywhere(db_session_factory):
    with db_session_factory() as db:
        ann = submit(db, document_content="raw")
        r = cal.ingest_snapshot(
            db, market="SSE", source="sse_official_notice",
            source_tier="OFFICIAL", calendar_basis="basis", days=[day()],
            fetched_at=T0, raw_payload="raw", version="v1",
            quality_status="WARNING", announcement_pk=ann.id)
        db.commit()
        # PENDING: research candidate visible, formal excluded.
        shown = cal.pit_query(db, market="SSE", start=D1, end=D1,
                              as_of_cutoff=CUTOFF)[0]
        assert shown.status == "OK" and shown.formal_use_allowed is False
        assert cal.pit_query(db, market="SSE", start=D1, end=D1,
                             as_of_cutoff=CUTOFF,
                             authoritative_only=True)[0].status == "MISSING"
        cal.review_announcement(db, announcement_pk=ann.id,
                                decision="REJECTED", reviewer="owner",
                                reviewer_authorized=True, reviewed_at=T0)
        db.commit()
        # REJECTED: no formal, no PIT, no research candidate.
        assert cal.pit_query(db, market="SSE", start=D1, end=D1,
                             as_of_cutoff=CUTOFF)[0].status == "MISSING"
        assert cal.pit_query(db, market="SSE", start=D1, end=D1,
                             as_of_cutoff=CUTOFF,
                             authoritative_only=True)[0].status == "MISSING"
        calendar = cal.build_trading_calendar(
            db, product="etf_sse", start=D1, end=D1, as_of_cutoff=CUTOFF,
            authoritative_only=False)
        assert calendar.formal_use_allowed is False
        assert D1 not in calendar.evidenced_open
        report = cal.quality_report(db, market="SSE", start=D1, end=D1,
                                    as_of_cutoff=CUTOFF)
        assert report["rejected_rows_excluded"] == 1
        assert report["missing_days"] == [D1.isoformat()]
        # Audit history remains traceable and labelled REJECTED.
        audit = cal.announcement_audit(db, announcement_pk=ann.id)
        assert audit["verification_status"] == "REJECTED"
        assert audit["formal_use_allowed"] is False
        assert [x["decision"] for x in audit["reviews"]] == ["REJECTED"]
        # Re-ingesting rejected evidence is refused outright.
        with pytest.raises(ValueError):
            cal.ingest_snapshot(
                db, market="SSE", source="sse_official_notice",
                source_tier="OFFICIAL", calendar_basis="basis",
                days=[day()], fetched_at=T0 + timedelta(days=1),
                raw_payload="raw", version="v2", announcement_pk=ann.id)
        db.rollback()


def test_r41_verified_enters_formal_and_audit_reviewer_only(
        db_session_factory, client, monkeypatch):
    from app.config import settings
    from tests.conftest import login
    with db_session_factory() as db:
        ann = submit(db, document_content="raw")
        cal.review_announcement(db, announcement_pk=ann.id,
                                decision="VERIFIED", reviewer="owner",
                                reviewer_authorized=True, reviewed_at=T0)
        cal.ingest_snapshot(
            db, market="SSE", source="sse_official_notice",
            source_tier="OFFICIAL", calendar_basis="basis", days=[day()],
            fetched_at=T0, raw_payload="raw", version="v1",
            quality_status="PASS", verified_announcement_pk=ann.id)
        db.commit()
        got = cal.pit_query(db, market="SSE", start=D1, end=D1,
                            as_of_cutoff=CUTOFF, authoritative_only=True)[0]
        assert got.status == "OK" and got.formal_use_allowed is True
        ann_pk = ann.id
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "calendar_reviewer_usernames", "someone")
    login(client)
    # Ordinary login cannot read review-management information.
    resp = client.get(f"/api/v1/quant2/calendar/announcements/{ann_pk}")
    assert resp.status_code == 403
    monkeypatch.setattr(settings, "calendar_reviewer_usernames", "owner")
    resp = client.get(f"/api/v1/quant2/calendar/announcements/{ann_pk}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["verification_status"] == "VERIFIED"
    assert body["evidence_type"] == "STRUCTURED_TRANSCRIPTION"
    assert body["source_document_sha256"] is None


# --- R4.1 real PostgreSQL concurrency (embedded PG, NOT Docker) -----------

@pytest.fixture(scope="module")
def pg_session_factory(tmp_path_factory):
    import os
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.database import Base
    # Owner-PC Docker acceptance sets R41_TEST_PG_URL to the isolated
    # compose PostgreSQL test database; locally an embedded pgserver
    # instance is used (real PG locking, NOT Docker evidence).
    external_url = os.environ.get("R41_TEST_PG_URL")
    server = None
    if external_url:
        engine = create_engine(external_url)
    else:
        pgserver = pytest.importorskip(
            "pgserver", reason="BLOCKED: embedded PostgreSQL "
                               "unavailable; SQLite must not "
                               "substitute for PG locking")
        server = pgserver.get_server(
            str(tmp_path_factory.mktemp("r41-pg")))
        engine = create_engine(server.get_uri().replace(
            "postgresql://", "postgresql+psycopg://", 1))
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False,
                           expire_on_commit=False)
    yield factory
    engine.dispose()
    if server is not None:
        server.cleanup()


@pytest.fixture()
def pg_clean(pg_session_factory):
    from sqlalchemy import delete
    with pg_session_factory() as db:
        for model in (Quant2CalendarAnnouncementReview,
                      Quant2TradingCalendar, Quant2CalendarSnapshot,
                      Quant2CalendarAnnouncement):
            db.execute(delete(model))
        db.commit()
    return pg_session_factory


def _concurrent_reviews(factory, ann_pk, decisions):
    barrier = threading.Barrier(len(decisions))
    outcomes = []
    def worker(decision, reviewer):
        with factory() as db:
            barrier.wait(timeout=30)
            try:
                cal.review_announcement(
                    db, announcement_pk=ann_pk, decision=decision,
                    reviewer=reviewer, reviewer_authorized=True,
                    reviewed_at=T0)
                db.commit()
                outcomes.append((decision, "ok"))
            except Exception as exc:  # loser: no partial record
                db.rollback()
                outcomes.append((decision, type(exc).__name__))
    threads = [threading.Thread(target=worker, args=d) for d in decisions]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert all(not t.is_alive() for t in threads)
    return outcomes


def test_r41_pg_concurrent_review_one_terminal(pg_clean):
    factory = pg_clean
    for label, decisions in (
            ("different users", [("VERIFIED", "alice"),
                                 ("REJECTED", "bob")]),
            ("same user", [("VERIFIED", "alice"), ("REJECTED", "alice")])):
        with factory() as db:
            ann = submit(db, announcement_id=f"PG-{label}",
                         document_content="raw")
            db.commit()
            ann_pk = ann.id
        outcomes = _concurrent_reviews(factory, ann_pk, decisions)
        assert sorted(o[1] for o in outcomes).count("ok") == 1, outcomes
        with factory() as db:
            ann = db.get(Quant2CalendarAnnouncement, ann_pk)
            reviews = db.scalars(select(
                Quant2CalendarAnnouncementReview).where(
                Quant2CalendarAnnouncementReview.announcement_pk
                == ann_pk)).all()
            assert ann.verification_status in ("VERIFIED", "REJECTED")
            assert len(reviews) == 1
            assert reviews[0].decision == ann.verification_status
            # Repeat submission after decision: refused, history intact.
            with pytest.raises(ValueError):
                cal.review_announcement(
                    db, announcement_pk=ann_pk, decision="VERIFIED",
                    reviewer="alice", reviewer_authorized=True)
            db.rollback()


def test_r41_pg_review_rollback_and_db_error_no_partial(pg_clean):
    factory = pg_clean
    with factory() as db:
        ann = submit(db, announcement_id="PG-ROLLBACK",
                     document_content="raw")
        db.commit()
        ann_pk = ann.id
    # Transaction interrupted (rollback after review): still PENDING.
    with factory() as db:
        cal.review_announcement(db, announcement_pk=ann_pk,
                                decision="VERIFIED", reviewer="alice",
                                reviewer_authorized=True)
        db.rollback()
    with factory() as db:
        assert db.get(Quant2CalendarAnnouncement,
                      ann_pk).verification_status == "PENDING"
        assert db.scalar(select(func.count()).select_from(
            Quant2CalendarAnnouncementReview)) == 0
        # Database error (note overflows varchar(500) on PG): rollback
        # leaves no partial decision or review record.
        with pytest.raises(Exception):
            cal.review_announcement(db, announcement_pk=ann_pk,
                                    decision="VERIFIED", reviewer="alice",
                                    reviewer_authorized=True,
                                    note="x" * 600)
        db.rollback()
        assert db.get(Quant2CalendarAnnouncement,
                      ann_pk).verification_status == "PENDING"
        assert db.scalar(select(func.count()).select_from(
            Quant2CalendarAnnouncementReview)) == 0
        # Clean retry then succeeds exactly once.
        cal.review_announcement(db, announcement_pk=ann_pk,
                                decision="REJECTED", reviewer="alice",
                                reviewer_authorized=True)
        db.commit()
        assert db.get(Quant2CalendarAnnouncement,
                      ann_pk).verification_status == "REJECTED"


def test_r41_pg_concurrent_identical_ingest_no_duplicate(pg_clean):
    factory = pg_clean
    raw = _payload_bytes(True).decode()
    barrier = threading.Barrier(2)
    outcomes = []
    def worker(version):
        with factory() as db:
            barrier.wait(timeout=30)
            try:
                r = cal.ingest_snapshot(
                    db, market="SSE", source="akshare_sina_calendar",
                    source_tier="THIRD_PARTY", calendar_basis="basis",
                    days=[day()], fetched_at=T0, raw_payload=raw,
                    version=version, quality_status="WARNING")
                db.commit()
                outcomes.append(("ok", r.duplicate_snapshot, r.inserted))
            except Exception as exc:
                db.rollback()
                outcomes.append(("err", type(exc).__name__, 0))
    threads = [threading.Thread(target=worker, args=(v,))
               for v in ("v1", "v1b")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert all(not t.is_alive() for t in threads)
    assert [o[0] for o in outcomes] == ["ok", "ok"], outcomes
    assert sum(o[2] for o in outcomes) == 1, outcomes
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(
            Quant2CalendarSnapshot)) == 1
        assert db.scalar(select(func.count()).select_from(
            Quant2TradingCalendar)) == 1


def test_r41_pg_concurrent_different_payloads_linear_chain(pg_clean):
    factory = pg_clean
    barrier = threading.Barrier(2)
    outcomes = []
    def worker(is_open, version):
        raw = _payload_bytes(is_open).decode()
        with factory() as db:
            barrier.wait(timeout=30)
            try:
                r = cal.ingest_snapshot(
                    db, market="SSE", source="akshare_sina_calendar",
                    source_tier="THIRD_PARTY", calendar_basis="basis",
                    days=[day(is_open=is_open)], fetched_at=T0,
                    raw_payload=raw, version=version,
                    quality_status="WARNING")
                db.commit()
                outcomes.append(("ok", r.inserted))
            except Exception as exc:
                db.rollback()
                outcomes.append(("err", type(exc).__name__))
    threads = [threading.Thread(target=worker, args=(True, "vA")),
               threading.Thread(target=worker, args=(False, "vB"))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert all(o[0] == "ok" for o in outcomes), outcomes
    with factory() as db:
        snaps = db.scalars(select(Quant2CalendarSnapshot)).all()
        assert len(snaps) == 2
        # Linear chain: exactly one genesis, one successor.
        assert sum(1 for s in snaps
                   if s.predecessor_key.startswith("GENESIS|")) == 1
        assert len({s.predecessor_key for s in snaps}) == 2
        assert db.scalar(select(func.count()).select_from(
            Quant2TradingCalendar)) == 2
