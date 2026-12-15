"""Read a bounded local snapshot. No provider requests or database writes."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from app.api.deps import get_current_user

router = APIRouter()
SNAPSHOT = Path(__file__).resolve().parents[3] / "imports/quotes/latest.json"
CST = timezone(timedelta(hours=8))


class Quote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    market: Literal["CN"]
    code: str = Field(pattern=r"^[0-9]{6}$")
    share_class: str = Field(min_length=1, max_length=24)
    source: str = Field(min_length=1, max_length=64)


class Nav(Quote):
    kind: Literal["nav"]
    nav_date: date
    nav: Decimal = Field(gt=0, max_digits=18, decimal_places=8)


class Trade(Quote):
    kind: Literal["etf"]
    exchange: Literal["SSE", "SZSE"]
    traded_at: AwareDatetime
    price: Decimal = Field(gt=0, max_digits=18, decimal_places=8)


snapshot_type = TypeAdapter(list[Nav | Trade])


@router.get("/local-quotes", dependencies=[Depends(get_current_user)])
def local_quotes(response: Response) -> list[Nav | Trade]:
    response.headers["Cache-Control"] = "no-store"
    try:
        with SNAPSHOT.open("rb") as stream:
            data = stream.read(1048577)
        if len(data) > 1048576:
            raise ValueError
        rows = snapshot_type.validate_json(data, strict=True)
        seen = set()
        now = datetime.now(CST)
        for row in rows:
            key = row.market, row.code, row.share_class, row.kind
            if key in seen or not row.source.strip():
                raise ValueError
            seen.add(key)
            if isinstance(row, Nav):
                if row.nav_date > now.date():
                    raise ValueError
            elif row.traded_at > now:
                raise ValueError
        return rows
    except FileNotFoundError:
        return []
    except (OSError, ValidationError, ValueError):
        raise HTTPException(503, "Local snapshot invalid or unreadable") from None
