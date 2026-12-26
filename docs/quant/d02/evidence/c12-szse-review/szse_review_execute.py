"""Controlled SZSE 2026 calendar admission review (C12 follow-up).

Owner ruling: SZSE admission review approved, owner is the reviewer,
formal_use_allowed stays false, 0033 deferred, SSE/NASDAQ/NYSE
untouched, formal-research/weight/live gates unchanged.

Flow (one-off container only, long-running api never restarted):
  dry-run  -> zero writes, identity/count/payload verification
  register -> submit PENDING announcement (submitted_by=dev agent)
  review   -> owner-identity VERIFIED (reviewer != submitter,
              service-layer separation fail-closed) + ingest 365 rows
  review again -> ALREADY_DECIDED (idempotent, zero writes)
  status   -> read-only recount

Evidence honesty:
- STRUCTURED_TRANSCRIPTION only. The transcription file (hash-locked,
  unmodified) was made from the cninfo PDF; cninfo is corroborating
  provenance, never the official admission URL. The admission
  source_url is the official szse.cn page, verified 2026-12-26 to
  match the transcription item-for-item. No original-document bytes
  are supplied, so source_document_sha256 stays NULL.
- Signed-date discrepancy recorded as-is: cninfo PDF signed
  2025-12-18, official szse.cn page signed 2025-12-22;
  claimed_publication_date=2025-12-22. available_at is never
  backfilled to either date.
- formal_use_allowed=false by construction: ingest uses the
  UNREGISTERED source id szse_official_notice_transcription, so
  authority_admission fails closed (source_not_registered...) and
  the snapshot stays authority=UNKNOWN / verification=PENDING /
  quality=WARNING, exactly like BSE. The registered
  szse_official_notice source is deliberately NOT used: a
  transcription-consistency review without original bytes must not
  formalise the calendar under the owner ruling. Upgrading later
  requires a separate owner decision (authority-upgrade ingest).
- Switches: exactly QUANT2_ENABLED +
  QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED true in the one-off
  container; reviewer list empty for register, exactly the owner
  username for review. Identity-locked db/user/alembic; writes only
  when sync_running=0; any assertion failure rolls back.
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
MARKET = "SZSE"
YEAR = 2026
ANNOUNCEMENT_ID = "深证会〔2025〕481号"
OFFICIAL_URL = ("https://www.szse.cn/disclosure/notice/"
                "t20251222_618087.html")
CORROBORATING_URL = ("http://dataclouds.cninfo.com.cn/sjother2/"
                     "regulatory/2025/20251222/"
                     "50b258f0d89b4076b459eb746a7e100d.pdf")
TRANSCRIPTION_SHA256 = ("df3952d606c07839fe7a54480039630f895b1ef761f"
                        "12ce9d950aa4f3fd5fabf")
SOURCE_ID = "szse_official_notice_transcription"  # unregistered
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


def parse_transcription(text: str) -> set[date]:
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


def build_payload(transcription_path: Path) -> tuple[dict, str]:
    raw = transcription_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != TRANSCRIPTION_SHA256:
        raise SystemExit(f"transcription hash mismatch: {digest}")
    parsed = parse_transcription(raw.decode("utf-8"))
    covered: set[date] = set()
    for s, e, _n in CLOSED_RANGES:
        d, end = date.fromisoformat(s), date.fromisoformat(e)
        while d <= end:
            covered.add(d)
            d += timedelta(days=1)
    if parsed != covered or len(covered) != 39:
        raise SystemExit(f"range/transcription mismatch parsed="
                         f"{len(parsed)} covered={len(covered)} "
                         f"only_parsed={sorted(parsed - covered)} "
                         f"only_ranges={sorted(covered - parsed)}")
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
        "evidence_type": "STRUCTURED_TRANSCRIPTION",
        "registration": {
            "purpose": "SZSE admission review per owner ruling; "
                       "transcription-consistency VERIFIED only, "
                       "formal_use_allowed=false, gates unchanged",
            "submitted_by": SUBMITTED_BY,
            "reviewer": REVIEWER,
            "announcement_id_kind": "OFFICIAL_NOTICE_NUMBER",
            "official_announcement_number": ANNOUNCEMENT_ID,
            "transcription_path":
                "docs/quant/d02/evidence/szse-2026-notice-2025-481.txt",
            "transcription_sha256": digest,
            "corroborating_source_url": CORROBORATING_URL,
            "corroborating_source_note":
                "cninfo PDF the transcription was made from; "
                "corroboration only, not an exact official domain, "
                "never the admission URL",
            "official_page_verified":
                "2026-12-26 szse.cn page ranges match transcription "
                "item-for-item (39 closed days)",
            "signed_date_cninfo_pdf": "2025-12-18",
            "signed_date_official_page": "2025-12-22",
            "claimed_publication_date": "2025-12-22",
            "claimed_first_observed_at": "2026-12-26T12:45:00+08:00",
            "closed_days": 39, "early_close_days": 0,
            "entries": entries,
            "ingest_source_id": SOURCE_ID,
            "formal_use_allowed": False,
            "formal_note":
                "unregistered transcription source id; authority "
                "UNKNOWN/PENDING/WARNING; registered "
                "szse_official_notice deliberately not used without "
                "original bytes + separate owner decision",
            "available_at": None,
            "available_at_rule":
                "None until reviewed; then max(first_observed_at, "
                "reviewed_at), never backfilled to signed/publication "
                "dates",
        },
    }
    content = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"))
    return payload, content


def assert_switches(mode: str) -> dict:
    env = {k: v for k, v in os.environ.items() if k.endswith("_ENABLED")}
    on = sorted(k for k, v in env.items() if v.lower() == "true")
    if set(on) != TEMP_ON:
        raise SystemExit(f"switch assertion failed: on={on} "
                         f"expected exactly {sorted(TEMP_ON)}")
    reviewers = os.environ.get("CALENDAR_REVIEWER_USERNAMES", "")
    expected = REVIEWER if mode == "review" else ""
    if reviewers != expected:
        raise SystemExit(f"reviewer list mismatch for mode={mode}: "
                         f"set={bool(reviewers)} expected_exact_owner="
                         f"{mode == 'review'}")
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
    out["szse_calendar_rows"] = db.execute(text(
        "SELECT count(*) FROM quant2_trading_calendar "
        "WHERE market='SZSE'")).scalar()
    out["szse_open"] = db.execute(text(
        "SELECT count(*) FROM quant2_trading_calendar "
        "WHERE market='SZSE' AND is_open")).scalar()
    out["szse_closed"] = db.execute(text(
        "SELECT count(*) FROM quant2_trading_calendar "
        "WHERE market='SZSE' AND NOT is_open")).scalar()
    out["bse_open"] = db.execute(text(
        "SELECT count(*) FROM quant2_trading_calendar "
        "WHERE market='BSE' AND is_open")).scalar()
    out["bse_closed"] = db.execute(text(
        "SELECT count(*) FROM quant2_trading_calendar "
        "WHERE market='BSE' AND NOT is_open")).scalar()
    return out


def check_delta(before: dict, after: dict, expected: dict) -> dict:
    delta = {k: after[k] - before[k] for k in before
             if isinstance(before[k], int)}
    for k, v in expected.items():
        if delta.get(k) != v:
            raise SystemExit(f"count delta mismatch {k}: "
                             f"{delta.get(k)} != {v}; delta={delta}")
    # NAV may grow only via the separately approved daily batch;
    # everything else must be untouched.
    allowed = set(expected) | {"quant2_fund_nav",
                               "quant2_fund_nav_versions",
                               "sync_running"}
    bad = {k: v for k, v in delta.items() if k not in allowed and v}
    if bad:
        raise SystemExit(f"unexpected count changes {bad}; delta={delta}")
    return delta


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("mode",
                   choices=["dry-run", "register", "review", "status"])
    p.add_argument("--transcription", required=True)
    p.add_argument("--expect-db", default="private_fund_manager")
    p.add_argument("--expect-user", default="pfm")
    p.add_argument("--expect-alembic", default="0032_quant2_c09_cov")
    p.add_argument("--out", default=None)
    args = p.parse_args()
    mode = args.mode
    switches = assert_switches(mode)
    payload, content = build_payload(Path(args.transcription))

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

    # Official-domain gate: official URL passes, cninfo must not.
    assert cal.validate_official_url(MARKET, OFFICIAL_URL) == OFFICIAL_URL
    try:
        cal.validate_official_url(MARKET, CORROBORATING_URL)
    except ValueError:
        pass
    else:
        raise SystemExit("cninfo URL unexpectedly passes official gate")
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
        write_mode = mode in ("register", "review")
        if write_mode and before["sync_running"]:
            raise SystemExit("sync running; aborting write")
        ann = db.scalar(select(Quant2CalendarAnnouncement).where(
            Quant2CalendarAnnouncement.market == MARKET,
            Quant2CalendarAnnouncement.announcement_id
            == ANNOUNCEMENT_ID))
        result: dict = {"mode": mode, "identity": identity,
                        "switches": switches,
                        "structured_payload_sha256": expected_hash,
                        "transcription_sha256": TRANSCRIPTION_SHA256,
                        "source_url": OFFICIAL_URL,
                        "corroborating_source_url": CORROBORATING_URL,
                        "submitted_by": SUBMITTED_BY,
                        "reviewer": REVIEWER,
                        "formal_use_allowed": False,
                        "authoritative_calendar": "UNKNOWN",
                        "formal_research": "BLOCKED"}
        expected_delta: dict = {}
        if ann is not None:
            if ann.structured_payload_sha256 != expected_hash \
                    or ann.submitted_by != SUBMITTED_BY \
                    or ann.source_document_sha256 is not None \
                    or ann.source_url != OFFICIAL_URL:
                raise SystemExit("existing SZSE announcement differs; "
                                 "history not overwritten")
            result.update(announcement_pk=ann.id,
                          verification_status=ann.verification_status,
                          verified_by=ann.verified_by,
                          verified_at=ann.verified_at.isoformat()
                          if ann.verified_at else None,
                          source_document_sha256=None)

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
            db.rollback()
        elif mode == "dry-run":
            result["status"] = ("DRY_RUN_ALREADY_DECIDED"
                                if ann is not None
                                and ann.verification_status == "VERIFIED"
                                else "DRY_RUN_ALREADY_PENDING"
                                if ann is not None
                                else "DRY_RUN_WOULD_REGISTER")
            db.rollback()  # zero writes
        elif mode == "register":
            if ann is not None:
                result["status"] = ("ALREADY_DECIDED"
                                    if ann.verification_status
                                    == "VERIFIED"
                                    else "ALREADY_REGISTERED")
                db.rollback()
            else:
                ann = cal.submit_announcement(
                    db, market=MARKET,
                    announcement_id=ANNOUNCEMENT_ID,
                    source_url=OFFICIAL_URL, document_content=content,
                    published_at=datetime(2025, 12, 22,
                                          tzinfo=timezone.utc),
                    submitted_by=SUBMITTED_BY,
                    evidence_type=cal.EVIDENCE_STRUCTURED)
                if ann.verification_status != "PENDING" \
                        or ann.source_document_sha256 is not None:
                    raise SystemExit("register assertion failed")
                result.update(status="REGISTERED_PENDING",
                              announcement_pk=ann.id,
                              verification_status="PENDING",
                              observed_at=ann.observed_at.isoformat())
                expected_delta = {"quant2_calendar_announcements": 1}
                db.commit()
        elif mode == "review":
            if ann is None:
                raise SystemExit("SZSE announcement not registered; "
                                 "run register first")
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
                    note="Owner ruling 2026-12-26: SZSE transcription "
                         "consistency verified against official "
                         "szse.cn page; formal_use_allowed=false; "
                         "gates unchanged")
                fetch = OfficialNoticeAdapter().parse(
                    payload, fetched_at=ann.verified_at)
                # Deliberately unregistered source id (see docstring).
                fetch.source = SOURCE_ID
                fetch.calendar_basis = "szse_official_notice_2026"
                open_days = sum(1 for d in fetch.days if d.is_open)
                closed_days = sum(1 for d in fetch.days
                                  if d.is_open is False)
                if (len(fetch.days), open_days, closed_days) \
                        != (365, 242, 123):
                    raise SystemExit(f"ingest shape mismatch "
                                     f"{len(fetch.days)}/{open_days}/"
                                     f"{closed_days}")
                detail = dict(fetch.detail or {})
                detail["formal_ruling"] = (
                    "formal_use_allowed=false per owner ruling; "
                    "transcription source unregistered")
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
                    "szse_calendar_rows": 365,
                    "szse_open": 242, "szse_closed": 123}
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
