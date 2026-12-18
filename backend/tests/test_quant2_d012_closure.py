"""D01.2 evidence closure: exchange_session_close vs
product_execution_cutoff separation + product boundaries.
15:00 fund cutoff is never the HKEX exchange close."""
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

import pytest

from app.quant2.services import calendar_service as cal
from app.trading_rules import CalendarBlockedError, timing_for_submission
from tests.test_quant2_d012_half_day import day, feb2026, ingest_hk, CUTOFF
from tests.test_quant2_d011_calendar import verified_ingest

HKT = ZoneInfo("Asia/Hong_Kong"); SH = ZoneInfo("Asia/Shanghai")


def test_hk_stock_bounded_by_exchange_close_not_fund_cutoff(db_session_factory):
    with db_session_factory() as db:
        calendar = feb2026(db)
        # 15:30 HKT full day: after 15:00 fund cutoff, before 16:00 close.
        t = timing_for_submission(datetime(2026, 2, 13, 15, 30, tzinfo=HKT),
                                  calendar=calendar)
        assert t.trade_date == date(2026, 2, 13)
        assert t.exchange_session_close == time(16, 0)
        assert t.product_execution_cutoff is None
        assert t.effective_cutoff == time(16, 0)
        at = timing_for_submission(datetime(2026, 2, 13, 16, 0, tzinfo=HKT),
                                   calendar=calendar)
        assert at.trade_date == date(2026, 2, 16)  # strict < close


def test_hk_fund_keeps_1500_product_cutoff_distinct_from_close(db_session_factory):
    with db_session_factory() as db:
        feb2026(db)
        calendar = cal.build_trading_calendar(
            db, product="hk_fund", start=date(2026, 2, 13),
            end=date(2026, 2, 20), as_of_cutoff=CUTOFF)
        t = timing_for_submission(datetime(2026, 2, 13, 15, 30, tzinfo=HKT),
                                  calendar=calendar)
        assert t.trade_date == date(2026, 2, 16)  # fund cutoff rolls
        assert t.exchange_session_close == time(12, 0)  # half-day close
        assert t.product_execution_cutoff == time(15, 0)
        assert t.effective_cutoff == time(12, 0)


def test_etf_sse_exchange_close_1500_distinct_from_fund_cutoff(db_session_factory):
    with db_session_factory() as db:
        verified_ingest(
            db, market="SSE", source="sse_official_notice",
            days=[day(date(2026, 2, 16), True), day(date(2026, 2, 17), True), day(date(2026, 2, 18), True), day(date(2026, 2, 19), True)],
            fetched=datetime(2025, 12, 20, tzinfo=timezone.utc),
            raw="sse", version="v1")
        calendar = cal.build_trading_calendar(
            db, product="etf_sse", start=date(2026, 2, 16),
            end=date(2026, 2, 19), as_of_cutoff=CUTOFF)
        assert calendar.product_execution_cutoff is None
        t = timing_for_submission(datetime(2026, 2, 16, 14, 0, tzinfo=SH),
                                  calendar=calendar)
        assert t.trade_date == date(2026, 2, 16)
        assert t.exchange_session_close == time(15, 0)  # exchange close
        assert t.product_execution_cutoff is None       # not a fund cutoff
        at = timing_for_submission(datetime(2026, 2, 16, 15, 0, tzinfo=SH),
                                   calendar=calendar)
        assert at.trade_date == date(2026, 2, 17)
