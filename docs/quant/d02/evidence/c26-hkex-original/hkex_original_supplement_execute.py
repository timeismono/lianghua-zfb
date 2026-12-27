"""C26 HKEX original-evidence supplement (owner approval 2026-12-27).

Registers the zh-HK original PDF bytes of SEHK circular CT/075/25
as a NEW ORIGINAL_DOCUMENT announcement linked to the existing
VERIFIED structured-transcription announcement, then owner review.
This is evidence supplement, NOT re-admission: no ingest_snapshot
call, no 365-row re-ingest, historical transcription/review/
available_at preserved, formal_use_allowed stays false, gates
unchanged, 0033 deferred. Submitter != reviewer enforced by the
service layer. Modes: dry-run / register / review / status.
"""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

SUBMITTED_BY = "claude-dev-agent"
REVIEWER = "3266492408"  # owner; != SUBMITTED_BY
MARKET = "HKEX"
YEAR = 2026
ORIGINAL_ANNOUNCEMENT_ID = "CT/075/25"
SUPPLEMENT_ID = "CT/075/25-ZH-ORIGINAL-SUPPLEMENT"
OFFICIAL_URL = ("https://www.hkex.com.hk/-/media/HKEX-Market/"
                "Services/Circulars-and-Notices/Participant-and-"
                "Members-Circulars/SEHK/2025/"
                "cc_SEHK_CT_075_2025.pdf")
PDF_SHA256 = ("e9868c877a691df9829a79ee41771a5ec6ded6dc3732e3c13b"
              "5bb07b86849a41")
PDF_BYTES = 395566
ZIP_SHA256 = ("0dd62347a83a656c24b447769f39589edd2b3c1d325b3c478b"
              "db14bccc986fc8")
TEMP_ON = {"QUANT2_ENABLED", "QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED"}

# Corrected labels per original: 2026-04-06 is the day after Ching
# Ming, 2026-04-07 the day after Easter Monday. The C13/C14
# transcription swapped these two labels; dates/status unchanged.
CLOSED = [
    ("2026-01-01", "New Year's Day"),
    ("2026-02-17", "Lunar New Year holiday"),
    ("2026-02-18", "Lunar New Year holiday"),
    ("2026-02-19", "Lunar New Year holiday"),
    ("2026-04-03", "Good Friday"),
    ("2026-04-06", "Ching Ming Festival holiday"),
    ("2026-04-07", "Easter Monday holiday"),
    ("2026-05-01", "Labour Day"),
    ("2026-05-25", "Buddha's Birthday holiday"),
    ("2026-06-19", "Tuen Ng Festival"),
    ("2026-07-01", "HKSAR Establishment Day"),
    ("2026-10-01", "National Day"),
    ("2026-10-19", "Chung Yeung Festival holiday"),
    ("2026-12-25", "Christmas Day"),
]
HALF_DAYS = ["2026-02-16", "2026-12-24", "2026-12-31"]


