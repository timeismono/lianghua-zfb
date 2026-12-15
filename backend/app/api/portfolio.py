"""Manual remaining lots only. No orders, settlements or cash movements."""
from collections import defaultdict
from datetime import date as Day, datetime
from decimal import Decimal, ROUND_HALF_UP, localcontext
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf
from app.api.local_quotes import CST
from app.database import get_db
from app.models import Account, DailyQuote, Fund, HoldingEntry, User

router = APIRouter(prefix="/portfolio")
CENT = Decimal("0.01")


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account_id: str
    fund_id: str
    kind: Literal["nav", "etf"]
    date: Day
    shares: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    cost: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    recurring: bool = False


def owned(user):
    return select(HoldingEntry).join(Account).where(Account.user_id == user.id)


@router.post("/entries", status_code=201, dependencies=[Depends(require_csrf)])
def add_entry(payload: Entry, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    account = db.scalar(select(Account).where(
        Account.id == payload.account_id, Account.user_id == user.id
    ).with_for_update())
    if not account:
        raise HTTPException(404, "账户不存在")
    fund = db.get(Fund, payload.fund_id, with_for_update=True)
    if not fund:
        raise HTTPException(404, "基金不存在")
    if account.status != 'active':
        raise HTTPException(409, '账户已停用，请先启用账户')
    if account.currency != "CNY" or fund.currency != "CNY" or fund.market != "CN":
        raise HTTPException(422, "目前仅支持人民币账户与境内人民币基金")
    if payload.date > datetime.now(CST).date():
        raise HTTPException(422, "日期不能晚于今天")
    entry = HoldingEntry(day=payload.date, **payload.model_dump(exclude={"date"}))
    db.add(entry)
    db.commit()
    return {"id": entry.id}


@router.delete("/entries/{entry_id}", status_code=204, dependencies=[Depends(require_csrf)])
def remove_entry(entry_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    entry = db.scalar(owned(user).where(HoldingEntry.id == entry_id).with_for_update())
    if not entry:
        raise HTTPException(404, "记录不存在")
    db.delete(entry)
    db.commit()


def money(value):
    return None if value is None else str(value.quantize(CENT, rounding=ROUND_HALF_UP))


@router.get("")
def portfolio(response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    # The composite price index supplies the latest matching day for each lot.
    # One statement keeps prices and holdings in the same database snapshot.
    match = and_(
        DailyQuote.market == Fund.market, DailyQuote.code == Fund.code,
        DailyQuote.share_class == Fund.share_class, DailyQuote.kind == HoldingEntry.kind,
    )
    last_day = (
        select(DailyQuote.day).where(match).order_by(DailyQuote.day.desc())
        .limit(1).correlate(Fund, HoldingEntry).scalar_subquery()
    )
    query = (
        owned(user).join(Fund, Fund.id == HoldingEntry.fund_id)
        .outerjoin(DailyQuote, and_(match, DailyQuote.day == last_day))
        .add_columns(DailyQuote).order_by(HoldingEntry.day.desc(), HoldingEntry.id)
    )
    groups = defaultdict(list)
    prices = {}
    for lot, quote in db.execute(query):
        groups[lot.account_id, lot.fund_id, lot.kind].append(lot)
        prices[lot.fund_id, lot.kind] = quote
    positions, entries = [], []
    total_cost, total_value = Decimal(0), Decimal(0)
    with localcontext() as ctx:
        ctx.prec = 50
        for (account_id, fund_id, kind), lots in groups.items():
            quote = prices[fund_id, kind]
            price = Decimal(quote.payload["value"]) if quote else None
            shares = sum(x.shares for x in lots)
            cost = sum(x.cost for x in lots)
            value = None
            if quote and quote.day >= lots[0].day:
                value = (price * shares).quantize(CENT, rounding=ROUND_HALF_UP)
            total_cost += cost
            total_value = None if value is None or total_value is None else total_value + value
            common = dict(account_id=account_id, fund_id=fund_id, kind=kind)
            positions.append(dict(
                **common, shares=format(shares, "f"), cost=money(cost),
                average=str((cost / shares).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)),
                price=format(price, "f") if price is not None else None,
                date=quote.day if quote else None, value=money(value),
                profit=money(value - cost) if value is not None else None,
            ))
            for lot in lots:
                profit = None
                if quote and quote.day >= lot.day:
                    profit = (price * lot.shares).quantize(CENT, rounding=ROUND_HALF_UP) - lot.cost
                entries.append(dict(**common, id=lot.id, date=lot.day, shares=format(lot.shares, "f"),
                                    cost=money(lot.cost), recurring=lot.recurring, profit=money(profit)))
    return dict(positions=positions, entries=sorted(entries, key=lambda e: e["date"], reverse=True),
                totals=dict(cost=money(total_cost), value=money(total_value),
                            profit=money(total_value - total_cost) if total_value is not None else None))
