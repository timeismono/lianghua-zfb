"""C10 calendar transcription-evidence intake tests.

Transcriptions stay STRUCTURED_TRANSCRIPTION / PENDING_ADMISSION:
intake never grants VERIFIED/admissible/formal eligibility, never
backfills available_at, and fails closed on hash mismatch/missing.
"""
import hashlib
import os
from pathlib import Path

from app.config import settings
from app.quant2.services import calendar_evidence_intake_service as svc

REPO = Path(__file__).resolve().parents[2]


def _census():
    env = os.environ.get("D02BC02_EVIDENCE_DIR")
    if os.environ.get("D02BC02_DOCKER_ACCEPTANCE") == "1":
        assert env and Path(env).is_dir(), "evidence mount missing"
        return svc.intake_census(REPO, evidence_dir=Path(env))
    return svc.intake_census(REPO)


def test_switch_defaults_off():
    assert settings.quant2_calendar_evidence_intake_enabled is False


def test_real_manifest_all_hash_match_and_pending():
    c = _census()
    assert [i["market"] for i in c["items"]] == ["BSE", "SZSE", "HKEX", "NASDAQ", "NYSE"]
    for i in c["items"]:
        assert i["integrity"] == "TRANSCRIPTION_HASH_MATCH"
        assert i["evidence_type"] == "STRUCTURED_TRANSCRIPTION"
        assert i["status"] == "PENDING_ADMISSION"
        assert i["admissible"] is False and i["verified"] is False
        assert i["formal_research_eligible"] is False
        assert i["available_at"] == i["first_observed_at"]
    assert c["pending_admission"] == 5
    assert c["admissible_count"] == 0 and c["verified_count"] == 0
    assert c["authoritative_calendar"] == "UNKNOWN"
    assert c["formal_research"] == "BLOCKED"


def test_parsed_counts_real_files():
    c = _census()
    by = {i["market"]: i for i in c["items"]}
    assert (by["BSE"]["closed_days"], by["BSE"]["early_close_days"]) == (39, 0)
    # SZSE: 33 range days + 6 enumerated weekend closures
    # (1/4, 2/14, 2/28, 5/9, 9/20, 10/10) via "另外，X为周末休市".
    assert (by["SZSE"]["closed_days"],
            by["SZSE"]["early_close_days"]) == (39, 0)
    szse_days = {e["day"] for e in by["SZSE"]["entries"]}
    assert {"2026-01-04", "2026-02-14", "2026-02-28", "2026-05-09",
            "2026-09-20", "2026-10-10"} <= szse_days
    assert "2026-01-05" not in szse_days  # reopening day
    assert (by["HKEX"]["closed_days"],
            by["HKEX"]["early_close_days"]) == (14, 3)
    assert (by["NASDAQ"]["closed_days"],
            by["NASDAQ"]["early_close_days"]) == (10, 2)
    assert (by["NYSE"]["closed_days"],
            by["NYSE"]["early_close_days"]) == (10, 2)
    bse_days = {e["day"] for e in by["BSE"]["entries"]}
    # Enumerated weekend closures must not be dropped.
    assert {"2026-02-14", "2026-09-20"} <= bse_days
    assert "2026-02-24" not in bse_days  # reopening day


def test_available_at_never_backfilled_to_claimed_publication():
    c = _census()
    bse = c["items"][0]
    assert bse["claimed_publication_date"] == "2025-12-22"
    assert bse["available_at"].startswith("2026-12-20")
    assert bse["available_at"][:10] != bse["claimed_publication_date"]


def test_nyse_nasdaq_agreement_is_corroboration_only():
    c = _census()
    x = c["cross_check"]
    assert x["result"] == "CORROBORATION_ONLY"
    assert x["agreed_entries"] == 12
    assert x["independence"] == "UNKNOWN" and x["verified"] is False


