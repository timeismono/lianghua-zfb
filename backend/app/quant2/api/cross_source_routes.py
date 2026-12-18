"""D02-B05 cross-source governance API.

QUANT2_ENABLED=false or QUANT2_CROSS_SOURCE_ENABLED=false (both
default) -> 404. Reads require login. Writes/tasks require login +
operator allowlist (CROSS_SOURCE_OPERATOR_USERNAMES, empty = nobody,
fail-closed) + CSRF. Sample validation additionally requires
AKSHARE_ENABLED and the 3-security allowlist. No trading capability,
no formal-research consumption path."""
from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf
from app.config import settings
from app.database import get_db
from app.models import User
from ..providers.akshare_provider import AkshareProvider
from ..services import cross_source_service as svc

router = APIRouter(tags=["quant2-cross-source"])


def require_enabled():
    if not settings.quant2_enabled or \
            not settings.quant2_cross_source_enabled:
        raise HTTPException(status_code=404, detail="Not found")


router.dependencies.append(Depends(require_enabled))


def require_operator(session=Depends(require_csrf)) -> User:
    allowed = {u.strip() for u in
               settings.cross_source_operator_usernames.split(",")
               if u.strip()}
    if session.user.username not in allowed:
        raise HTTPException(
            status_code=403,
            detail="cross-source operator permission required")
    return session.user


def _lineage_out(r):
    return {"id": r.id, "provider_id": r.provider_id,
            "upstream_source_id": r.upstream_source_id,
            "source_family": r.source_family,
            "data_domain": r.data_domain, "interface": r.interface,
            "source_role": r.source_role, "source_ref": r.source_ref,
            "authorization_status": r.authorization_status,
            "supported_markets": r.supported_markets,
            "supported_security_types": r.supported_security_types,
            "supported_fields": r.supported_fields,
            "time_precision": r.time_precision,
            "update_frequency": r.update_frequency,
            "revision_policy": r.revision_policy,
            "semantic_basis": r.semantic_basis, "units": r.units,
            "independence_status": r.independence_status,
            "independence_evidence_ref":
            r.independence_evidence_ref,
            "observed_at": r.observed_at.isoformat()
            if r.observed_at else None,
            "available_at": r.available_at.isoformat()
            if r.available_at else None,
            "basis_level": r.basis_level, "version": r.version,
            "raw_payload_hash": r.raw_payload_hash}


@router.get("/quant2/cross-source/sources")
def sources(cutoff: datetime | None = None,
            db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    out = svc.list_source_lineage(db, cutoff)
    return {"cutoff": out["cutoff"],
            "items": [_lineage_out(r) for r in out["items"]],
            "catalog_not_visible_at_cutoff":
            out["catalog_not_visible_at_cutoff"]}


@router.get("/quant2/cross-source/sources/relations")
def relations(left_source: str, right_source: str, data_domain: str,
              cutoff: datetime, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    return svc.independence_assessment(db, left_source, right_source,
                                       data_domain, cutoff)


@router.get("/quant2/cross-source/comparisons")
def comparisons(security_id: str, cutoff: datetime,
                data_domain: str | None = None,
                db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    try:
        return svc.status_at_cutoff(db, security_id, cutoff, data_domain)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


@router.get("/quant2/cross-source/status/{security_id}")
def status(security_id: str, cutoff: datetime,
           data_domain: str | None = None,
           db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    try:
        return svc.status_at_cutoff(db, security_id, cutoff, data_domain)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


@router.get("/quant2/cross-source/evidence")
def evidence(security_id: str, cutoff: datetime,
             data_domain: str | None = None,
             db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    try:
        out = svc.status_at_cutoff(db, security_id, cutoff, data_domain)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return {"security_id": security_id, "cutoff": out["cutoff"],
            "items": out["items"]}


@router.get("/quant2/cross-source/conflicts")
def conflicts(cutoff: datetime | None = None,
              security_id: str | None = None,
              db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    return svc.list_conflicts(db, cutoff, security_id)


@router.get("/quant2/cross-source/conflicts/{evidence_id}")
def conflict_detail(evidence_id: str, cutoff: datetime,
                    db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    out = svc.list_conflicts(db, cutoff)
    for item in out["conflicts"] + out["superseded_conflicts"]:
        if item["id"] == evidence_id:
            return item
    raise HTTPException(404, "conflict not visible at cutoff")


@router.get("/quant2/cross-source/coverage")
def coverage(cutoff: datetime | None = None,
             db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    return svc.coverage_report(db, cutoff)


@router.post("/quant2/cross-source/sources/seed")
def seed(db: Session = Depends(get_db),
         user: User = Depends(require_operator)):
    return svc.seed_source_lineage(db)


class CompareIn(BaseModel):
    data_domain: str
    security_id: str
    on_date: date
    left_source: str
    right_source: str
    cutoff: datetime
    scope: str = "CURRENT"
    prev_date: date | None = None


@router.post("/quant2/cross-source/compare")
def compare(body: CompareIn, db: Session = Depends(get_db),
            user: User = Depends(require_operator)):
    try:
        if body.data_domain == "STOCK_DAILY":
            out = svc.compare_stock_daily(
                db, body.security_id, body.on_date, body.left_source,
                body.right_source, body.cutoff, scope=body.scope)
        elif body.data_domain == "CORPORATE_ACTION":
            out = svc.compare_corporate_actions(
                db, body.security_id, body.on_date, body.left_source,
                body.right_source, body.cutoff, scope=body.scope)
        elif body.data_domain == "ADJUST_FACTOR":
            out = svc.compare_adjust_factors(
                db, body.security_id, body.on_date, body.left_source,
                body.right_source, body.cutoff,
                prev_effective_date=body.prev_date, scope=body.scope)
        else:
            raise ValueError(
                f"compare not wired for domain {body.data_domain}")
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    out.pop("independence", None)
    return out


class GovernanceIn(BaseModel):
    action: str
    basis: str
    scope: str
    selected_candidate_source: str | None = None
    selected_candidate_record_id: str | None = None


@router.post("/quant2/cross-source/conflicts/{evidence_id}/actions")
def governance(evidence_id: str, body: GovernanceIn,
               db: Session = Depends(get_db),
               user: User = Depends(require_operator)):
    try:
        return svc.record_governance_action(
            db, evidence_id, body.action, actor=user.username,
            basis=body.basis, scope=body.scope,
            selected_candidate_source=body.selected_candidate_source,
            selected_candidate_record_id=
            body.selected_candidate_record_id)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


class SampleIn(BaseModel):
    security_id: str
    limit_recent: int = 10


@router.post("/quant2/cross-source/sample-validation")
def sample_validation(body: SampleIn, db: Session = Depends(get_db),
                      user: User = Depends(require_operator)):
    if not settings.akshare_enabled:
        raise HTTPException(409, "AKSHARE_ENABLED=false; task disabled")
    try:
        out = svc.run_small_sample_validation(
            db, AkshareProvider(), body.security_id,
            limit_recent=body.limit_recent)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    for comp in out["comparisons"]:
        comp.pop("independence", None)
    return out
