"""Unified quant API (Q02/Q03). Default-off, owner-isolated, read-only.

When QUANT_ENABLED is not true every route here answers 404, so the feature
is indistinguishable from absent. Jobs only ever forecast from authorised,
cutoff-filtered snapshots; there is no trading, order or ledger surface.
"""
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import quant_service
from app.api.deps import get_current_user, require_csrf
from app.database import get_db
from app import quant_data
from app.models import (BenchmarkObservation, QuantForecast, QuantJob,
                        QuantModelVersion, User, UserSession)


def require_quant_enabled():
    if not quant_service.quant_enabled():
        raise HTTPException(status_code=404, detail="Not found")


router = APIRouter(tags=["quant"], dependencies=[Depends(require_quant_enabled)])


class JobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")  # no URL/path/code smuggling
    model_key: Literal["qlib_lgbm", "chronos3_mini"]
    job_type: Literal["forecast", "backtest"] = "forecast"
    fund_id: str = Field(min_length=1, max_length=36)
    horizon: int = Field(default=20, ge=1, le=60)  # disclosures, default 20
    cadence: Literal["daily", "weekly", "monthly"] = "daily"
    cutoff_at: AwareDatetime | None = None
    benchmark_code: str | None = Field(default=None, max_length=32,
                                       pattern=r"^[A-Za-z0-9._-]+$")
    seed: int = Field(default=42, ge=0, le=2_147_483_647)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=120,
                                        pattern=r"^[A-Za-z0-9._:-]+$")


class BacktestCreate(JobCreate):
    job_type: Literal["backtest"] = "backtest"


class BenchmarkObservationIn(BaseModel):
    """Owner-submitted authorised index observation. No fetching, ever."""
    model_config = ConfigDict(extra="forbid")
    index_code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9._-]+$")
    name: str | None = Field(default=None, max_length=160)
    obs_date: date
    available_at: AwareDatetime  # disclosure time, timezone required
    value: Decimal = Field(gt=0)
    source: str = Field(min_length=1, max_length=64)

    @field_validator("source", "name")
    @classmethod
    def _strip(cls, value):
        return value.strip() if isinstance(value, str) else value


class BenchmarkImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    observations: list[BenchmarkObservationIn] = Field(min_length=1, max_length=2000)


def _job_out(job: QuantJob) -> dict:
    return {
        "id": job.id,
        "job_type": job.job_type,
        "model_key": job.model_key,
        "model_version_id": job.model_version_id,
        "fund_id": job.fund_id,
        "share_class": job.share_class,
        "status": job.status,
        "horizon": job.horizon,
        "cadence": job.cadence,
        "cutoff_at": job.cutoff_at,
        "snapshot_hash": job.snapshot_hash,
        "snapshot_points": len((job.snapshot or {}).get("series", [])),
        "evaluation": job.evaluation,
        "failure_reason": job.failure_reason,
        "attempts": job.attempts,
        "created_at": job.created_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
    }


@router.get("/quant/models")
def list_models(_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    versions = db.scalars(select(QuantModelVersion).order_by(
        QuantModelVersion.model_key, QuantModelVersion.created_at)).all()
    by_key: dict[str, list[dict]] = {}
    for version in versions:
        by_key.setdefault(version.model_key, []).append({
            "id": version.id, "version_label": version.version_label,
            "params": version.params, "artifact_sha256": version.artifact_sha256,
            "created_at": version.created_at,
        })
    return [{**descriptor, "versions": by_key.get(key, [])}
            for key, descriptor in quant_service.MODEL_REGISTRY.items()]


def _create(payload: JobCreate, user: User, db: Session, response: Response):
    try:
        job, created = quant_service.create_job(db, user.id, payload)
    except LookupError:
        raise HTTPException(status_code=404, detail="Fund not found") from None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)[:300]) from None
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return _job_out(job)


@router.post("/quant/jobs")
def create_job(payload: JobCreate, response: Response,
               user: User = Depends(get_current_user),
               _csrf: UserSession = Depends(require_csrf),
               db: Session = Depends(get_db)):
    return _create(payload, user, db, response)


@router.post("/quant/backtests")
def create_backtest(payload: BacktestCreate, response: Response,
                    user: User = Depends(get_current_user),
                    _csrf: UserSession = Depends(require_csrf),
                    db: Session = Depends(get_db)):
    return _create(payload, user, db, response)


