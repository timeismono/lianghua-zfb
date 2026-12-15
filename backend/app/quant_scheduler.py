"""Background quant scheduler: `python -m app.quant_scheduler [--once]`.

Claims pending jobs (row-locked on PostgreSQL), dispatches the stored
snapshot to the isolated worker, persists forecasts/evaluation or the
failure reason. A failing job or a not-yet-migrated database never kills
the loop, and nothing here can reach holdings, the ledger or any broker.
"""
import sys
import time

from app import quant_service
from app.config import settings
from app.database import SessionLocal


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    once = "--once" in argv
    while True:
        try:
            with SessionLocal() as db:
                job = quant_service.run_once(db)
            if job is not None:
                print(f"quant job {job.id} {job.model_key} -> {job.status}", flush=True)
                if once:
                    return 0
                continue  # drain the queue before sleeping
        except Exception as exc:  # e.g. migration not applied yet; keep retrying
            print(f"quant scheduler waiting: {type(exc).__name__}", flush=True)
            if once:
                return 1
        if once:
            return 0
        time.sleep(max(0.5, settings.quant_scheduler_poll_seconds))


if __name__ == "__main__":
    raise SystemExit(main())