def _spec(tmp_path, text, sha=None):
    p = tmp_path / "ev.txt"
    p.write_text(text, encoding="utf-8")
    return {"market": "NYSE", "year": 2026, "path": "ev.txt",
            "sha256": sha or hashlib.sha256(p.read_bytes()).hexdigest(),
            "source_url": "https://example.invalid", "announcement_id": None,
            "first_observed_at": "2026-12-25T00:00:00+08:00",
            "claimed_publication_date": None}


def test_hash_mismatch_fails_closed(tmp_path):
    spec = _spec(tmp_path, "2026-01-01 | Closed\n", sha="0" * 64)
    item = svc.intake_item(tmp_path, spec)
    assert item["integrity"] == "HASH_MISMATCH"
    assert item["entries"] == [] and item["verified"] is False


def test_missing_file_fails_closed(tmp_path):
    spec = _spec(tmp_path, "x")
    spec["path"] = "nope.txt"
    item = svc.intake_item(tmp_path, spec)
    assert item["integrity"] == "MISSING" and item["entries"] == []


def test_conflict_keeps_both_sides():
    items = [
        {"market": "NYSE", "integrity": "TRANSCRIPTION_HASH_MATCH",
         "entries": [{"day": "2026-01-01", "status": "CLOSED"}]},
        {"market": "NASDAQ", "integrity": "TRANSCRIPTION_HASH_MATCH",
         "entries": [{"day": "2026-01-02", "status": "CLOSED"}]},
    ]
    x = svc.cross_check(items)
    assert x["result"] == "CONFLICT"
    assert x["only_nyse"] == ["2026-01-01|CLOSED"]
    assert x["only_nasdaq"] == ["2026-01-02|CLOSED"]
    assert x["verified"] is False


def test_no_provider_or_db_imports():
    src = Path(svc.__file__).read_text(encoding="utf-8")
    for banned in ("sqlalchemy", "akshare", "requests", "httpx",
                   "urllib", "socket"):
        assert banned not in src


def test_szse_bse_agreement_is_corroboration_only():
    c = _census()
    x = c["cross_check_cn"]
    assert x["pair"] == "SZSE/BSE"
    assert x["result"] == "CORROBORATION_ONLY"
    assert x["agreed_entries"] == 39
    assert x["independence"] == "UNKNOWN" and x["verified"] is False
    by = {i["market"]: i for i in c["items"]}
    assert {e["day"] for e in by["SZSE"]["entries"]} == \
        {e["day"] for e in by["BSE"]["entries"]}
    assert by["SZSE"]["formal_use_allowed"] is False


def test_szse_available_at_never_backfilled():
    c = _census()
    szse = {i["market"]: i for i in c["items"]}["SZSE"]
    assert szse["announcement_id"] == "深证会〔2025〕481号"
    assert szse["signed_date"] == "2025-12-18"
    assert szse["claimed_publication_date"] == "2025-12-22"
    assert szse["available_at"].startswith("2026-12-26")
    assert szse["available_at"][:10] not in (
        szse["signed_date"], szse["claimed_publication_date"])


def test_sse_blocked_official_not_retrieved_explicit():
    c = _census()
    assert [b["market"] for b in c["blocked_items"]] == ["SSE"]
    sse = c["blocked_items"][0]
    assert sse["status"] == "BLOCKED_OFFICIAL_NOT_RETRIEVED"
    assert sse["entries"] == [] and sse["closed_days"] == 0
    assert sse["announcement_id"] is None  # never fabricated
    assert sse["verified"] is False and sse["admissible"] is False
    assert sse["formal_use_allowed"] is False
    # SSE must not appear among transcribed items.
    assert "SSE" not in {i["market"] for i in c["items"]}


