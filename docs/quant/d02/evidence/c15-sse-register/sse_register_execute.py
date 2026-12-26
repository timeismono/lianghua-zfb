"""Controlled SSE 2026 calendar evidence registration (C15).

Owner uploaded an SSE 2026 source-capture pack. Verification (dev
agent, 2026-12-26): SHA256SUMS all OK; HTML is the SSE official
notice 上证公告〔2025〕45号 signed 2025-12-22 from www.sse.com.cn;
explicit closures 39 days (33 interval + 6 named weekend days);
draft reconciliation 365 rows = 242 open / 123 closed, exact match
to notice intervals + weekend rule; intervals identical to the
already-admitted BSE/SZSE 2026 notices (corroboration only, never
independence proof).

This script ONLY registers PENDING. There is deliberately NO
review mode: the dev agent must not self-review. Owner approval
is required before any VERIFIED/ingest step, formal_use_allowed
stays false, gates unchanged, 0033 deferred.

Evidence honesty:
- ORIGINAL_DOCUMENT bytes ARE supplied (official-page HTML,
  sha256 8adf4e5e...3959d, capture metadata archived), so
  evidence_type=ORIGINAL_DOCUMENT and source_document_sha256 is
  computed server-side from the bytes. Provenance of the capture
  (who fetched, when) rests on capture-metadata.json claims;
  registration observed_at is the server clock at submit time,
  never backfilled to claimed publication 2025-12-22 or claimed
  first observation 2026-12-26T06:36:19Z.
- Structured payload is derived from the hash-locked transcription
  and cross-checked against the original HTML text in-script.
- Switches: exactly QUANT2_ENABLED +
  QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED in the one-off container;
  reviewer list empty. Identity-locked db/user/alembic; writes
  only when sync_running=0; assertion failure rolls back.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

SUBMITTED_BY = "claude-dev-agent"
MARKET = "SSE"
YEAR = 2026
ANNOUNCEMENT_ID = "上证公告〔2025〕45号"
OFFICIAL_URL = ("https://www.sse.com.cn/disclosure/announcement/"
                "general/c/c_20251222_10802507.shtml")
TRANSCRIPTION_SHA256 = ("a45fa4a27c46cf51dd0d8200943e9c4f770bbd69e2"
                        "50cc1471fa0c56975974d9")
ORIGINAL_SHA256 = ("8adf4e5e2c283c886c169bc95f89b23a25c82f8e74bb9"
                   "4520d7e308a5723959d")
TEMP_ON = {"QUANT2_ENABLED", "QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED"}

CLOSED_RANGES = [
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
]


def parse_closures(text: str) -> set[date]:
    days: set[date] = set()
    for m in re.finditer(
            r"(\d{1,2})月(\d{1,2})日（星期.）至"
            r"(\d{1,2})月(\d{1,2})日（星期.）休市", text):
        d = date(YEAR, int(m.group(1)), int(m.group(2)))
        end = date(YEAR, int(m.group(3)), int(m.group(4)))
        while d <= end:
            days.add(d)
            d += timedelta(days=1)
    for m in re.finditer(r"((?:\d{1,2}月\d{1,2}日（星期.）、?)+)为周末休市",
                         text):
        for d in re.finditer(r"(\d{1,2})月(\d{1,2})日", m.group(1)):
            days.add(date(YEAR, int(d.group(1)), int(d.group(2))))
    return days


def build_payload(transcription_path: Path,
                  original_path: Path) -> tuple[dict, str, bytes]:
    raw = transcription_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != TRANSCRIPTION_SHA256:
        raise SystemExit(f"transcription hash mismatch: {digest}")
    original = original_path.read_bytes()
    odigest = hashlib.sha256(original).hexdigest()
    if odigest != ORIGINAL_SHA256:
        raise SystemExit(f"original hash mismatch: {odigest}")
    html_text = original.decode("utf-8", errors="replace")
    for needle in (ANNOUNCEMENT_ID, "2026年部分节假日休市安排",
                   "2025年12月22日"):
        if needle not in html_text:
            raise SystemExit(f"original HTML missing {needle!r}")
    parsed_t = parse_closures(raw.decode("utf-8"))
    # Original HTML carries the same wording; parse it independently.
    plain = re.sub(r"<[^>]+>", " ", html_text)
    parsed_o = parse_closures(plain)
    covered: set[date] = set()
    for s, e, _n in CLOSED_RANGES:
        d, end = date.fromisoformat(s), date.fromisoformat(e)
        while d <= end:
            covered.add(d)
            d += timedelta(days=1)
    if parsed_t != covered or parsed_o != covered or len(covered) != 39:
        raise SystemExit(
            f"closure mismatch transcription={len(parsed_t)} "
            f"original={len(parsed_o)} ranges={len(covered)}")
    # Full-year shape: notice closures + weekend rule = 123 closed.
    closed_all = set(covered)
    d = date(YEAR, 1, 1)
    while d.year == YEAR:
        if d.weekday() >= 5:
            closed_all.add(d)
        d += timedelta(days=1)
    if len(closed_all) != 123:
        raise SystemExit(f"full-year closed={len(closed_all)} != 123")
    entries = [{"day": d.isoformat(), "status": "CLOSED", "detail": ""}
               for d in sorted(covered)]
    payload = {
        "market": MARKET, "year": YEAR,
        "published_on": "2025-12-22",
        "source_url": OFFICIAL_URL,
        "notice_no": ANNOUNCEMENT_ID,
        "closed": [{"start": s, "end": e, "holiday_name": n}
                   for s, e, n in CLOSED_RANGES],
        "half_days": [],
        "evidence_type": "ORIGINAL_DOCUMENT",
        "registration": {
            "purpose": "SSE 2026 evidence registration PENDING owner "
                       "review; no self-review; formal_use_allowed="
                       "false; gates unchanged",
            "submitted_by": SUBMITTED_BY,
            "announcement_id_kind": "OFFICIAL_NOTICE_NUMBER",
            "official_announcement_number": ANNOUNCEMENT_ID,
            "transcription_path":
                "docs/quant/d02/evidence/sse-2026-notice-2025-45.txt",
            "transcription_sha256": digest,
            "original_document_path":
                "docs/quant/d02/evidence/c15-sse-register/"
                "SSE-2026-notice-original.html",
            "original_document_sha256": odigest,
            "capture_metadata_path":
                "docs/quant/d02/evidence/c15-sse-register/"
                "capture-metadata.json",
            "claimed_publication_date": "2025-12-22",
            "claimed_first_observed_at":
                "2026-12-26T06:36:19.070397+00:00",
            "explicit_closed_days": 39,
            "full_year_open_closed": [242, 123],
            "cross_check":
                "intervals identical to admitted BSE/SZSE 2026 "
                "notices; corroboration only, not independence",
            "entries": entries,
            "formal_use_allowed": False,
            "available_at": None,
            "available_at_rule":
                "None until owner review; observed_at is server "
                "clock at registration, never backfilled",
        },
    }
    content = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"))
    return payload, content, original


def assert_switches() -> dict:
    env = {k: v for k, v in os.environ.items() if k.endswith("_ENABLED")}
    on = sorted(k for k, v in env.items() if v.lower() == "true")
    if set(on) != TEMP_ON:
        raise SystemExit(f"switch assertion failed: on={on}")
    reviewers = os.environ.get("CALENDAR_REVIEWER_USERNAMES", "")
    if reviewers:
        raise SystemExit("reviewer list must be empty for registration")
    return {"temporarily_on": on, "off_count": len(env) - len(on),
            "reviewer_usernames_empty": True}


def counts(db) -> dict:
    from sqlalchemy import text
    tables = ["quant2_calendar_announcements",
              "quant2_calendar_announcement_reviews",
              "quant2_calendar_snapshots", "quant2_trading_calendar",
              "quant2_funds", "quant2_fund_nav",
              "quant2_fund_nav_versions", "quant2_fund_holdings",
              "quant2_news_items", "quant2_news_entity_links",
              "quant2_news_fund_impacts"]
    out = {t: db.execute(text(f"SELECT count(*) FROM {t}")).scalar()
           for t in tables}
    out["alembic"] = db.execute(
        text("SELECT version_num FROM alembic_version")).scalar()
    out["sync_running"] = db.execute(text(
        "SELECT count(*) FROM quant2_sync_runs "
        "WHERE status='running'")).scalar()
    for market in ("SSE", "BSE", "SZSE", "HKEX"):
        out[f"{market.lower()}_calendar_rows"] = db.execute(text(
            "SELECT count(*) FROM quant2_trading_calendar "
            f"WHERE market='{market}'")).scalar()
    return out


def check_delta(before, after, expected):
    delta = {k: after[k] - before[k] for k in before
             if isinstance(before[k], int)}
    for k, v in expected.items():
        if delta.get(k) != v:
            raise SystemExit(f"delta mismatch {k}: {delta.get(k)}!={v}")
    allowed = set(expected) | {"quant2_fund_nav",
                               "quant2_fund_nav_versions",
                               "sync_running"}
    bad = {k: v for k, v in delta.items() if k not in allowed and v}
    if bad:
        raise SystemExit(f"unexpected count changes {bad}")
    return delta


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["dry-run", "register", "status"])
    p.add_argument("--transcription", required=True)
    p.add_argument("--original", required=True)
    p.add_argument("--expect-db", default="private_fund_manager")
    p.add_argument("--expect-user", default="pfm")
    p.add_argument("--expect-alembic", default="0032_quant2_c09_cov")
    p.add_argument("--out", default=None)
    args = p.parse_args()
    switches = assert_switches()
    payload, content, original = build_payload(
        Path(args.transcription), Path(args.original))

    sys.path.insert(0, "/app")
    from sqlalchemy import select
    from sqlalchemy.engine import make_url
    from app.config import settings
    from app.database import SessionLocal
    from app.models import Quant2CalendarAnnouncement
    from app.quant2.services import calendar_service as cal

    assert cal.validate_official_url(MARKET, OFFICIAL_URL) == OFFICIAL_URL
    expected_hash = cal.structured_payload_sha256(content)
    url = make_url(settings.database_url)
    identity = {"database": url.database, "user": url.username,
                "host": url.host}
    if identity["database"] != args.expect_db \
            or identity["user"] != args.expect_user:
        raise SystemExit(f"identity mismatch: {identity}")

    db = SessionLocal()
    try:
        before = counts(db)
        if before["alembic"] != args.expect_alembic:
            raise SystemExit(f"alembic mismatch: {before['alembic']}")
        if args.mode == "register" and before["sync_running"]:
            raise SystemExit("sync running; aborting write")
        ann = db.scalar(select(Quant2CalendarAnnouncement).where(
            Quant2CalendarAnnouncement.market == MARKET,
            Quant2CalendarAnnouncement.announcement_id
            == ANNOUNCEMENT_ID))
        result = {"mode": args.mode, "identity": identity,
                  "switches": switches,
                  "structured_payload_sha256": expected_hash,
                  "transcription_sha256": TRANSCRIPTION_SHA256,
                  "original_document_sha256": ORIGINAL_SHA256,
                  "source_url": OFFICIAL_URL,
                  "submitted_by": SUBMITTED_BY,
                  "evidence_type": "ORIGINAL_DOCUMENT",
                  "formal_use_allowed": False,
                  "authoritative_calendar": "UNKNOWN",
                  "formal_research": "BLOCKED",
                  "owner_review_required": True}
        expected_delta: dict = {}
        if ann is not None:
            if ann.structured_payload_sha256 != expected_hash \
                    or ann.submitted_by != SUBMITTED_BY \
                    or ann.source_document_sha256 != ORIGINAL_SHA256 \
                    or ann.source_url != OFFICIAL_URL:
                raise SystemExit("existing SSE announcement differs; "
                                 "history not overwritten")
            result.update(announcement_pk=ann.id,
                          verification_status=ann.verification_status,
                          verified_by=ann.verified_by,
                          observed_at=ann.observed_at.isoformat()
                          if ann.observed_at else None)
        if args.mode == "status":
            result["status"] = "STATUS"
            db.rollback()
        elif args.mode == "dry-run":
            result["status"] = ("DRY_RUN_ALREADY_REGISTERED"
                                if ann is not None
                                else "DRY_RUN_WOULD_REGISTER")
            db.rollback()
        elif args.mode == "register":
            if ann is not None:
                result["status"] = "ALREADY_REGISTERED"
                db.rollback()
            else:
                ann = cal.submit_announcement(
                    db, market=MARKET,
                    announcement_id=ANNOUNCEMENT_ID,
                    source_url=OFFICIAL_URL, document_content=content,
                    published_at=datetime(2025, 12, 22,
                                          tzinfo=timezone.utc),
                    submitted_by=SUBMITTED_BY,
                    evidence_type=cal.EVIDENCE_ORIGINAL,
                    original_document_bytes=original)
                if ann.verification_status != "PENDING" \
                        or ann.source_document_sha256 != ORIGINAL_SHA256 \
                        or ann.verified_by is not None:
                    raise SystemExit("register assertion failed")
                result.update(status="REGISTERED_PENDING",
                              announcement_pk=ann.id,
                              verification_status="PENDING",
                              observed_at=ann.observed_at.isoformat())
                expected_delta = {"quant2_calendar_announcements": 1}
                db.commit()
        after = counts(db)
        result["counts_before"] = before
        result["counts_after"] = after
        result["count_delta"] = check_delta(before, after,
                                            expected_delta)
        text = json.dumps(result, ensure_ascii=False, indent=2,
                          sort_keys=True)
        if args.out:
            Path(args.out).write_text(text + "\n", encoding="utf-8")
            print(result["status"], result.get("announcement_pk"),
                  "REPORT_WRITTEN", args.out)
        else:
            print(text)
        return 0
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
