"""Controlled full-market NAV batch runner (owner-approved 2026-12-25).

Runs INSIDE the api container (PYTHONPATH=/app) as a one-off process whose
environment temporarily sets QUANT2_ENABLED=true and AKSHARE_ENABLED=true;
the long-running api service keeps every switch off. This script refuses
to collect unless exactly those two switches are on and the scheduler /
observation / formal-research switches are off.

Semantics preserved from the existing services (no new collection logic):
- nav_batch_service queue in quant2_sync_runs.params: priority order,
  checkpoint after every fund, daily_limit (default 200) and batch_size
  (default 20) from settings, failed funds stay queued until the attempts
  cap (settings.quant2_max_retries; C25: suspected-deterministic
  no-NAV-page failures exhaust after 1 attempt) and remain in the
  failed record with the original error.
- sync_service.sync_nav: per-fund transaction, idempotent upsert,
  legacy quant2_fund_nav.available_at stays NULL / basis 'unknown'
  (AKShare gives no disclosure time; never fabricated or backfilled),
  append-only versions get available_at = first-observed server time
  (BACKFILL_FIRST_OBSERVED for history older than 7 days).
- AKShare is owner-authorised for personal research only; this runner is
  MORE conservative than settings: provider retries=1 (no retry storm;
  a failed fund is retried on a later manual run via the queue) and a
  2s minimum interval between upstream calls. Any rate-limit-looking
  error, or >=3 failures in one batch, pauses the queue and stops.

Queue refill is chunked (default 500 codes) instead of enqueueing all
~30,915 funds at once: params JSON is rewritten at every checkpoint, so
a full-market queue would rewrite megabytes per fund. Selection is
deterministic, skips funds that already have NAV rows, funds already
queued/done in any nav_batch run, and funds whose failed attempts are
exhausted (re-queue those explicitly with --include-failed after a
cooldown). Order (owner-approved 2026-12-28): P1 = funds with portfolio
holdings rows first; then ordinary funds in code order; money-market
funds (fund_type contains 货币) and back-end-load funds (name contains
后端) go last, code order within the deferred group. Deferred is NOT
exclusion: when the refill limit reaches them they enqueue normally
(their no-NAV-page failures still exhaust after one attempt, C25).

Usage (one-off container; see docs/quant/d02/D02-NAV-BATCH-FIRST-RUN-*.md):
  python scripts/nav_batch_controlled.py status
  python scripts/nav_batch_controlled.py enqueue --limit 500
  python scripts/nav_batch_controlled.py run --batches 1 --batch-size 5
  python scripts/nav_batch_controlled.py run --batches 9   # 20/batch
  python scripts/nav_batch_controlled.py report
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, "/app")

from sqlalchemy import func, select  # noqa: E402

from app.config import settings  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models import (Quant2Fund, Quant2FundHolding, Quant2FundNav,  # noqa: E402
                        Quant2FundNavVersion, Quant2SyncRun)
from app.quant2.providers.akshare_provider import AkshareProvider  # noqa: E402
from app.quant2.services import nav_batch_service as batch  # noqa: E402

# Failure classification single source of truth lives in
# nav_batch_service (C25): the stop latch below and the service's
# retry-exhaustion cap share the exact same regexes/classifier, so
# they cannot drift. Suspected-deterministic, not proven; no-page
# failures do not by themselves trip the stop latch.
RATE_LIMIT_RE = batch.RATE_LIMIT_RE
NO_NAV_PAGE_RE = batch.NO_NAV_PAGE_RE
FAIL_STOP_PER_BATCH = 3
# C25 audit guard: no-page exhaustion assumes the page shape is
# fund-specific (neighbours succeed). If a whole sub-batch returns
# no-page errors with ZERO successes, the likelier cause is an
# upstream-wide HTML/WAF response -- exhausting then would silently
# drop every fund that night (default enqueue skips exhausted).
# Trip the pause latch instead; damage is bounded to one sub-batch
# and the exhausted few stay re-queueable via --include-failed.
NO_PAGE_STOP_PER_BATCH = 10


def _switches() -> dict:
    return {k: getattr(settings, k) for k in dir(settings)
            if k.endswith("_enabled")}


def _guard_collect() -> None:
    sw = _switches()
    print("SWITCHES " + json.dumps(sw, sort_keys=True), flush=True)
    if not (settings.quant2_enabled and settings.akshare_enabled):
        raise SystemExit("REFUSED: QUANT2_ENABLED and AKSHARE_ENABLED must "
                         "both be true in this one-off process env")
    on = [k for k, v in sw.items()
           if v and k not in ("quant2_enabled", "akshare_enabled")]
    if on:
        raise SystemExit(f"REFUSED: unexpected switches on: {on}")


def _counts(db) -> dict:
    return {
        "funds": db.scalar(select(func.count()).select_from(Quant2Fund)),
        "nav_rows": db.scalar(select(func.count()).select_from(Quant2FundNav)),
        "nav_funds": db.scalar(select(func.count(
            func.distinct(Quant2FundNav.fund_code)))),
        "nav_versions": db.scalar(select(func.count()).select_from(
            Quant2FundNavVersion)),
        "holdings_q2": db.scalar(select(func.count()).select_from(
            Quant2FundHolding)),
    }


def _known_codes(db) -> tuple[set, set, dict]:
    """(queued_or_done, exhausted_failed, failed_record) across all runs."""
    queued_done, exhausted, failed = set(), set(), {}
    for run in db.scalars(select(Quant2SyncRun).where(
            Quant2SyncRun.job_type == batch.JOB)).all():
        s = batch._state(run)
        queued_done |= {q["code"] for q in s["queue"]} | set(s["done"])
        for code, rec in (s["failed"] or {}).items():
            failed[code] = rec
            if code not in {q["code"] for q in s["queue"]}:
                exhausted.add(code)
    return queued_done, exhausted, failed


def cmd_status(db, _args) -> dict:
    return {"counts": _counts(db), "batch": batch.status(db),
            "switches": _switches(),
            "batch_size_setting": settings.quant2_nav_batch_size,
            "daily_limit_setting": settings.quant2_nav_daily_limit,
            "interval_setting": settings.quant2_request_interval_seconds,
            "max_retries_setting": settings.quant2_max_retries}


def is_deferred_enqueue(name, fund_type) -> bool:
    """Money-market / back-end-load funds refill last (never excluded).

    Classification is exactly the owner-approved substring rule on the
    profile fields as stored: fund_type contains 货币, or name contains
    后端. NULL/empty fields are ordinary (not deferred)."""
    return "货币" in (fund_type or "") or "后端" in (name or "")


def order_enqueue_candidates(rows, p1_codes) -> list:
    """Pure refill ordering over (code, name, fund_type) rows.

    Groups: P1 (holdings) first -- even if deferred, P1 priority is
    unchanged -- then ordinary funds, then deferred funds; code order
    inside every group. Returns the FULL ordered item list; the caller
    slices the refill limit, so a tight limit prefers ordinary funds
    while a sufficient limit still selects deferred funds (no
    exclusion)."""
    def rank(row):
        code, name, fund_type = row
        if code in p1_codes:
            group = 0
        elif is_deferred_enqueue(name, fund_type):
            group = 2
        else:
            group = 1
        return (group, code)
    return [{"code": code,
             "priority": "P1" if code in p1_codes else "P3",
             "deferred": is_deferred_enqueue(name, fund_type)}
            for code, name, fund_type in sorted(rows, key=rank)]


def cmd_enqueue(db, args) -> dict:
    _guard_collect()
    queued_done, exhausted, _ = _known_codes(db)
    has_nav = set(db.scalars(select(Quant2FundNav.fund_code).distinct()).all())
    p1 = set(db.scalars(select(Quant2FundHolding.fund_code).distinct()).all())
    skip = queued_done | has_nav
    if not args.include_failed:
        skip |= exhausted
    rows = [tuple(r) for r in db.execute(
        select(Quant2Fund.code, Quant2Fund.name, Quant2Fund.fund_type)
        .order_by(Quant2Fund.code)).all()
        if r[0] not in skip]
    ordered = order_enqueue_candidates(rows, p1)
    selected = ordered[:args.limit]
    items = [{"code": i["code"], "priority": i["priority"]}
             for i in selected]
    res = batch.enqueue(db, items)
    # remaining_unqueued keeps its pre-C33 meaning: candidates not
    # selected by this refill (all groups), i.e. still awaiting a
    # future refill. Deferred counts are reported separately so the
    # composition change is visible, never hidden in the total.
    return {"selected": len(items),
            "selected_p1": sum(1 for i in selected
                               if i["priority"] == "P1"),
            "selected_deferred": sum(1 for i in selected if i["deferred"]),
            "deferred_candidates": sum(1 for i in ordered if i["deferred"]),
            "remaining_unqueued": len(ordered) - len(items),
            "p1_codes": sorted(p1), **{k: res[k] for k in
            ("run_id", "added", "queue", "done", "day", "day_count")},
            "rejected": res["rejected"]}


def cmd_run(db, args) -> dict:
    _guard_collect()
    # Unpause only on explicit operator run; pause flag is the stop latch.
    st = batch.status(db)
    if st.get("paused"):
        print("QUEUE_PAUSED -> resuming for this controlled run", flush=True)
        batch.set_paused(db, False)
    provider = AkshareProvider(interval=2.0, retries=1)
    out = {"batches": [], "processed": 0, "succeeded": 0, "failed": 0,
           "stopped_reason": None,
           "started_at": datetime.now(timezone.utc).isoformat()}
    for i in range(args.batches):
        t0 = time.monotonic()
        r = batch.run_batch(db, provider, batch_size=args.batch_size,
                            daily_limit=settings.quant2_nav_daily_limit)
        secs = round(time.monotonic() - t0, 1)
        fails = [x for x in r.get("results", []) if x["status"] == "failed"]
        for f in fails:
            f["failure_class"] = batch.classify_nav_failure(f.get("error"))
        ok = [x for x in r.get("results", []) if x["status"] == "succeeded"]
        out["processed"] += r["processed"]
        out["succeeded"] += len(ok)
        out["failed"] += len(fails)
        summary = {"batch_index": i, "seconds": secs,
                   "processed": r["processed"], "succeeded": len(ok),
                   "failed": len(fails), "reason": r.get("reason"),
                   "queue": r.get("queue"), "done": r.get("done"),
                   "day": r.get("day"), "day_count": r.get("day_count"),
                   "results": r.get("results", [])}
        out["batches"].append(summary)
        print("BATCH " + json.dumps(summary, ensure_ascii=False), flush=True)
        rate_limited = [f for f in fails
                        if f["failure_class"] == "rate_limit"]
        other_fails = [f for f in fails if f["failure_class"] == "other"]
        no_page_fails = [f for f in fails
                         if f["failure_class"] == "upstream_no_nav_page"]
        summary["failed_by_class"] = {
            c: sum(1 for f in fails if f["failure_class"] == c)
            for c in ("rate_limit", "upstream_no_nav_page", "other")}
        if rate_limited:
            out["stopped_reason"] = "rate_limit_error"
        elif len(other_fails) >= FAIL_STOP_PER_BATCH:
            out["stopped_reason"] = f"other_failures>={FAIL_STOP_PER_BATCH}_in_batch"
        elif len(no_page_fails) >= NO_PAGE_STOP_PER_BATCH and not ok:
            out["stopped_reason"] = (
                f"no_page_failures>={NO_PAGE_STOP_PER_BATCH}_zero_success_in_batch")
        elif r["processed"] == 0:
            out["stopped_reason"] = r.get("reason") or "no_progress"
        if out["stopped_reason"]:
            if out["stopped_reason"] in (
                    "rate_limit_error",
                    f"other_failures>={FAIL_STOP_PER_BATCH}_in_batch",
                    f"no_page_failures>={NO_PAGE_STOP_PER_BATCH}_zero_success_in_batch"):
                batch.set_paused(db, True)
                print("QUEUE_PAUSED stop latch set", flush=True)
            break
    out["finished_at"] = datetime.now(timezone.utc).isoformat()
    out["counts_after"] = _counts(db)
    out["batch_status"] = batch.status(db)
    return out


def cmd_report(db, _args) -> dict:
    def grouped(col, model):
        return {str(k): v for k, v in db.execute(
            select(col, func.count()).group_by(col)).all()}
    per_fund = db.execute(
        select(Quant2FundNav.fund_code, func.count(),
               func.min(Quant2FundNav.nav_date),
               func.max(Quant2FundNav.nav_date))
        .group_by(Quant2FundNav.fund_code)
        .order_by(Quant2FundNav.fund_code)).all()
    sample = []
    for code, n, dmin, dmax in per_fund[:5] + per_fund[-5:]:
        latest = db.scalar(select(Quant2FundNav).where(
            Quant2FundNav.fund_code == code)
            .order_by(Quant2FundNav.nav_date.desc()))
        sample.append({"code": code, "rows": n,
                       "min_date": str(dmin), "max_date": str(dmax),
                       "latest_unit_nav": str(latest.unit_nav),
                       "latest_accum": (str(latest.accumulated_nav)
                                        if latest.accumulated_nav is not None
                                        else None)})
    runs = db.scalars(select(Quant2SyncRun).where(
        Quant2SyncRun.job_type.in_((batch.JOB, "sync_nav")))
        .order_by(Quant2SyncRun.started_at.desc()).limit(30)).all()
    _, exhausted, failed = _known_codes(db)
    return {
        "counts": _counts(db),
        "legacy_available_at_basis": grouped(
            Quant2FundNav.available_at_basis, Quant2FundNav),
        "legacy_available_at_null": db.scalar(select(func.count()).where(
            Quant2FundNav.available_at.is_(None))),
        "legacy_quality": grouped(Quant2FundNav.quality_status, Quant2FundNav),
        "version_basis": grouped(Quant2FundNavVersion.available_at_basis,
                                 Quant2FundNavVersion),
        "version_basis_level": grouped(Quant2FundNavVersion.basis_level,
                                       Quant2FundNavVersion),
        "version_available_at_null": db.scalar(select(func.count()).where(
            Quant2FundNavVersion.available_at.is_(None))),
        "version_disclosed_null": db.scalar(select(func.count()).where(
            Quant2FundNavVersion.disclosed_at.is_(None),
            Quant2FundNavVersion.disclosed_on.is_(None))),
        "accum_null_rows": db.scalar(select(func.count()).where(
            Quant2FundNav.accumulated_nav.is_(None))),
        "per_fund_rows_min_max": (
            [min(r[1] for r in per_fund), max(r[1] for r in per_fund)]
            if per_fund else None),
        "sample_funds": sample,
        "failed_record": failed,
        "exhausted_failed_codes": sorted(exhausted),
        "batch_status": batch.status(db),
        "recent_runs": [{"job": r.job_type, "status": r.status,
                         "fetched": r.fetched, "inserted": r.inserted,
                         "updated": r.updated, "skipped": r.skipped,
                         "invalid": r.invalid, "cursor": r.cursor,
                         "error": (r.error or "")[:300] or None,
                         "started_at": str(r.started_at),
                         "finished_at": str(r.finished_at)} for r in runs],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    e = sub.add_parser("enqueue")
    e.add_argument("--limit", type=int, default=500)
    e.add_argument("--include-failed", action="store_true")
    r = sub.add_parser("run")
    r.add_argument("--batches", type=int, default=1)
    r.add_argument("--batch-size", type=int,
                   default=settings.quant2_nav_batch_size)
    sub.add_parser("report")
    args = ap.parse_args()
    with SessionLocal() as db:
        fn = {"status": cmd_status, "enqueue": cmd_enqueue,
              "run": cmd_run, "report": cmd_report}[args.cmd]
        result = fn(db, args)
    print("RESULT_JSON_BEGIN")
    print(json.dumps(result, ensure_ascii=False, indent=1, default=str))
    print("RESULT_JSON_END")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
