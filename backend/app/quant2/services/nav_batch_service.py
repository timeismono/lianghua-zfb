"""S01.1-04 prioritized NAV batch collection.

Queue state lives in quant2_sync_runs (job_type='nav_batch', one active row;
params holds queue/done/failed/paused/daily counters) so no new table is
needed and state survives restarts (断点续传). Priorities: P0 user watchlist,
P1 current holdings, P2 key pool, P3 rest. Each fund is collected through
sync_service.sync_nav (incremental, idempotent upsert, quality checks).
Conservative defaults come from settings; nothing auto-starts.
"""
from __future__ import annotations
import copy
import re
from datetime import date, datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified
from app.config import settings
from app.models import Quant2SyncRun
from ..providers.base import DataProvider, valid_fund_code
from . import sync_service

PRIORITIES = ("P0", "P1", "P2", "P3")
JOB = "nav_batch"

# Single source of truth for NAV failure classification (C25). The
# controlled runner (backend/scripts/nav_batch_controlled.py) imports
# these instead of keeping its own copies, so the stop-latch class and
# the retry-exhaustion class can never drift apart.
RATE_LIMIT_RE = re.compile(
    r"429|rate.?limit|too many|限流|频繁|forbidden|403", re.IGNORECASE)
# Fund-specific upstream page shape (observed 2026-12-25/26 batches):
# money-market funds have no Data_netWorthTrend variable on the eastmoney
# page and back-end-load share classes return an HTML page instead of
# the JS payload, while neighbouring funds succeed. Classification is
# suspected-deterministic, NOT proven: it only shortens the retry cap
# (see run_batch); it never excludes a fund, upgrades any status, or
# grants formal use. The failed record keeps the original error and the
# fund stays re-queueable via the runner's explicit --include-failed.
NO_NAV_PAGE_RE = re.compile(
    r"Data_netWorthTrend is not defined|Unexpected token '<'")
FAILURE_RATE_LIMIT = "rate_limit"
FAILURE_NO_NAV_PAGE = "upstream_no_nav_page"
FAILURE_OTHER = "other"


def classify_nav_failure(error: str | None) -> str:
    """rate_limit > upstream_no_nav_page > other (runner latch order)."""
    err = str(error or "")
    if RATE_LIMIT_RE.search(err):
        return FAILURE_RATE_LIMIT
    if NO_NAV_PAGE_RE.search(err):
        return FAILURE_NO_NAV_PAGE
    return FAILURE_OTHER


def _now():
    return datetime.now(timezone.utc)


def _active(db: Session) -> Quant2SyncRun | None:
    return db.scalar(select(Quant2SyncRun).where(
        Quant2SyncRun.job_type == JOB,
        Quant2SyncRun.status.in_(("queued", "paused", "running")))
        .order_by(Quant2SyncRun.started_at.desc()))


def _state(run: Quant2SyncRun) -> dict:
    # Deep copy (C25 fix): params is plain JSON (no MutableDict), so a
    # shallow copy shares queue/done/failed with the ORM value and
    # in-place appends compare equal old-vs-new -- SQLAlchemy then
    # skips the UPDATE and an enqueue into an existing active run is
    # silently lost while reporting added>0 (reproduced in C25 tests:
    # --include-failed re-queue never landed). Deep copy + flag_modified
    # in _save make every checkpoint actually persist.
    p = copy.deepcopy(run.params or {})
    p.setdefault("queue", []); p.setdefault("done", []); p.setdefault("failed", {})
    p.setdefault("paused", False); p.setdefault("day", None); p.setdefault("day_count", 0)
    return p


def _save(db: Session, run: Quant2SyncRun, state: dict) -> None:
    run.params = state  # reassign so JSON change is tracked
    flag_modified(run, "params")
    run.cursor = state["done"][-1] if state["done"] else None
    db.commit(); db.refresh(run)


def enqueue(db: Session, items: list[dict], provider: str = "akshare") -> dict:
    """items: [{code, priority}]. Dedupes against queue and done."""
    run = _active(db)
    if run is None:
        run = Quant2SyncRun(job_type=JOB, provider=provider, status="queued", params={})
        db.add(run); db.commit(); db.refresh(run)
    state = _state(run)
    known = {q["code"] for q in state["queue"]} | set(state["done"])
    # dedupe against the most recent finished batch too (repeat enqueue)
    last = db.scalar(select(Quant2SyncRun).where(
        Quant2SyncRun.job_type == JOB, Quant2SyncRun.id != run.id)
        .order_by(Quant2SyncRun.started_at.desc()))
    if last is not None:
        known |= set(_state(last)["done"])
    added, rejected = 0, []
    for it in items:
        code, pri = str(it.get("code", "")), str(it.get("priority", "P3")).upper()
        if not valid_fund_code(code) or pri not in PRIORITIES:
            rejected.append(it); continue
        if code in known:
            continue
        state["queue"].append({"code": code, "priority": pri, "attempts": 0})
        known.add(code); added += 1
    state["queue"].sort(key=lambda q: PRIORITIES.index(q["priority"]))
    _save(db, run, state)
    return {"run_id": run.id, "added": added, "rejected": rejected, **status(db)}