@router.get("/quant/jobs")
def list_jobs(limit: int = 50, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    """Read-only research history for the Quant Lab UI (owner-isolated)."""
    limit = max(1, min(limit, 200))
    jobs = db.scalars(select(QuantJob).where(QuantJob.owner_id == user.id)
                      .order_by(QuantJob.created_at.desc()).limit(limit)).all()
    return [_job_out(job) for job in jobs]


@router.get("/quant/jobs/{job_id}")
def get_job(job_id: str, user: User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    job = db.scalar(select(QuantJob).where(
        QuantJob.id == job_id, QuantJob.owner_id == user.id))
    if job is None:  # other owners' jobs are indistinguishable from absent
        raise HTTPException(status_code=404, detail="Job not found")
    return _job_out(job)


@router.get("/funds/{fund_id}/forecasts")
def fund_forecasts(fund_id: str, job_id: str | None = None,
                   user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    stmt = select(QuantJob).where(
        QuantJob.owner_id == user.id, QuantJob.fund_id == fund_id,
        QuantJob.status == "succeeded")
    if job_id:
        stmt = stmt.where(QuantJob.id == job_id)
    job = db.scalar(stmt.order_by(QuantJob.finished_at.desc(), QuantJob.created_at.desc()).limit(1))
    if job is None:
        return {"fund_id": fund_id, "job": None, "forecasts": []}
    rows = db.scalars(select(QuantForecast).where(
        QuantForecast.job_id == job.id, QuantForecast.owner_id == user.id,
    ).order_by(QuantForecast.step)).all()
    forecasts = []
    for row in rows:
        width = (row.q90 - row.q10) if row.q10 is not None and row.q90 is not None else None
        forecasts.append({
            "step": row.step,
            "target_date": row.target_date,
            "point_value": str(row.point_value) if row.point_value is not None else None,
            "q10": str(row.q10) if row.q10 is not None else None,
            "q50": str(row.q50) if row.q50 is not None else None,
            "q90": str(row.q90) if row.q90 is not None else None,
            # Labelled risk measure: interquantile width in NAV units.
            "quantile_width": str(width) if width is not None else None,
        })
    return {"fund_id": fund_id, "job": _job_out(job), "forecasts": forecasts}


@router.post("/quant/benchmarks", status_code=status.HTTP_201_CREATED)
def import_benchmarks(payload: BenchmarkImport,
                      user: User = Depends(get_current_user),
                      _csrf: UserSession = Depends(require_csrf),
                      db: Session = Depends(get_db)):
    """Import owner-supplied authorised benchmark index observations.

    Atomic batch: any invalid or duplicate row rejects the whole batch
    (422 invalid, 409 duplicate on owner+index_code+obs_date+source).
    Source must already be in the QUANT_SOURCES whitelist, matching the
    snapshot gate, so imported rows are actually usable. Nothing is
    fetched from any third party.
    """
    seen = set()
    rows = []
    for item in payload.observations:
        if not item.source or not quant_data.allowed("QUANT_SOURCES", item.source):
            raise HTTPException(status_code=422,
                                detail="benchmark source not authorised")
        if item.available_at.date() < item.obs_date:
            raise HTTPException(status_code=422,
                                detail="available_at must not precede obs_date")
        key = (item.index_code, item.obs_date, item.source)
        if key in seen:
            raise HTTPException(status_code=409, detail="duplicate observation in batch")
        seen.add(key)
        rows.append(BenchmarkObservation(
            owner_id=user.id, index_code=item.index_code,
            name=item.name or item.index_code, source=item.source,
            observation_date=item.obs_date, available_at=item.available_at,
            value=item.value, quality_status="ok"))
    existing = db.scalars(select(BenchmarkObservation).where(
        BenchmarkObservation.owner_id == user.id,
        BenchmarkObservation.index_code.in_({r.index_code for r in rows}),
    )).all()
    existing_keys = {(r.index_code, r.observation_date, r.source) for r in existing}
    if seen & existing_keys:
        raise HTTPException(status_code=409, detail="benchmark observation already exists")
    db.add_all(rows)
    db.commit()
    return {"created": len(rows),
            "index_codes": sorted({r.index_code for r in rows})}
