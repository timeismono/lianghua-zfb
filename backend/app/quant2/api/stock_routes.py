"""D02-B03 stock adjustment foundation API. QUANT2_ENABLED=false
(default) -> 404. Reads require login; collect POSTs require
login+CSRF (also AKSHARE_ENABLED). No trading capability."""
from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf
from .gate_deps import require_operator
from app.config import settings
from app.database import get_db
from app.models import User
from ..providers.akshare_provider import AkshareProvider
from ..services import stock_adjustment_service as svc

router = APIRouter(tags=["quant2-stock-adjustment"])


def require_quant2_enabled():
    if not settings.quant2_enabled:
        raise HTTPException(status_code=404, detail="Not found")


router.dependencies.append(Depends(require_quant2_enabled))


def _dec_str(v):
    return str(v) if v is not None else None


@router.get("/quant2/stock-adjustment/{security_id}/pit")
def pit(security_id: str, cutoff: datetime, adjustment: str = "NONE",
        start: date | None = None, end: date | None = None,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user)):
    try:
        out = svc.stock_pit(db, security_id, cutoff,
                            adjustment=adjustment, start=start, end=end)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return {"security_id": security_id, "adjustment": out["adjustment"],
            "cutoff": out["cutoff"],
            "research_eligible": out["research_eligible"],
            "research_blocker": out["research_blocker"],
            "conflicts": out["conflicts"], "missing": out["missing"],
            "items": [{"trade_date": str(i["row"].trade_date),
                       "open": _dec_str(i["row"].open),
                       "high": _dec_str(i["row"].high),
                       "low": _dec_str(i["row"].low),
                       "close": _dec_str(i["row"].close),
                       "volume": _dec_str(i["row"].volume),
                       "volume_unit": i["row"].volume_unit,
                       "amount": _dec_str(i["row"].amount),
                       "amount_unit": i["row"].amount_unit,
                       "currency": i["row"].currency,
                       "adjustment": i["row"].adjustment,
                       "source": i["row"].source,
                       "sources": i["sources"],
                       "version": i["row"].version,
                       "evidence_class": i["row"].evidence_class,
                       "available_at": i["row"].available_at.isoformat(),
                       "available_at_basis":
                           i["row"].available_at_basis,
                       "basis_level": i["row"].basis_level,
                       "quality_status": i["row"].quality_status,
                       "cross_source_status": i["cross_source_status"]}
                      for i in out["items"]]}


@router.get("/quant2/stock-adjustment/{security_id}/factor")
def factor(security_id: str, on_date: date, cutoff: datetime,
           db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    try:
        out = svc.factor_pit(db, security_id, on_date, cutoff)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return {**out, "factor": _dec_str(out["factor"])}


@router.get("/quant2/stock-adjustment/{security_id}/return")
def pit_return(security_id: str, start: date, end: date,
               cutoff: datetime, db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    try:
        out = svc.pit_return(db, security_id, start, end, cutoff)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return {**out, "return": _dec_str(out["return"]),
            "raw_close_start": _dec_str(out["raw_close_start"]),
            "raw_close_end": _dec_str(out["raw_close_end"]),
            "factor_start": _dec_str(out["factor_start"]),
            "factor_end": _dec_str(out["factor_end"])}


@router.get("/quant2/stock-adjustment/{security_id}/adjusted-price")
def adjusted_price(security_id: str, trade_date: date, cutoff: datetime,
                   basis: str = "BACKWARD",
                   reference_date: date | None = None,
                   db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    try:
        out = svc.adjusted_price(db, security_id, trade_date, cutoff,
                                 basis=basis,
                                 reference_date=reference_date)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return {**out, "adjusted_close": _dec_str(out["adjusted_close"]),
            "raw_close": _dec_str(out["raw_close"]),
            "factor": _dec_str(out["factor"]),
            "reference_factor": _dec_str(out.get("reference_factor"))}


@router.get("/quant2/stock-adjustment/coverage")
def coverage(cutoff: datetime | None = None,
             db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    return svc.coverage_report(db, cutoff=cutoff)


class CollectIn(BaseModel):
    security_id: str
    source_kind: str = "akshare_sina"
    start: date | None = None
    end: date | None = None
    limit_recent: int | None = None
    collect_factors: bool = False


@router.post("/quant2/stock-adjustment/collect")
def collect(body: CollectIn, db: Session = Depends(get_db),
            user: User = Depends(require_operator)):
    if not settings.akshare_enabled:
        raise HTTPException(409, "AKSHARE_ENABLED=false; collect disabled")
    try:
        out = svc.collect_stock(db, AkshareProvider(), body.security_id,
                                source_kind=body.source_kind,
                                start=body.start, end=body.end,
                                limit_recent=body.limit_recent)
        if body.collect_factors:
            out["factors"] = svc.collect_adjust_factors(
                db, AkshareProvider(), body.security_id)
        return out
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
