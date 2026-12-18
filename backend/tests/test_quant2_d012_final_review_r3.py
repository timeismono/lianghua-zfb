"""D01.2-FINAL-REVIEW-R3: forged-object / guard-bypass tests.

Flag flipping (dataclasses.replace, direct construction, object.__setattr__
on the frozen SignalTiming) must not upgrade research timing into formal
timing. Genuine strict-evidence timings still pass. Copying a genuine
formal timing and mutating its dates is NOT prevented by the provenance
sentinel - that needs the A03 FormalOrderTiming/FormalSignalTiming type
precondition, recorded in D01.2-FINAL-ACCEPTANCE-REPORT-R3.md; no test
here claims otherwise.
"""
import dataclasses
from datetime import date, datetime, timezone

import pytest

from app.quant2.services import time_engine
from app.trading_rules import (SHANGHAI, FormalCalendarRequiredError,
                               OrderTiming, TradingCalendar,
                               assert_formal_timing, timing_for_submission)

UTC = timezone.utc
EVIDENCED = TradingCalendar(
    basis="pit_calendar:test", strict_evidence=True, status="OK",
    authority_level="OFFICIAL_VERIFIED",
    evidenced_open=frozenset({date(2026, 12, 17), date(2026, 12, 18),
                              date(2026, 12, 21), date(2026, 12, 22)}),
    evidenced_closed=frozenset({date(2026, 12, 19), date(2026, 12, 20)}))
TS = datetime(2026, 12, 17, 10, 0, tzinfo=SHANGHAI)


def test_replace_flag_flip_order_timing_rejected():
    research = timing_for_submission(TS)
    forged = dataclasses.replace(
        research, research_only=False, calendar_status="OK",
        calendar_basis="pit_calendar:forged")
    assert not forged.formal_use_allowed
    with pytest.raises(FormalCalendarRequiredError):
        assert_formal_timing(forged, "factor panel")


def test_direct_construction_order_timing_rejected():
    forged = OrderTiming(
        order_type="subscribe", submitted_at=TS,
        trade_date=date(2026, 12, 17), nav_date=date(2026, 12, 17),
        confirm_date=date(2026, 12, 18),
        calendar_basis="pit_calendar:forged", calendar_status="OK",
        research_only=False)
    with pytest.raises(FormalCalendarRequiredError):
        assert_formal_timing(forged, "label generation")


def test_replace_flag_flip_signal_timing_rejected():
    research = time_engine.signal_timing(
        datetime(2026, 12, 17, 6, 0, tzinfo=UTC),
        time_engine.BASIS_DISCLOSED_ON)
    forged = dataclasses.replace(
        research, research_only=False, execution_date_verified=True,
        formal_use_allowed=True, backtest_usable=True,
        calendar_status="OK", calendar_basis="pit_calendar:forged")
    with pytest.raises(FormalCalendarRequiredError):
        time_engine.assert_formal_signal_timing(forged, "training")


def test_setattr_bypass_frozen_signal_timing_rejected():
    research = time_engine.signal_timing(
        datetime(2026, 12, 17, 6, 0, tzinfo=UTC),
        time_engine.BASIS_DISCLOSED_ON)
    object.__setattr__(research, "research_only", False)
    object.__setattr__(research, "execution_date_verified", True)
    object.__setattr__(research, "formal_use_allowed", True)
    with pytest.raises(FormalCalendarRequiredError):
        time_engine.assert_formal_signal_timing(research, "backtest")


def test_genuine_evidenced_timings_still_pass():
    t = timing_for_submission(TS, calendar=EVIDENCED, formal=True)
    assert t.formal_use_allowed and assert_formal_timing(t) is t
    st = time_engine.signal_timing(
        datetime(2026, 12, 17, 6, 0, tzinfo=UTC),
        time_engine.BASIS_DISCLOSED_ON, calendar=EVIDENCED)
    assert time_engine.assert_formal_signal_timing(st) is st
