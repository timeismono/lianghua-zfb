"""S02 screener API under /api/v1/quant2/screener/*.
QUANT2_ENABLED=false (default) -> 404. Reads need login; run/config/compare
POSTs additionally need CSRF. Research only, no trade actions."""
from __future__ import annotations
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.api.deps import get_current_user, require_csrf
from app.config import settings
from app.database import get_db
from app.models import (Quant2FactorStabilityRun, Quant2Fund,
                        Quant2FundFactorSnapshot, Quant2FundScreeningResult,
                        Quant2ScreeningConfig, Quant2ScreeningRun,
                        Quant2ValidationRun, User)
from ..services import screener_service as svc
from ..services import validation_service as vsvc
from .data_routes import require_quant2_enabled

router = APIRouter(tags=["quant2-screener"], dependencies=[Depends(require_quant2_enabled)])


def _run_out(r: Quant2ScreeningRun) -> dict:
    return {"id": r.id, "status": r.status, "criteria": r.criteria,
            "config_version": r.config_version, "as_of_date": str(r.as_of_date),
            "model_version": r.model_version, "total_funds": r.total_funds,
            "scored": r.scored, "excluded": r.excluded, "summary": r.summary,
            "error": r.error,
            "started_at": r.started_at.isoformat() if r.started_at else None,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None}


def _result_out(db: Session, r: Quant2FundScreeningResult) -> dict:
    f = db.get(Quant2Fund, r.fund_code)
    return {"fund_code": r.fund_code, "name": f.name if f else None,
            "category": r.category, "share_class": r.share_class,
            "coverage_grade": r.coverage_grade, "coverage": r.coverage,
            "eligible": r.eligible, "exclusion_reason": r.exclusion_reason,
            "composite_score": float(r.composite_score) if r.composite_score is not None else None,
            "return_score": float(r.return_score) if r.return_score is not None else None,
            "risk_score": float(r.risk_score) if r.risk_score is not None else None,
            "stability_score": float(r.stability_score) if r.stability_score is not None else None,
            "cost_score": float(r.cost_score) if r.cost_score is not None else None,
            "category_rank": r.category_rank, "category_size": r.category_size,
            "confidence": r.confidence, "rationale": r.rationale,
            # S02.1 confidence detail (back-compat: rationale keeps everything)
            "confidence_detail": (r.rationale or {}).get("confidence_detail"),
            "peer_entity_count": (r.rationale or {}).get("peer_entity_count"),
            "entity_key": (r.rationale or {}).get("entity_key"),
            "cost_analysis": (r.rationale or {}).get("cost_analysis")}


