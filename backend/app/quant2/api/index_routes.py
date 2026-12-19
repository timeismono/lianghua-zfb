"""D02-B01 index foundation API. QUANT2_ENABLED=false (default) -> 404.
Reads require login; seed/collect POSTs require login+CSRF (collect also
AKSHARE_ENABLED). No trading capability anywhere."""
from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf
from .gate_deps import require_operator
from app.config import settings
from app.database import get_db
from app.models import Quant2IndexProfile, Quant2IndexProviderAlias, User
from ..providers.akshare_provider import AkshareProvider
from ..services import index_foundation_service as svc

router = APIRouter(tags=["quant2-index-foundation"])


def require_quant2_enabled():
    if not settings.quant2_enabled:
        raise HTTPException(status_code=404, detail="Not found")


router.dependencies.append(Depends(require_quant2_enabled))


def _profile_out(db: Session, p: Quant2IndexProfile) -> dict:
    aliases = db.scalars(select(Quant2IndexProviderAlias).where(
        Quant2IndexProviderAlias.index_id == p.index_id,
        Quant2IndexProviderAlias.valid_to.is_(None))).all()
    return {"index_id": p.index_id, "index_code": p.index_code,
            "publisher": p.publisher,
            "publisher_namespace": p.publisher_namespace,
            "market": p.market, "name": p.name, "short_name": p.short_name,
            "index_type": p.index_type, "currency": p.currency,
            "return_basis": p.return_basis,
            "base_date": str(p.base_date) if p.base_date else None,
            "base_point": str(p.base_point) if p.base_point is not None else None,
            "launch_date": str(p.launch_date) if p.launch_date else None,
            "status": p.status, "version": p.version, "source": p.source,
            "available_at_basis": p.available_at_basis,
            "basis_level": p.basis_level, "quality_status": p.quality_status,
            "aliases": [{"provider": a.provider,
                         "provider_code": a.provider_code, "role": a.role}
                        for a in aliases]}


@router.get("/quant2/index-foundation/profiles")
def profiles(db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    rows = db.scalars(select(Quant2IndexProfile).where(
        Quant2IndexProfile.valid_to.is_(None))
        .order_by(Quant2IndexProfile.index_id)).all()
    return {"items": [_profile_out(db, p) for p in rows]}


@router.get("/quant2/index-foundation/profiles/{index_id}")
def profile(index_id: str, db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    p = svc.current_profile(db, index_id)
    if p is None:
        raise HTTPException(404, "No index profile (no placeholder fallback)")
    return _profile_out(db, p)


@router.get("/quant2/index-foundation/{index_id}/pit")
def pit(index_id: str, cutoff: datetime,
        start: date | None = None, end: date | None = None,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user)):
    if svc.current_profile(db, index_id) is None:
        raise HTTPException(404, "No index profile")
    out = svc.index_pit(db, index_id, cutoff, start=start, end=end)
    return {"index_id": index_id, "cutoff": out["cutoff"],
            "research_eligible": out["research_eligible"],
            "conflicts": out["conflicts"],
            "items": [{"trade_date": str(i["row"].trade_date),
                       "open": str(i["row"].open), "high": str(i["row"].high),
                       "low": str(i["row"].low), "close": str(i["row"].close),
                       "volume": str(i["row"].volume) if i["row"].volume is not None else None,
                       "volume_unit": i["row"].volume_unit,
                       "amount": str(i["row"].amount) if i["row"].amount is not None else None,
                       "amount_unit": i["row"].amount_unit,
                       "change_pct": str(i["row"].change_pct) if i["row"].change_pct is not None else None,
                       "return_basis": i["row"].return_basis,
                       "source": i["row"].source, "sources": i["sources"],
                       "version": i["row"].version,
                       "evidence_class": i["row"].evidence_class,
                       "available_at": i["row"].available_at.isoformat(),
                       "available_at_basis": i["row"].available_at_basis,
                       "basis_level": i["row"].basis_level,
                       "quality_status": i["row"].quality_status,
                       "is_revision": i["row"].is_revision}
                      for i in out["items"]]}


@router.get("/quant2/index-foundation/coverage")
def coverage(cutoff: datetime | None = None,
             db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    return svc.coverage_report(db, cutoff=cutoff)


@router.get("/quant2/index-foundation/{index_id}/quality")
def quality(index_id: str, db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    if svc.current_profile(db, index_id) is None:
        raise HTTPException(404, "No index profile")
    return svc.quality_audit(db, index_id)


@router.post("/quant2/index-foundation/seed")
def seed(db: Session = Depends(get_db), user: User = Depends(require_operator)):
    return svc.seed_profiles(db, observed_at=datetime.now(timezone.utc))


class CollectIn(BaseModel):
    index_id: str
    source_kind: str = "akshare_sina"


@router.post("/quant2/index-foundation/collect")
def collect(body: CollectIn, db: Session = Depends(get_db),
            user: User = Depends(require_operator)):
    if not settings.akshare_enabled:
        raise HTTPException(409, "AKSHARE_ENABLED=false; collect disabled")
    try:
        return svc.collect_index(db, AkshareProvider(), body.index_id,
                                 source_kind=body.source_kind)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
