"""Quant job lifecycle: snapshot, claim, dispatch to isolated workers, persist.

Safety properties:
- Workers only ever receive the authorised, cutoff-filtered snapshot captured
  at job creation (quant_data whitelists already applied). No URL, path or
  code from a request reaches a worker.
- A job failure is recorded on the job row; it never propagates into the
  main fund-management API.
- Owner isolation is enforced by callers filtering on owner_id; forecasts
  carry owner_id denormalised for the same reason.
"""
import hashlib
import json
import math
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlsplit

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import quant_data
from app.config import settings
from app.models import BenchmarkObservation, Fund, QuantForecast, QuantJob, QuantModelVersion
from app.quant2.services import research_gate_service as gate

MODEL_REGISTRY = {
    "qlib_lgbm": {
        "model_key": "qlib_lgbm",
        "name": "Qlib + LightGBM walk-forward baseline",
        "version_label": "qlib-lgbm-v1",
        "worker": "qlib-worker",
        "quantiles": [],
        "min_history": 120,
        "default_horizon": 20,
    },
    "chronos3_mini": {
        "model_key": "chronos3_mini",
        "name": "Amazon Chronos-3 Mini (local weights, pinned revision)",
        "version_label": "chronos-3-mini@5cb6b99",
        "worker": "chronos-worker",
        "quantiles": [0.1, 0.5, 0.9],
        "min_history": 32,
        "default_horizon": 20,
    },
}
MAX_ATTEMPTS = 3
MAX_PAYLOAD_BYTES = 7_500_000
MAX_RESPONSE_BYTES = 8_000_000


def quant_enabled() -> bool:
    raw = os.getenv("QUANT_ENABLED")
    if raw is not None:
        return raw.strip().lower() in ("1", "true", "yes", "on")
    return settings.quant_enabled


def _worker_url(model_key: str) -> str:
    env = {"qlib_lgbm": "QUANT_QLIB_WORKER_URL", "chronos3_mini": "QUANT_CHRONOS_WORKER_URL"}[model_key]
    default = (settings.quant_qlib_worker_url if model_key == "qlib_lgbm"
               else settings.quant_chronos_worker_url)
    url = os.getenv(env, default)
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.fragment:
        raise RuntimeError("inference_unavailable: worker URL is not an approved internal endpoint")
    return url


def build_snapshot(db: Session, owner_id: str, fund_id: str, cutoff: datetime,
                   cadence: str, benchmark_code: str | None) -> dict:
    """Authorised, cutoff-filtered inputs. Raises ValueError on any gate."""
    gate.require_formal(gate.FORMAL_BACKTEST_MODEL, cutoff=cutoff,
                        reason_codes=("MODEL_INPUT_BLOCKED",))
    points = quant_data.series(db, fund_id, cutoff, cadence)
    benchmark = []
    if benchmark_code:
        rows = db.scalars(select(BenchmarkObservation).where(
            BenchmarkObservation.owner_id == owner_id,
            BenchmarkObservation.index_code == benchmark_code,
            BenchmarkObservation.available_at < cutoff,
        ).order_by(BenchmarkObservation.observation_date)).all()
        previous = None
        for row in rows:
            if not quant_data.allowed("QUANT_SOURCES", row.source):
                raise ValueError("benchmark source not authorised")
            available = row.available_at
            if available.tzinfo is None:  # SQLite may drop tzinfo
                available = available.replace(tzinfo=timezone.utc)
            if previous is not None and (row.observation_date <= previous[0] or available <= previous[1]):
                raise ValueError("benchmark series duplicate or nonchronological")
            previous = (row.observation_date, available)
            benchmark.append({
                "index_code": row.index_code,
                "observation_date": row.observation_date.isoformat(),
                "available_at": available.astimezone(timezone.utc).isoformat(),
                "value": str(row.value),
                "source": row.source,
                "quality_status": row.quality_status,
            })
        if len(benchmark) < 32:
            raise ValueError("benchmark history too short")
    return {"series": points, "benchmark_series": benchmark}


