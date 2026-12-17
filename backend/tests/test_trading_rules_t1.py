"""T+1 unified trading rules (owner core business rule 2026-12-17).
Simulation only - no live trading. Dates: 2026-12-17 Thu, 18 Fri, 21 Mon."""
from datetime import date, datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.trading_rules import (SimulationLedger, TradingCalendar,
                               conversion_timing, execution_for_signal,
                               timing_for_submission)

SH = ZoneInfo("Asia/Shanghai")
D = Decimal


def ts(s):
    return datetime.fromisoformat(s).replace(tzinfo=SH)


def test_normal_t1_confirmation():
    t = timing_for_submission(ts("2026-12-17T10:00:00"))  # Thu before cutoff
    assert t.trade_date == date(2026, 12, 17)
    assert t.nav_date == date(2026, 12, 17)
    assert t.confirm_date == date(2026, 12, 18)  # T+1 trading day
    assert t.confirmed_at is None and t.settlement_status == "pending"
    assert t.available_at == date(2026, 12, 21)


def test_cutoff_1500_nav_date_difference():
    before = timing_for_submission(ts("2026-12-17T14:59:59"))
    at = timing_for_submission(ts("2026-12-17T15:00:00"))
    after = timing_for_submission(ts("2026-12-17T16:30:00"))
    assert before.nav_date == date(2026, 12, 17)
    assert at.nav_date == date(2026, 12, 18)     # at cutoff rolls to next day
    assert after.nav_date == date(2026, 12, 18)
    assert after.confirm_date == date(2026, 12, 21)
    # UTC input judged in Asia/Shanghai: 07:30 UTC = 15:30 Shanghai
    utc = timing_for_submission(datetime(2026, 12, 17, 7, 30, tzinfo=timezone.utc))
    assert utc.nav_date == date(2026, 12, 18)
    with pytest.raises(ValueError):
        timing_for_submission(datetime(2026, 12, 17, 10, 0))  # naive rejected


def test_friday_application_confirms_next_trading_day():
    fri = timing_for_submission(ts("2026-12-18T10:00:00"))  # Fri
    assert fri.trade_date == date(2026, 12, 18)
    assert fri.confirm_date == date(2026, 12, 21)  # Mon, weekend skipped
    sat = timing_for_submission(ts("2026-12-19T10:00:00"))
    assert sat.trade_date == date(2026, 12, 21)
    assert sat.confirm_date == date(2026, 12, 22)


def test_holiday_rollover_with_configured_calendar():
    # holiday set is caller-supplied evidence; default calendar labels basis
    cal = TradingCalendar(holidays=frozenset({date(2026, 12, 21)}),
                          basis="test_holiday_fixture")
    t = timing_for_submission(ts("2026-12-18T10:00:00"), calendar=cal)
    assert t.confirm_date == date(2026, 12, 22)  # Mon holiday -> Tue
    assert t.calendar_basis == "test_holiday_fixture"
    default = timing_for_submission(ts("2026-12-18T10:00:00"))
    assert default.calendar_basis == "weekday_only_holidays_not_configured"


def test_unconfirmed_not_in_formal_holdings_and_no_double_use():
    led = SimulationLedger(cash_cny=D("10000"))
    order = led.submit_subscribe("012650", D("6000"), ts("2026-12-17T10:00:00"),
                                 subscription_fee_rate=D("0.0015"))
    assert led.formal_shares.get("012650", D(0)) == 0       # pending != formal
    assert led.available_cash == D("4000")                   # cash reserved
    with pytest.raises(ValueError):
        led.submit_subscribe("012650", D("5000"), ts("2026-12-17T11:00:00"))
    # confirm before T+1 does nothing; on T+1 priced at nav_date NAV
    assert led.confirm_due(date(2026, 12, 17),
                           {("012650", date(2026, 12, 17)): D("2.0")}) == []
    done = led.confirm_due(date(2026, 12, 18),
                           {("012650", date(2026, 12, 17)): D("2.0")})
    assert len(done) == 1 and order.status == "confirmed"
    assert order.fee_cny == D("9.00")
    assert led.formal_shares["012650"] == D("2995.50")       # (6000-9)/2
    assert led.cash_cny == D("4000")
    # missing NAV of nav_date: stays pending, never priced with later NAV
    o2 = led.submit_subscribe("012650", D("1000"), ts("2026-12-18T10:00:00"))
    assert led.confirm_due(date(2026, 12, 21),
                           {("012650", date(2026, 12, 21)): D("2.1")}) == []
    assert o2.status == "pending"


def test_redemption_confirmation_vs_cash_arrival_separate():
    led = SimulationLedger(cash_cny=D("0"),
                           formal_shares={"012650": D("1000")})
    order = led.submit_redeem("012650", D("400"), ts("2026-12-17T10:00:00"),
                              cash_lag_trading_days=2)
    assert order.timing.confirm_date == date(2026, 12, 18)
    assert order.timing.cash_arrival_date == date(2026, 12, 22)  # +2 trading days
    assert led.formal_shares["012650"] == D("1000")  # frozen, not yet removed
    with pytest.raises(ValueError):  # frozen shares cannot be redeemed twice
        led.submit_redeem("012650", D("700"), ts("2026-12-17T11:00:00"))
    led.confirm_due(date(2026, 12, 18),
                    {("012650", date(2026, 12, 17)): D("2.0")},
                    redemption_fee_rate=D("0.005"))
    assert led.formal_shares["012650"] == D("600")   # removed at confirmation
    assert led.cash_cny == D("0")                    # cash NOT yet arrived
    assert led.settle_cash_due(date(2026, 12, 21)) == 0
    assert led.settle_cash_due(date(2026, 12, 22)) == D("796.00")  # 800-4 fee
    assert led.cash_cny == D("796.00")
    # unknown cash lag stays unknown, never assumed
    t = timing_for_submission(ts("2026-12-17T10:00:00"), "redeem")
    assert t.cash_arrival_date is None


def test_backtest_signal_no_lookahead():
    # signal from post-close T data (news 16:00 Thu) cannot take Thu NAV
    t = execution_for_signal(ts("2026-12-17T16:00:00"),
                             data_available_at=ts("2026-12-17T15:30:00"))
    assert t.nav_date == date(2026, 12, 18)
    assert t.confirm_date == date(2026, 12, 21)
    assert t.signal_created_at == ts("2026-12-17T16:00:00")
    # intraday signal before cutoff may take same-day (unknown-price) NAV
    t2 = execution_for_signal(ts("2026-12-17T10:00:00"),
                              data_available_at=ts("2026-12-17T09:00:00"))
    assert t2.nav_date == date(2026, 12, 17)
    # Friday evening signal -> Monday NAV, Tuesday confirmation
    t3 = execution_for_signal(ts("2026-12-18T20:00:00"))
    assert t3.nav_date == date(2026, 12, 21)
    assert t3.confirm_date == date(2026, 12, 22)


def test_conversion_legs_sequential():
    out, inn = conversion_timing(ts("2026-12-17T10:00:00"))
    assert out.order_type == "convert_out" and inn.order_type == "convert_in"
    assert out.confirm_date == date(2026, 12, 18)
    assert inn.trade_date == date(2026, 12, 18)   # in-leg after out confirmation
    assert inn.confirm_date == date(2026, 12, 21)
