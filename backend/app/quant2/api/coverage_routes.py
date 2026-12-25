"""C09 coverage-expansion planning API.

QUANT2_ENABLED=false (default) -> 404. Status read requires login
and reports PARTIAL/BLOCKED honestly even while the C09 switch is
off. Plan creation requires login+CSRF+operator allowlist and the
C09 switch (default off -> 403 DISABLED). The execute endpoint
exists only to refuse: a plan never authorises collection, so it
always answers 403 BLOCKED (first real NAV sync scope needs
separate owner approval). Nothing here enqueues or collects.
"""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.config import settings
from app.database import get_db
from app.models import User
from ..services import coverage_expansion_service as svc
from ..services.calendar_governance_service import AuthenticatedPrincipal
from .gate_deps import require_operator

router = APIRouter(tags=["quant2-coverage"])


def require_quant2_enabled():
    if not settings.quant2_enabled:
        raise HTTPException(status_code=404, detail="Not found")


router.dependencies.append(Depends(require_quant2_enabled))


def _disabled():
    return HTTPException(status_code=403, detail={
        "status": "DISABLED",
        "reason": "QUANT2_COVERAGE_EXPANSION_ENABLED=false",
        "collection_authorized": False,
        "formal_research_eligible": False})


@router.get("/quant2/coverage/c09/status")
def c09_status(db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    return svc.status(db)


@router.get("/quant2/coverage/c09/plans/{plan_id}")
def c09_get_plan(plan_id: str, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    if not settings.quant2_coverage_expansion_enabled:
        raise _disabled()
    try:
        return svc.get_plan(db, plan_id)
    except ValueError as e:
        raise HTTPException(404, str(e)) from None


class C09PlanIn(BaseModel):
    name: str
    seed: str
    targets: dict[str, int] | None = None
    source: str = "akshare"
    batch_size: int = 20
    daily_quota_subjects: int = 200
    min_interval_seconds: Decimal = Decimal("1")
    min_nav_points: int = 252
    revision_of_id: str | None = None


@router.post("/quant2/coverage/c09/plans")
def c09_create_plan(body: C09PlanIn, db: Session = Depends(get_db),
                    user: User = Depends(require_operator)):
    if not settings.quant2_coverage_expansion_enabled:
        raise _disabled()
    try:
        return svc.create_plan(
            db, name=body.name, seed=body.seed, targets=body.targets,
            source=body.source, batch_size=body.batch_size,
            daily_quota_subjects=body.daily_quota_subjects,
            min_interval_seconds=body.min_interval_seconds,
            min_nav_points=body.min_nav_points,
            revision_of_id=body.revision_of_id,
            principal=AuthenticatedPrincipal(
                principal_id=user.username, authenticated=True,
                auth_method="session"))
    except svc.C09Disabled:
        raise _disabled() from None
    except ValueError as e:
        db.rollback()
        raise HTTPException(422, str(e)) from None


@router.post("/quant2/coverage/c09/plans/{plan_id}/execute")
def c09_execute_plan(plan_id: str, db: Session = Depends(get_db),
                     user: User = Depends(require_operator)):
    # Deliberately always refused, switch on or off: planning is
    # not collection authorisation.
    try:
        svc.assert_collection_authorized(db, plan_id)
    except svc.CollectionNotAuthorized as e:
        raise HTTPException(status_code=403, detail={
            "status": "BLOCKED",
            "reason": "COLLECTION_NOT_AUTHORIZED",
            "detail": str(e),
            "collection_authorized": False,
            "formal_research_status": "BLOCKED",
            "model_weight": 0}) from None
    except ValueError as e:
        raise HTTPException(404, str(e)) from None
    raise HTTPException(status_code=403, detail={
        "status": "BLOCKED", "reason": "COLLECTION_NOT_AUTHORIZED"})