def status(db: Session) -> dict:
    run = _active(db)
    if run is None:
        last = db.scalar(select(Quant2SyncRun).where(Quant2SyncRun.job_type == JOB)
                         .order_by(Quant2SyncRun.started_at.desc()))
        if last is None:
            return {"active": False, "queue": 0, "done": 0, "failed": {}, "paused": False}
        s = _state(last)
        return {"active": False, "run_id": last.id, "run_status": last.status,
                "queue": len(s["queue"]), "done": len(s["done"]),
                "failed": s["failed"], "paused": s["paused"],
                "day": s["day"], "day_count": s["day_count"]}
    s = _state(run)
    return {"active": True, "run_id": run.id, "run_status": run.status,
            "queue": len(s["queue"]), "queue_head": s["queue"][:10],
            "done": len(s["done"]), "failed": s["failed"], "paused": s["paused"],
            "day": s["day"], "day_count": s["day_count"],
            "batch_size": settings.quant2_nav_batch_size,
            "daily_limit": settings.quant2_nav_daily_limit}


def set_paused(db: Session, paused: bool) -> dict:
    run = _active(db)
    if run is None:
        return {"active": False, "paused": paused}
    state = _state(run); state["paused"] = paused
    run.status = "paused" if paused else "queued"
    _save(db, run, state)
    return status(db)


def run_batch(db: Session, provider: DataProvider,
              batch_size: int | None = None, daily_limit: int | None = None,
              today: date | None = None) -> dict:
    """Process up to batch_size funds (priority order), honoring daily limit,
    pause flag and per-fund retry cap. Safe to re-run: done funds are skipped,
    NAV upserts are idempotent, failed funds stay queued until attempts cap.
    C25: a suspected-deterministic no-NAV-page failure exhausts after ONE
    attempt (cap 1) instead of burning settings.quant2_max_retries daily
    slots; transient/other failures keep the full retry cap. Funds already
    queued with attempts>=1 exhaust on their next no-page failure -- history
    is never rewritten retroactively."""
    batch_size = batch_size or settings.quant2_nav_batch_size
    daily_limit = daily_limit or settings.quant2_nav_daily_limit
    today = (today or date.today()).isoformat()
    run = _active(db)
    if run is None:
        return {"processed": 0, "reason": "no_active_queue", **status(db)}
    state = _state(run)
    if state["paused"]:
        return {"processed": 0, "reason": "paused", **status(db)}
    if state["day"] != today:
        state["day"], state["day_count"] = today, 0
    processed, results = 0, []
    while state["queue"] and processed < batch_size and state["day_count"] < daily_limit:
        item = state["queue"][0]
        code = item["code"]
        try:
            sub = sync_service.sync_nav(db, provider, [code], incremental=True)
        except sync_service.SyncLocked as e:
            # Fresh sync_nav lock held elsewhere: latch paused and
            # return a structured reason instead of crashing the
            # batch (and the daily scheduler). Queue head, done
            # checkpoint and day_count are preserved exactly --
            # nothing was processed, so nothing is counted.
            state["paused"] = True
            run.status = "paused"
            _save(db, run, state)
            return {"processed": processed, "reason": "sync_locked",
                    "detail": str(e), "results": results, **status(db)}
        state["day_count"] += 1; processed += 1
        run.fetched += sub.fetched; run.inserted += sub.inserted
        run.updated += sub.updated; run.skipped += sub.skipped; run.invalid += sub.invalid
        if sub.status == "succeeded":
            state["queue"].pop(0); state["done"].append(code)
            state["failed"].pop(code, None)
            results.append({"code": code, "priority": item["priority"],
                            "status": "succeeded", "inserted": sub.inserted,
                            "fetched": sub.fetched})
        else:
            item["attempts"] += 1
            failure_class = classify_nav_failure(sub.error)
            cap = (1 if failure_class == FAILURE_NO_NAV_PAGE
                   else max(1, settings.quant2_max_retries))
            exhausted = item["attempts"] >= cap
            state["failed"][code] = {"attempts": item["attempts"],
                                     "error": sub.error,
                                     "failure_class": failure_class,
                                     "exhausted": exhausted}
            results.append({"code": code, "priority": item["priority"],
                            "status": "failed", "attempts": item["attempts"],
                            "error": sub.error,
                            "failure_class": failure_class,
                            "exhausted": exhausted})
            if exhausted:
                state["queue"].pop(0)  # exhausted; stays in failed record
            else:
                state["queue"].append(state["queue"].pop(0))  # retry later in queue
        _save(db, run, state)  # checkpoint after every fund (断点续传)
    if not state["queue"]:
        run.status = "succeeded"; run.finished_at = _now(); _save(db, run, state)
    reason = ("daily_limit" if state["day_count"] >= daily_limit and state["queue"]
              else "batch_size" if processed >= batch_size and state["queue"]
              else "queue_empty" if not state["queue"] else None)
    return {"processed": processed, "reason": reason, "results": results, **status(db)}