def test_hkex_half_day_separate_from_full_day_closed():
    c = _census()
    hkex = {i["market"]: i for i in c["items"]}["HKEX"]
    closed = {e["day"] for e in hkex["entries"] if e["status"] == "CLOSED"}
    half = {e["day"] for e in hkex["entries"]
            if e["status"] == "EARLY_CLOSE"}
    assert closed == {"2026-01-01", "2026-02-17", "2026-02-18",
                      "2026-02-19", "2026-04-03", "2026-04-06",
                      "2026-04-07", "2026-05-01", "2026-05-25",
                      "2026-06-19", "2026-07-01", "2026-10-01",
                      "2026-10-19", "2026-12-25"}
    # Half-days are trading days, never merged into closures.
    assert half == {"2026-02-16", "2026-12-24", "2026-12-31"}
    assert not (closed & half)


def test_hkex_available_at_never_backfilled_and_not_verified():
    c = _census()
    hkex = {i["market"]: i for i in c["items"]}["HKEX"]
    assert hkex["announcement_id"] == "CT/075/25"
    assert hkex["claimed_publication_date"] == "2025-06-02"
    assert hkex["available_at"].startswith("2026-12-26")
    assert hkex["available_at"][:10] != hkex["claimed_publication_date"]
    # Original PDF was ACCESS_DENIED: no original claim, no VERIFIED.
    assert hkex["original_retrieval"] == "ACCESS_DENIED"
    assert hkex["evidence_type"] == "STRUCTURED_TRANSCRIPTION"
    assert hkex["status"] == "PENDING_ADMISSION"
    assert hkex["admissible"] is False and hkex["verified"] is False
    assert hkex["formal_use_allowed"] is False


def test_szse_official_url_passes_domain_gate_cninfo_corroborating_only():
    """C12 admission prep: manifest source_url is the exact official
    szse.cn page (HTTPS) so D01 submit_announcement accepts it; the
    cninfo PDF the transcription was made from stays corroborating
    provenance and must NOT pass the official-domain gate."""
    from sqlalchemy import select

    from app.quant2.services import calendar_service as cal
    szse = {i["market"]: i for i in _census()["items"]}["SZSE"]
    assert szse["source_url"] == (
        "https://www.szse.cn/disclosure/notice/t20251222_618087.html")
    assert cal.validate_official_url("SZSE", szse["source_url"]) == \
        szse["source_url"]
    assert "dataclouds.cninfo.com.cn" in szse["corroborating_source_url"]
    assert "corroboration only" in szse["corroborating_source_note"]
    try:
        cal.validate_official_url("SZSE", szse["corroborating_source_url"])
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("cninfo URL must not pass official gate")
    # Signed-date discrepancy kept as-is; claimed publication is the
    # official page date; available_at still first observation only.
    assert szse["signed_date"] == "2025-12-18"
    assert szse["official_page_signed_date"] == "2025-12-22"
    assert szse["claimed_publication_date"] == "2025-12-22"
    assert szse["available_at"].startswith("2026-12-26")
    assert szse["formal_use_allowed"] is False
    assert szse["verified"] is False and szse["admissible"] is False


