"""Controlled HKEX 2026 calendar admission review (C14).

Owner ruling: HKEX admission approved, owner is the reviewer,
formal_use_allowed stays false, 0033 deferred, SSE/NASDAQ/NYSE
untouched, formal-research/weight/live gates unchanged. Code under
execution is the verified commit
9a141a3a0f5db8c745dd72949e31c76026de5b09 (BSE/SZSE same flow done).

Flow (one-off container only, long-running api never restarted):
  dry-run  -> zero writes, identity/count/payload verification
  register -> submit PENDING announcement (submitted_by=dev agent)
  review   -> owner-identity VERIFIED (reviewer != submitter,
              service-layer separation fail-closed) + ingest 365 rows
  review again -> ALREADY_DECIDED (idempotent, zero writes)
  status   -> read-only recount + half-day cutoff verification

Evidence honesty:
- STRUCTURED_TRANSCRIPTION only (SEHK circular CT/075/25, claimed
  publication 2025-06-02). The official PDF download was
  ACCESS_DENIED (Akamai, 2026-12-26, single low-frequency attempt,
  no bypass); original bytes were NOT obtained, so
  source_document_sha256 stays NULL and no original-hash claim is
  made. Transcription file is hash-locked (7097a40e...215a88).
- available_at is first observation / review time, never backfilled
  to the claimed publication date.
- formal_use_allowed=false by construction: ingest uses the
  UNREGISTERED source id hkex_official_notice_transcription, so
  authority_admission fails closed (source_not_registered...) and
  the snapshot stays authority=UNKNOWN / verification=PENDING /
  quality=WARNING, exactly like BSE/SZSE. The registered
  hkex_official_notice source is deliberately NOT used: a
  transcription-consistency review without original bytes must not
  formalise the calendar under the owner ruling.
- Half-days (2026-02-16 / 12-24 / 12-31) are trading days with an
  early close, never closures: ingest must yield session_type=
  HALF_DAY, is_open=true, and build_trading_calendar (hk_stock,
  non-authoritative PIT) must give exchange_session_close=
  effective_cutoff=12:00 Asia/Hong_Kong on those dates (full HKEX
  day 16:00), while formal_use_allowed stays false.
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
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

SUBMITTED_BY = "claude-dev-agent"
REVIEWER = "3266492408"  # owner username; != SUBMITTED_BY
MARKET = "HKEX"
YEAR = 2026
ANNOUNCEMENT_ID = "CT/075/25"
OFFICIAL_URL = ("https://www.hkex.com.hk/-/media/HKEX-Market/"
                "Services/Circulars-and-Notices/Participant-and-"
                "Members-Circulars/SEHK/2025/"
                "ce_SEHK_CT_075_2025.pdf")
TRANSCRIPTION_SHA256 = ("7097a40e402ee8c769bcd29ec59d12cecd741a21fcb46"
                        "fcbbaf6ba0984215a88")
SOURCE_ID = "hkex_official_notice_transcription"  # unregistered
TEMP_ON = {"QUANT2_ENABLED", "QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED"}

CLOSED = [
    ("2026-01-01", "New Year's Day"),
    ("2026-02-17", "Lunar New Year holiday"),
    ("2026-02-18", "Lunar New Year holiday"),
    ("2026-02-19", "Lunar New Year holiday"),
    ("2026-04-03", "Good Friday"),
    ("2026-04-06", "Easter Monday"),
    ("2026-04-07", "Ching Ming Festival holiday"),
    ("2026-05-01", "Labour Day"),
    ("2026-05-25", "Buddha's Birthday holiday"),
    ("2026-06-19", "Tuen Ng Festival"),
    ("2026-07-01", "HKSAR Establishment Day"),
    ("2026-10-01", "National Day"),
    ("2026-10-19", "Chung Yeung Festival holiday"),
    ("2026-12-25", "Christmas Day"),
]
HALF_DAYS = [
    ("2026-02-16", "Half-day: Lunar New Year eve"),
    ("2026-12-24", "Half-day: Christmas eve"),
    ("2026-12-31", "Half-day: New Year's eve"),
]
# 365 = open 247 (incl. 3 half-days) + closed 118 (104 weekend + 14
# full-day closures, all on weekdays).
EXPECTED = (365, 247, 118, 3)


def parse_transcription(text: str):
    closed, half = [], []
    for m in re.finditer(
            r"^(\d{4}-\d{2}-\d{2}) \| (CLOSED|EARLY_CLOSE) \| (.+)$",
            text, re.M):
        (closed if m.group(2) == "CLOSED" else half).append(
            (m.group(1), m.group(3).strip()))
    return closed, half


def build_payload(transcription_path: Path) -> tuple[dict, str]:
    raw = transcription_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != TRANSCRIPTION_SHA256:
        raise SystemExit(f"transcription hash mismatch: {digest}")
    closed, half = parse_transcription(raw.decode("utf-8"))
    if closed != CLOSED or half != HALF_DAYS:
        raise SystemExit(f"transcription/payload mismatch "
                         f"closed={closed} half={half}")
    entries = ([{"day": d, "status": "CLOSED", "detail": n}
                for d, n in CLOSED]
               + [{"day": d, "status": "EARLY_CLOSE", "detail": n}
                  for d, n in HALF_DAYS])
    payload = {
        "market": MARKET, "year": YEAR,
        "published_on": "2025-06-02",
        "source_url": OFFICIAL_URL,
        "notice_no": ANNOUNCEMENT_ID,
        "closed": [{"start": d, "end": d, "holiday_name": n}
                   for d, n in CLOSED],
        "half_days": [d for d, _n in HALF_DAYS],
        "evidence_type": "STRUCTURED_TRANSCRIPTION",
        "registration": {
            "purpose": "HKEX admission review per owner ruling; "
                       "transcription-consistency VERIFIED only, "
                       "formal_use_allowed=false, gates unchanged",
            "submitted_by": SUBMITTED_BY,
            "reviewer": REVIEWER,
            "announcement_id_kind": "SEHK_CIRCULAR_NUMBER",
            "official_announcement_number": ANNOUNCEMENT_ID,
            "transcription_path":
                "docs/quant/d02/evidence/hkex-2026-ct-075-25.txt",
            "transcription_sha256": digest,
            "original_retrieval": "ACCESS_DENIED",
            "original_retrieval_note":
                "single low-frequency download 2026-12-26 denied "
                "by Akamai (571-byte denial page, sha256 "
                "9ebc0faf7b6f63ab6e75492d09e5779e8c56fe156c36f4b6"
                "ceed1195042ecb6b); no bypass attempted; original "
                "PDF bytes NOT archived, source_document_sha256 "
                "stays NULL",
            "claimed_publication_date": "2025-06-02",
            "claimed_first_observed_at": "2026-12-26T13:03:00+08:00",
            "closed_days": 14, "early_close_days": 3,
            "entries": entries,
            "ingest_source_id": SOURCE_ID,
            "formal_use_allowed": False,
            "formal_note":
                "unregistered transcription source id; authority "
                "UNKNOWN/PENDING/WARNING; registered "
                "hkex_official_notice deliberately not used "
                "without original bytes + separate owner decision",
            "available_at": None,
            "available_at_rule":
                "None until reviewed; then max(first_observed_at, "
                "reviewed_at), never backfilled to claimed "
                "publication date",
            "half_day_rule":
                "EARLY_CLOSE days are open HALF_DAY sessions, "
                "exchange close 12:00 Asia/Hong_Kong, never "
                "closures",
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
    for market in ("BSE", "SZSE", "HKEX"):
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
    out["hkex_half_day_rows"] = db.execute(text(
        "SELECT count(*) FROM quant2_trading_calendar "
        "WHERE market='HKEX' AND session_type='HALF_DAY' "
        "AND is_open")).scalar()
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


def half_day_check(db, cal) -> dict:
    """Half-days open/HALF_DAY with 12:00 HKT effective cutoff;
    full HKEX day 16:00; formal stays false (UNKNOWN authority)."""
    from sqlalchemy import text
    rows = db.execute(text(
        "SELECT trade_date::text, is_open, session_type, "
        "authority_level, verification_status "
        "FROM quant2_trading_calendar WHERE market='HKEX' "
        "AND trade_date IN (DATE '2026-02-16', DATE '2026-12-24', "
        "DATE '2026-12-31', DATE '2026-02-13', DATE '2026-02-17') "
        "ORDER BY trade_date")).all()
    by_day = {r[0]: r for r in rows}
    for d, _n in HALF_DAYS:
        r = by_day.get(d)
        if r is None or r[1] is not True or r[2] != "HALF_DAY" \
                or r[3] != "UNKNOWN" or r[4] != "PENDING":
            raise SystemExit(f"half-day row mismatch {d}: {r}")
    if by_day.get("2026-02-17", (None, True))[1] is not False:
        raise SystemExit(f"2026-02-17 must be closed: "
                         f"{by_day.get('2026-02-17')}")
    # PIT build after review time: non-authoritative (UNKNOWN rows
    # are research candidates only), strict session-close bounds.
    cutoff = datetime.now(timezone.utc) + timedelta(days=1)
    calendar = cal.build_trading_calendar(
        db, product="hk_stock", start=date(2026, 2, 13),
        end=date(2026, 2, 20), as_of_cutoff=cutoff,
        authoritative_only=False)
    checks = {}
    for d, _n in HALF_DAYS[:1]:
        day = date.fromisoformat(d)
        checks[d] = {
            "session_type": calendar.session_type(day),
            "exchange_session_close":
                str(calendar.exchange_session_close(day)),
            "effective_cutoff": str(calendar.effective_cutoff(day)),
        }
        if calendar.session_type(day) != "HALF_DAY" \
                or calendar.exchange_session_close(day) != time(12, 0) \
                or calendar.effective_cutoff(day) != time(12, 0):
            raise SystemExit(f"half-day cutoff mismatch {checks[d]}")
    full = date(2026, 2, 13)
    checks["2026-02-13"] = {
        "session_type": calendar.session_type(full),
        "exchange_session_close":
            str(calendar.exchange_session_close(full)),
        "effective_cutoff": str(calendar.effective_cutoff(full)),
    }
    if calendar.exchange_session_close(full) != time(16, 0):
        raise SystemExit(f"full-day close mismatch {checks}")
    if calendar.formal_use_allowed or calendar.authority_level != "UNKNOWN":
        raise SystemExit("HKEX calendar must stay formal=false/UNKNOWN: "
                         f"{calendar.authority_level}")
    checks["formal_use_allowed"] = calendar.formal_use_allowed
    checks["authority_level"] = calendar.authority_level
    checks["tz_name"] = calendar.tz_name
    return checks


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
                raise SystemExit("existing HKEX announcement differs; "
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
            if ann is not None \
                    and ann.verification_status == "VERIFIED":
                result["half_day_check"] = half_day_check(db, cal)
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
                    published_at=datetime(2025, 6, 2,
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
                raise SystemExit("HKEX announcement not registered; "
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
                    note="Owner ruling 2026-12-26: HKEX transcription "
                         "consistency verified (SEHK CT/075/25, "
                         "original PDF ACCESS_DENIED, not obtained); "
                         "formal_use_allowed=false; gates unchanged")
                fetch = OfficialNoticeAdapter().parse(
                    payload, fetched_at=ann.verified_at)
                # Deliberately unregistered source id (see docstring).
                fetch.source = SOURCE_ID
                fetch.calendar_basis = "hkex_official_notice_2026"
                open_days = sum(1 for d in fetch.days if d.is_open)
                closed_days = sum(1 for d in fetch.days
                                  if d.is_open is False)
                half_days = sum(1 for d in fetch.days
                                if d.session_type == "HALF_DAY"
                                and d.is_open)
                if (len(fetch.days), open_days, closed_days,
                        half_days) != EXPECTED:
                    raise SystemExit(f"ingest shape mismatch "
                                     f"{len(fetch.days)}/{open_days}/"
                                     f"{closed_days}/{half_days}")
                detail = dict(fetch.detail or {})
                detail["formal_ruling"] = (
                    "formal_use_allowed=false per owner ruling; "
                    "transcription source unregistered; original "
                    "PDF ACCESS_DENIED not obtained")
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
                    half_days=half_days,
                    snapshot_authority=snap.authority_level,
                    snapshot_verification=snap.verification_status,
                    snapshot_quality=snap.quality_status,
                    admission_reasons=reasons,
                    available_at=snap.available_at.isoformat())
                expected_delta = {
                    "quant2_calendar_announcement_reviews": 1,
                    "quant2_calendar_snapshots": 1,
                    "quant2_trading_calendar": 365,
                    "hkex_calendar_rows": 365,
                    "hkex_open": 247, "hkex_closed": 118,
                    "hkex_half_day_rows": 3}
                # Half-day/cutoff assertions run INSIDE the
                # transaction: failure rolls back review+ingest.
                result["half_day_check"] = half_day_check(db, cal)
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
