"""D01.2 HKEX half-day专项: session_type must constrain execution.

Normal day / half-day before close / after close / next trading day /
half-day + historical as_of / timezone conversion / strict 12:00 boundary.
HKEX half-day close = 12:00 Asia/Hong_Kong (morning session only).
"""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.quant2.services import calendar_service as cal
from app.trading_rules import (CalendarBlockedError, execution_for_signal,
                               timing_for_submission)

UTC = timezone.utc
HKT = ZoneInfo("Asia/Hong_Kong")
T0 = datetime(2025, 12, 20, 2, 0, tzinfo=UTC)
CUTOFF = datetime(2026, 6, 1, tzinfo=UTC)


def day(d, is_open, session=None):
    return cal.CalendarDayInput(
        trade_date=d, is_open=is_open,
        session_type=session or ("FULL" if is_open else "CLOSED"),
        day_type="TRADING" if is_open else "HOLIDAY")


def ingest_hk(db, days, fetched=T0, raw="hk", version="v1"):
    # R4-03 reviewed-announcement flow for formal HKEX evidence.
    ann = cal.submit_announcement(
        db, market="HKEX", announcement_id=f"HKEX-{version}-{raw}",
        source_url="https://www.hkex.com.hk/notice", document_content=raw,
        submitted_by="claude-dev-agent", observed_at=fetched)
    cal.review_announcement(db, announcement_pk=ann.id, decision="VERIFIED",
                            reviewer="owner", reviewer_authorized=True,
                            reviewed_at=fetched)
    r = cal.ingest_snapshot(
        db, market="HKEX", source="hkex_official_notice",
        source_tier="OFFICIAL", calendar_basis="hkex_official_basis",
        days=days, fetched_at=fetched, raw_payload=raw, version=version,
        quality_status="PASS", source_url="https://www.hkex.com.hk/notice",
        notice_no=ann.announcement_id, verified_announcement_pk=ann.id)
    db.commit()
    return r


def feb2026(db):
    # 02-13 Fri full, 02-16 Mon HALF_DAY, 02-17 Tue closed, 02-18/19 open.
    ingest_hk(db, [day(date(2026, 2, 13), True),
                   day(date(2026, 2, 14), False),
                   day(date(2026, 2, 15), False),
                   day(date(2026, 2, 16), True, session="HALF_DAY"),
                   day(date(2026, 2, 17), False),
                   day(date(2026, 2, 18), True),
                   day(date(2026, 2, 19), True),
                   day(date(2026, 2, 20), True)])
    return cal.build_trading_calendar(
        db, product="hk_stock", start=date(2026, 2, 13),
        end=date(2026, 2, 20), as_of_cutoff=CUTOFF)


def test_normal_day_full_session(db_session_factory):
    with db_session_factory() as db:
        calendar = feb2026(db)
        assert calendar.tz_name == "Asia/Hong_Kong"
        t = timing_for_submission(datetime(2026, 2, 13, 14, 0, tzinfo=HKT),
                                  calendar=calendar)
        assert t.trade_date == date(2026, 2, 13)
        assert t.session_type == "FULL"
        # D01.2 closure: HKEX full-day exchange close 16:00 HKT evidenced
        assert t.exchange_session_close.hour == 16
        assert t.product_execution_cutoff is None  # hk_stock: no fund cutoff
        assert t.confirm_date == date(2026, 2, 16)  # next trading (half) day


def test_half_day_before_close_executes_same_day(db_session_factory):
    with db_session_factory() as db:
        calendar = feb2026(db)
        t = timing_for_submission(datetime(2026, 2, 16, 11, 0, tzinfo=HKT),
                                  calendar=calendar)
        assert t.trade_date == date(2026, 2, 16)
        assert t.session_type == "HALF_DAY"
        assert t.effective_cutoff.hour == 12
        assert t.confirm_date == date(2026, 2, 18)


def test_half_day_after_close_rolls_to_next_trading_day(db_session_factory):
    with db_session_factory() as db:
        calendar = feb2026(db)
        # 13:00 HKT is before the 15:00 fund cutoff but AFTER half-day
        # close: session_type must constrain, not merely display.
        t = timing_for_submission(datetime(2026, 2, 16, 13, 0, tzinfo=HKT),
                                  calendar=calendar)
        assert t.trade_date == date(2026, 2, 18)
        assert t.confirm_date == date(2026, 2, 19)
        # Signal path enforces the same (no look-ahead into closed session).
        s = execution_for_signal(datetime(2026, 2, 16, 12, 30, tzinfo=HKT),
                                 calendar=calendar)
        assert s.trade_date == date(2026, 2, 18)


