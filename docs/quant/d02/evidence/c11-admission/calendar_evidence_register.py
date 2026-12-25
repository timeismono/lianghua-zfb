"""Controlled calendar-evidence registration (admission review startup).

Registers the C10 2026 transcription evidence as PENDING D01
announcements for owner review. Hard rules enforced here:

- Submitter is the development agent identity below; this script
  NEVER reviews, never grants VERIFIED / admissible / formal use.
  Review requires a designated reviewer in
  CALENDAR_REVIEWER_USERNAMES (default empty = nobody) who is the
  owner, different from the submitter.
- Transcriptions stay STRUCTURED_TRANSCRIPTION; no original-document
  bytes are supplied, so source_document_sha256 stays NULL and the
  evidence never upgrades to an official original by registration.
- observed_at is the server clock at registration (submit_announcement
  default); claimed publication / first-observation times live only
  inside the payload provenance and never backfill availability.
  Unreviewed evidence has available_at = None; after a future review
  availability is max(first_observed, reviewed_at), never earlier.
- Only markets the D01 contract can hold (calendar_service.MARKETS +
  exact OFFICIAL_DOMAINS + DB check constraint) are written. Other
  markets are reported BLOCKED_SCHEMA with no DB write attempt and
  no market falsification.
- Runs in a one-off container with exactly QUANT2_ENABLED=true and
  QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED=true temporarily on; every
  other *_ENABLED switch must be false. The long-running api service
  is never restarted and keeps all switches off.
- Identity-locked: expected database / user / Alembic revision must
  match before any write; counts before/after must differ only by
  the announcements delta. Any mismatch rolls back.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

SUBMITTED_BY = "claude-dev-agent"
TEMP_ON = {"QUANT2_ENABLED", "QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED"}

# OfficialNoticeAdapter closed ranges transcribed from the notices.
# BSE ranges are the notice's own holiday ranges plus its explicitly
# enumerated weekend closures; NASDAQ/NYSE are single-day closures.
CLOSED_RANGES = {
    "BSE": [
        ("2026-01-01", "2026-01-03", "元旦"),
        ("2026-01-04", "2026-01-04", "周末休市"),
        ("2026-02-14", "2026-02-14", "周末休市"),
        ("2026-02-15", "2026-02-23", "春节"),
        ("2026-02-28", "2026-02-28", "周末休市"),
        ("2026-04-04", "2026-04-06", "清明节"),
        ("2026-05-01", "2026-05-05", "劳动节"),
        ("2026-05-09", "2026-05-09", "周末休市"),
        ("2026-06-19", "2026-06-21", "端午节"),
        ("2026-09-20", "2026-09-20", "周末休市"),
        ("2026-09-25", "2026-09-27", "中秋节"),
        ("2026-10-01", "2026-10-07", "国庆节"),
        ("2026-10-10", "2026-10-10", "周末休市"),
    ],
    "NASDAQ": [
        ("2026-01-01", "2026-01-01", "New Year's Day"),
        ("2026-01-19", "2026-01-19", "MLK, Jr. Day"),
        ("2026-02-16", "2026-02-16", "Presidents Day"),
        ("2026-04-03", "2026-04-03", "Good Friday"),
        ("2026-05-25", "2026-05-25", "Memorial Day"),
        ("2026-06-19", "2026-06-19", "Juneteenth"),
        ("2026-07-03", "2026-07-03", "Independence Day (Observed)"),
        ("2026-09-07", "2026-09-07", "Labor Day"),
        ("2026-11-26", "2026-11-26", "Thanksgiving Day"),
        ("2026-12-25", "2026-12-25", "Christmas Day"),
    ],
    # NYSE transcription does not name holidays; names are not invented.
    "NYSE": [
        ("2026-01-01", "2026-01-01", None),
        ("2026-01-19", "2026-01-19", None),
        ("2026-02-16", "2026-02-16", None),
        ("2026-04-03", "2026-04-03", None),
        ("2026-05-25", "2026-05-25", None),
        ("2026-06-19", "2026-06-19", None),
        ("2026-07-03", "2026-07-03", "Closed (observed)"),
        ("2026-09-07", "2026-09-07", None),
        ("2026-11-26", "2026-11-26", None),
        ("2026-12-25", "2026-12-25", None),
    ],
}
REGISTRATION_ID = {
    "BSE": ("北证公告〔2025〕58号", "OFFICIAL_NOTICE_NUMBER"),
    "NASDAQ": ("NASDAQ-2026-HOLIDAY-SCHEDULE-TRANSCRIPTION",
               "INTERNAL_REGISTRATION_KEY_NOT_OFFICIAL_NOTICE_NO"),
    "NYSE": ("NYSE-2026-HOLIDAY-SCHEDULE-TRANSCRIPTION",
             "INTERNAL_REGISTRATION_KEY_NOT_OFFICIAL_NOTICE_NO"),
}


def load_intake(repo_root: Path):
    path = (repo_root / "backend" / "app" / "quant2" / "services"
            / "calendar_evidence_intake_service.py")
    if not path.is_file():
        # One-off container layout: intake service inside the image.
        sys.path.insert(0, "/app")
        from app.quant2.services import calendar_evidence_intake_service as m
        return m
    spec = importlib.util.spec_from_file_location("intake", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["intake"] = mod
    spec.loader.exec_module(mod)
    return mod


def build_payloads(repo_root: Path, evidence_dir: Path | None) -> list[dict]:
    intake = load_intake(repo_root)
    census = intake.intake_census(repo_root, enabled=True,
                                  evidence_dir=evidence_dir)
    payloads = []
    for item in census["items"]:
        if item["integrity"] != "TRANSCRIPTION_HASH_MATCH":
            raise SystemExit(f"intake integrity fail-closed: "
                             f"{item['market']} {item['integrity']}")
        market = item["market"]
        closed = [{"start": s, "end": e, "holiday_name": n}
                  for s, e, n in CLOSED_RANGES[market]]
        half = sorted(e["day"] for e in item["entries"]
                      if e["status"] == "EARLY_CLOSE")
        # Cross-check ranges+half-days reproduce the parsed entries.
        from datetime import date, timedelta
        covered = set()
        for c in closed:
            d = date.fromisoformat(c["start"])
            end = date.fromisoformat(c["end"])
            while d <= end:
                covered.add((d.isoformat(), "CLOSED"))
                d += timedelta(days=1)
        covered |= {(d, "EARLY_CLOSE") for d in half}
        parsed = {(e["day"], e["status"]) for e in item["entries"]}
        if covered != parsed:
            raise SystemExit(f"{market} range/entry mismatch: "
                             f"only_ranges={sorted(covered - parsed)} "
                             f"only_entries={sorted(parsed - covered)}")
        reg_id, reg_kind = REGISTRATION_ID[market]
        payload = {
            "market": market,
            "year": item["year"],
            "published_on": item["claimed_publication_date"],
            "source_url": item["source_url"],
            "notice_no": reg_id,
            "closed": closed,
            "half_days": half,
            "evidence_type": "STRUCTURED_TRANSCRIPTION",
            "registration": {
                "purpose": "PENDING admission review by owner; "
                           "registration grants no VERIFIED/admissible/"
                           "formal use",
                "submitted_by": SUBMITTED_BY,
                "announcement_id_kind": reg_kind,
                "official_announcement_number": item["announcement_id"],
                "transcription_path": item["path"],
                "transcription_sha256": item["actual_sha256"],
                "claimed_first_observed_at": item["first_observed_at"],
                "claimed_publication_date":
                    item["claimed_publication_date"],
                "closed_days": item["closed_days"],
                "early_close_days": item["early_close_days"],
                "entries": item["entries"],
                "available_at": None,
                "available_at_rule": "None until reviewed; then "
                                     "max(first_observed_at, "
                                     "reviewed_at), never backfilled",
            },
        }
        payloads.append({"item": item, "payload": payload,
                         "registration_id": reg_id})
    return payloads


def assert_switches() -> dict:
    env = {k: v for k, v in os.environ.items() if k.endswith("_ENABLED")}
    on = sorted(k for k, v in env.items() if v.lower() == "true")
    if set(on) != TEMP_ON:
        raise SystemExit(f"switch assertion failed: on={on} "
                         f"expected exactly {sorted(TEMP_ON)}")
    return {"temporarily_on": on,
            "off_count": len(env) - len(on),
            "reviewer_usernames_set":
                bool(os.environ.get("CALENDAR_REVIEWER_USERNAMES", ""))}


def counts(db) -> dict:
    from sqlalchemy import text
    tables = ["quant2_calendar_announcements",
              "quant2_calendar_announcement_reviews",
              "quant2_calendar_snapshots", "quant2_trading_calendar",
              "quant2_funds", "quant2_fund_nav",
              "quant2_fund_nav_versions", "quant2_fund_holdings",
              "quant2_news_items", "quant2_news_entity_links",
              "quant2_news_fund_impacts"]
    out = {}
    for t in tables:
        out[t] = db.execute(text(f"SELECT count(*) FROM {t}")).scalar()
    out["alembic"] = db.execute(
        text("SELECT version_num FROM alembic_version")).scalar()
    out["sync_running"] = db.execute(text(
        "SELECT count(*) FROM quant2_sync_runs "
        "WHERE status='running'")).scalar()
    return out


def cmd_register(args) -> int:
    switches = assert_switches()
    payloads = build_payloads(Path(args.repo_root),
                              Path(args.evidence_dir)
                              if args.evidence_dir else None)
    sys.path.insert(0, "/app")
    from sqlalchemy import select, text
    from sqlalchemy.engine import make_url
    from app.config import settings
    from app.database import SessionLocal
    from app.models import Quant2CalendarAnnouncement
    from app.quant2.services import calendar_service as cal

    url = make_url(settings.database_url)
    identity = {"database": url.database, "user": url.username,
                "host": url.host}
    if identity["database"] != args.expect_db \
            or identity["user"] != args.expect_user:
        raise SystemExit(f"identity mismatch: {identity} expected "
                         f"db={args.expect_db} user={args.expect_user}")
    db = SessionLocal()
    try:
        before = counts(db)
        if before["alembic"] != args.expect_alembic:
            raise SystemExit(f"alembic mismatch: {before['alembic']} "
                             f"expected {args.expect_alembic}")
        if before["sync_running"]:
            raise SystemExit("a sync run is running; aborting to avoid "
                             "conflicting with collection")
        results = []
        for entry in payloads:
            item, payload = entry["item"], entry["payload"]
            market = item["market"]
            base = {"market": market,
                    "registration_id": entry["registration_id"],
                    "source_url": item["source_url"],
                    "transcription_sha256": item["actual_sha256"],
                    "closed_days": item["closed_days"],
                    "early_close_days": item["early_close_days"],
                    "evidence_type": "STRUCTURED_TRANSCRIPTION",
                    "submitted_by": SUBMITTED_BY,
                    "admissible": False, "verified": False,
                    "formal_research_eligible": False,
                    "available_at": None}
            if market not in cal.MARKETS \
                    or market not in cal.OFFICIAL_DOMAINS:
                results.append({**base, "status": "BLOCKED_SCHEMA",
                                "announcement_pk": None,
                                "reason": "D01 announcement contract "
                                          "holds only "
                                          f"{sorted(cal.MARKETS)} "
                                          "(service MARKETS + exact "
                                          "OFFICIAL_DOMAINS + DB check "
                                          "ck_q2_cal_ann_market); "
                                          "registering under another "
                                          "market would falsify "
                                          "identity, and dropping the "
                                          "constraint without a "
                                          "migration would falsify "
                                          "the schema contract"})
                continue
            existing = db.scalar(select(Quant2CalendarAnnouncement).where(
                Quant2CalendarAnnouncement.market == market,
                Quant2CalendarAnnouncement.announcement_id
                == entry["registration_id"]))
            content = json.dumps(payload, ensure_ascii=False,
                                 sort_keys=True, separators=(",", ":"))
            expected_hash = cal.structured_payload_sha256(content)
            if existing is not None:
                ok = (existing.structured_payload_sha256 == expected_hash
                      and existing.verification_status == "PENDING"
                      and existing.submitted_by == SUBMITTED_BY
                      and existing.source_document_sha256 is None)
                if not ok:
                    raise SystemExit(f"existing {market} announcement "
                                     "differs; history not overwritten")
                results.append({**base, "status": "ALREADY_REGISTERED",
                                "announcement_pk": existing.id,
                                "verification_status": "PENDING",
                                "structured_payload_sha256": expected_hash,
                                "source_document_sha256": None,
                                "observed_at":
                                    existing.observed_at.isoformat()})
                continue
            if not args.execute:
                results.append({**base, "status": "DRY_RUN_WOULD_REGISTER",
                                "announcement_pk": None,
                                "structured_payload_sha256": expected_hash})
                continue
            published_at = None
            if item["claimed_publication_date"]:
                published_at = datetime.fromisoformat(
                    item["claimed_publication_date"]).replace(
                        tzinfo=timezone.utc)
            ann = cal.submit_announcement(
                db, market=market,
                announcement_id=entry["registration_id"],
                source_url=item["source_url"],
                document_content=content,
                published_at=published_at,
                submitted_by=SUBMITTED_BY,
                evidence_type=cal.EVIDENCE_STRUCTURED)
            # No snapshot ingest: PENDING evidence only, no calendar
            # rows are asserted before owner review.
            results.append({**base, "status": "REGISTERED_PENDING",
                            "announcement_pk": ann.id,
                            "verification_status": ann.verification_status,
                            "structured_payload_sha256":
                                ann.structured_payload_sha256,
                            "source_document_sha256":
                                ann.source_document_sha256,
                            "observed_at": ann.observed_at.isoformat(),
                            "published_at_claimed":
                                item["claimed_publication_date"]})
        if args.execute:
            db.commit()
        else:
            db.rollback()
        after = counts(db)
        delta = {k: after[k] - before[k] for k in before
                 if isinstance(before[k], int)}
        registered = sum(1 for r in results
                         if r["status"] == "REGISTERED_PENDING")
        if delta["quant2_calendar_announcements"] != registered:
            raise SystemExit(f"announcement delta mismatch {delta}")
        others = {k: v for k, v in delta.items()
                  if k != "quant2_calendar_announcements"}
        if any(others.values()):
            raise SystemExit(f"unexpected count changes {others}")
        report = {
            "mode": "execute" if args.execute else "dry-run",
            "identity": identity, "switches": switches,
            "counts_before": before, "counts_after": after,
            "count_delta": delta, "results": results,
            "authoritative_calendar": "UNKNOWN",
            "formal_research": "BLOCKED",
        }
        text = json.dumps(report, ensure_ascii=False, indent=2,
                          sort_keys=True)
        if args.out:
            # Write UTF-8 directly: PowerShell console capture garbles
            # non-ASCII and Tee-Object writes UTF-16.
            Path(args.out).write_text(text + "\n", encoding="utf-8")
            for r in results:
                print(r["market"], r["status"], r.get("announcement_pk"))
            print("REPORT_WRITTEN", args.out)
        else:
            print(text)
        return 0
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def cmd_status(args) -> int:
    sys.path.insert(0, "/app")
    from sqlalchemy import select
    from app.database import SessionLocal
    from app.models import Quant2CalendarAnnouncement
    db = SessionLocal()
    try:
        rows = db.scalars(select(Quant2CalendarAnnouncement).order_by(
            Quant2CalendarAnnouncement.created_at)).all()
        report = {
            "counts": counts(db),
            "announcements": [{
                "announcement_pk": r.id, "market": r.market,
                "announcement_id": r.announcement_id,
                "source_url": r.source_url,
                "verification_status": r.verification_status,
                "evidence_type": r.evidence_type,
                "structured_payload_sha256":
                    r.structured_payload_sha256,
                "source_document_sha256": r.source_document_sha256,
                "submitted_by": r.submitted_by,
                "observed_at": r.observed_at.isoformat(),
                "published_at": r.published_at.isoformat()
                if r.published_at else None,
                "verified_by": r.verified_by,
                "available_at": None,
            } for r in rows],
        }
        text = json.dumps(report, ensure_ascii=False, indent=2,
                          sort_keys=True)
        if args.out:
            Path(args.out).write_text(text + "\n", encoding="utf-8")
            print("announcements", len(rows), "REPORT_WRITTEN", args.out)
        else:
            print(text)
        return 0
    finally:
        db.close()


def cmd_payloads(args) -> int:
    payloads = build_payloads(Path(args.repo_root),
                              Path(args.evidence_dir)
                              if args.evidence_dir else None)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for entry in payloads:
        name = entry["item"]["market"].lower() + "-2026-payload.json"
        (out / name).write_text(json.dumps(
            entry["payload"], ensure_ascii=False, indent=2,
            sort_keys=True) + "\n", encoding="utf-8")
        print(name, entry["item"]["closed_days"],
              entry["item"]["early_close_days"],
              entry["item"]["actual_sha256"])
    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("payloads", "register"):
        sp = sub.add_parser(name)
        sp.add_argument("--repo-root", default=".")
        sp.add_argument("--evidence-dir", default=None)
        if name == "payloads":
            sp.add_argument("--out", required=True)
        else:
            sp.add_argument("--expect-db", required=True)
            sp.add_argument("--expect-user", required=True)
            sp.add_argument("--expect-alembic", required=True)
            sp.add_argument("--execute", action="store_true")
            sp.add_argument("--out", default=None)
    sp = sub.add_parser("status")
    sp.add_argument("--out", default=None)
    args = p.parse_args()
    return {"payloads": cmd_payloads, "register": cmd_register,
            "status": cmd_status}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
