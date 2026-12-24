"""S09 simulated holdings ledger (product layer, default off).

Physically isolated: only sim_accounts / sim_orders are read or
written; real holdings/ledger tables are never touched. All T+1
timing comes from app.trading_rules (the single rule layer):
15:00 Asia/Shanghai cutoff, T+1 confirmation, unconfirmed orders
never enter formal simulated holdings, pending subscriptions
reserve cash (no double-use), redemption shares freeze at
submission, redemption cash is a receivable until its separately
calculated arrival date (unknown lag stays None, never assumed),
fees deducted. Confirmation requires the NAV of nav_date; a
missing NAV leaves the order pending (never priced with a later
NAV). Simulated results are never real trades.
"""
from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import SimAccount, SimOrder
from app.trading_rules import (DEFAULT_CALENDAR, SHANGHAI, TradingCalendar,
                               timing_for_submission)

CENT = Decimal("0.01")
ZERO = Decimal("0")


class SimDisabledError(RuntimeError):
    status = "DISABLED"


class SimAccountNotFoundError(LookupError):
    """Account missing OR owned by another user: indistinguishable
    by design so existence never leaks across users."""


def _require_enabled(enabled: bool | None) -> None:
    if enabled is None:
        enabled = settings.quant2_sim_enabled
    if not enabled:
        raise SimDisabledError(
            "S09 simulated ledger disabled (quant2_sim_enabled=false)")


def create_account(db: Session, *, owner_user_id: str, name: str,
                   initial_cash_cny: Decimal,
                   enabled: bool | None = None) -> SimAccount:
    _require_enabled(enabled)
    if not owner_user_id or not owner_user_id.strip():
        raise ValueError("owner_user_id required")
    if not name.strip() or initial_cash_cny <= 0:
        raise ValueError("name non-empty and initial cash positive required")
    acct = SimAccount(owner_user_id=owner_user_id.strip(),
                      name=name.strip(),
                      initial_cash_cny=Decimal(initial_cash_cny))
    db.add(acct)
    db.flush()
    return acct


def _orders(db: Session, account_id: str) -> list[SimOrder]:
    return list(db.scalars(select(SimOrder).where(
        SimOrder.account_id == account_id).order_by(SimOrder.submitted_at)))


def _account(db: Session, account_id: str,
             owner_user_id: str) -> SimAccount:
    acct = db.get(SimAccount, account_id)
    if acct is None or acct.owner_user_id != owner_user_id:
        raise SimAccountNotFoundError("sim account not found")
    return acct


def cash_state(db: Session, account_id: str, *,
               owner_user_id: str) -> dict:
    """Cash derived from orders: confirmed subscriptions deduct,
    arrived redemption cash adds, pending subscriptions reserve."""
    acct = _account(db, account_id, owner_user_id)
    cash = Decimal(acct.initial_cash_cny)
    reserved = ZERO
    receivable = ZERO
    for o in _orders(db, account_id):
        if o.order_type == "subscribe":
            if o.status == "pending":
                reserved += Decimal(o.amount_cny)
            else:
                cash -= Decimal(o.amount_cny)
        else:
            net = (Decimal(o.shares) * Decimal(o.nav) - Decimal(o.fee_cny)
                   if o.nav is not None else ZERO)
            if o.status == "cash_arrived":
                cash += net
            elif o.status == "confirmed":
                receivable += net
    return {"cash_cny": cash, "reserved_cny": reserved,
            "available_cny": cash - reserved,
            "receivable_cny": receivable}


def positions(db: Session, account_id: str, *,
              owner_user_id: str) -> dict[str, Decimal]:
    """Formal simulated holdings: confirmed orders only."""
    _account(db, account_id, owner_user_id)
    pos: dict[str, Decimal] = {}
    for o in _orders(db, account_id):
        if o.status == "pending":
            continue
        delta = Decimal(o.shares)
        if o.order_type == "redeem":
            delta = -delta
        pos[o.fund_code] = pos.get(o.fund_code, ZERO) + delta
    return {k: v for k, v in pos.items() if v != 0}


def frozen_shares(db: Session, account_id: str, fund_code: str, *,
                  owner_user_id: str) -> Decimal:
    _account(db, account_id, owner_user_id)
    return sum((Decimal(o.shares) for o in _orders(db, account_id)
                if o.status == "pending" and o.order_type == "redeem"
                and o.fund_code == fund_code), ZERO)


