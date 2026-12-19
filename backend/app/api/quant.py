"""Unified quant API (Q02/Q03). Default-off, owner-isolated, read-only.

When QUANT_ENABLED is not true every route here answers 404, so the feature
is indistinguishable from absent. Jobs only ever forecast from authorised,
cutoff-filtered snapshots; there is no trading, order or ledger surface.
"""
import math
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from statistics import pstdev
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import quant_service
from app.api.deps import get_current_user, require_csrf
from app.database import get_db
from app import quant_data
from app.models import (BenchmarkObservation, DailyQuote, Fund, QuantForecast,
                        QuantJob, QuantModelVersion, User, UserSession)
from app.quant2.api.gate_deps import blocked_http, require_operator
from app.quant2.services import research_gate_service as gate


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
        "duration_seconds": (
            (job.finished_at - job.started_at).total_seconds()
            if job.started_at and job.finished_at else None),
        "archive_status": gate.ARCHIVE_STATUS,
        "gate": gate.archive_payload(run_id=job.id, kind="quant_job",
                                     data_snapshot_hash=job.snapshot_hash),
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
    except gate.ResearchGateBlocked as exc:
        raise blocked_http(exc) from None
    except LookupError:
        raise HTTPException(status_code=404, detail="Fund not found") from None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)[:300]) from None
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return _job_out(job)


@router.post("/quant/jobs")
def create_job(payload: JobCreate, response: Response,
               user: User = Depends(require_operator),
               db: Session = Depends(get_db)):
    return _create(payload, user, db, response)


