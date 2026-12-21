"""D02-B06 quality governance API. Default off (404); reads login;
writes operator allowlist (empty=nobody) + CSRF. No trading, no
formal-research release path."""
from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf
from app.config import settings
from app.database import get_db
from app.models import Quant2DataQuality, User
from ..services import quality_governance_service as svc

router = APIRouter(tags=["quant2-quality-governance"])


def require_enabled():
    if not settings.quant2_enabled or not settings.quant2_quality_enabled:
        raise HTTPException(status_code=404, detail="Not found")


router.dependencies.append(Depends(require_enabled))


def require_operator(session=Depends(require_csrf)) -> User:
    allowed = {u.strip() for u in settings.quality_operator_usernames.split(",")
               if u.strip()}
    if session.user.username not in allowed:
        raise HTTPException(status_code=403,
                            detail="quality operator permission required")
    return session.user


class RunIn(BaseModel):
    domain: str
    cutoff: datetime
    config: dict | None = None
    rule_version: str = svc.RULE_VERSION
    expected_keys: list[str] | None = None
    expected_reasons: dict | None = None
    expected_reason_evidence: dict | None = None


class RuleIn(BaseModel):
    domain: str
    rule_version: str
    config: dict


class SectionAuditIn(BaseModel):
    domain: str
    cutoff: datetime
    record_ids: list[str]
    config: dict | None = None
    rule_version: str = svc.RULE_VERSION


class AdjudicateIn(BaseModel):
    issue_id: str
    decision: str
    basis: str
    grant_formal: bool = False


@router.get("/quant2/quality-governance/coverage")
def coverage(cutoff: datetime | None = None,
             rule_version: str = svc.RULE_VERSION,
             calendar_market: str | None = None,
             calendar_start: date | None = None,
             calendar_end: date | None = None,
             db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    # R1-P1: partial or reversed calendar scope is a client error,
    # never silently ignored / treated as an empty denominator.
    _given = [calendar_market is not None, calendar_start is not None,
              calendar_end is not None]
    if any(_given) and not all(_given):
        raise HTTPException(
            status_code=422,
            detail="calendar_market, calendar_start and calendar_end "
                   "must be provided together")
    if calendar_start is not None and calendar_end is not None \
            and calendar_start > calendar_end:
        raise HTTPException(status_code=422,
                            detail="calendar_start must be <= calendar_end")
    if calendar_start is not None and calendar_end is not None \
            and (calendar_end - calendar_start).days > 3662:
        raise HTTPException(status_code=422,
                            detail="calendar range exceeds 3662 days")
    try:
        return svc.coverage_report(
            db, cutoff, rule_version=rule_version,
            calendar_market=calendar_market,
            calendar_start=calendar_start, calendar_end=calendar_end)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post("/quant2/quality-governance/rules")
def register_rule(body: RuleIn, db: Session = Depends(get_db),
                  user: User = Depends(require_operator)):
    try:
        row = svc.register_rule_version(
            db, body.domain, body.config, user.username,
            datetime.now(timezone.utc), body.rule_version)
        db.commit()
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(e))
    return {"domain": row.data_domain, "rule_version": row.rule_version,
            "config": row.config, "config_hash": row.config_hash}


@router.get("/quant2/quality-governance/rules/{domain}/{rule_version}")
def get_rule(domain: str, rule_version: str,
             db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    try:
        row = svc.select_rule_version(db, domain, rule_version)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"domain": row.data_domain, "rule_version": row.rule_version,
            "config": row.config, "config_hash": row.config_hash,
            "actor": row.actor}


@router.post("/quant2/quality-governance/section-audit")
def section_audit(body: SectionAuditIn, db: Session = Depends(get_db),
                  user: User = Depends(require_operator)):
    try:
        return svc.audit_section_by_ids(
            db, body.domain, body.record_ids, body.cutoff, body.config,
            body.rule_version)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.get("/quant2/quality-governance/historical")
def historical(cutoff: datetime, db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    return svc.historical_quality(db, cutoff)


@router.get("/quant2/quality-governance/issues")
def issues(domain: str | None = None, limit: int = 100,
           db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    q = select(Quant2DataQuality).where(
        Quant2DataQuality.check_name.like("b06:%"))
    if domain:
        q = q.where(Quant2DataQuality.entity_type == domain)
    rows = db.scalars(q.order_by(Quant2DataQuality.checked_at.desc())
                      .limit(min(limit, 500))).all()
    return {"items": [{"id": r.id, "domain": r.entity_type,
                       "entity_key": r.entity_key, "check": r.check_name,
                       "status": r.status, "detail": r.detail}
                      for r in rows]}


@router.post("/quant2/quality-governance/run")
def run(body: RunIn, db: Session = Depends(get_db),
        user: User = Depends(require_operator)):
    try:
        return svc.run_quality(
            db, body.domain, body.cutoff, user.username,
            datetime.now(timezone.utc), body.config, body.rule_version,
            expected_keys=body.expected_keys,
            expected_reasons=body.expected_reasons,
            expected_reason_evidence=body.expected_reason_evidence)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post("/quant2/quality-governance/adjudicate")
def adjudicate(body: AdjudicateIn, db: Session = Depends(get_db),
               user: User = Depends(require_operator)):
    try:
        row = svc.adjudicate(db, body.issue_id, body.decision, body.basis,
                             user.username, datetime.now(timezone.utc),
                             grant_formal=body.grant_formal)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {"id": row.id, "decision": row.decision,
            "formal_research_eligible": False}