def submit_subscribe(db: Session, account_id: str, *, owner_user_id: str,
                     fund_code: str,
                     amount_cny: Decimal, submitted_at: datetime,
                     fee_rate: Decimal = ZERO,
                     calendar: TradingCalendar = DEFAULT_CALENDAR,
                     enabled: bool | None = None) -> SimOrder:
    _require_enabled(enabled)
    _account(db, account_id, owner_user_id)
    amount_cny, fee_rate = Decimal(amount_cny), Decimal(fee_rate)
    if len(fund_code) != 6 or not fund_code.isdigit():
        raise ValueError("fund_code must be 6 digits")
    if amount_cny <= 0 or fee_rate < 0:
        raise ValueError("amount positive, fee_rate non-negative required")
    if amount_cny > cash_state(db, account_id, owner_user_id=owner_user_id)["available_cny"]:
        raise ValueError("insufficient available cash (pending orders "
                         "reserve cash; funds cannot be double-used)")
    t = timing_for_submission(submitted_at, "subscribe", calendar)
    order = SimOrder(
        account_id=account_id, fund_code=fund_code, order_type="subscribe",
        status="pending", amount_cny=amount_cny,
        fee_cny=(amount_cny * fee_rate).quantize(CENT), fee_rate=fee_rate,
        submitted_at=submitted_at, trade_date=t.trade_date,
        nav_date=t.nav_date, confirm_date=t.confirm_date,
        calendar_basis=t.calendar_basis)
    db.add(order)
    db.flush()
    return order


def submit_redeem(db: Session, account_id: str, *, owner_user_id: str,
                  fund_code: str,
                  shares: Decimal, submitted_at: datetime,
                  fee_rate: Decimal = ZERO,
                  cash_lag_trading_days: int | None = None,
                  calendar: TradingCalendar = DEFAULT_CALENDAR,
                  enabled: bool | None = None) -> SimOrder:
    _require_enabled(enabled)
    _account(db, account_id, owner_user_id)
    shares, fee_rate = Decimal(shares), Decimal(fee_rate)
    held = positions(db, account_id, owner_user_id=owner_user_id).get(fund_code, ZERO)
    if shares <= 0 or fee_rate < 0:
        raise ValueError("shares positive, fee_rate non-negative required")
    if shares > held - frozen_shares(db, account_id, fund_code, owner_user_id=owner_user_id):
        raise ValueError("redeem shares exceed formal (confirmed, "
                         "unfrozen) simulated holdings")
    t = timing_for_submission(
        submitted_at, "redeem", calendar,
        cash_lag_trading_days=cash_lag_trading_days)
    order = SimOrder(
        account_id=account_id, fund_code=fund_code, order_type="redeem",
        status="pending", shares=shares, fee_cny=ZERO, fee_rate=fee_rate,
        submitted_at=submitted_at, trade_date=t.trade_date,
        nav_date=t.nav_date, confirm_date=t.confirm_date,
        cash_arrival_date=t.cash_arrival_date,
        calendar_basis=t.calendar_basis)
    db.add(order)
    db.flush()
    return order


def confirm_due(db: Session, account_id: str, *, owner_user_id: str,
                as_of: date,
                nav_by_fund_date: dict[tuple[str, date], Decimal],
                enabled: bool | None = None) -> list[SimOrder]:
    """Confirm pending orders due by as_of at nav_date NAV only."""
    _require_enabled(enabled)
    _account(db, account_id, owner_user_id)
    done = []
    for o in _orders(db, account_id):
        if o.status != "pending" or o.confirm_date > as_of:
            continue
        nav = nav_by_fund_date.get((o.fund_code, o.nav_date))
        if nav is None:
            continue  # missing NAV: stays pending, never repriced later
        nav = Decimal(nav)
        if nav <= 0:
            raise ValueError("NAV must be positive")
        o.nav = nav
        o.confirmed_at = datetime.combine(o.confirm_date, time(9, 0),
                                          tzinfo=SHANGHAI)
        if o.order_type == "subscribe":
            net = Decimal(o.amount_cny) - Decimal(o.fee_cny)
            o.shares = (net / nav).quantize(CENT)
        else:
            gross = Decimal(o.shares) * nav
            o.fee_cny = (gross * Decimal(o.fee_rate)).quantize(CENT)
        o.status = "confirmed"
        done.append(o)
    db.flush()
    return done


