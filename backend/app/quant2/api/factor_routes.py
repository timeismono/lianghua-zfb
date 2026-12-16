"""S02.2 factor research API under /api/v1/quant2/factors/*.
QUANT2_ENABLED=false (default) -> 404. Reads need login and return persisted
results (GET never recomputes); run POSTs additionally need CSRF and execute
synchronously with a full status machine on the experiment row.
Research only, no trade actions; Qlib/Chronos weight stays 0."""
from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.deps import get_current_user, require_csrf
from app.database import get_db
from app.models import Quant2FactorExperiment, User
from ..services import factor_research_service as fr
from .data_routes import require_quant2_enabled

router = APIRouter(tags=["quant2-factors"],
                   dependencies=[Depends(require_quant2_enabled)])


class ResearchRunIn(BaseModel):
    horizons: list[int] = Field(default=[30, 91, 182, 365], min_length=1, max_length=6)
    lag_days: int = Field(default=2, ge=0, le=30)
    lags: list[int] = Field(default=[2, 3, 5], min_length=1, max_length=5)
    frequency: str = Field(default="semiannual", pattern="^(semiannual|annual)$")
    max_cutoffs: int = Field(default=32, ge=4, le=60)
    bootstrap_iterations: int = Field(default=300, ge=10, le=2000)
    seed: int = 42


def _latest_result(db: Session) -> dict | None:
    exp = fr.latest_experiment(db)
    if exp is None or not exp.result:
        return None
    return exp.result


def _not_run(what: str) -> dict:
    return {"status": "NOT_RUN", "kind": what,
            "note": "尚无持久化因子研究结果：POST /quant2/factors/research/run "
                    "触发（GET 不重算）。"}


@router.get("/quant2/factors")
def factors(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    result = _latest_result(db)
    statuses = ((result or {}).get("factor_status") or {}).get("factors") or {}
    items = []
    for entry in fr.FACTOR_REGISTRY:
        st = statuses.get(entry["factor_id"]) or {}
        items.append({**entry, "research_status": st.get("status"),
                      "primary_12m_pooled": st.get("primary_12m_pooled")})
    return {"factor_version": fr.FACTOR_VERSION, "items": items,
            "research_factors": fr.RESEARCH_FACTORS,
            "status_counts": ((result or {}).get("factor_status") or {})
            .get("status_counts"),
            "last_run_id": (result or {}).get("run_id"),
            "model_weights": {"qlib": 0, "chronos": 0}}


@router.get("/quant2/factors/correlation")
def correlation(db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    result = _latest_result(db)
    if not result or "correlation" not in result:
        return _not_run("correlation")
    return {"run_id": result["run_id"], **result["correlation"]}


@router.get("/quant2/factors/validation")
def validation(db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    """Nested walk-forward + regimes + ablation summary (persisted)."""
    result = _latest_result(db)
    if not result or "nested" not in result:
        return _not_run("validation")
    return {"run_id": result["run_id"], "status": result["status"],
            "sample": result.get("sample"), "nested": result["nested"],
            "regimes": result.get("regimes"),
            "ablation": result.get("ablation"),
            "factor_status": result.get("factor_status")}


@router.get("/quant2/factors/experiments")
def experiments(limit: int = Query(20, ge=1, le=100),
                db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    rows = db.scalars(select(Quant2FactorExperiment).order_by(
        Quant2FactorExperiment.started_at.desc()).limit(limit)).all()
    return {"items": [fr._experiment_out(r) for r in rows]}


@router.get("/quant2/factors/experiments/{run_id}")
def experiment_detail(run_id: str, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    exp = db.get(Quant2FactorExperiment, run_id)
    if exp is None:
        raise HTTPException(404, "experiment not found")
    return {"experiment": fr._experiment_out(exp), "result": exp.result}


@router.post("/quant2/factors/research/run", dependencies=[Depends(require_csrf)])
def research_run(body: ResearchRunIn, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    return fr.run_factor_research(db, body.model_dump(), created_by=user.id,
                                  kind="research")


@router.post("/quant2/factors/ablation/run", dependencies=[Depends(require_csrf)])
def ablation_run(body: ResearchRunIn, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """Ablation needs the full panel/IC/selection pipeline; runs it and
    returns the ablation section plus experiment metadata."""
    result = fr.run_factor_research(db, body.model_dump(), created_by=user.id,
                                    kind="ablation")
    return {"run_id": result.get("run_id"), "status": result.get("status"),
            "experiment": result.get("experiment"),
            "ablation": result.get("ablation"),
            "reason": result.get("reason")}


@router.post("/quant2/factors/experiments", dependencies=[Depends(require_csrf)])
def create_experiment(body: ResearchRunIn, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    return fr.run_factor_research(db, body.model_dump(), created_by=user.id,
                                  kind="research")


@router.get("/quant2/factors/{factor_id}")
def factor_detail(factor_id: str, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    entry = fr._REGISTRY_BY_ID.get(factor_id)
    if entry is None:
        raise HTTPException(404, "factor not found")
    result = _latest_result(db)
    status = (((result or {}).get("factor_status") or {}).get("factors")
              or {}).get(factor_id)
    return {**entry, "research": status,
            "last_run_id": (result or {}).get("run_id")}


@router.get("/quant2/factors/{factor_id}/ic")
def factor_ic(factor_id: str, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    if factor_id not in fr._REGISTRY_BY_ID:
        raise HTTPException(404, "factor not found")
    result = _latest_result(db)
    if not result or "ic" not in result:
        return _not_run("ic")
    rows = [r for r in result["ic"]["results"] if r["factor_id"] == factor_id]
    return {"run_id": result["run_id"], "factor_id": factor_id, "items": rows,
            "attempts_total": result["ic"]["attempts_total"],
            "attempts_with_p_value": result["ic"]["attempts_with_p_value"],
            "fdr_method": result["ic"]["fdr_method"]}
