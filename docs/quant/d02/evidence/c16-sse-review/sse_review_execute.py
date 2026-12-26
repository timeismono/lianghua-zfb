"""Controlled SSE 2026 calendar admission review (C16).

Owner ruling: SSE admission review approved, owner is the reviewer
(3266492408 != submitted_by claude-dev-agent), formal_use_allowed
stays false (no separate formalisation), 0033 deferred, NASDAQ/NYSE
remain BLOCKED_SCHEMA, no main merge, switches all off. The agent
executes the owner ruling only; it does not self-review.

Already registered PENDING in C15 (pk
0deb736b-e612-4ff9-b9fc-8e39a22fa070, ORIGINAL_DOCUMENT,
source_document_sha256 8adf4e5e...3959d). build_payload below is
verbatim from c15 sse_register_execute.py so the structured payload
hash matches the registered announcement exactly; transcription and
original HTML are both hash-locked and dual-parsed three-way
(39 explicit closures, 242 open / 123 closed).

Flow (one-off container only, long-running api never restarted):
  dry-run -> zero writes, identity/count/payload verification
  review  -> owner-identity VERIFIED (method
             MANUAL_ORIGINAL_DOCUMENT_REVIEW, service-layer
             submitter/reviewer separation fail-closed) + ingest
             365 rows in the same transaction
  review again -> ALREADY_DECIDED (idempotent, zero writes)
  status  -> read-only recount + snapshot/cross-market checks

Evidence honesty:
- ORIGINAL_DOCUMENT bytes exist, but formalisation is NOT done in
  this step: ingest uses the UNREGISTERED source id
  sse_official_notice_transcription (same ruling as BSE/SZSE/HKEX),
  so authority_admission fails closed and the snapshot stays
  authority=UNKNOWN / verification=PENDING / quality=WARNING,
  formal_use_allowed=false. The registered sse_official_notice
  source is deliberately NOT used; formalising requires a separate
  owner decision.
- calendar_basis=sse_official_notice_2026.
- available_at is review/first-observation time, never backfilled
  to claimed publication 2025-12-22.
- SSE vs BSE/SZSE day-by-day is_open diff must be 0 (corroboration
  only, never independence proof).
- Switches: exactly QUANT2_ENABLED +
  QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED true in the one-off
  container; reviewer list empty except review = owner only.
  Identity-locked db/user/alembic; writes only when
  sync_running=0; any assertion failure rolls back.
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
REVIEWER = "3266492408"  # owner username; != SUBMITTED_BY
MARKET = "SSE"
YEAR = 2026
ANNOUNCEMENT_ID = "上证公告〔2025〕45号"
ANNOUNCEMENT_PK = "0deb736b-e612-4ff9-b9fc-8e39a22fa070"
OFFICIAL_URL = ("https://www.sse.com.cn/disclosure/announcement/"
                "general/c/c_20251222_10802507.shtml")
TRANSCRIPTION_SHA256 = ("a45fa4a27c46cf51dd0d8200943e9c4f770bbd69e2"
                        "50cc1471fa0c56975974d9")
ORIGINAL_SHA256 = ("8adf4e5e2c283c886c169bc95f89b23a25c82f8e74bb9"
                   "4520d7e308a5723959d")
SOURCE_ID = "sse_official_notice_transcription"  # unregistered
TEMP_ON = {"QUANT2_ENABLED", "QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED"}
EXPECTED = (365, 242, 123)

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



def assert_switches(mode: str) -> dict:
    env = {k: v for k, v in os.environ.items() if k.endswith("_ENABLED")}
    on = sorted(k for k, v in env.items() if v.lower() == "true")
    if set(on) != TEMP_ON:
        raise SystemExit(f"switch assertion failed: on={on} "
                         f"expected exactly {sorted(TEMP_ON)}")
    reviewers = os.environ.get("CALENDAR_REVIEWER_USERNAMES", "")
    expected = REVIEWER if mode == "review" else ""
    if reviewers != expected:
        raise SystemExit(f"reviewer list mismatch for mode={mode}")
    return {"temporarily_on": on, "off_count": len(env) - len(on),
            "reviewer_usernames_exact_owner": reviewers == REVIEWER}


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
        key = market.lower()
        out[f"{key}_calendar_rows"] = db.execute(text(
            "SELECT count(*) FROM quant2_trading_calendar "
            f"WHERE market='{market}'")).scalar()
        out[f"{key}_open"] = db.execute(text(
            "SELECT count(*) FROM quant2_trading_calendar "
            f"WHERE market='{market}' AND is_open")).scalar()
        out[f"{key}_closed"] = db.execute(text(
            "SELECT count(*) FROM quant2_trading_calendar "
            f"WHERE market='{market}' AND NOT is_open")).scalar()
    return out


def check_delta(before: dict, after: dict, expected: dict) -> dict:
    delta = {k: after[k] - before[k] for k in before
             if isinstance(before[k], int)}
    for k, v in expected.items():
        if delta.get(k) != v:
            raise SystemExit(f"count delta mismatch {k}: "
                             f"{delta.get(k)} != {v}; delta={delta}")
    allowed = set(expected) | {"quant2_fund_nav",
                               "quant2_fund_nav_versions",
                               "sync_running"}
    bad = {k: v for k, v in delta.items() if k not in allowed and v}
    if bad:
        raise SystemExit(f"unexpected count changes {bad}; delta={delta}")
    return delta


def cross_market_diff(db) -> dict:
    """SSE vs BSE/SZSE day-by-day is_open diff (corroboration only)."""
    from sqlalchemy import text
    out = {}
    for other in ("BSE", "SZSE"):
        diff = db.execute(text(
            "SELECT count(*) FROM quant2_trading_calendar a "
            "JOIN quant2_trading_calendar b "
            "ON a.trade_date=b.trade_date "
            f"WHERE a.market='SSE' AND b.market='{other}' "
            "AND a.is_open <> b.is_open")).scalar()
        joined = db.execute(text(
            "SELECT count(*) FROM quant2_trading_calendar a "
            "JOIN quant2_trading_calendar b "
            "ON a.trade_date=b.trade_date "
            f"WHERE a.market='SSE' AND b.market='{other}'")).scalar()
        out[f"sse_vs_{other.lower()}"] = {"joined_days": joined,
                                         "is_open_diff": diff}
        if joined != 365 or diff != 0:
            raise SystemExit(f"cross-market diff mismatch {other}: "
                             f"joined={joined} diff={diff}")
    return out


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["dry-run", "review", "status"])
    p.add_argument("--transcription", required=True)
    p.add_argument("--original", required=True)
    p.add_argument("--expect-db", default="private_fund_manager")
    p.add_argument("--expect-user", default="pfm")
    p.add_argument("--expect-alembic", default="0032_quant2_c09_cov")
    p.add_argument("--out", default=None)
    args = p.parse_args()
    mode = args.mode
    switches = assert_switches(mode)
    payload, content, _original = build_payload(
        Path(args.transcription), Path(args.original))

    sys.path.insert(0, "/app")
    from sqlalchemy import select
    from sqlalchemy.engine import make_url
    from app.config import settings
    from app.database import SessionLocal
    from app.models import (Quant2CalendarAnnouncement,
                            Quant2CalendarSnapshot)
    from app.quant2.providers.calendar_providers import (
        OfficialNoticeAdapter)
    from app.quant2.services import calendar_service as cal

    assert cal.validate_official_url(MARKET, OFFICIAL_URL) == OFFICIAL_URL
    expected_hash = cal.structured_payload_sha256(content)
    url = make_url(settings.database_url)
    identity = {"database": url.database, "user": url.username,
                "host": url.host}
    if identity["database"] != args.expect_db \
            or identity["user"] != args.expect_user:
        raise SystemExit(f"identity mismatch: {identity}")
    if REVIEWER == SUBMITTED_BY:
        raise SystemExit("reviewer/submitter separation impossible")

    db = SessionLocal()
    try:
        before = counts(db)
        if before["alembic"] != args.expect_alembic:
            raise SystemExit(f"alembic mismatch: {before['alembic']}")
        if mode == "review" and before["sync_running"]:
            raise SystemExit("sync running; aborting write")
        ann = db.scalar(select(Quant2CalendarAnnouncement).where(
            Quant2CalendarAnnouncement.market == MARKET,
            Quant2CalendarAnnouncement.announcement_id
            == ANNOUNCEMENT_ID))
        if ann is None:
            raise SystemExit("SSE announcement not registered; "
                             "C15 registration missing, aborting")
        if ann.id != ANNOUNCEMENT_PK \
                or ann.structured_payload_sha256 != expected_hash \
                or ann.submitted_by != SUBMITTED_BY \
                or ann.source_document_sha256 != ORIGINAL_SHA256 \
                or ann.source_url != OFFICIAL_URL \
                or ann.evidence_type != "ORIGINAL_DOCUMENT":
            raise SystemExit("existing SSE announcement differs; "
                             "history not overwritten")
        result: dict = {"mode": mode, "identity": identity,
                        "switches": switches,
                        "announcement_pk": ann.id,
                        "structured_payload_sha256": expected_hash,
                        "transcription_sha256": TRANSCRIPTION_SHA256,
                        "original_document_sha256": ORIGINAL_SHA256,
                        "source_url": OFFICIAL_URL,
                        "submitted_by": SUBMITTED_BY,
                        "reviewer": REVIEWER,
                        "evidence_type": "ORIGINAL_DOCUMENT",
                        "verification_status": ann.verification_status,
                        "verified_by": ann.verified_by,
                        "verified_at": ann.verified_at.isoformat()
                        if ann.verified_at else None,
                        "verification_method": ann.verification_method,
                        "formal_use_allowed": False,
                        "authoritative_calendar": "UNKNOWN",
                        "formal_research": "BLOCKED"}
        expected_delta: dict = {}
        if mode == "status":
            result["status"] = "STATUS"
            snaps = db.scalars(select(Quant2CalendarSnapshot).where(
                Quant2CalendarSnapshot.market == MARKET)).all()
            result["snapshots"] = [{
                "snapshot_id": s.id, "source": s.source,
                "authority_level": s.authority_level,
                "verification_status": s.verification_status,
                "quality_status": s.quality_status,
                "record_count": s.record_count,
                "available_at": s.available_at.isoformat()
                if s.available_at else None,
                "admission_reasons":
                    (s.detail or {}).get("admission_reasons"),
            } for s in snaps]
            if ann.verification_status == "VERIFIED":
                result["cross_market"] = cross_market_diff(db)
            db.rollback()
        elif mode == "dry-run":
            result["status"] = ("DRY_RUN_ALREADY_DECIDED"
                                if ann.verification_status == "VERIFIED"
                                else "DRY_RUN_WOULD_REVIEW")
            db.rollback()  # zero writes
        elif mode == "review":
            if ann.verification_status == "VERIFIED":
                result["status"] = "ALREADY_DECIDED"
                db.rollback()
            elif ann.verification_status != "PENDING":
                raise SystemExit(f"unexpected status "
                                 f"{ann.verification_status}")
            else:
                ann = cal.review_announcement(
                    db, announcement_pk=ann.id, decision="VERIFIED",
                    reviewer=REVIEWER, reviewer_authorized=True,
                    note="Owner ruling 2026-12-26: SSE original "
                         "document verified (notice 2025-45, "
                         "ORIGINAL_DOCUMENT); formal_use_allowed="
                         "false, no separate formalisation; gates "
                         "unchanged, 0033 deferred")
                if ann.verification_method != \
                        "MANUAL_ORIGINAL_DOCUMENT_REVIEW":
                    raise SystemExit("verification method mismatch: "
                                     f"{ann.verification_method}")
                fetch = OfficialNoticeAdapter().parse(
                    payload, fetched_at=ann.verified_at)
                # Deliberately unregistered source id (see docstring).
                fetch.source = SOURCE_ID
                fetch.calendar_basis = "sse_official_notice_2026"
                open_days = sum(1 for d in fetch.days if d.is_open)
                closed_days = sum(1 for d in fetch.days
                                  if d.is_open is False)
                if (len(fetch.days), open_days,
                        closed_days) != EXPECTED:
                    raise SystemExit(f"ingest shape mismatch "
                                     f"{len(fetch.days)}/{open_days}/"
                                     f"{closed_days}")
                detail = dict(fetch.detail or {})
                detail["formal_ruling"] = (
                    "formal_use_allowed=false per owner ruling; "
                    "unregistered transcription source id despite "
                    "ORIGINAL_DOCUMENT evidence; formalisation "
                    "requires separate owner decision")
                ingest = cal.ingest_snapshot(
                    db, market=MARKET, source=SOURCE_ID,
                    source_tier="OFFICIAL",
                    calendar_basis=fetch.calendar_basis,
                    days=fetch.days, fetched_at=fetch.fetched_at,
                    raw_payload=content, version=fetch.version,
                    published_at=fetch.published_at,
                    source_url=OFFICIAL_URL, quality_status="WARNING",
                    detail=detail, notice_no=ANNOUNCEMENT_ID,
                    verified_announcement_pk=ann.id)
                snap = db.get(Quant2CalendarSnapshot, ingest.snapshot_id)
                admitted, reasons = cal.authority_admission(
                    market=MARKET, source_id=SOURCE_ID,
                    authority_level=cal.AUTHORITY_OFFICIAL_VERIFIED,
                    verification_status="VERIFIED", announcement=ann,
                    available_at=snap.available_at, basis_level="A",
                    evidence_hash=expected_hash)
                if admitted or ingest.inserted != 365 \
                        or snap.authority_level != "UNKNOWN" \
                        or snap.verification_status != "PENDING" \
                        or snap.quality_status != "WARNING":
                    raise SystemExit(
                        f"ingest assertion failed admitted={admitted} "
                        f"inserted={ingest.inserted} "
                        f"authority={snap.authority_level} "
                        f"verification={snap.verification_status} "
                        f"quality={snap.quality_status}")
                result.update(
                    status="VERIFIED_INGESTED",
                    verification_status="VERIFIED",
                    verified_by=ann.verified_by,
                    verified_at=ann.verified_at.isoformat(),
                    verification_method=ann.verification_method,
                    snapshot_id=snap.id, inserted=ingest.inserted,
                    open_days=open_days, closed_days=closed_days,
                    snapshot_authority=snap.authority_level,
                    snapshot_verification=snap.verification_status,
                    snapshot_quality=snap.quality_status,
                    admission_reasons=reasons,
                    available_at=snap.available_at.isoformat())
                expected_delta = {
                    "quant2_calendar_announcement_reviews": 1,
                    "quant2_calendar_snapshots": 1,
                    "quant2_trading_calendar": 365,
                    "sse_calendar_rows": 365,
                    "sse_open": 242, "sse_closed": 123}
                # Cross-market assertions inside the transaction:
                # failure rolls back review+ingest.
                result["cross_market"] = cross_market_diff(db)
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