def snapshot_hash(snapshot: dict) -> str:
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def create_job(db: Session, owner_id: str, payload) -> tuple[QuantJob, bool]:
    """Returns (job, created). Idempotency-Key replay returns the same job."""
    # C01: formal forecast/backtest creation hard-blocked before any
    # snapshot/idempotency replay can resurrect a legacy job.
    gate.require_formal(gate.FORMAL_BACKTEST_MODEL,
                        cutoff=getattr(payload, "cutoff_at", None),
                        reason_codes=("MODEL_INPUT_BLOCKED",))
    if payload.idempotency_key:
        existing = db.scalar(select(QuantJob).where(
            QuantJob.owner_id == owner_id,
            QuantJob.idempotency_key == payload.idempotency_key))
        if existing is not None:
            return existing, False
    fund = db.get(Fund, payload.fund_id)
    if fund is None:
        raise LookupError("fund not found")
    cutoff = payload.cutoff_at or datetime.now(timezone.utc)
    snapshot = build_snapshot(db, owner_id, payload.fund_id, cutoff,
                              payload.cadence, payload.benchmark_code)
    minimum = MODEL_REGISTRY[payload.model_key]["min_history"]
    if len(snapshot["series"]) < minimum:
        raise ValueError(
            f"insufficient_history: {payload.model_key} needs >={minimum} disclosures, "
            f"got {len(snapshot['series'])}")
    job = QuantJob(
        owner_id=owner_id, fund_id=fund.id, share_class=fund.share_class,
        job_type=payload.job_type, model_key=payload.model_key, status="pending",
        horizon=payload.horizon, cadence=payload.cadence, cutoff_at=cutoff,
        params={"seed": payload.seed, "benchmark_code": payload.benchmark_code},
        idempotency_key=payload.idempotency_key,
        snapshot=snapshot, snapshot_hash=snapshot_hash(snapshot),
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job, True


def claim_next_job(db: Session, now: datetime | None = None) -> QuantJob | None:
    """Recover stale running jobs, then claim the oldest pending job.

    PostgreSQL: SELECT ... FOR UPDATE SKIP LOCKED so multiple schedulers
    never claim the same row. SQLite (tests) has no row locks; the status
    transition is still a single conditional UPDATE.
    """
    gate.require_formal(gate.FORMAL_BACKTEST_MODEL,
                        reason_codes=("QUEUED_JOB_BLOCKED",))
    now = now or datetime.now(timezone.utc)
    stale_before = now - timedelta(seconds=settings.quant_job_stale_seconds)
    db.execute(update(QuantJob).where(
        QuantJob.status == "running", QuantJob.claimed_at < stale_before,
        QuantJob.attempts < MAX_ATTEMPTS,
    ).values(status="pending", claimed_at=None, started_at=None))
    db.execute(update(QuantJob).where(
        QuantJob.status == "running", QuantJob.claimed_at < stale_before,
        QuantJob.attempts >= MAX_ATTEMPTS,
    ).values(status="failed", failure_reason="worker_timeout: stale claim exceeded max attempts",
             finished_at=now))
    db.commit()

    stmt = (select(QuantJob).where(QuantJob.status == "pending")
            .order_by(QuantJob.created_at, QuantJob.id).limit(1))
    if db.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)
    job = db.scalar(stmt)
    if job is None:
        db.rollback()
        return None
    claimed = db.execute(update(QuantJob).where(
        QuantJob.id == job.id, QuantJob.status == "pending",
    ).values(status="running", claimed_at=now, started_at=now,
             attempts=QuantJob.attempts + 1))
    if claimed.rowcount != 1:  # lost the race on SQLite / non-locking path
        db.rollback()
        return None
    db.commit()
    db.refresh(job)
    return job


def _call_worker(model_key: str, payload: dict) -> dict:
    # R1 last-line gate: before payload construction, URL resolution,
    # any network access or model execution. No caller identity,
    # switch or payload content can bypass the formal block.
    gate.require_formal(gate.FORMAL_BACKTEST_MODEL,
                        reason_codes=("MODEL_EXECUTION_BLOCKED",))
    raw = json.dumps(payload, allow_nan=False).encode("utf-8")
    if len(raw) > MAX_PAYLOAD_BYTES:
        raise ValueError("worker payload too large")
    request = urllib.request.Request(
        _worker_url(model_key), data=raw, method="POST",
        headers={"Content-Type": "application/json"})
    timeout = float(os.getenv("QUANT_WORKER_TIMEOUT_SECONDS",
                              settings.quant_worker_timeout_seconds))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = json.loads(exc.read(4096)).get("detail", "")
        except Exception:
            pass
        kind = "input_rejected" if exc.code == 422 else "inference_unavailable"
        raise RuntimeError(f"{kind}: worker HTTP {exc.code} {detail}".strip()) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"inference_unavailable: worker unreachable ({type(exc).__name__})") from None
    if len(body) > MAX_RESPONSE_BYTES:
        raise RuntimeError("inference_unavailable: worker response too large")
    try:
        result = json.loads(body)
    except ValueError:
        raise RuntimeError("inference_unavailable: worker returned invalid JSON") from None
    if not isinstance(result, dict):
        raise RuntimeError("inference_unavailable: worker returned a non-object result")
    return result


