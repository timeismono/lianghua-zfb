"""Stale running-lock recovery (data-governance).

A crashed worker must not wedge sync/nav_batch forever: same-job_type
running rows older than quant2_sync_stale_lock_seconds (default 1800)
are marked failed/stale_lock_recovered and the queue proceeds. Fresh
locks still raise SyncLocked; nav_batch latches paused with a
structured reason instead of crashing, preserving queue head, done
checkpoint and day_count exactly. No collection scope expands.
"""
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.config import settings
from app.models import Quant2SyncRun
from app.quant2.services import nav_batch_service as batch
from app.quant2.services import sync_service
from tests.test_quant2_nav_batch import BatchProvider


def _running(db, job_type, age_seconds):
    run = Quant2SyncRun(
        job_type=job_type, provider="akshare", status="running",
        params={}, started_at=datetime.now(timezone.utc)
        - timedelta(seconds=age_seconds))
    db.add(run); db.commit(); db.refresh(run)
    return run


def _seed_queue(db, day_count=5):
    batch.enqueue(db, [{"code": "000001", "priority": "P0"},
                       {"code": "000002", "priority": "P1"}])
    run = batch._active(db)
    state = batch._state(run)
    state["done"] = ["000099"]  # prior checkpoint
    state["day"] = date.today().isoformat()
    state["day_count"] = day_count
    batch._save(db, run, state)
    return run


def test_stale_lock_threshold_default_1800():
    assert settings.quant2_sync_stale_lock_seconds == 1800


def test_stale_sync_nav_lock_recovered_queue_continues(db_session_factory):
    p = BatchProvider()
    with db_session_factory() as db:
        _seed_queue(db)
        stale = _running(db, "sync_nav", 7200)
        r = batch.run_batch(db, p, batch_size=1)
        assert r["processed"] == 1 and r["reason"] == "batch_size"
        assert p.calls == ["000001"]
        db.refresh(stale)
        assert stale.status == "failed"
        assert stale.error.startswith("stale_lock_recovered")
        assert stale.finished_at is not None
        # Checkpoint/day_count advance, never roll back.
        assert r["done"] == 2 and r["queue"] == 1
        assert r["day_count"] == 6
        state = batch._state(batch._active(db))
        assert state["done"] == ["000099", "000001"]
        assert state["queue"][0]["code"] == "000002"


def test_fresh_lock_rejected_batch_pauses_without_counting(db_session_factory):
    p = BatchProvider()
    with db_session_factory() as db:
        _seed_queue(db)
        fresh = _running(db, "sync_nav", 60)
        r = batch.run_batch(db, p, batch_size=10)
        assert r["processed"] == 0 and r["reason"] == "sync_locked"
        assert r["paused"] is True and p.calls == []
        # Nothing processed: queue/done/day_count preserved exactly.
        assert r["queue"] == 2 and r["done"] == 1 and r["day_count"] == 5
        state = batch._state(batch._active(db))
        assert [q["code"] for q in state["queue"]] == ["000001", "000002"]
        assert state["done"] == ["000099"] and state["day_count"] == 5
        db.refresh(fresh)
        assert fresh.status == "running" and fresh.error is None
        # Direct start also still refuses a fresh lock.
        with pytest.raises(sync_service.SyncLocked):
            sync_service._start_run(db, "sync_nav", "akshare", {})


def test_recovery_only_same_job_type_and_disabled_threshold(db_session_factory,
                                                            monkeypatch):
    with db_session_factory() as db:
        other = _running(db, "sync_funds", 7200)
        run = sync_service._start_run(db, "sync_nav", "akshare", {})
        assert run.status == "running"
        db.refresh(other)  # other job's stale row untouched
        assert other.status == "running"
        sync_service._finish(db, run, "succeeded")
        # Threshold <=0 disables recovery (fail-closed).
        monkeypatch.setattr(settings, "quant2_sync_stale_lock_seconds", 0)
        with pytest.raises(sync_service.SyncLocked):
            sync_service._start_run(db, "sync_funds", "akshare", {})
        db.refresh(other)
        assert other.status == "running"
        # All stale rows of the job recover together once enabled.
        monkeypatch.setattr(settings, "quant2_sync_stale_lock_seconds", 1800)
        stale2 = _running(db, "sync_funds", 3600)
        run2 = sync_service._start_run(db, "sync_funds", "akshare", {})
        assert run2.status == "running"
        for old in (other, stale2):
            db.refresh(old)
            assert old.status == "failed"
            assert old.error.startswith("stale_lock_recovered")
        # The recovered rows are queryable audit history, not deleted.
        failed = db.scalars(select(Quant2SyncRun).where(
            Quant2SyncRun.job_type == "sync_funds",
            Quant2SyncRun.status == "failed")).all()
        assert len(failed) == 2