def settle_cash_due(db: Session, account_id: str, *, owner_user_id: str,
                    as_of: date,
                    enabled: bool | None = None) -> Decimal:
    """Redemption cash arrival, separate from confirmation. Orders
    with unknown arrival (cash_arrival_date None) never settle."""
    _require_enabled(enabled)
    _account(db, account_id, owner_user_id)
    total = ZERO
    for o in _orders(db, account_id):
        if (o.order_type == "redeem" and o.status == "confirmed"
                and o.cash_arrival_date is not None
                and o.cash_arrival_date <= as_of):
            o.status = "cash_arrived"
            total += Decimal(o.shares) * Decimal(o.nav) - Decimal(o.fee_cny)
    db.flush()
    return total


def history(db: Session, account_id: str, *,
            owner_user_id: str) -> list[dict]:
    _account(db, account_id, owner_user_id)
    return [{"id": o.id, "fund_code": o.fund_code,
             "order_type": o.order_type, "status": o.status,
             "amount_cny": o.amount_cny, "shares": o.shares,
             "nav": o.nav, "fee_cny": o.fee_cny,
             "submitted_at": o.submitted_at, "trade_date": o.trade_date,
             "nav_date": o.nav_date, "confirm_date": o.confirm_date,
             "cash_arrival_date": o.cash_arrival_date,
             "calendar_basis": o.calendar_basis}
            for o in _orders(db, account_id)]


def equity_curve(db: Session, account_id: str, *, owner_user_id: str,
                 nav_series: dict[str, dict[date, Decimal]],
                 dates: list[date]) -> list[dict]:
    """Daily simulated equity = cash(as of date) + confirmed
    positions valued at that date's NAV. Dates missing any held
    fund's NAV are marked value=None (never forward-filled)."""
    acct = _account(db, account_id, owner_user_id)
    orders = _orders(db, account_id)
    curve = []
    for d in sorted(dates):
        cash = Decimal(acct.initial_cash_cny)
        pos: dict[str, Decimal] = {}
        for o in orders:
            if o.confirm_date > d or o.status == "pending":
                continue
            if o.order_type == "subscribe":
                cash -= Decimal(o.amount_cny)
                pos[o.fund_code] = pos.get(o.fund_code, ZERO) + Decimal(o.shares)
            else:
                pos[o.fund_code] = pos.get(o.fund_code, ZERO) - Decimal(o.shares)
                if (o.cash_arrival_date is not None
                        and o.cash_arrival_date <= d):
                    cash += (Decimal(o.shares) * Decimal(o.nav)
                             - Decimal(o.fee_cny))
        value, complete = cash, True
        for code, sh in pos.items():
            if sh == 0:
                continue
            nav = nav_series.get(code, {}).get(d)
            if nav is None:
                complete = False
                break
            value += sh * Decimal(nav)
        curve.append({"date": d, "value_cny": value if complete else None,
                      "cash_cny": cash})
    return curve


def max_drawdown(curve: list[dict]) -> Decimal | None:
    peak, worst = None, ZERO
    for point in curve:
        v = point["value_cny"]
        if v is None:
            continue
        peak = v if peak is None else max(peak, v)
        if peak > 0:
            worst = max(worst, (peak - v) / peak)
    return worst if peak is not None else None


def benchmark_comparison(curve: list[dict],
                         benchmark: dict[date, Decimal]) -> dict:
    """Normalised return vs benchmark over common valued dates."""
    points = [(p["date"], p["value_cny"]) for p in curve
              if p["value_cny"] is not None and p["date"] in benchmark]
    if len(points) < 2:
        return {"status": "INSUFFICIENT_COMMON_DATES", "points": len(points)}
    (d0, v0), (d1, v1) = points[0], points[-1]
    sim_ret = v1 / v0 - 1
    bench_ret = Decimal(benchmark[d1]) / Decimal(benchmark[d0]) - 1
    return {"status": "OK", "from": d0, "to": d1,
            "sim_return": sim_ret, "benchmark_return": bench_ret,
            "excess_return": sim_ret - bench_ret,
            "max_drawdown": max_drawdown(curve)}
