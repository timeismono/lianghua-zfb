"""Import a single fund's local UTF-8 CSV without storing the source file."""
import csv
from datetime import date
from io import StringIO
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.daily_quotes import Daily, store_daily
from app.api.deps import get_current_user, require_csrf
from app.database import get_db
from app.models import DailyQuote, Fund

router = APIRouter(dependencies=[Depends(get_current_user), Depends(require_csrf)])


class Upload(BaseModel):
    fund_id: str
    code: str
    share_class: str
    source: str = Field(min_length=1, max_length=64)
    exchange: Literal["SSE", "SZSE"] | None = None
    content: str = Field(max_length=2097152)
    confirm: bool = False


def parse_rows(upload: Upload) -> list[Daily]:
    reader = csv.DictReader(StringIO(upload.content.lstrip("\ufeff")), strict=True)
    day, price, change = ("日期", "收盘", "涨跌幅") if upload.exchange else (
        "净值日期", "单位净值", "日增长率"
    )
    fields = reader.fieldnames or []
    if not {day, price}.issubset(fields) or len(set(fields)) != len(fields):
        raise HTTPException(422, f"需要唯一表头，至少包含「{day}」和「{price}」")
    result = []
    seen = set()
    for row in reader:
        line = reader.line_num
        if len(result) >= 10000:
            raise HTTPException(422, "单次最多导入 10000 条")
        if None in row or None in row.values():
            raise HTTPException(422, f"第 {line} 行列数与表头不一致")
        for key in ("代码", "基金代码", "证券代码"):
            if key in row and row[key].strip() != upload.code:
                raise HTTPException(422, f"第 {line} 行代码与所选基金不符")
        if "份额类别" in row and row["份额类别"].strip().upper() != upload.share_class:
            raise HTTPException(422, f"第 {line} 行份额与所选基金不符")
        try:
            quote = Daily(
                market="CN", code=upload.code, share_class=upload.share_class,
                kind="etf" if upload.exchange else "nav", exchange=upload.exchange,
                date=date.fromisoformat(row[day].strip()), value=row[price].strip(), source=upload.source.strip(),
                change_pct=row.get(change, "").strip().removesuffix("%") or None,
                available_at=row.get('披露时间', '').strip() or None,
                accumulated_nav=row.get("累计净值", "").strip() or None,
            )
        except ValueError:
            raise HTTPException(422, f"第 {line} 行无效，请检查日期、价格、涨跌幅和基金代码") from None
        if quote.date in seen:
            raise HTTPException(422, f"第 {line} 行日期重复")
        seen.add(quote.date)
        result.append(quote)
    if not result:
        raise HTTPException(422, "文件没有数据行")
    return sorted(result, key=lambda q: q.date, reverse=True)


@router.post("/daily-quotes/csv")
def import_csv(upload: Upload, db: Session = Depends(get_db)):
    fund = db.get(Fund, upload.fund_id, with_for_update=upload.confirm)
    if not fund:
        raise HTTPException(404, "基金档案不存在")
    if (fund.market, fund.currency, fund.code, fund.share_class) != (
        "CN", "CNY", upload.code, upload.share_class
    ):
        raise HTTPException(409, "档案已变更或不支持该市场，请刷新")
    try:
        rows = parse_rows(upload)
    except csv.Error:
        raise HTTPException(422, "CSV 引号或字段长度异常") from None
    if upload.confirm:
        try:
            return {"imported": store_daily(db, rows)}
        except ValueError:
            db.rollback()
            raise HTTPException(409, "与已有历史冲突，整批未写入") from None
    existing = dict(db.execute(select(DailyQuote.day, DailyQuote.payload).where(
        DailyQuote.market == fund.market, DailyQuote.code == fund.code,
        DailyQuote.share_class == fund.share_class, DailyQuote.kind == rows[0].kind,
        DailyQuote.day.between(rows[-1].date, rows[0].date),
    )).all())
    for row in rows:
        if row.date in existing and Daily.model_validate(existing[row.date]) != row:
            raise HTTPException(409, f"{row.date} 与历史记录冲突，请核对价格和来源")
    return {"count": len(rows), "new": sum(q.date not in existing for q in rows),
            "first": rows[-1].date, "last": rows[0].date, "sample": rows[:3]}

