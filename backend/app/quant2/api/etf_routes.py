"""D02-B02 ETF foundation API. QUANT2_ENABLED=false (default) -> 404.
Reads require login; mapping/collect POSTs require login+CSRF (collect
also AKSHARE_ENABLED) and are idempotent at the service layer.
No trading capability anywhere."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf
from .gate_deps import require_operator
from app.config import settings
from app.database import get_db
from app.models import User
from ..providers.akshare_provider import AkshareProvider
from ..services import etf_foundation_service as svc

router = APIRouter(tags=["quant2-etf-foundation"])


def _now() -> datetime:
    """Server clock (single injection point).

    Registration observed_at always comes from here, never from the
    client, so a caller cannot backdate evidence. Tests monkeypatch
    this function with a fixed instant to exercise Shanghai/UTC
    date boundaries deterministically instead of depending on the
    wall-clock time the suite happens to run."""
    return datetime.now(timezone.utc)


def require_quant2_enabled():
    if not settings.quant2_enabled:
        raise HTTPException(status_code=404, detail="Not found")


router.dependencies.append(Depends(require_quant2_enabled))


def _dec_str(v):
    return str(v) if v is not None else None


@router.get("/quant2/etf-foundation/{etf_security_id}/mapping")
def mapping(etf_security_id: str, query_date: date, cutoff: datetime,
            db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    try:
        return svc.mapping_pit(db, etf_security_id, query_date, cutoff)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


@router.get("/quant2/etf-foundation/{etf_security_id}/pit")
def pit(etf_security_id: str, cutoff: datetime,
        adjustment: str = "NONE",
        start: date | None = None, end: date | None = None,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user)):
    try:
        out = svc.etf_pit(db, etf_security_id, cutoff,
                          adjustment=adjustment, start=start, end=end)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return {"etf_security_id": etf_security_id,
            "adjustment": out["adjustment"], "cutoff": out["cutoff"],
            "research_eligible": out["research_eligible"],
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
                       "change_pct": _dec_str(i["row"].change_pct),
                       "currency": i["row"].currency,
                       "adjustment": i["row"].adjustment,
                       "source": i["row"].source, "sources": i["sources"],
                       "version": i["row"].version,
                       "evidence_class": i["row"].evidence_class,
                       "available_at": i["row"].available_at.isoformat(),
                       "available_at_basis": i["row"].available_at_basis,
                       "basis_level": i["row"].basis_level,
                       "quality_status": i["row"].quality_status,
                       "is_revision": i["row"].is_revision,
                       "cross_source_status": i["cross_source_status"]}
                      for i in out["items"]]}


@router.get("/quant2/etf-foundation/{etf_security_id}/premium")
def premium(etf_security_id: str, trade_date: date, cutoff: datetime,
            premium_kind: str = "HISTORICAL_NAV",
            db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    if premium_kind not in ("HISTORICAL_NAV", "IOPV"):
        raise HTTPException(422, "premium_kind must be HISTORICAL_NAV or IOPV")
    try:
        out = svc.premium_for(db, etf_security_id, trade_date, cutoff,
                              premium_kind=premium_kind)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return {**out, "premium": _dec_str(out["premium"]),
            "price": _dec_str(out.get("price")),
            "comparable_nav": _dec_str(out.get("comparable_nav"))}


@router.get("/quant2/etf-foundation/{etf_security_id}/nav-identity")
def nav_identity(etf_security_id: str, query_date: date, cutoff: datetime,
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    try:
        return svc.nav_identity_pit(db, etf_security_id, query_date, cutoff)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


class NavIdentityIn(BaseModel):
    etf_security_id: str
    fund_code: str | None = None
    relation_type: str = "SAME_LISTED_FUND"
    nav_currency: str | None = None
    nav_currency_source: str | None = None
    evidence_source: str
    source: str = "manual_evidence"
    valid_from: date | None = None
    valid_to: date | None = None
    evidence_on: date | None = None
    evidence_detail: str | None = None


@router.post("/quant2/etf-foundation/nav-identity")
def register_nav_identity(body: NavIdentityIn,
                          db: Session = Depends(get_db),
                          user: User = Depends(require_operator)):
    try:
        return svc.register_nav_identity_link(
            db, body.etf_security_id, fund_code=body.fund_code,
            relation_type=body.relation_type,
            nav_currency=body.nav_currency,
            nav_currency_source=body.nav_currency_source,
            evidence_source=body.evidence_source, source=body.source,
            observed_at=_now(),
            valid_from=body.valid_from, valid_to=body.valid_to,
            evidence_on=body.evidence_on,
            evidence_detail=body.evidence_detail)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


@router.get("/quant2/etf-foundation/coverage")
def coverage(cutoff: datetime | None = None,
             db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    return svc.coverage_report(db, cutoff=cutoff)


class MappingIn(BaseModel):
    etf_security_id: str
    index_id: str | None = None
    relation_type: str = "UNKNOWN"
    evidence_source: str
    source: str = "manual_evidence"
    valid_from: date | None = None
    valid_to: date | None = None
    evidence_on: date | None = None
    evidence_detail: str | None = None


@router.post("/quant2/etf-foundation/mapping")
def register_mapping(body: MappingIn, db: Session = Depends(get_db),
                     user: User = Depends(require_operator)):
    try:
        return svc.register_mapping(
            db, body.etf_security_id, index_id=body.index_id,
            relation_type=body.relation_type,
            evidence_source=body.evidence_source, source=body.source,
            observed_at=_now(),
            valid_from=body.valid_from, valid_to=body.valid_to,
            evidence_on=body.evidence_on,
            evidence_detail=body.evidence_detail)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


class CollectIn(BaseModel):
    etf_security_id: str
    source_kind: str = "akshare_sina"
    start: date | None = None
    end: date | None = None
    limit_recent: int | None = None


@router.post("/quant2/etf-foundation/collect")
def collect(body: CollectIn, db: Session = Depends(get_db),
            user: User = Depends(require_operator)):
    if not settings.akshare_enabled:
        raise HTTPException(409, "AKSHARE_ENABLED=false; collect disabled")
    try:
        return svc.collect_etf(db, AkshareProvider(),
                               body.etf_security_id,
                               source_kind=body.source_kind,
                               start=body.start, end=body.end,
                               limit_recent=body.limit_recent)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


# --- C05 tracking census / premium scan (switch default off) -----------------
def _require_c05():
    # Unified DISABLED contract (product_routes pattern): 403 with
    # detail.status=DISABLED + meta. c05/status GET stays 200 while
    # disabled by design so the UI can render the BLOCKED state.
    if not settings.quant2_etf_tracking_enabled:
        raise HTTPException(status_code=403, detail={
            "status": "DISABLED",
            "switch": "quant2_etf_tracking_enabled",
            "reason": "quant2_etf_tracking_enabled_is_off",
            "iopv_status": "BLOCKED"})


@router.get("/quant2/etf-foundation/c05/status")
def c05_status(user: User = Depends(get_current_user)):
    return {"c05_enabled": settings.quant2_etf_tracking_enabled,
            **svc.iopv_status()}


class CensusIn(BaseModel):
    etf_security_ids: list[str] = Field(max_length=500)
    query_date: date
    cutoff: datetime


@router.post("/quant2/etf-foundation/c05/mapping-census")
def c05_mapping_census(body: CensusIn, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user),
                       _csrf=Depends(require_csrf)):
    _require_c05()
    return svc.mapping_census(db, body.etf_security_ids,
                              body.query_date, body.cutoff)


class PremiumScanIn(BaseModel):
    etf_security_ids: list[str] = Field(max_length=500)
    trade_date: date
    cutoff: datetime


@router.post("/quant2/etf-foundation/c05/premium-scan")
def c05_premium_scan(body: PremiumScanIn, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user),
                     _csrf=Depends(require_csrf)):
    _require_c05()
    return svc.premium_scan(db, body.etf_security_ids,
                            body.trade_date, body.cutoff)