def build_content(original_pk: str) -> str:
    payload = {
        "market": MARKET, "year": YEAR,
        "published_on": "2025-06-02",
        "source_url": OFFICIAL_URL,
        "notice_no": ORIGINAL_ANNOUNCEMENT_ID,
        "closed": [{"start": d, "end": d, "holiday_name": n}
                   for d, n in CLOSED],
        "half_days": HALF_DAYS,
        "evidence_type": "ORIGINAL_DOCUMENT",
        "registration": {
            "purpose": "HKEX original-evidence supplement per owner "
                       "approval 2026-12-27; not re-admission; no "
                       "re-ingest; formal_use_allowed=false; "
                       "gates unchanged; 0033 deferred",
            "submitted_by": SUBMITTED_BY,
            "reviewer": REVIEWER,
            "announcement_id_kind": "SUPPLEMENT_RECORD",
            "official_announcement_number": ORIGINAL_ANNOUNCEMENT_ID,
            "supplements_announcement_pk": original_pk,
            "language": "zh-HK",
            "original_file": "hkex-ct-075-25-zh.pdf",
            "original_bytes": PDF_BYTES,
            "original_sha256": PDF_SHA256,
            "evidence_zip_sha256": ZIP_SHA256,
            "claimed_publication_date": "2025-06-02",
            "retrieval": "2026-12-27T06:36:53Z/06:36:58Z HTTP 200",
            "date_session_match": "14 closures + 3 half-days match "
                                  "ingested HKEX 365 rows day by day",
            "label_audit": "transcription swapped 2026-04-06/04-07 "
                           "holiday labels; original: 04-06 Ching "
                           "Ming Festival holiday, 04-07 Easter "
                           "Monday holiday; dates and trading "
                           "status unchanged; historical rows kept",
            "available_at_rule": "server first-observation/review "
                                 "time only; never backfilled to "
                                 "2025-06-02 or transcription time",
            "formal_use_allowed": False,
        },
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def assert_switches(mode: str) -> dict:
    env = {k: v for k, v in os.environ.items() if k.endswith("_ENABLED")}
    on = sorted(k for k, v in env.items() if v.lower() == "true")
    if set(on) != TEMP_ON:
        raise SystemExit(f"switch assertion failed: on={on}")
    reviewers = os.environ.get("CALENDAR_REVIEWER_USERNAMES", "")
    expected = REVIEWER if mode == "review" else ""
    if reviewers != expected:
        raise SystemExit(f"reviewer list mismatch mode={mode}")
    return {"temporarily_on": on, "off_count": len(env) - len(on)}


def counts(db) -> dict:
    from sqlalchemy import text
    tables = ["quant2_calendar_announcements",
              "quant2_calendar_announcement_reviews",
              "quant2_calendar_snapshots", "quant2_trading_calendar",
              "quant2_funds", "quant2_fund_nav", "quant2_fund_holdings"]
    out = {t: db.execute(text(f"SELECT count(*) FROM {t}")).scalar()
           for t in tables}
    out["alembic"] = db.execute(
        text("SELECT version_num FROM alembic_version")).scalar()
    out["hkex_rows"] = db.execute(text(
        "SELECT count(*) FROM quant2_trading_calendar "
        "WHERE market='HKEX'")).scalar()
    out["hkex_open"] = db.execute(text(
        "SELECT count(*) FROM quant2_trading_calendar "
        "WHERE market='HKEX' AND is_open")).scalar()
    out["hkex_closed"] = db.execute(text(
        "SELECT count(*) FROM quant2_trading_calendar "
        "WHERE market='HKEX' AND NOT is_open")).scalar()
    out["hkex_half"] = db.execute(text(
        "SELECT count(*) FROM quant2_trading_calendar "
        "WHERE market='HKEX' AND session_type='HALF_DAY' "
        "AND is_open")).scalar()
    out["sync_running"] = db.execute(text(
        "SELECT count(*) FROM quant2_sync_runs "
        "WHERE status='running'")).scalar()
    return out


def check_delta(before, after, expected):
    delta = {k: after[k] - before[k] for k in before
             if isinstance(before[k], int)}
    for k, v in expected.items():
        if delta.get(k) != v:
            raise SystemExit(f"delta mismatch {k}: {delta.get(k)}!={v} {delta}")
    bad = {k: v for k, v in delta.items()
           if k not in expected and v}
    if bad:
        raise SystemExit(f"unexpected changes {bad}; delta={delta}")
    return delta


def day_match(db) -> dict:
    from sqlalchemy import text
    rows = db.execute(text(
        "SELECT trade_date::text, is_open, session_type FROM "
        "quant2_trading_calendar WHERE market='HKEX' "
        "ORDER BY trade_date")).all()
    if len(rows) != 365:
        raise SystemExit(f"hkex rows {len(rows)} != 365")
    closed = {d for d, o, _s in rows if not o}
    half = {d for d, o, s in rows if o and s == "HALF_DAY"}
    from datetime import date, timedelta
    weekends = set()
    d = date(2026, 1, 1)
    while d.year == 2026:
        if d.weekday() >= 5:
            weekends.add(d.isoformat())
        d += timedelta(days=1)
    expect_closed = weekends | {d for d, _n in CLOSED}
    if closed != expect_closed or half != set(HALF_DAYS):
        raise SystemExit("day-by-day mismatch vs original dates")
    return {"rows": 365, "closed": len(closed), "half": len(half),
            "open_incl_half": 365 - len(closed)}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("mode",
                   choices=["dry-run", "register", "review", "status"])
    p.add_argument("--pdf", required=True)
    p.add_argument("--expect-db", default="private_fund_manager")
    p.add_argument("--expect-user", default="pfm")
    p.add_argument("--expect-alembic", default="0032_quant2_c09_cov")
    args = p.parse_args()
    mode = args.mode
    switches = assert_switches(mode)
    pdf = Path(args.pdf).read_bytes()
    if len(pdf) != PDF_BYTES or hashlib.sha256(pdf).hexdigest() != PDF_SHA256:
        raise SystemExit("pdf bytes/hash mismatch; refusing")

    sys.path.insert(0, "/app")
    from sqlalchemy import select
    from sqlalchemy.engine import make_url
    from app.config import settings
    from app.database import SessionLocal
    from app.models import Quant2CalendarAnnouncement
    from app.quant2.services import calendar_service as cal

    assert cal.validate_official_url(MARKET, OFFICIAL_URL) == OFFICIAL_URL
    url = make_url(settings.database_url)
    if url.database != args.expect_db or url.username != args.expect_user:
        raise SystemExit("identity mismatch")

    db = SessionLocal()
    try:
        before = counts(db)
        if before["alembic"] != args.expect_alembic:
            raise SystemExit(f"alembic {before['alembic']}")
        if mode in ("register", "review") and before["sync_running"]:
            raise SystemExit("sync running; aborting write")
        orig = db.scalar(select(Quant2CalendarAnnouncement).where(
            Quant2CalendarAnnouncement.market == MARKET,
            Quant2CalendarAnnouncement.announcement_id
            == ORIGINAL_ANNOUNCEMENT_ID))
        if orig is None or orig.verification_status != "VERIFIED" \
                or orig.evidence_type != "STRUCTURED_TRANSCRIPTION" \
                or orig.source_document_sha256 is not None:
            raise SystemExit("existing HKEX transcription announcement "
                             "unexpected state; aborting")
        content = build_content(orig.id)
        expected_hash = cal.structured_payload_sha256(content)
        supp = db.scalar(select(Quant2CalendarAnnouncement).where(
            Quant2CalendarAnnouncement.market == MARKET,
            Quant2CalendarAnnouncement.announcement_id == SUPPLEMENT_ID))
        result = {"mode": mode, "switches": switches,
                  "original_pk": orig.id,
                  "original_verified_by": orig.verified_by,
                  "original_verified_at": orig.verified_at.isoformat()
                  if orig.verified_at else None,
                  "pdf_sha256": PDF_SHA256, "zip_sha256": ZIP_SHA256,
                  "structured_payload_sha256": expected_hash,
                  "formal_use_allowed": False,
                  "day_match": day_match(db)}
        if supp is not None:
            if supp.structured_payload_sha256 != expected_hash \
                    or supp.source_document_sha256 != PDF_SHA256 \
                    or supp.evidence_type != "ORIGINAL_DOCUMENT" \
                    or supp.submitted_by != SUBMITTED_BY \
                    or supp.source_url != OFFICIAL_URL:
                raise SystemExit("existing supplement differs; "
                                 "history not overwritten")
            result.update(supplement_pk=supp.id,
                          verification_status=supp.verification_status,
                          verified_by=supp.verified_by,
                          verified_at=supp.verified_at.isoformat()
                          if supp.verified_at else None,
                          verification_method=supp.verification_method)
        expected_delta = {}
        if mode in ("status", "dry-run"):
            result["status"] = (
                "DRY_RUN_ALREADY_VERIFIED" if supp is not None
                and supp.verification_status == "VERIFIED"
                else "DRY_RUN_ALREADY_PENDING" if supp is not None
                else "DRY_RUN_WOULD_REGISTER") if mode == "dry-run" \
                else "STATUS"
            db.rollback()
        elif mode == "register":
            if supp is not None:
                result["status"] = ("ALREADY_DECIDED"
                                    if supp.verification_status == "VERIFIED"
                                    else "ALREADY_REGISTERED")
                db.rollback()
            else:
                supp = cal.submit_announcement(
                    db, market=MARKET, announcement_id=SUPPLEMENT_ID,
                    source_url=OFFICIAL_URL, document_content=content,
                    published_at=datetime(2025, 6, 2,
                                          tzinfo=timezone.utc),
                    submitted_by=SUBMITTED_BY,
                    evidence_type=cal.EVIDENCE_ORIGINAL,
                    original_document_bytes=pdf)
                if supp.verification_status != "PENDING" \
                        or supp.source_document_sha256 != PDF_SHA256:
                    raise SystemExit("register assertion failed")
                result.update(status="REGISTERED_PENDING",
                              supplement_pk=supp.id,
                              verification_status="PENDING",
                              observed_at=supp.observed_at.isoformat())
                expected_delta = {"quant2_calendar_announcements": 1}
                db.commit()
        elif mode == "review":
            if supp is None:
                raise SystemExit("supplement not registered")
            if supp.verification_status == "VERIFIED":
                result["status"] = "ALREADY_DECIDED"
                db.rollback()
            elif supp.verification_status != "PENDING":
                raise SystemExit(f"unexpected {supp.verification_status}")
            else:
                supp = cal.review_announcement(
                    db, announcement_pk=supp.id, decision="VERIFIED",
                    reviewer=REVIEWER, reviewer_authorized=True,
                    note="Owner approval 2026-12-27: HKEX CT/075/25 "
                         "zh-HK original PDF supplement verified; "
                         "not re-admission, no re-ingest, "
                         "formal_use_allowed=false, gates unchanged")
                result.update(
                    status="VERIFIED_SUPPLEMENT",
                    supplement_pk=supp.id,
                    verification_status=supp.verification_status,
                    verified_by=supp.verified_by,
                    verified_at=supp.verified_at.isoformat(),
                    verification_method=supp.verification_method)
                expected_delta = {
                    "quant2_calendar_announcement_reviews": 1}
                db.commit()
        after = counts(db)
        result["counts_before"] = before
        result["counts_after"] = after
        result["delta"] = check_delta(before, after, expected_delta)
        print("RESULT_JSON_BEGIN")
        print(json.dumps(result, ensure_ascii=False, indent=1,
                         default=str))
        print("RESULT_JSON_END")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
