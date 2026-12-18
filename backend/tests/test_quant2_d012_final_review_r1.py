"""D01.2-FINAL-REVIEW-R1: news_impact date safety + bare-default guards.

Proves weekday-only (research-only) execution dates cannot enter formal
chains, formal entry points BLOCK without an evidence calendar, and
research compatibility is explicitly marked instead of silently upgraded.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.quant2.services import time_engine
from app.trading_rules import (DEFAULT_CALENDAR, SHANGHAI,
                               FormalCalendarRequiredError, SimulationLedger,
                               TradingCalendar, assert_formal_timing,
                               conversion_timing, execution_for_signal,
                               require_formal_calendar, timing_for_submission)

UTC = timezone.utc
EVIDENCED = TradingCalendar(
    basis="pit_calendar:test", strict_evidence=True, status="OK",
    authority_level="OFFICIAL_VERIFIED",
    evidenced_open=frozenset({date(2026, 12, 17), date(2026, 12, 18),
                              date(2026, 12, 21), date(2026, 12, 22)}),
    evidenced_closed=frozenset({date(2026, 12, 19), date(2026, 12, 20)}))


def test_weekday_signal_timing_is_research_only_not_backtest_usable():
    st = time_engine.signal_timing(datetime(2026, 12, 17, 6, 0, tzinfo=UTC),
                                   time_engine.BASIS_DISCLOSED_ON)
    assert st.execution_date == date(2026, 12, 17)  # research dating kept
    assert st.research_only and not st.execution_date_verified
    assert not st.formal_use_allowed and not st.backtest_usable
    assert st.calendar_status == "CONDITIONAL"
    assert "RESEARCH ONLY" in st.note
    with pytest.raises(FormalCalendarRequiredError):
        time_engine.assert_formal_signal_timing(st, "factor panel")


def test_evidenced_signal_timing_is_verified_and_formal():
    st = time_engine.signal_timing(datetime(2026, 12, 17, 6, 0, tzinfo=UTC),
                                   time_engine.BASIS_DISCLOSED_ON,
                                   calendar=EVIDENCED)
    assert st.execution_date_verified and st.formal_use_allowed
    assert st.backtest_usable and not st.research_only
    assert time_engine.assert_formal_signal_timing(st) is st


def test_usable_at_strict_less_than():
    t = datetime(2026, 12, 17, 6, 0, tzinfo=UTC)
    assert not time_engine.usable_at(t, t)               # equality = leakage
    assert time_engine.usable_at(t, t + timedelta(milliseconds=1))
    assert not time_engine.usable_at(None, t)


def test_bare_default_timing_marked_research_only():
    t = timing_for_submission(datetime(2026, 12, 17, 10, 0, tzinfo=SHANGHAI))
    assert t.research_only and not t.formal_use_allowed
    with pytest.raises(FormalCalendarRequiredError):
        assert_formal_timing(t, "label generation")


def test_formal_entry_points_block_on_bare_default():
    ts = datetime(2026, 12, 17, 10, 0, tzinfo=SHANGHAI)
    with pytest.raises(FormalCalendarRequiredError):
        timing_for_submission(ts, formal=True)
    with pytest.raises(FormalCalendarRequiredError):
        execution_for_signal(ts, formal=True)
    with pytest.raises(FormalCalendarRequiredError):
        conversion_timing(ts, formal=True)
    led = SimulationLedger(cash_cny=Decimal("10000"))
    with pytest.raises(FormalCalendarRequiredError):
        led.submit_subscribe("110011", Decimal("100"), ts, formal=True)
    assert led.orders == []  # nothing half-submitted
    with pytest.raises(FormalCalendarRequiredError):
        require_formal_calendar(DEFAULT_CALENDAR)


def test_formal_entry_points_accept_evidenced_calendar():
    ts = datetime(2026, 12, 17, 10, 0, tzinfo=SHANGHAI)
    t = timing_for_submission(ts, calendar=EVIDENCED, formal=True)
    assert not t.research_only and t.formal_use_allowed
    assert assert_formal_timing(t) is t
    out, inn = conversion_timing(ts, calendar=EVIDENCED, formal=True)
    assert out.formal_use_allowed and inn.formal_use_allowed
    led = SimulationLedger(cash_cny=Decimal("10000"))
    o = led.submit_subscribe("110011", Decimal("100"), ts,
                             calendar=EVIDENCED, formal=True)
    assert o.timing.formal_use_allowed


def test_research_ledger_still_works_but_marked():
    led = SimulationLedger(cash_cny=Decimal("10000"))
    o = led.submit_subscribe("110011", Decimal("100"),
                             datetime(2026, 12, 17, 10, 0, tzinfo=SHANGHAI))
    assert o.timing.research_only
