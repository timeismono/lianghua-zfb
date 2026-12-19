"""D02-B04 corporate-action + factor-verification API.
QUANT2_ENABLED=false (default) -> 404. Reads require login;
collect/verify POSTs require login+CSRF (collect also
AKSHARE_ENABLED, allowlisted sample only). No trading capability,
no production-database writes beyond governed append-only rows."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf
from .gate_deps import require_operator
from app.config import settings
from app.database import get_db
from app.models import User
from ..providers.akshare_provider import AkshareProvider
from ..services import corporate_action_service as svc

router = APIRouter(tags=["quant2-corporate-action"])


def require_quant2_enabled():
    if not settings.quant2_enabled:
        raise HTTPException(status_code=404, detail="Not found")


router.dependencies.append(Depends(require_quant2_enabled))


def _s(v):
    return str(v) if v is not None else None


def _event_out(r, sources=None, cross=None):
    return {
        "id": r.id, "security_id": r.security_id,
        "event_type": r.event_type, "event_subtype": r.event_subtype,
        "event_status": r.event_status,
        "announcement_date": _s(r.announcement_date),
        "record_date": _s(r.record_date), "ex_date": _s(r.ex_date),
        "implementation_date": _s(r.implementation_date),
        "payment_date": _s(r.payment_date),
        "cash_amount": _s(r.cash_amount), "cash_unit": r.cash_unit,
        "bonus_ratio": _s(r.bonus_ratio),
        "capitalization_ratio": _s(r.capitalization_ratio),
        "split_ratio": _s(r.split_ratio),
        "rights_ratio": _s(r.rights_ratio),
        "rights_price": _s(r.rights_price),
        "ratio_unit": r.ratio_unit, "source": r.source,
        "sources": sources or [r.source],
        "cross_source_status": cross,
        "evidence_grade": r.evidence_grade,
        "announcement_evidence_ref": r.announcement_evidence_ref,
        "source_published_at": _s(r.source_published_at),
        "observed_at": _s(r.observed_at),
        "available_at": _s(r.available_at),
        "available_at_basis": r.available_at_basis,
        "basis_level": r.basis_level,
        "time_precision": r.time_precision,
        "evidence_class": r.evidence_class,
        "verification_status": r.verification_status,
        "quality_status": r.quality_status, "version": r.version,
        "raw_payload_hash": r.raw_payload_hash}


@router.get("/quant2/corporate-action/{security_id}/pit")
def pit(security_id: str, cutoff: datetime,
        ex_from: date | None = None, ex_to: date | None = None,
        db: Session = Depends(get_db),
        user: User = Depends(get_current_user)):
    try:
        out = svc.events_pit(db, security_id, cutoff,
                             ex_from=ex_from, ex_to=ex_to)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return {"security_id": security_id, "cutoff": out["cutoff"],
            "formal_research_eligible":
            out["formal_research_eligible"],
            "formal_blocker": out["formal_blocker"],
            "conflicts": out["conflicts"],
            "items": [_event_out(i["row"], i["sources"],
                                 i["cross_source_status"])
                      for i in out["items"]]}


@router.get("/quant2/corporate-action/{security_id}/versions")
def versions(security_id: str, db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    try:
        rows = svc.event_versions(db, security_id)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return {"security_id": security_id,
            "items": [_event_out(r) for r in rows]}


@router.get("/quant2/corporate-action/{security_id}/verification")
def verification(security_id: str, cutoff: datetime | None = None,
                 db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    try:
        rows = svc.verification_evidence(db, security_id, cutoff)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return {"security_id": security_id, "items": [{
        "id": r.id, "factor_version_id": r.factor_version_id,
        "factor_effective_date": _s(r.factor_effective_date),
        "event_version_ids": r.event_version_ids,
        "verification_cutoff": r.verification_cutoff.isoformat(),
        "dimensions": {
            "convention": r.dim_convention,
            "effective_date": r.dim_effective_date,
            "event_mapping": r.dim_event_mapping,
            "numeric": r.dim_numeric,
            "source_authenticity": r.dim_source_authenticity,
            "historical_availability":
            r.dim_historical_availability,
            "revision_completeness": r.dim_revision_completeness},
        "scope_current_semantics": r.scope_current_semantics,
        "scope_current_visible": r.scope_current_visible,
        "scope_historical_pit": r.scope_historical_pit,
        "formal_research_eligible": r.formal_research_eligible,
        "numeric_rel_diff": _s(r.numeric_rel_diff),
        "evidence_hash": r.evidence_hash} for r in rows]}


@router.get("/quant2/corporate-action/coverage")
def coverage(cutoff: datetime | None = None,
             db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    return svc.coverage_report(db, cutoff=cutoff)


class CollectIn(BaseModel):
    security_id: str
    source_kind: str = "akshare_cninfo_dividend"
    limit_recent: int | None = 40


@router.post("/quant2/corporate-action/collect")
def collect(body: CollectIn, db: Session = Depends(get_db),
            user: User = Depends(require_operator)):
    if not settings.akshare_enabled:
        raise HTTPException(409, "AKSHARE_ENABLED=false; collect disabled")
    try:
        return svc.collect_corporate_actions(
            db, AkshareProvider(), body.security_id,
            source_kind=body.source_kind,
            limit_recent=body.limit_recent)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


class VerifyIn(BaseModel):
    security_id: str
    effective_date: date
    cutoff: datetime
    prev_close: Decimal | None = None
    prev_close_date: date | None = None
    tolerance: Decimal = Decimal("0.000001")


@router.post("/quant2/corporate-action/verify")
def verify(body: VerifyIn, db: Session = Depends(get_db),
           user: User = Depends(require_operator)):
    try:
        out = svc.verify_factor_step(
            db, body.security_id, body.effective_date, body.cutoff,
            prev_close=body.prev_close,
            prev_close_date=body.prev_close_date,
            tolerance=body.tolerance)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return {**out,
            "theoretical_ref_price": _s(out["theoretical_ref_price"]),
            "theoretical_factor_ratio":
            _s(out["theoretical_factor_ratio"]),
            "observed_factor_ratio": _s(out["observed_factor_ratio"]),
            "numeric_rel_diff": _s(out["numeric_rel_diff"]),
            "tolerance": _s(out["tolerance"])}
