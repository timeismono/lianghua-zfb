"""Controlled INDEX_DAILY lineage seed into the business DB (C18).

Owner approval (2026-12-26): csindex/cni admission preparation +
lineage seed into the business DB. Scope is exactly the 3
INDEX_DAILY records (akshare_sina_index / akshare_csindex /
akshare_cni) from cross_source_service.SOURCE_LINEAGE -- NOT the
full 16-record catalog. Authorization stays UNVERIFIED and
independence stays UNKNOWN on every record (C18 terms check found
no permission granting systematic collection; sina is a licensed
redistributor of publisher values, negative evidence only). This
seed grants no VERIFIED, no formal use, no collection admission.

Flow (one-off container only, long-running api never restarted):
  dry-run -> zero writes, identity/count/catalog verification
  seed    -> register the 3 records (idempotent: identical latest
             version = DUPLICATE, zero new rows)
  seed again -> all DUPLICATE (idempotency proof)
  status  -> read-only recount + pairwise independence UNKNOWN

Switches: exactly QUANT2_ENABLED + QUANT2_CROSS_SOURCE_ENABLED
true in the one-off container; operator list empty (this script
calls the service layer directly inside the approved one-off,
never the HTTP API). Identity-locked db/user/alembic; writes only
when sync_running=0; any assertion failure aborts before commit
of further records (each register commits its own row, so the
pre-checks run before the first write).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

EXPECTED_DB = "private_fund_manager"
EXPECTED_USER = "pfm"
EXPECTED_ALEMBIC = "0032_quant2_c09_cov"
PROVIDERS = ("akshare_sina_index", "akshare_csindex", "akshare_cni")
PAIRS = (("akshare_sina_index", "akshare_csindex"),
         ("akshare_sina_index", "akshare_cni"),
         ("akshare_csindex", "akshare_cni"))


def fail(msg):
    print(json.dumps({"status": "FAILED", "error": msg},
                     ensure_ascii=False))
    sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("dry-run", "seed", "status"))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    # Switch discipline inside the one-off container.
    on = sorted(k for k, v in os.environ.items()
                if k.endswith("_ENABLED") and v == "true")
    if on != ["QUANT2_CROSS_SOURCE_ENABLED", "QUANT2_ENABLED"]:
        fail(f"one-off switches on={on}, expected exactly QUANT2 + "
             "QUANT2_CROSS_SOURCE")
    for var in ("CROSS_SOURCE_OPERATOR_USERNAMES",
                "CALENDAR_REVIEWER_USERNAMES",
                "QUALITY_OPERATOR_USERNAMES",
                "CORP_ACTION_REVIEWER_USERNAMES"):
        if os.environ.get(var):
            fail(f"{var} must be empty in the one-off container")

    sys.path.insert(0, "/app")
    from sqlalchemy import func, select, text
    from app.database import SessionLocal
    from app.models import (
        Quant2CalendarAnnouncement, Quant2CalendarAnnouncementReview,
        Quant2CalendarSnapshot, Quant2Fund, Quant2FundHolding,
        Quant2FundNav, Quant2IndexDaily, Quant2NewsEntityLink,
        Quant2NewsFundImpact, Quant2NewsItem,
        Quant2SourceLineageVersion, Quant2SyncRun,
        Quant2TradingCalendar)
    from app.quant2.services import cross_source_service as svc

    catalog = [r for r in svc.SOURCE_LINEAGE
               if r["data_domain"] == "INDEX_DAILY"]
    if sorted(r["provider_id"] for r in catalog) != sorted(PROVIDERS):
        fail("catalog INDEX_DAILY providers mismatch: "
             f"{[r['provider_id'] for r in catalog]}")
    for rec in catalog:
        if rec["authorization_status"] != "UNVERIFIED":
            fail(f"{rec['provider_id']} authorization not UNVERIFIED")
        if rec["independence_status"] != "UNKNOWN":
            fail(f"{rec['provider_id']} independence not UNKNOWN")
        if "terms_check" not in (rec.get("detail") or {}):
            fail(f"{rec['provider_id']} detail lacks C18 terms_check")

    db = SessionLocal()
    try:
        ident = db.execute(text(
            "SELECT current_database(), current_user")).one()
        if (ident[0], ident[1]) != (EXPECTED_DB, EXPECTED_USER):
            fail(f"identity lock: db={ident[0]} user={ident[1]}")
        alembic = db.execute(text(
            "SELECT version_num FROM alembic_version")).scalar()
        if alembic != EXPECTED_ALEMBIC:
            fail(f"alembic={alembic}, expected {EXPECTED_ALEMBIC}")

        def counts():
            def c(model):
                return db.scalar(select(func.count()).select_from(model))
            return {
                "lineage_total": c(Quant2SourceLineageVersion),
                "funds": c(Quant2Fund), "nav": c(Quant2FundNav),
                "holdings_q2": c(Quant2FundHolding),
                "news": c(Quant2NewsItem),
                "links": c(Quant2NewsEntityLink),
                "impacts": c(Quant2NewsFundImpact),
                "announcements": c(Quant2CalendarAnnouncement),
                "reviews": c(Quant2CalendarAnnouncementReview),
                "snapshots": c(Quant2CalendarSnapshot),
                "trading_calendar": c(Quant2TradingCalendar),
                "index_daily": c(Quant2IndexDaily),
                "sync_running": db.scalar(select(func.count())
                    .select_from(Quant2SyncRun)
                    .where(Quant2SyncRun.status == "running")),
            }

        def lineage_rows():
            rows = db.scalars(select(Quant2SourceLineageVersion)
                              .order_by(
                                  Quant2SourceLineageVersion.provider_id,
                                  Quant2SourceLineageVersion.version)
                              ).all()
            return [{
                "id": r.id, "provider_id": r.provider_id,
                "data_domain": r.data_domain, "version": r.version,
                "authorization_status": r.authorization_status,
                "independence_status": r.independence_status,
                "basis_level": r.basis_level,
                "available_at": (r.available_at.isoformat()
                                 if r.available_at else None),
                "available_at_basis": r.available_at_basis,
                "raw_payload_hash": r.raw_payload_hash,
            } for r in rows]

        before = counts()
        if before["sync_running"] != 0:
            fail(f"sync_running={before['sync_running']}, refuse write")
        existing = lineage_rows()
        non_index = [r for r in existing
                     if r["data_domain"] != "INDEX_DAILY"]
        if non_index:
            fail(f"unexpected non-INDEX_DAILY lineage rows: {non_index}")

        result = {"mode": args.mode, "db": ident[0], "user": ident[1],
                  "alembic": alembic, "counts_before": before,
                  "lineage_before": existing,
                  "catalog_providers": list(PROVIDERS),
                  "formal_use_allowed": False,
                  "verified_count": 0}

        if args.mode == "dry-run":
            result["status"] = "DRY_RUN_WOULD_SEED"
            result["would_register"] = [
                p for p in PROVIDERS
                if p not in {r["provider_id"] for r in existing}]
        elif args.mode == "seed":
            observed = datetime.now(timezone.utc)
            outcomes = []
            for rec in catalog:
                out = svc.register_source_lineage(
                    db, rec, observed_at=observed)
                outcomes.append({"provider_id": rec["provider_id"],
                                 **out})
            result["observed_at"] = observed.isoformat()
            result["outcomes"] = outcomes
            inserted = sum(1 for o in outcomes
                           if o["status"] == "INSERTED")
            result["status"] = ("SEEDED" if inserted else
                                "ALREADY_SEEDED_IDEMPOTENT")
        else:
            result["status"] = "STATUS"

        after = counts()
        result["counts_after"] = after
        result["lineage_after"] = lineage_rows()
        # Nothing outside lineage may move; lineage moves by at most
        # the 3 approved records and only in seed mode.
        for key in before:
            if key == "lineage_total":
                continue
            if after[key] != before[key]:
                fail(f"count {key} moved {before[key]}->{after[key]}")
        delta = after["lineage_total"] - before["lineage_total"]
        if args.mode != "seed" and delta != 0:
            fail(f"{args.mode} wrote {delta} lineage rows")
        if delta not in (0, 3):
            fail(f"lineage delta={delta}, expected 0 or 3")

        if after["lineage_total"] >= 3:
            cutoff = datetime.now(timezone.utc) + timedelta(minutes=5)
            pairs = {}
            for left, right in PAIRS:
                a = svc.independence_assessment(
                    db, left, right, "INDEX_DAILY", cutoff)
                pairs[f"{left} vs {right}"] = {
                    "status": a.get("status"),
                    "independent_source_count":
                        a.get("independent_source_count")}
                if a.get("independent_source_count") is not None:
                    fail(f"pair {left}/{right} independent count "
                         "not None")
            result["independence_pairs"] = pairs

        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print(json.dumps(result, ensure_ascii=False))
    finally:
        db.close()


if __name__ == "__main__":
    main()