def test_half_day_strict_1200_boundary_ms(db_session_factory):
    with db_session_factory() as db:
        calendar = feb2026(db)
        before = timing_for_submission(
            datetime(2026, 2, 16, 11, 59, 59, 999000, tzinfo=HKT),
            calendar=calendar)
        at = timing_for_submission(
            datetime(2026, 2, 16, 12, 0, 0, 0, tzinfo=HKT),
            calendar=calendar)
        assert before.trade_date == date(2026, 2, 16)  # t < 12:00:00.000
        assert at.trade_date == date(2026, 2, 18)      # t >= close rolls


def test_half_day_timezone_conversion(db_session_factory):
    with db_session_factory() as db:
        calendar = feb2026(db)
        # 03:30Z = 11:30 HKT (before close); 04:30Z = 12:30 HKT (after).
        a = timing_for_submission(datetime(2026, 2, 16, 3, 30, tzinfo=UTC),
                                  calendar=calendar)
        b = timing_for_submission(datetime(2026, 2, 16, 4, 30, tzinfo=UTC),
                                  calendar=calendar)
        assert a.trade_date == date(2026, 2, 16)
        assert b.trade_date == date(2026, 2, 18)
        with pytest.raises(ValueError):
            timing_for_submission(datetime(2026, 2, 16, 11, 0),
                                  calendar=calendar)  # naive rejected


def test_half_day_with_historical_as_of(db_session_factory):
    with db_session_factory() as db:
        # Originally published FULL; revision (available later) says HALF_DAY.
        ingest_hk(db, [day(date(2026, 2, 16), True),
                       day(date(2026, 2, 17), True),
                       day(date(2026, 2, 18), True),
                       day(date(2026, 2, 19), True)], raw="orig")
        ingest_hk(db, [day(date(2026, 2, 16), True, session="HALF_DAY")],
                  fetched=T0 + timedelta(days=10), raw="rev", version="v2")
        hist = cal.build_trading_calendar(
            db, product="hk_stock", start=date(2026, 2, 16),
            end=date(2026, 2, 19), as_of_cutoff=T0 + timedelta(days=5))
        assert hist.session_type(date(2026, 2, 16)) == "FULL"
        t_hist = timing_for_submission(
            datetime(2026, 2, 16, 13, 0, tzinfo=HKT), calendar=hist)
        assert t_hist.trade_date == date(2026, 2, 16)  # revision invisible
        later = cal.build_trading_calendar(
            db, product="hk_stock", start=date(2026, 2, 16),
            end=date(2026, 2, 19), as_of_cutoff=T0 + timedelta(days=11))
        assert later.session_type(date(2026, 2, 16)) == "HALF_DAY"
        t_later = timing_for_submission(
            datetime(2026, 2, 16, 13, 0, tzinfo=HKT), calendar=later)
        assert t_later.trade_date == date(2026, 2, 17)


def test_half_day_unknown_close_blocks_not_guessed(db_session_factory):
    with db_session_factory() as db:
        # CN exchange half-day: close time not a known rule here -> BLOCKED
        # in strict mode rather than assuming 12:00 or 15:00.
        cal.ingest_snapshot(
            db, market="SSE", source="sse_official_notice",
            source_tier="OFFICIAL", calendar_basis="sse_basis",
            days=[day(date(2026, 2, 16), True, session="HALF_DAY"),
                  day(date(2026, 2, 17), True)],
            fetched_at=T0, raw_payload="sse-half", version="v1",
            quality_status="PASS")
        db.commit()
        calendar = cal.build_trading_calendar(
            db, product="etf_sse", start=date(2026, 2, 16),
            end=date(2026, 2, 17), as_of_cutoff=CUTOFF)
        with pytest.raises(CalendarBlockedError):
            timing_for_submission(datetime(2026, 2, 16, 10, 0, tzinfo=HKT),
                                  calendar=calendar)
