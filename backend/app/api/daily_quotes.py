"""Daily local import shared by the authenticated API and Windows scheduler."""
from datetime import date as Day, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import AwareDatetime, Field, TypeAdapter, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf
from app.api.local_quotes import CST, SNAPSHOT, Quote
from app.database import SessionLocal, get_db
from app.models import DailyQuote

router = APIRouter(prefix="/daily-quotes", dependencies=[Depends(get_current_user)])
DAILY = SNAPSHOT.with_name("daily.json")
Price = Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=8)]


class Daily(Quote):
    date: Day
    available_at: AwareDatetime | None = None
    kind: Literal["nav", "etf"]
    value: Price
    exchange: Literal["SSE", "SZSE"] | None = None
    accumulated_nav: Price | None = None
    volume: int | None = Field(default=None, ge=0, le=9007199254740991)
    change_pct: Decimal | None = Field(default=None, ge=-100, max_digits=14, decimal_places=6)

    @model_validator(mode="after")
    def check_fields(self):
        if self.date > datetime.now(CST).date() or not self.source.strip():
            raise ValueError("Invalid date or source")
        self.source = self.source.strip()
        if self.available_at is not None and self.available_at.astimezone(CST).date() < self.date:
            raise ValueError("Disclosure precedes NAV date")
        if self.kind == "nav" and (self.exchange or self.volume is not None):
            raise ValueError("Invalid NAV fields")
        if self.kind == "etf" and (not self.exchange or self.accumulated_nav is not None):
            raise ValueError("Invalid ETF fields")
        if self.share_class != self.share_class.strip().upper() or not self.share_class.strip():
            raise ValueError("Invalid share class")
        return self


batch = TypeAdapter(list[Daily])


def sync_daily(db: Session) -> int:
    with DAILY.open("rb") as stream:
        data = stream.read(4194305)
    if len(data) > 4194304:
        raise ValueError("File too large")
    return store_daily(db, batch.validate_json(data, strict=True))


def store_daily(db: Session, rows: list[Daily]) -> int:
    if not rows:
        raise ValueError("Empty batch")
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    count = 0
    seen = set()
    for row in rows:
        key = (row.market, row.code, row.share_class, row.kind, row.date)
        if key in seen:
            raise ValueError("Duplicate identity and date")
        seen.add(key)
        payload = row.model_dump(mode="json", exclude_none=True)
        stmt = insert(DailyQuote).values(
            market=row.market, code=row.code, share_class=row.share_class,
            kind=row.kind, day=row.date, payload=payload,
        ).on_conflict_do_nothing()
        if db.execute(stmt.returning(DailyQuote.code)).scalar_one_or_none() is not None:
            count += 1
        elif Daily.model_validate(db.get(DailyQuote, key).payload) != row:
            raise ValueError("Conflicting historical data")
    db.commit()
    return count


@router.get("")
def history(response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return list(db.scalars(select(DailyQuote.payload).order_by(DailyQuote.day.desc())))


@router.post("/sync", dependencies=[Depends(require_csrf)])
def sync(db: Session = Depends(get_db)):
    try:
        return {"imported": sync_daily(db)}
    except FileNotFoundError:
        raise HTTPException(404, "未找到 imports/quotes/daily.json，请先放入每日数据文件") from None
    except (ValueError, OSError):
        db.rollback()
        raise HTTPException(422, "每日文件无效、重复或与历史记录冲突，整批未写入") from None


if __name__ == "__main__":
    with SessionLocal() as session:
        try:
            print("imported", sync_daily(session))
        except FileNotFoundError:
            print("Waiting for daily.json")
        except (OSError, ValueError):
            raise SystemExit("Daily import failed: check file and historical conflicts") from None