def _validate_result(job: QuantJob, result: dict) -> list[dict]:
    forecasts = result.get("forecasts")
    if not isinstance(forecasts, list) or len(forecasts) != job.horizon:
        raise RuntimeError("inference_unavailable: worker forecast length mismatch")
    cleaned = []
    for expected_step, item in enumerate(forecasts, start=1):
        if not isinstance(item, dict) or item.get("step") != expected_step:
            raise RuntimeError("inference_unavailable: worker forecast steps invalid")
        row = {"step": expected_step}
        for field in ("point_value", "q10", "q50", "q90"):
            value = item.get(field)
            if value is None:
                row[field] = None
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)) \
                    or not math.isfinite(value) or value <= 0:
                raise RuntimeError(f"inference_unavailable: worker {field} not positive/finite")
            row[field] = Decimal(str(value))
        if row["point_value"] is None and row["q50"] is None:
            raise RuntimeError("inference_unavailable: worker forecast has no central value")
        ordered = [row[f] for f in ("q10", "q50", "q90") if row[f] is not None]
        if ordered != sorted(ordered):
            raise RuntimeError("inference_unavailable: worker quantiles out of order")
        cleaned.append(row)
    return cleaned


def _model_version(db: Session, job: QuantJob, result: dict) -> QuantModelVersion:
    label = str(result.get("model_version") or MODEL_REGISTRY[job.model_key]["version_label"])[:120]
    version = db.scalar(select(QuantModelVersion).where(
        QuantModelVersion.model_key == job.model_key,
        QuantModelVersion.version_label == label))
    if version is None:
        version = QuantModelVersion(
            model_key=job.model_key, version_label=label,
            params=result.get("model_params") if isinstance(result.get("model_params"), dict) else {},
            artifact_sha256=result.get("artifact_sha256") if isinstance(
                result.get("artifact_sha256"), str) else None)
        db.add(version)
        db.flush()
    return version


def process_job(db: Session, job: QuantJob, worker_client=None) -> QuantJob:
    """Run one claimed job. Failure is recorded, never raised to callers."""
    gate.require_formal(gate.FORMAL_BACKTEST_MODEL,
                        cutoff=getattr(job, "cutoff_at", None),
                        data_snapshot_hash=getattr(job, "snapshot_hash", None),
                        reason_codes=("QUEUED_JOB_BLOCKED",))
    try:
        snapshot = job.snapshot or {}
        payload = {
            "model_key": job.model_key,
            "job_type": job.job_type,
            "horizon": job.horizon,
            "cadence": job.cadence,
            "cutoff_at": job.cutoff_at.astimezone(timezone.utc).isoformat()
            if job.cutoff_at.tzinfo else job.cutoff_at.replace(tzinfo=timezone.utc).isoformat(),
            "series": snapshot.get("series", []),
            "benchmark_series": snapshot.get("benchmark_series", []),
            "params": {"seed": (job.params or {}).get("seed", 42)},
        }
        result = (worker_client or _call_worker)(job.model_key, payload) \
            if worker_client is None else worker_client(job.model_key, payload)
        forecasts = _validate_result(job, result)
        version = _model_version(db, job, result)
        # Retry-safe: replace any partial forecast rows from an earlier attempt.
        for old in db.scalars(select(QuantForecast).where(QuantForecast.job_id == job.id)):
            db.delete(old)
        db.flush()
        for row in forecasts:
            db.add(QuantForecast(
                job_id=job.id, owner_id=job.owner_id, fund_id=job.fund_id,
                share_class=job.share_class, model_version_id=version.id, **row))
        evaluation = result.get("evaluation") if isinstance(result.get("evaluation"), dict) else {}
        if isinstance(result.get("risk"), dict):
            evaluation = {**evaluation, "risk": result["risk"]}
        if isinstance(result.get("elapsed_ms"), (int, float)):
            evaluation = {**evaluation, "worker_elapsed_ms": result["elapsed_ms"]}
        job.model_version_id = version.id
        job.evaluation = evaluation
        job.failure_reason = None
        job.status = "succeeded"
        job.finished_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as exc:  # failure isolation: main API must not notice
        db.rollback()
        job = db.get(QuantJob, job.id)
        if job is not None and job.status == "running":
            reason = str(exc) if isinstance(exc, (ValueError, RuntimeError)) \
                else f"inference_failed: {type(exc).__name__}"
            job.status = "failed"
            job.failure_reason = reason[:500]
            job.finished_at = datetime.now(timezone.utc)
            db.commit()
    db.refresh(job)
    return job


def run_once(db: Session, worker_client=None) -> QuantJob | None:
    """Background entry: gate-blocked queue is a no-op (job stays
    queued/archived, worker never called, no forecast persisted)."""
    try:
        job = claim_next_job(db)
    except gate.ResearchGateBlocked:
        return None
    if job is None:
        return None
    return process_job(db, job, worker_client=worker_client)
