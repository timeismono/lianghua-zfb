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
from ..services import research_gate_service as gate
from ..services import screener_service as svc
from ..services import validation_service as vsvc
from .data_routes import require_quant2_enabled
from .gate_deps import blocked_http, require_operator

router = APIRouter(tags=["quant2-screener"], dependencies=[Depends(require_quant2_enabled)])


def _run_out(r: Quant2ScreeningRun) -> dict:
    return {"id": r.id, "status": r.status, "criteria": r.criteria,
            "config_version": r.config_version, "as_of_date": str(r.as_of_date),
            "model_version": r.model_version, "total_funds": r.total_funds,
            "scored": r.scored, "excluded": r.excluded, "summary": None,
            "archive_status": gate.ARCHIVE_STATUS,
            "gate": gate.archive_payload(run_id=r.id, kind="screening_run"),
            "error": r.error,
            "started_at": r.started_at.isoformat() if r.started_at else None,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None}


def _result_out(db: Session, r: Quant2FundScreeningResult) -> dict:
    """Archive metadata only; legacy scores/ranks never re-served."""
    return {"fund_code": r.fund_code, "run_id": r.run_id,
            "archive_status": gate.ARCHIVE_STATUS,
            "gate": gate.archive_payload(run_id=r.run_id,
                                         kind="screening_result")}