def test_announcement_audit_formal_derived_from_actual_snapshot(
        db_session_factory):
    """C14: audit formal must match the ingested snapshot, not an
    assumed registered source. SZSE/HKEX-style VERIFIED transcription
    ingested under an unregistered transcription source (snapshot
    UNKNOWN/PENDING/WARNING) audits formal=false; a VERIFIED
    announcement with no snapshot is not formal; only a registered
    OFFICIAL_VERIFIED snapshot audits true (positive control)."""
    from datetime import date, datetime, timezone

    from sqlalchemy import select

    from app.quant2.services import calendar_service as cal

    t0 = datetime(2026, 12, 26, tzinfo=timezone.utc)
    day = cal.CalendarDayInput(
        trade_date=date(2026, 2, 16), is_open=True,
        session_type="HALF_DAY", day_type="TRADING")

    def verified_ann(db, market, ann_id, url, content):
        ann = cal.submit_announcement(
            db, market=market, announcement_id=ann_id, source_url=url,
            document_content=content, submitted_by="claude-dev-agent",
            observed_at=t0)
        cal.review_announcement(
            db, announcement_pk=ann.id, decision="VERIFIED",
            reviewer="3266492408", reviewer_authorized=True,
            reviewed_at=t0)
        return ann

    with db_session_factory() as db:
        # HKEX transcription-source ingest: formal false everywhere.
        ann = verified_ann(db, "HKEX", "CT/075/25",
                           "https://www.hkex.com.hk/notice", "hkex-raw")
        # No snapshot yet: VERIFIED alone is not formal data.
        audit = cal.announcement_audit(db, announcement_pk=ann.id)
        assert audit["formal_use_allowed"] is False
        assert audit["formal_admission_reasons"] == [
            "no_ingested_snapshot_linked"]
        r = cal.ingest_snapshot(
            db, market="HKEX",
            source="hkex_official_notice_transcription",
            source_tier="OFFICIAL", calendar_basis="hkex_2026",
            days=[day], fetched_at=t0, raw_payload="hkex-raw",
            version="v1", quality_status="WARNING",
            verified_announcement_pk=ann.id)
        db.commit()
        from app.models import Quant2CalendarSnapshot
        snap = db.get(Quant2CalendarSnapshot, r.snapshot_id)
        assert (snap.authority_level, snap.verification_status) == (
            "UNKNOWN", "PENDING")
        audit = cal.announcement_audit(db, announcement_pk=ann.id)
        assert audit["verification_status"] == "VERIFIED"
        assert audit["formal_use_allowed"] is False
        assert "source_not_registered_verified_official" in \
            audit["formal_admission_reasons"]
        assert audit["ingested_snapshots"][0]["source"] == \
            "hkex_official_notice_transcription"
        assert audit["ingested_snapshots"][0]["formal_use_allowed"] \
            is False
        # SZSE same shape (registered market, transcription source).
        ann2 = verified_ann(db, "SZSE", "SZSE-TEST",
                            "https://www.szse.cn/notice", "szse-raw")
        cal.ingest_snapshot(
            db, market="SZSE",
            source="szse_official_notice_transcription",
            source_tier="OFFICIAL", calendar_basis="szse_2026",
            days=[cal.CalendarDayInput(
                trade_date=date(2026, 1, 5), is_open=True,
                session_type="FULL", day_type="TRADING")],
            fetched_at=t0, raw_payload="szse-raw", version="v1",
            quality_status="WARNING", verified_announcement_pk=ann2.id)
        db.commit()
        assert cal.announcement_audit(
            db, announcement_pk=ann2.id)["formal_use_allowed"] is False
        # Positive control: registered source OFFICIAL_VERIFIED.
        ann3 = verified_ann(db, "SSE", "SSE-TEST",
                            "https://www.sse.com.cn/notice", "sse-raw")
        cal.ingest_snapshot(
            db, market="SSE", source="sse_official_notice",
            source_tier="OFFICIAL", calendar_basis="sse_2026",
            days=[cal.CalendarDayInput(
                trade_date=date(2026, 1, 5), is_open=True,
                session_type="FULL", day_type="TRADING")],
            fetched_at=t0, raw_payload="sse-raw", version="v1",
            quality_status="PASS", verified_announcement_pk=ann3.id)
        db.commit()
        audit3 = cal.announcement_audit(db, announcement_pk=ann3.id)
        assert audit3["formal_use_allowed"] is True
        assert audit3["formal_admission_reasons"] == []
        # Legacy row with no payload bytes cannot bind the evidence
        # hash and must not audit formal on the source name alone.
        snap3 = db.scalar(select(
            Quant2CalendarSnapshot).where(
            Quant2CalendarSnapshot.announcement_id == ann3.id))
        snap3.raw_payload = ""
        db.commit()
        audit3 = cal.announcement_audit(db, announcement_pk=ann3.id)
        assert audit3["formal_use_allowed"] is False
        assert "evidence_hash_missing" in \
            audit3["formal_admission_reasons"]
