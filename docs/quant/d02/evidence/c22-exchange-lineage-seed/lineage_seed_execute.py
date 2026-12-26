"""Controlled exchange-official lineage seed into business DB (C22).

Owner approval (2026-12-27): the 4 C21 exchange-official
COMMODITY lineage records seed into the business DB. Scope is
exactly akshare_dce_daily / akshare_czce_daily /
akshare_ine_daily / akshare_gfex_daily -- NOT the full catalog
(26) and NOT the C22 Shenwan/stock records (catalog-only
pending a separate owner decision). DCE has no numeric sample
(anti-bot HTTP 412 BLOCKED both egress in C21, never bypassed)
and is registered honestly as such. The prior 8 records
(INDEX_DAILY 3 + ETF_DAILY 2 + COMMODITY 3) must already be
present and stay untouched; no other lineage rows may exist.
Authorization stays UNVERIFIED and independence stays UNKNOWN
on every record. This seed grants no VERIFIED, no formal
use, no collection admission.

Flow (one-off container only, long-running api never restarted):
  dry-run -> zero writes, identity/count/catalog verification
  seed    -> register the 3 records (idempotent)
  seed again -> all DUPLICATE (idempotency proof)
  status  -> read-only recount + pairwise independence UNKNOWN

Switches: exactly QUANT2_ENABLED + QUANT2_CROSS_SOURCE_ENABLED
true in the one-off container; operator lists empty.
Identity-locked db/user/alembic; writes only when
sync_running=0 (NAV daily batch must have finished);
pre-checks run before the first write.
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
PROVIDERS = ("akshare_dce_daily", "akshare_czce_daily",
             "akshare_ine_daily", "akshare_gfex_daily")
PRIOR_PROVIDERS = ("akshare_sina_index", "akshare_csindex",
                   "akshare_cni", "akshare_em_etf",
                   "akshare_sina_etf",
                   "akshare_sina_futures_main",
                   "akshare_em_futures", "akshare_shfe_daily")
CATALOG_ONLY = ("akshare_sw_industry_index", "akshare_sina",
                "akshare_tx", "baostock")


def fail(msg):
    print(json.dumps({"status": "FAILED", "error": msg},
                     ensure_ascii=False))
    sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("dry-run", "seed", "status"))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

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
        Quant2CalendarSnapshot, Quant2EtfDaily, Quant2Fund,
        Quant2FundHolding, Quant2FundNav, Quant2IndexDaily,
        Quant2NewsEntityLink, Quant2NewsFundImpact, Quant2NewsItem,
        Quant2SourceLineageVersion, Quant2SyncRun,
        Quant2TradingCalendar)
    from app.quant2.services import cross_source_service as svc

    if len(svc.SOURCE_LINEAGE) != 26:
        fail(f"catalog size {len(svc.SOURCE_LINEAGE)} != 26")
    commodity = {r["provider_id"] for r in svc.SOURCE_LINEAGE
                 if r["data_domain"] == "COMMODITY"}
    if commodity != set(PROVIDERS) | {
            "akshare_sina_futures_main", "akshare_em_futures",
            "akshare_shfe_daily"}:
        fail(f"catalog COMMODITY providers mismatch: {commodity}")
    catalog = [r for r in svc.SOURCE_LINEAGE
               if r["provider_id"] in PROVIDERS]
    for rec in catalog:
        if rec["authorization_status"] != "UNVERIFIED":
            fail(f"{rec['provider_id']} authorization not UNVERIFIED")
        if rec["independence_status"] != "UNKNOWN":
            fail(f"{rec['provider_id']} independence not UNKNOWN")
        if rec["units"].get("volume") != "UNKNOWN":
            fail(f"{rec['provider_id']} volume unit not UNKNOWN")
        if rec["units"].get("amount") != "UNKNOWN":
            fail(f"{rec['provider_id']} amount unit not UNKNOWN")
        if rec["units"].get("open_interest") != "UNKNOWN":
            fail(f"{rec['provider_id']} OI unit not UNKNOWN")
    dce = {r["provider_id"]: r for r in catalog}[
        "akshare_dce_daily"]
    if "BLOCKED" not in dce["source_ref"] or \
            "no numeric sample" not in dce["detail"]["gaps"]:
        fail("DCE record must honestly carry BLOCKED/no-sample")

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
                "nav_funds": db.scalar(
                    select(func.count(func.distinct(
                        Quant2FundNav.fund_code)))),
                "holdings_q2": c(Quant2FundHolding),
                "news": c(Quant2NewsItem),
                "links": c(Quant2NewsEntityLink),
                "impacts": c(Quant2NewsFundImpact),
                "announcements": c(Quant2CalendarAnnouncement),
                "reviews": c(Quant2CalendarAnnouncementReview),
                "snapshots": c(Quant2CalendarSnapshot),
                "trading_calendar": c(Quant2TradingCalendar),
                "index_daily": c(Quant2IndexDaily),
                "etf_daily": c(Quant2EtfDaily),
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
        allowed = set(PRIOR_PROVIDERS) | set(PROVIDERS)
        unexpected = [r for r in existing
                      if r["provider_id"] not in allowed]
        if unexpected:
            fail(f"unexpected lineage rows: {unexpected}")
        prior = {r["provider_id"] for r in existing
                 if r["provider_id"] in PRIOR_PROVIDERS}
        if prior != set(PRIOR_PROVIDERS):
            fail(f"prior 8 rows missing: {sorted(prior)}")
        # Exactly one v1 row per provider, total 8 (pre-seed)
        # or 12 (post-seed); anything else fails before writes.
        if len(existing) not in (8, 12):
            fail(f"lineage rows {len(existing)}, expected 8 or 12")
        seen = [r["provider_id"] for r in existing]
        if len(seen) != len(set(seen)):
            fail(f"duplicate provider versions: {seen}")
        for r in existing:
            if r["version"] != "v1":
                fail(f"{r['provider_id']} version {r['version']} != v1")
            if r["authorization_status"] != "UNVERIFIED":
                fail(f"{r['provider_id']} authorization not UNVERIFIED")
            if r["independence_status"] != "UNKNOWN":
                fail(f"{r['provider_id']} independence not UNKNOWN")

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
        for key in before:
            if key == "lineage_total":
                continue
            if after[key] != before[key]:
                fail(f"count {key} moved {before[key]}->{after[key]}")
        delta = after["lineage_total"] - before["lineage_total"]
        if args.mode != "seed" and delta != 0:
            fail(f"{args.mode} wrote {delta} lineage rows")
        if delta not in (0, 4):
            fail(f"lineage delta={delta}, expected 0 or 4")

        present = {r["provider_id"]
                   for r in result["lineage_after"]
                   if r["provider_id"] in PROVIDERS}
        if present == set(PROVIDERS):
            cutoff = datetime.now(timezone.utc) + timedelta(minutes=5)
            pairs = []
            for left, right in (
                    ("akshare_sina_futures_main",
                     "akshare_dce_daily"),
                    ("akshare_sina_futures_main",
                     "akshare_czce_daily"),
                    ("akshare_sina_futures_main",
                     "akshare_ine_daily"),
                    ("akshare_sina_futures_main",
                     "akshare_gfex_daily"),
                    ("akshare_czce_daily",
                     "akshare_ine_daily")):
                a = svc.independence_assessment(
                    db, left, right, "COMMODITY", cutoff)
                pairs.append({
                    "pair": f"{left} vs {right}",
                    "status": a.get("status"),
                    "independent_source_count":
                        a.get("independent_source_count")})
                if a.get("independent_source_count") is not None:
                    fail(f"{left} pair independent count not None")
                if a.get("status") != "UNKNOWN":
                    fail(f"{left} pair status "
                         f"{a.get('status')} != UNKNOWN")
            result["independence_pairs"] = pairs

        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print(json.dumps(result, ensure_ascii=False))
    finally:
        db.close()


if __name__ == "__main__":
    main()