@router.get("/quant2/screener/status")
def status(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    last = db.scalar(select(Quant2ScreeningRun).order_by(Quant2ScreeningRun.started_at.desc()))
    return {"quant2_enabled": settings.quant2_enabled,
            "scheduler_enabled": settings.quant2_scheduler_enabled,
            "coverage": svc.coverage_summary(db),
            "last_run": _run_out(last) if last else None,
            "model_weights": {"qlib": 0, "chronos": 0},
            "note": "Historical descriptive scoring; not a prediction or trade signal."}


@router.get("/quant2/screener/categories")
def categories(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return {"categories": svc.coverage_summary(db)["categories"],
            "all": list(svc.CATEGORIES)}


@router.get("/quant2/screener/coverage")
def coverage(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return svc.coverage_summary(db)


class RunIn(BaseModel):
    criteria: dict = Field(default_factory=dict)
    as_of_date: date | None = None


@router.post("/quant2/screener/run", dependencies=[Depends(require_csrf)])
def run(body: RunIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    r = svc.run_screening(db, body.criteria, as_of=body.as_of_date, created_by=user.id)
    return _run_out(r)


@router.get("/quant2/screener/runs")
def runs(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db),
         user: User = Depends(get_current_user)):
    rows = db.scalars(select(Quant2ScreeningRun)
                      .order_by(Quant2ScreeningRun.started_at.desc()).limit(limit)).all()
    return {"items": [_run_out(r) for r in rows]}


@router.get("/quant2/screener/runs/{run_id}")
def run_detail(run_id: str, db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    r = db.get(Quant2ScreeningRun, run_id)
    if r is None:
        raise HTTPException(404, "run not found")
    return _run_out(r)


@router.get("/quant2/screener/rankings")
def rankings(run_id: str = "", category: str = "", q: str = "",
             sort: str = Query("composite", pattern="^(composite|risk|return|stability|cost)$"),
             limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
             db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if not run_id:
        last = db.scalar(select(Quant2ScreeningRun).where(
            Quant2ScreeningRun.status == "COMPLETED")
            .order_by(Quant2ScreeningRun.started_at.desc()))
        if last is None:
            return {"run_id": None, "total": 0, "items": [],
                    "note": "no completed screening run yet"}
        run_id = last.id
    col = {"composite": Quant2FundScreeningResult.composite_score,
           "risk": Quant2FundScreeningResult.risk_score,
           "return": Quant2FundScreeningResult.return_score,
           "stability": Quant2FundScreeningResult.stability_score,
           "cost": Quant2FundScreeningResult.cost_score}[sort]
    stmt = select(Quant2FundScreeningResult).where(
        Quant2FundScreeningResult.run_id == run_id,
        Quant2FundScreeningResult.eligible.is_(True))
    if category:
        stmt = stmt.where(Quant2FundScreeningResult.category == category)
    if q:
        stmt = stmt.where(Quant2FundScreeningResult.fund_code.like(f"%{q}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(col.desc().nulls_last()).limit(limit).offset(offset)).all()
    return {"run_id": run_id, "total": total, "items": [_result_out(db, r) for r in rows]}


@router.get("/quant2/screener/exclusions")
def exclusions(run_id: str = "", limit: int = Query(50, ge=1, le=500),
               offset: int = Query(0, ge=0), db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    if not run_id:
        last = db.scalar(select(Quant2ScreeningRun).where(
            Quant2ScreeningRun.status == "COMPLETED")
            .order_by(Quant2ScreeningRun.started_at.desc()))
        if last is None:
            return {"run_id": None, "total": 0, "items": []}
        run_id = last.id
    stmt = select(Quant2FundScreeningResult).where(
        Quant2FundScreeningResult.run_id == run_id,
        Quant2FundScreeningResult.eligible.is_(False))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Quant2FundScreeningResult.fund_code)
                      .limit(limit).offset(offset)).all()
    return {"run_id": run_id, "total": total, "items": [_result_out(db, r) for r in rows]}


@router.get("/quant2/screener/funds/{code}/analysis")
def analysis(code: str, db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    out = svc.fund_analysis(db, code)
    if out is None:
        raise HTTPException(404, "Fund not in data center")
    last = db.scalar(select(Quant2FundScreeningResult).where(
        Quant2FundScreeningResult.fund_code == code)
        .order_by(Quant2FundScreeningResult.id.desc()))
    out["latest_screening"] = _result_out(db, last) if last else None
    fund_obj = db.get(Quant2Fund, code)
    out["entity_key"] = vsvc.fund_entity_key(fund_obj)
    out["cost_analysis"] = vsvc.cost_analysis(
        fund_obj, out.get("factors"),
        gross_return=(out.get("factors") or {}).get("return_1y"))
    if last:
        snap = db.scalar(select(Quant2FundFactorSnapshot).where(
            Quant2FundFactorSnapshot.run_id == last.run_id,
            Quant2FundFactorSnapshot.fund_code == code))
        fund = db.get(Quant2Fund, code)
        out["research_report"] = svc.research_report(last, fund, snap.factors if snap else None)
    return out


class CompareIn(BaseModel):
    codes: list[str] = Field(min_length=2, max_length=10)


@router.post("/quant2/screener/compare", dependencies=[Depends(require_csrf)])
def compare(body: CompareIn, db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    return svc.compare_funds(db, body.codes)


@router.get("/quant2/screener/configs")
def configs(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    svc.get_or_create_default_config(db)
    rows = db.scalars(select(Quant2ScreeningConfig)
                      .order_by(Quant2ScreeningConfig.name, Quant2ScreeningConfig.version)).all()
    return {"items": [{"id": c.id, "name": c.name, "version": c.version,
                       "weights": c.weights, "gates": c.gates,
                       "category_weights": c.category_weights} for c in rows]}


class ConfigIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    weights: dict
    gates: dict = Field(default_factory=dict)
    category_weights: dict = Field(default_factory=dict)


@router.post("/quant2/screener/configs", dependencies=[Depends(require_csrf)])
def create_config(body: ConfigIn, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    if set(body.weights) != set(svc.DEFAULT_WEIGHTS) or abs(sum(body.weights.values()) - 100) > 0.01:
        raise HTTPException(422, "weights must cover 5 dimensions and sum to 100")
    latest = db.scalar(select(func.max(Quant2ScreeningConfig.version)).where(
        Quant2ScreeningConfig.name == body.name)) or 0
    cfg = Quant2ScreeningConfig(name=body.name, version=latest + 1, weights=body.weights,
                                gates={**svc.DEFAULT_GATES, **body.gates},
                                category_weights=body.category_weights or svc.CATEGORY_WEIGHTS,
                                created_by=user.id)
    db.add(cfg); db.commit(); db.refresh(cfg)
    return {"id": cfg.id, "name": cfg.name, "version": cfg.version, "weights": cfg.weights}


def _persisted_out(run, kind: str) -> dict:
    if run is None:
        return {"status": "NOT_RUN", "kind": kind,
                "note": f"尚无持久化{kind}结果：POST /quant2/screener/{kind}/run 触发（GET 不重算）。"}
    return {"id": run.id, "status": run.status, "params": run.params,
            "error": run.error,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "result": run.result}


@router.get("/quant2/screener/confidence")
def confidence(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    return vsvc.latest_confidence(db, limit=limit)


@router.get("/quant2/screener/stability")
def stability(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    last = db.scalar(select(Quant2FactorStabilityRun)
                     .order_by(Quant2FactorStabilityRun.started_at.desc()))
    return _persisted_out(last, "stability")


class StabilityRunIn(BaseModel):
    as_of_date: date | None = None


@router.post("/quant2/screener/stability/run", dependencies=[Depends(require_csrf)])
def stability_run(body: StabilityRunIn, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    return _persisted_out(vsvc.run_stability(db, body.as_of_date, created_by=user.id),
                          "stability")


@router.get("/quant2/screener/validation")
def validation(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """S02.1 v2 result, latest persisted run (GET never recomputes)."""
    last = db.scalar(select(Quant2ValidationRun)
                     .order_by(Quant2ValidationRun.started_at.desc()))
    return _persisted_out(last, "validation")


class ValidationRunIn(BaseModel):
    horizon_days: int = Field(default=365, ge=30, le=1095)
    lags: list[int] = Field(default=[2, 3, 5], min_length=1, max_length=5)
    bootstrap_iterations: int = Field(default=500, ge=10, le=2000)
    seed: int = 42


@router.post("/quant2/screener/validation/run", dependencies=[Depends(require_csrf)])
def validation_run(body: ValidationRunIn, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    if any(lag < 0 or lag > 30 for lag in body.lags):
        raise HTTPException(422, "lags must be within 0..30 days")
    return _persisted_out(vsvc.run_validation(db, body.model_dump(), created_by=user.id),
                          "validation")
