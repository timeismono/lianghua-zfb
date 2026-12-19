"""D02-A fund foundation API. QUANT2_ENABLED=false (default) -> 404.
Reads require login; sync POSTs require login+CSRF and AKSHARE_ENABLED."""
from __future__ import annotations

from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf
from .gate_deps import require_operator
from app.config import settings
from app.database import get_db
from app.models import (Quant2FundDividend, Quant2FundFeeTier,
                        Quant2FundProfileVersion, User)
from ..providers.akshare_provider import AkshareProvider
from ..providers.base import valid_fund_code
from ..services import fund_foundation_service as svc

router = APIRouter(tags=["quant2-foundation"])


def require_quant2_enabled():
    if not settings.quant2_enabled:
        raise HTTPException(status_code=404, detail="Not found")


router.dependencies.append(Depends(require_quant2_enabled))


def _provider():
    if not settings.akshare_enabled:
        raise HTTPException(status_code=409, detail="AKSHARE_ENABLED=false; sync disabled")
    return AkshareProvider()


def _profile_out(v: Quant2FundProfileVersion) -> dict:
    return {"fund_code": v.fund_code, "valid_from": str(v.valid_from),
            "valid_to": str(v.valid_to) if v.valid_to else None,
            "valid_from_basis": v.valid_from_basis, "name": v.name,
            "fund_type_raw": v.fund_type_raw,
            "canonical_category": v.canonical_category,
            "classification_version": v.classification_version,
            "calendar_product": v.calendar_product,
            "calendar_product_source": v.calendar_product_source,
            "calendar_product_confidence": v.calendar_product_confidence,
            "calendar_product_formal": v.calendar_product_formal,
            "formal_open_day_conclusion": None,
            "manager_names": v.manager_names,
            "scale_cny": str(v.scale_cny) if v.scale_cny is not None else None,
            "scale_as_of": str(v.scale_as_of) if v.scale_as_of else None,
            "status": v.status, "source": v.source,
            "available_at": v.available_at.isoformat() if v.available_at else None,
            "available_at_basis": v.available_at_basis, "basis_level": v.basis_level}


@router.get("/quant2/foundation/funds/{code}/profile")
def profile(code: str, as_of: date | None = None,
            db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if as_of is None:
        v = svc.current_profile(db, code)
    else:
        cutoff = datetime.combine(as_of, time(15, 0),
                                  tzinfo=ZoneInfo("Asia/Shanghai")).astimezone(timezone.utc)
        v = svc.profile_as_of(db, code, as_of, cutoff)
    if v is None:
        raise HTTPException(404, "No profile version available at as_of (no fallback)")
    return _profile_out(v)


@router.get("/quant2/foundation/funds/{code}/nav-pit")
def nav_pit(code: str, cutoff: datetime,
            mode: str = Query("production", pattern="^(production|assumed_research)$"),
            assumed_n: int | None = Query(None, ge=0, le=10),
            db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    out = svc.nav_pit_detailed(db, code, cutoff, mode=mode, assumed_n=assumed_n)
    return {"mode": mode, "assumed_n": assumed_n,
            "assumption_disclosure": ("ASSUMED_T_PLUS_N research only" if mode != "production" else None),
            "conflicts": out["conflicts"],
            "items": [{"nav_date": str(i["row"].nav_date),
                       "unit_nav": str(i["row"].unit_nav),
                       "accumulated_nav": str(i["row"].accumulated_nav) if i["row"].accumulated_nav is not None else None,
                       "available_at_basis": i["effective_basis"],
                       "basis_level": i["effective_basis_level"],
                       "effective_available_at": i["effective_available_at"].isoformat(),
                       "assumed_n": i.get("assumed_n"),
                       "assumed_calendar_basis": i.get("assumed_calendar_basis"),
                       "is_revision": i["row"].is_revision}
                      for i in out["items"]]}


@router.get("/quant2/foundation/funds/{code}/dividends")
def dividends(code: str, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    pit = svc.dividends_pit(db, code, datetime.now(timezone.utc))
    rows = pit["items"]
    return {"return_basis": "UNIT_NAV", "conflicts": pit["conflicts"],
            "note": "accumulated NAV is not TOTAL_RETURN without verified reconstruction",
            "items": [{"ex_date": str(r.ex_date), "record_date": str(r.record_date),
                       "pay_date": str(r.pay_date),
                       "cash_per_share": str(r.cash_per_share),
                       "raw_amount": str(r.raw_amount), "raw_unit": r.raw_unit}
                      for r in rows]}


@router.get("/quant2/foundation/funds/{code}/fee-tiers")
def fee_tiers(code: str, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    pit = svc.fee_tiers_pit(db, code, datetime.now(timezone.utc))
    rows = pit["items"]
    return {"cost_status": pit["cost_status"], "conflicts": pit["conflicts"],
            "quarantined_count": pit["quarantined_count"],
            "items": [{"fee_type": r.fee_type, "rate_pct": str(r.rate_pct),
                       "fixed_fee_cny": str(r.fixed_fee_cny),
                       "amount_min_cny": str(r.amount_min_cny),
                       "amount_max_cny": str(r.amount_max_cny),
                       "holding_days_min": r.holding_days_min,
                       "holding_days_max": r.holding_days_max,
                       "valid_from": str(r.valid_from), "raw_text": r.raw_text}
                      for r in rows]}


@router.get("/quant2/foundation/coverage")
def coverage(as_of: date | None = None,
             db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return svc.coverage_report(db, as_of=as_of)


class SyncFundIn(BaseModel):
    code: str


@router.post("/quant2/foundation/sync/enrich")
def sync_enrich(body: SyncFundIn, db: Session = Depends(get_db),
                user: User = Depends(require_operator)):
    if not valid_fund_code(body.code):
        raise HTTPException(422, "invalid fund code")
    return svc.enrich_fund(db, _provider(), body.code)


@router.post("/quant2/foundation/sync/dividends-fees")
def sync_dividends_fees(body: SyncFundIn, db: Session = Depends(get_db),
                        user: User = Depends(require_operator)):
    if not valid_fund_code(body.code):
        raise HTTPException(422, "invalid fund code")
    provider, now = _provider(), datetime.now(timezone.utc)
    div = svc.ingest_dividends(db, body.code, provider.get_fund_dividends(body.code),
                               source=provider.name, observed_at=now)
    raw_rows = provider.get_fund_fee_tiers_raw(body.code)
    tiers = [svc.parse_fee_tier_text(t, s, r) for t, s, r in raw_rows]
    fees = svc.ingest_fee_tiers(db, body.code, tiers, source=provider.name,
                                observed_at=now, raw_rows=raw_rows)
    return {"code": body.code, "dividends": div, "fee_tiers": fees}
