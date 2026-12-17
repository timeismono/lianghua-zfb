"""Unified T+1 OTC fund trading rules (owner core business rule, 2026-12-17).

THE single implementation every module (quant analysis, decisions, return
accounting, order management, backtests) must call. No module may
re-implement its own T+1 / cutoff / confirmation judgement.

Rules modelled (simulation / decision / accounting only - there is NO live
trading interface, and simulated results are never real trades):
- Submit on T; before the 15:00 Asia/Shanghai cutoff on a trading day the
  order takes that day's NAV (unknown-price principle: NAV is published
  after close), at/after cutoff or on a non-trading day it rolls to the
  next trading day's NAV.
- Confirmation on T+1 (next trading day after trade_date); formal shares
  change ONLY on confirmation. Unconfirmed orders are pending, never part
  of formal holdings.
- Redemption cash arrival is calculated separately from confirmation
  (fund-dependent lag, must be supplied - never assumed).
- Signal / news / market-data / NAV / submission / confirmation times are
  strictly separated. Data available after T's cutoff can never execute at
  T's NAV (no look-ahead): execution_for_signal enforces the next tradable
  slot.

Calendar honesty: no authoritative holiday feed is integrated yet. The
default calendar is Mon-Fri with calendar_basis labelled
'weekday_only_holidays_not_configured'; callers with real evidence inject
holidays (statutory/exchange closures) or derive trading days from actual
NAV disclosure dates via calendar_from_nav_dates(). Weekend makeup
workdays (调休) are NOT exchange trading days and are never added by
default.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")
CUTOFF = time(15, 0)  # OTC fund application cutoff, Asia/Shanghai

SETTLEMENT_RULE = ("T+1: submit T, NAV by 15:00 cutoff, confirm next trading "
                   "day, formal shares on confirmation only")


@dataclass(frozen=True)
class TradingCalendar:
    holidays: frozenset[date] = frozenset()
    extra_trading_days: frozenset[date] = frozenset()
    basis: str = "weekday_only_holidays_not_configured"

    def is_trading_day(self, d: date) -> bool:
        if d in self.extra_trading_days:
            return True
        return d.weekday() < 5 and d not in self.holidays

    def next_trading_day(self, d: date, *, inclusive: bool = False) -> date:
        cur = d if inclusive else d + timedelta(days=1)
        while not self.is_trading_day(cur):
            cur += timedelta(days=1)
        return cur

    def add_trading_days(self, d: date, n: int) -> date:
        cur = d
        for _ in range(n):
            cur = self.next_trading_day(cur)
        return cur


def calendar_from_nav_dates(nav_dates, holidays=()) -> TradingCalendar:
    """Evidence-based calendar: days with an actual NAV disclosure are
    trading days. Weekdays without disclosure in the observed range are
    treated as closures only inside that range via extra/holiday sets is
    NOT inferred (missing data != holiday); this only ADDS known trading
    days, basis labelled accordingly."""
    days = frozenset(nav_dates)
    return TradingCalendar(holidays=frozenset(holidays),
                           extra_trading_days=days,
                           basis="nav_disclosure_dates_plus_weekday")


DEFAULT_CALENDAR = TradingCalendar()


def _to_shanghai(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware; naive time "
                         "cannot be judged against the 15:00 cutoff")
    return ts.astimezone(SHANGHAI)


@dataclass
class OrderTiming:
    """All order times kept separate; nothing is backfilled."""
    order_type: str                     # subscribe / redeem / convert_out / convert_in
    submitted_at: datetime
    trade_date: date                    # application trading day (T)
    nav_date: date                      # NAV date applied (= trade_date, unknown price)
    confirm_date: date                  # T+1 trading day
    signal_created_at: datetime | None = None
    confirmed_at: datetime | None = None        # set only on confirmation
    available_at: date | None = None            # shares redeemable from (subscribe)
    cash_arrival_date: date | None = None       # redemption cash (separate!)
    settlement_status: str = "pending"          # pending/confirmed/cash_arrived
    settlement_rule: str = SETTLEMENT_RULE
    calendar_basis: str = DEFAULT_CALENDAR.basis


def timing_for_submission(submitted_at: datetime, order_type: str = "subscribe",
                          calendar: TradingCalendar = DEFAULT_CALENDAR,
                          signal_created_at: datetime | None = None,
                          cash_lag_trading_days: int | None = None,
                          redeemable_lag_trading_days: int = 1) -> OrderTiming:
    """T+1 timing for an application submitted at `submitted_at`.
    Redemption cash lag is fund-dependent: pass cash_lag_trading_days
    (trading days after confirm_date) or cash_arrival_date stays None
    (unknown - never assumed)."""
    local = _to_shanghai(submitted_at)
    d = local.date()
    if calendar.is_trading_day(d) and local.time() < CUTOFF:
        trade_date = d
    else:
        trade_date = calendar.next_trading_day(d)
    confirm_date = calendar.next_trading_day(trade_date)
    available_at = (calendar.add_trading_days(confirm_date, redeemable_lag_trading_days)
                    if order_type in ("subscribe", "convert_in") else None)
    cash_arrival = (calendar.add_trading_days(confirm_date, cash_lag_trading_days)
                    if order_type in ("redeem", "convert_out")
                    and cash_lag_trading_days is not None else None)
    return OrderTiming(order_type=order_type, submitted_at=submitted_at,
                       trade_date=trade_date, nav_date=trade_date,
                       confirm_date=confirm_date,
                       signal_created_at=signal_created_at,
                       available_at=available_at, cash_arrival_date=cash_arrival,
                       calendar_basis=calendar.basis)


def execution_for_signal(signal_created_at: datetime,
                         data_available_at: datetime | None = None,
                         order_type: str = "subscribe",
                         calendar: TradingCalendar = DEFAULT_CALENDAR,
                         **kw) -> OrderTiming:
    """Earliest honest execution for a signal. The order cannot be submitted
    before the signal exists nor before its input data was available, so
    post-close T data can never take T's NAV (no look-ahead). Backtests
    must execute through this, at the next tradable slot, T+1 confirmed."""
    submit = signal_created_at
    if data_available_at is not None and data_available_at > submit:
        submit = data_available_at
    return timing_for_submission(submit, order_type, calendar,
                                 signal_created_at=signal_created_at, **kw)


def conversion_timing(submitted_at: datetime,
                      calendar: TradingCalendar = DEFAULT_CALENDAR,
                      signal_created_at: datetime | None = None
                      ) -> tuple[OrderTiming, OrderTiming]:
    """Conversion = redeem leg then subscribe leg. The in-leg application
    is placed on the out-leg confirm date (before cutoff assumed by the
    transfer agency workflow; if that assumption does not hold for a
    platform, submit the in-leg later explicitly). Fees differ per leg and
    are applied by the ledger, not hidden here."""
    out = timing_for_submission(submitted_at, "convert_out", calendar,
                                signal_created_at=signal_created_at)
    in_submit = datetime.combine(out.confirm_date, time(10, 0), tzinfo=SHANGHAI)
    inn = timing_for_submission(in_submit, "convert_in", calendar,
                                signal_created_at=signal_created_at)
    return out, inn


# --------------------------------------------------------------------------
# Simulation ledger: cash reservation (no double-use), pending vs formal
# shares, fees, redemption receivable. Simulation only.
# --------------------------------------------------------------------------
@dataclass
class SimulatedOrder:
    timing: OrderTiming
    fund_code: str
    amount_cny: Decimal | None = None       # subscribe: cash amount
    shares: Decimal | None = None           # redeem: shares; subscribe: filled at confirm
    nav: Decimal | None = None              # NAV of nav_date, known only after close
    fee_cny: Decimal = Decimal("0")
    status: str = "pending"                 # pending/confirmed/cash_arrived/rejected


@dataclass
class SimulationLedger:
    """Formal holdings change only on confirmation. Cash submitted for a
    pending subscription is reserved and cannot be reused; redemption
    shares are frozen at submission, removed at confirmation, and cash is
    a receivable until cash_arrival_date."""
    cash_cny: Decimal = Decimal("0")
    formal_shares: dict[str, Decimal] = field(default_factory=dict)
    orders: list[SimulatedOrder] = field(default_factory=list)
    receivables: list[tuple[date, Decimal]] = field(default_factory=list)

    @property
    def reserved_cash(self) -> Decimal:
        return sum((o.amount_cny or Decimal(0)) for o in self.orders
                   if o.status == "pending" and o.timing.order_type
                   in ("subscribe", "convert_in"))

    @property
    def available_cash(self) -> Decimal:
        return self.cash_cny - self.reserved_cash

    def frozen_shares(self, fund_code: str) -> Decimal:
        return sum((o.shares or Decimal(0)) for o in self.orders
                   if o.status == "pending" and o.fund_code == fund_code
                   and o.timing.order_type in ("redeem", "convert_out"))

    def submit_subscribe(self, fund_code: str, amount_cny: Decimal,
                         submitted_at: datetime,
                         calendar: TradingCalendar = DEFAULT_CALENDAR,
                         signal_created_at: datetime | None = None,
                         subscription_fee_rate: Decimal = Decimal("0")
                         ) -> SimulatedOrder:
        if amount_cny <= 0:
            raise ValueError("amount must be positive")
        if amount_cny > self.available_cash:
            raise ValueError("insufficient available cash (pending orders "
                             "reserve cash; funds cannot be double-used)")
        timing = timing_for_submission(submitted_at, "subscribe", calendar,
                                       signal_created_at=signal_created_at)
        order = SimulatedOrder(timing=timing, fund_code=fund_code,
                               amount_cny=amount_cny,
                               fee_cny=(amount_cny * subscription_fee_rate).quantize(
                                   Decimal("0.01")))
        self.orders.append(order)
        return order

    def submit_redeem(self, fund_code: str, shares: Decimal,
                      submitted_at: datetime,
                      calendar: TradingCalendar = DEFAULT_CALENDAR,
                      signal_created_at: datetime | None = None,
                      cash_lag_trading_days: int | None = None) -> SimulatedOrder:
        held = self.formal_shares.get(fund_code, Decimal(0))
        if shares <= 0 or shares > held - self.frozen_shares(fund_code):
            raise ValueError("redeem shares exceed formal (confirmed, unfrozen) holdings")
        timing = timing_for_submission(
            submitted_at, "redeem", calendar,
            signal_created_at=signal_created_at,
            cash_lag_trading_days=cash_lag_trading_days)
        order = SimulatedOrder(timing=timing, fund_code=fund_code, shares=shares)
        self.orders.append(order)
        return order

    def confirm_due(self, as_of: date, nav_by_fund_date: dict[tuple[str, date], Decimal],
                    redemption_fee_rate: Decimal = Decimal("0")) -> list[SimulatedOrder]:
        """Confirm pending orders whose confirm_date <= as_of, priced at the
        NAV of nav_date (must be supplied - it is only known after that
        day's close; a missing NAV leaves the order pending, never priced
        with a later NAV)."""
        done = []
        for o in self.orders:
            if o.status != "pending" or o.timing.confirm_date > as_of:
                continue
            nav = nav_by_fund_date.get((o.fund_code, o.timing.nav_date))
            if nav is None:
                continue
            o.nav = nav
            o.timing.confirmed_at = datetime.combine(
                o.timing.confirm_date, time(9, 0), tzinfo=SHANGHAI)
            if o.timing.order_type in ("subscribe", "convert_in"):
                net = (o.amount_cny or Decimal(0)) - o.fee_cny
                o.shares = (net / nav).quantize(Decimal("0.01"))
                self.cash_cny -= o.amount_cny or Decimal(0)
                self.formal_shares[o.fund_code] = (
                    self.formal_shares.get(o.fund_code, Decimal(0)) + o.shares)
            else:  # redeem / convert_out
                gross = (o.shares or Decimal(0)) * nav
                o.fee_cny = (gross * redemption_fee_rate).quantize(Decimal("0.01"))
                self.formal_shares[o.fund_code] = (
                    self.formal_shares.get(o.fund_code, Decimal(0))
                    - (o.shares or Decimal(0)))
                if o.timing.cash_arrival_date is not None:
                    self.receivables.append(
                        (o.timing.cash_arrival_date, gross - o.fee_cny))
            o.status = "confirmed"
            o.timing.settlement_status = "confirmed"
            done.append(o)
        return done

    def settle_cash_due(self, as_of: date) -> Decimal:
        """Move arrived redemption cash into available cash (separate from
        confirmation). Returns amount settled."""
        arrived = sum((amt for d, amt in self.receivables if d <= as_of),
                      Decimal(0))
        self.receivables = [(d, a) for d, a in self.receivables if d > as_of]
        self.cash_cny += arrived
        return arrived