@router.post("/quant/backtests")
def create_backtest(payload: BacktestCreate, response: Response,
                    user: User = Depends(require_operator),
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
    """Legacy forecasts: archive metadata only, never prediction
    evidence or model input (D02-B-C01)."""
    stmt = select(QuantJob).where(
        QuantJob.owner_id == user.id, QuantJob.fund_id == fund_id,
        QuantJob.status == "succeeded")
    if job_id:
        stmt = stmt.where(QuantJob.id == job_id)
    job = db.scalar(stmt.order_by(QuantJob.finished_at.desc(),
                                  QuantJob.created_at.desc()).limit(1))
    return {"fund_id": fund_id,
            "job": _job_out(job) if job else None,
            "forecasts": [],
            "archive_status": gate.ARCHIVE_STATUS,
            "gate": gate.archive_payload(
                run_id=job.id if job else None, kind="forecast",
                data_snapshot_hash=job.snapshot_hash if job else None)}


def _nav_points(db: Session, fund: Fund) -> list[dict]:
    """Real imported NAV history for one fund, oldest first.

    Basis: accumulated NAV (total return) when every point carries it,
    else unit NAV; labelled in the response, never silently mixed.
    """
    rows = db.scalars(select(DailyQuote).where(
        DailyQuote.market == fund.market, DailyQuote.code == fund.code,
        DailyQuote.share_class == fund.share_class, DailyQuote.kind == "nav",
    ).order_by(DailyQuote.day)).all()
    points = []
    for row in rows:
        payload = row.payload or {}
        try:
            unit = float(payload["value"])
        except (KeyError, TypeError, ValueError):
            continue
        accumulated = payload.get("accumulated_nav")
        points.append({
            "date": row.day,
            "unit_nav": unit,
            "accumulated_nav": float(accumulated) if accumulated is not None else None,
            "available_at": payload.get("available_at"),
            "source": payload.get("source"),
        })
    basis = ("total_return" if points and all(
        p["accumulated_nav"] is not None for p in points) else "unit_nav")
    for point in points:
        point["value"] = (point["accumulated_nav"] if basis == "total_return"
                          else point["unit_nav"])
        point["nav_basis"] = basis
    return points


def _pct(value: float | None) -> float | None:
    return round(value * 100, 4) if value is not None else None


@router.get("/quant/funds/{fund_id}/nav-stats")
def fund_nav_stats(fund_id: str, limit: int = 500,
                   _user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """Read-only real NAV series + risk stats for the Quant Lab UI.

    Stats are computed over the full imported history; the returned
    series is the most recent `limit` points. Empty history returns
    explicit nulls (the UI shows an empty state, never demo numbers).
    """
    fund = db.get(Fund, fund_id)
    if fund is None:
        raise HTTPException(status_code=404, detail="Fund not found")
    limit = max(1, min(limit, 2000))
    points = _nav_points(db, fund)
    stats: dict = {
        "points": len(points), "nav_basis": points[0]["nav_basis"] if points else None,
        "first_date": points[0]["date"] if points else None,
        "latest_date": points[-1]["date"] if points else None,
        "latest_unit_nav": points[-1]["unit_nav"] if points else None,
        "latest_value": points[-1]["value"] if points else None,
        "latest_available_at": points[-1]["available_at"] if points else None,
        "source": points[-1]["source"] if points else None,
        "return_30d_pct": None, "return_30d_from": None,
        "volatility_annual_pct": None, "max_drawdown_pct": None,
        "drawdown_peak_date": None, "drawdown_trough_date": None,
        "disclosed_points": sum(1 for p in points if p["available_at"]),
    }
    if len(points) >= 2:
        latest = points[-1]
        anchor_date = latest["date"] - timedelta(days=30)
        anchor = None
        for point in points:
            if point["date"] <= anchor_date:
                anchor = point
        if anchor is not None and anchor["value"] > 0:
            stats["return_30d_pct"] = _pct(latest["value"] / anchor["value"] - 1)
            stats["return_30d_from"] = anchor["date"]
        log_returns = [math.log(b["value"] / a["value"])
                       for a, b in zip(points, points[1:])
                       if a["value"] > 0 and b["value"] > 0]
        if len(log_returns) >= 2:
            # ~252 disclosure steps/year annualisation, labelled as such.
            stats["volatility_annual_pct"] = _pct(pstdev(log_returns) * math.sqrt(252))
        peak_value, peak_date = points[0]["value"], points[0]["date"]
        worst, worst_peak, worst_trough = 0.0, None, None
        for point in points:
            if point["value"] > peak_value:
                peak_value, peak_date = point["value"], point["date"]
            drawdown = point["value"] / peak_value - 1 if peak_value > 0 else 0.0
            if drawdown < worst:
                worst, worst_peak, worst_trough = drawdown, peak_date, point["date"]
        stats["max_drawdown_pct"] = _pct(worst)
        stats["drawdown_peak_date"] = worst_peak
        stats["drawdown_trough_date"] = worst_trough
    series = [{
        "date": p["date"], "value": p["value"], "unit_nav": p["unit_nav"],
        "accumulated_nav": p["accumulated_nav"],
        "available_at": p["available_at"], "source": p["source"],
    } for p in points[-limit:]]
    return {"fund_id": fund_id, "stats": stats, "series": series,
            "gate": gate.gate_payload(gate.RAW_BROWSE),
            "archive_status": gate.ARCHIVE_STATUS}


def _pinball(actual: float, quantile_value: float, tau: float) -> float:
    diff = actual - quantile_value
    return max(tau * diff, (tau - 1) * diff)


@router.get("/quant/validation")
def quant_validation(user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    """Forward-validation scoring for the owner's succeeded forecast jobs.

    A forecast step matures only when a later NAV disclosure exists whose
    available_at has passed; immature steps stay 'pending' and are never
    scored early. Pinball/CRPS-approx follow quant/mini.score_quantiles.
    """
    now = datetime.now(timezone.utc)
    jobs = db.scalars(select(QuantJob).where(
        QuantJob.owner_id == user.id, QuantJob.status == "succeeded",
        QuantJob.job_type == "forecast",
    ).order_by(QuantJob.created_at.desc()).limit(50)).all()
    results = []
    for job in jobs:
        fund = db.get(Fund, job.fund_id)
        snapshot_series = (job.snapshot or {}).get("series", [])
        snapshot_last = snapshot_series[-1]["nav_date"] if snapshot_series else None
        basis = snapshot_series[0].get("nav_basis") if snapshot_series else None
        forecasts = db.scalars(select(QuantForecast).where(
            QuantForecast.job_id == job.id, QuantForecast.owner_id == user.id,
        ).order_by(QuantForecast.step)).all()
        actuals: list[float] = []
        if fund is not None and snapshot_last:
            for point in _nav_points(db, fund):
                if point["date"].isoformat() <= snapshot_last:
                    continue
                available = point["available_at"]
                if not available:
                    continue  # undisclosed/unknown disclosure time: not mature
                try:
                    available_dt = datetime.fromisoformat(
                        str(available).replace("Z", "+00:00"))
                except ValueError:
                    continue
                if available_dt.tzinfo is None:
                    available_dt = available_dt.replace(tzinfo=timezone.utc)
                if available_dt > now:
                    continue
                actual = (point["accumulated_nav"] if basis == "total_return"
                          else point["unit_nav"])
                if actual is not None:
                    actuals.append(actual)
        matured = min(len(actuals), len(forecasts))
        scoring = None
        if matured:
            pairs = [(actuals[i], forecasts[i]) for i in range(matured)]
            quantile_pairs = [(a, f) for a, f in pairs
                              if f.q10 is not None and f.q50 is not None
                              and f.q90 is not None]
            point_pairs = [(a, float(f.q50 if f.q50 is not None else f.point_value))
                           for a, f in pairs
                           if f.q50 is not None or f.point_value is not None]
            scoring = {"samples": matured}
            if point_pairs:
                scoring["mae_q50"] = round(
                    sum(abs(a - p) for a, p in point_pairs) / len(point_pairs), 6)
            if quantile_pairs:
                per_tau = {}
                for tau, attr in ((0.1, "q10"), (0.5, "q50"), (0.9, "q90")):
                    per_tau[f"pinball_q{int(tau * 100)}"] = round(
                        sum(_pinball(a, float(getattr(f, attr)), tau)
                            for a, f in quantile_pairs) / len(quantile_pairs), 6)
                scoring.update(per_tau)
                scoring["crps_approx"] = round(
                    2 * sum(per_tau.values()) / len(per_tau), 6)
                scoring["coverage_q10_q90"] = round(
                    sum(1 for a, f in quantile_pairs
                        if float(f.q10) <= a <= float(f.q90)) / len(quantile_pairs), 4)
        results.append({
            "job_id": job.id, "model_key": job.model_key, "fund_id": job.fund_id,
            "horizon": job.horizon, "snapshot_last_date": snapshot_last,
            "nav_basis": basis, "forecast_steps": len(forecasts),
            "matured_steps": matured,
            "state": "ARCHIVED",
            "scoring": None,
            "archive_status": gate.ARCHIVE_STATUS,
            "gate": gate.archive_payload(run_id=job.id,
                                         kind="quant_validation",
                                         data_snapshot_hash=job.snapshot_hash),
            "created_at": job.created_at, "finished_at": job.finished_at,
        })
    return {"jobs": results,
            "gate": gate.archive_payload(kind="quant_validation")}


@router.post("/quant/benchmarks", status_code=status.HTTP_201_CREATED)
def import_benchmarks(payload: BenchmarkImport,
                      user: User = Depends(require_operator),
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