@router.get("/quant2/screener/status")
def status(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    last = db.scalar(select(Quant2ScreeningRun).order_by(Quant2ScreeningRun.started_at.desc()))
    return {"quant2_enabled": settings.quant2_enabled,
            "scheduler_enabled": settings.quant2_scheduler_enabled,
            "coverage": svc.coverage_summary(db),
            "last_run": _run_out(last) if last else None,
            "model_weights": {"qlib": 0, "chronos": 0},
            "gate": gate.gate_payload(
                gate.FORMAL_SCREENING_RANKING_FACTOR),
            "note": "FORMAL_RESEARCH BLOCKED (D02-B-C01); legacy results "
                    "are LEGACY_UNVERIFIED archive metadata only."}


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


@router.post("/quant2/screener/run")
def run(body: RunIn, db: Session = Depends(get_db),
        user: User = Depends(require_operator)):
    try:
        r = svc.run_screening(db, body.criteria, as_of=body.as_of_date,
                              created_by=user.id)
    except gate.ResearchGateBlocked as exc:
        raise blocked_http(exc) from None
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
    """Legacy ranking archive: metadata only. Scores/ranks are never
    re-served as a formal ranking (old run_id/latest cannot bypass)."""
    run_row = None
    if run_id:
        run_row = db.get(Quant2ScreeningRun, run_id)
    else:
        run_row = db.scalar(select(Quant2ScreeningRun).where(
            Quant2ScreeningRun.status == "COMPLETED")
            .order_by(Quant2ScreeningRun.started_at.desc()))
    archived = 0
    if run_row is not None:
        archived = db.scalar(select(func.count()).select_from(
            Quant2FundScreeningResult).where(
                Quant2FundScreeningResult.run_id == run_row.id)) or 0
    return {"run_id": run_row.id if run_row else None, "total": 0,
            "items": [], "archived_results": int(archived),
            "archive_status": gate.ARCHIVE_STATUS,
            "gate": gate.archive_payload(
                run_id=run_row.id if run_row else None, kind="ranking"),
            "note": "FORMAL_RESEARCH BLOCKED; legacy ranking archived "
                    "LEGACY_UNVERIFIED, not a formal ranking."}


@router.get("/quant2/screener/exclusions")
def exclusions(run_id: str = "", limit: int = Query(50, ge=1, le=500),
               offset: int = Query(0, ge=0), db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    return rankings(run_id=run_id, limit=limit, offset=offset, db=db,
                    user=user)


@router.get("/quant2/screener/funds/{code}/analysis")
def analysis(code: str, db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    out = svc.fund_analysis(db, code)
    if out is None:
        raise HTTPException(404, "Fund not in data center")
    last = db.scalar(select(Quant2FundScreeningResult).where(
        Quant2FundScreeningResult.fund_code == code)
        .order_by(Quant2FundScreeningResult.id.desc()))
    out["latest_screening"] = (
        {"run_id": last.run_id, "fund_code": last.fund_code,
         "archive_status": gate.ARCHIVE_STATUS,
         "gate": gate.archive_payload(run_id=last.run_id,
                                      kind="screening_result")}
        if last else None)
    fund_obj = db.get(Quant2Fund, code)
    out["entity_key"] = vsvc.fund_entity_key(fund_obj)
    out["cost_analysis"] = vsvc.cost_analysis(
        fund_obj, out.get("factors"),
        gross_return=None)
    if last:
        snap = db.scalar(select(Quant2FundFactorSnapshot).where(
            Quant2FundFactorSnapshot.run_id == last.run_id,
            Quant2FundFactorSnapshot.fund_code == code))
        fund = db.get(Quant2Fund, code)
        out["research_report"] = svc.research_report(last, fund, snap.factors if snap else None)
    return out


class CompareIn(BaseModel):
    codes: list[str] = Field(min_length=2, max_length=10)


@router.post("/quant2/screener/compare")
def compare(body: CompareIn, db: Session = Depends(get_db),
            user: User = Depends(require_operator)):
    try:
        return svc.compare_funds(db, body.codes)
    except gate.ResearchGateBlocked as exc:
        raise blocked_http(exc) from None


@router.get("/quant2/screener/configs")
def configs(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    # R1: GET is strictly read-only. Default-config initialisation is
    # a governance write and only happens via the operator POST below;
    # an ordinary read must never INSERT/COMMIT. With no persisted
    # config, return the read-only default definition (id=None).
    rows = db.scalars(select(Quant2ScreeningConfig)
                      .order_by(Quant2ScreeningConfig.name, Quant2ScreeningConfig.version)).all()
    items = [{"id": c.id, "name": c.name, "version": c.version,
              "weights": c.weights, "gates": c.gates,
              "category_weights": c.category_weights,
              "persisted": True} for c in rows]
    if not items:
        items = [{"id": None, "name": "default", "version": 1,
                  "weights": svc.DEFAULT_WEIGHTS, "gates": svc.DEFAULT_GATES,
                  "category_weights": svc.CATEGORY_WEIGHTS,
                  "persisted": False}]
    return {"items": items,
            "gate": gate.gate_payload(gate.QUALITY_DIAGNOSTIC)}


class ConfigIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    weights: dict
    gates: dict = Field(default_factory=dict)
    category_weights: dict = Field(default_factory=dict)


@router.post("/quant2/screener/configs")
def create_config(body: ConfigIn, db: Session = Depends(get_db),
                  user: User = Depends(require_operator)):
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
                "gate": gate.gate_payload(gate.FORMAL_BACKTEST_MODEL),
                "note": "FORMAL_RESEARCH BLOCKED (D02-B-C01); no new "
                        "formal result can be generated."}
    return {"id": run.id, "status": "BLOCKED", "params": run.params,
            "error": run.error,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "result": None, "archive_status": gate.ARCHIVE_STATUS,
            "gate": gate.archive_payload(run_id=run.id, kind=kind)}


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


@router.post("/quant2/screener/stability/run")
def stability_run(body: StabilityRunIn, db: Session = Depends(get_db),
                  user: User = Depends(require_operator)):
    try:
        return _persisted_out(
            vsvc.run_stability(db, body.as_of_date, created_by=user.id),
            "stability")
    except gate.ResearchGateBlocked as exc:
        raise blocked_http(exc) from None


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


@router.post("/quant2/screener/validation/run")
def validation_run(body: ValidationRunIn, db: Session = Depends(get_db),
                   user: User = Depends(require_operator)):
    if any(lag < 0 or lag > 30 for lag in body.lags):
        raise HTTPException(422, "lags must be within 0..30 days")
    try:
        return _persisted_out(
            vsvc.run_validation(db, body.model_dump(), created_by=user.id),
            "validation")
    except gate.ResearchGateBlocked as exc:
        raise blocked_http(exc) from None
