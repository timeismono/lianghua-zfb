"""D01.1 calendar closeout tests A-L (owner list), isolated test DB.

A SSE holiday, B weekend special open, C makeup workday exchange closed,
D HKEX half day, E BSE unverified isolation, F market mapping,
G historical as_of version, H future revision not in section,
I identical-payload deterministic dedup, J trading_rules real calendar,
K unknown day blocked, L 15:00 strict boundary (ms).
"""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from app.models import Quant2CalendarSnapshot, Quant2TradingCalendar
from app.quant2.services import calendar_service as cal
from app.trading_rules import (CalendarBlockedError, execution_for_signal,
                               timing_for_submission)

UTC = timezone.utc
SH = ZoneInfo("Asia/Shanghai")
T0 = datetime(2025, 12, 20, 2, 0, tzinfo=UTC)
CUTOFF = datetime(2026, 6, 1, tzinfo=UTC)


def day(d, is_open, session=None, day_type=None, **kw):
    return cal.CalendarDayInput(
        trade_date=d, is_open=is_open,
        session_type=session or ("FULL" if is_open else "CLOSED"),
        day_type=day_type or ("TRADING" if is_open else "HOLIDAY"), **kw)



OFFICIAL_URLS = {"SSE": "https://www.sse.com.cn/notice",
                 "SZSE": "https://www.szse.cn/notice",
                 "BSE": "https://www.bse.cn/notice",
                 "HKEX": "https://www.hkex.com.hk/notice"}


def verified_ingest(db, *, market, source, days, fetched, version, raw,
                    quality="PASS"):
    """R4-03: official data enters formal use only via reviewed
    announcement evidence (server hash + authorized reviewer)."""
    ann = cal.submit_announcement(
        db, market=market, announcement_id=f"{market}-{version}-{raw}",
        source_url=OFFICIAL_URLS[market], document_content=raw,
        submitted_by="claude-dev-agent", observed_at=fetched)
    cal.review_announcement(db, announcement_pk=ann.id, decision="VERIFIED",
                            reviewer="owner", reviewer_authorized=True,
                            reviewed_at=fetched)
    r = cal.ingest_snapshot(
        db, market=market, source=source, source_tier="OFFICIAL",
        calendar_basis=f"{source}_basis", days=days, fetched_at=fetched,
        raw_payload=raw, version=version, quality_status=quality,
        source_url=OFFICIAL_URLS[market], notice_no=ann.announcement_id,
        verified_announcement_pk=ann.id)
    db.commit()
    return r

def ingest(db, *, market="SSE", source="sse_official_notice", tier="OFFICIAL",
           days, fetched=T0, version="v1", raw="raw", quality="PASS"):
    if tier == "OFFICIAL" and market != "BSE":
        return verified_ingest(db, market=market, source=source, days=days,
                               fetched=fetched, version=version, raw=raw,
                               quality=quality)
    r = cal.ingest_snapshot(db, market=market, source=source, source_tier=tier,
                            calendar_basis=f"{source}_basis", days=days,
                            fetched_at=fetched, raw_payload=raw,
                            version=version, quality_status=quality,
                            source_url="https://example.invalid/notice",
                            notice_no="TEST-1")
    db.commit()
    return r


def jan2026(db, market="SSE", source="sse_official_notice", **over):
    # 2026-01-01 Thu holiday, 01-02 Fri open, 01-03 Sat closed,
    # 01-04 Sun makeup workday but exchange closed, 01-05 Mon open.
    days = [day(date(2026, 1, 1), False, holiday_name="元旦"),
            day(date(2026, 1, 2), True),
            day(date(2026, 1, 3), False, day_type="WEEKEND"),
            day(date(2026, 1, 4), False, day_type="MAKEUP_WORKDAY"),
            day(date(2026, 1, 5), True),
            day(date(2026, 1, 6), True)]
    for d, v in over.items():
        days = [x if x.trade_date.isoformat() != d else v for x in days]
    return ingest(db, market=market, source=source, days=days,
                  raw=f"{market}-jan")


def test_a_sse_holiday_and_c_makeup_workday_closed(db_session_factory):
    with db_session_factory() as db:
        jan2026(db)
        days = cal.pit_query(db, market="SSE", start=date(2026, 1, 1),
                             end=date(2026, 1, 5), as_of_cutoff=CUTOFF)
        assert days[0].is_open is False and days[0].holiday_name == "元旦"
        assert days[3].is_open is False and days[3].day_type == "MAKEUP_WORKDAY"
        calendar = cal.build_trading_calendar(
            db, product="etf_sse", start=date(2026, 1, 1),
            end=date(2026, 1, 6), as_of_cutoff=CUTOFF)
        assert calendar.is_trading_day(date(2026, 1, 1)) is False
        assert calendar.is_trading_day(date(2026, 1, 4)) is False


def test_b_weekend_special_open(db_session_factory):
    with db_session_factory() as db:
        jan2026(db, **{"2026-01-03": day(date(2026, 1, 3), True)})
        calendar = cal.build_trading_calendar(
            db, product="etf_sse", start=date(2026, 1, 1),
            end=date(2026, 1, 6), as_of_cutoff=CUTOFF)
        assert calendar.is_trading_day(date(2026, 1, 3)) is True  # Saturday


def test_d_hkex_half_day_preserved(db_session_factory):
    with db_session_factory() as db:
        ingest(db, market="HKEX", source="hkex_official_notice", raw="hk",
               days=[day(date(2026, 2, 16), True, session="HALF_DAY"),
                     day(date(2026, 2, 17), False),
                     day(date(2026, 2, 18), True),
                     day(date(2026, 2, 19), True)])
        calendar = cal.build_trading_calendar(
            db, product="hk_stock", start=date(2026, 2, 16),
            end=date(2026, 2, 19), as_of_cutoff=CUTOFF)
        assert calendar.session_type(date(2026, 2, 16)) == "HALF_DAY"
        assert calendar.market == "HK"
        t = timing_for_submission(
            datetime(2026, 2, 16, 10, 0, tzinfo=SH), calendar=calendar)
        assert t.session_type == "HALF_DAY" and t.confirm_date == date(2026, 2, 18)


def test_e_bse_unverified_isolated_never_overrides(db_session_factory):
    with db_session_factory() as db:
        # Unverified BSE official-named data, fetched LATER, says open.
        ingest(db, market="BSE", source="bse_official_notice", raw="bse",
               fetched=T0 + timedelta(days=30),
               days=[day(date(2026, 1, 1), True)])
        # Verified-tier evidence for same market/date says closed (third party
        # registered source outranks unverified official).
        ingest(db, market="BSE", source="akshare_sina_calendar",
               tier="THIRD_PARTY", raw="sina", quality="WARNING",
               days=[day(date(2026, 1, 1), False)])
        got = cal.pit_query(db, market="BSE", start=date(2026, 1, 1),
                            end=date(2026, 1, 1), as_of_cutoff=CUTOFF)[0]
        assert got.is_open is False  # unverified BSE did not override
        # Authoritative query: unverified official isolated entirely.
        ingest(db, market="BSE", source="bse_official_notice", raw="bse2",
               fetched=T0 + timedelta(days=31),
               days=[day(date(2026, 1, 2), True)])
        auth = cal.pit_query(db, market="BSE", start=date(2026, 1, 2),
                             end=date(2026, 1, 2), as_of_cutoff=CUTOFF,
                             authoritative_only=True)[0]
        assert auth.status == "MISSING" and auth.is_open is None
        # Verification record persisted; quality never PASS.
        snap = db.scalars(select(Quant2CalendarSnapshot).where(
            Quant2CalendarSnapshot.source == "bse_official_notice")).first()
        v = snap.detail["source_verification"]
        assert v["verified"] is False
        assert v["result"] == "UNVERIFIED_OFFICIAL_ISOLATED"
        assert v["raw_payload_hash"] and v["fetched_at"]
        assert snap.quality_status == "WARNING"


def test_f_market_mapping_cn_a_needs_all_exchanges(db_session_factory):
    with db_session_factory() as db:
        jan2026(db)  # SSE only
        calendar = cal.build_trading_calendar(
            db, product="otc_fund_cn_a", start=date(2026, 1, 1),
            end=date(2026, 1, 6), as_of_cutoff=CUTOFF)
        # SSE alone must not represent CN_A: unknown -> BLOCKED.
        with pytest.raises(CalendarBlockedError):
            calendar.is_trading_day(date(2026, 1, 2))
        assert cal.EXCHANGE_TO_A02_MARKET == {
            "SSE": "CN_A", "SZSE": "CN_A", "BSE": "CN_A", "HKEX": "HK"}
        with pytest.raises(ValueError, match="BLOCKED"):
            cal.build_trading_calendar(
                db, product="us_stock", start=date(2026, 1, 1),
                end=date(2026, 1, 6), as_of_cutoff=CUTOFF)


def test_g_h_historical_as_of_and_future_revision(db_session_factory):
    with db_session_factory() as db:
        ingest(db, days=[day(date(2026, 1, 2), True)], raw="orig")
        ingest(db, days=[day(date(2026, 1, 2), False)], raw="rev",
               fetched=T0 + timedelta(days=10), version="v2")
        hist = cal.build_trading_calendar(
            db, product="etf_sse", start=date(2026, 1, 2), end=date(2026, 1, 2),
            as_of_cutoff=T0 + timedelta(days=5))
        assert hist.is_trading_day(date(2026, 1, 2)) is True  # revision invisible
        later = cal.build_trading_calendar(
            db, product="etf_sse", start=date(2026, 1, 2), end=date(2026, 1, 2),
            as_of_cutoff=T0 + timedelta(days=11))
        assert later.is_trading_day(date(2026, 1, 2)) is False


def test_i_identical_payload_canonical_dedup(db_session_factory):
    with db_session_factory() as db:
        ingest(db, days=[day(date(2026, 1, 2), True)], raw="a", version="v1")
        # Same payload, different version/fetch: ingest dedupes identical
        # payload per source; force a second version row via new source tier
        # snapshot is skipped, so audit = 1 row and query deterministic.
        ingest(db, days=[day(date(2026, 1, 2), True)], raw="b", version="v2",
               fetched=T0 + timedelta(days=1))
        rows = db.scalar(select(func.count()).select_from(Quant2TradingCalendar))
        got1 = cal.pit_query(db, market="SSE", start=date(2026, 1, 2),
                             end=date(2026, 1, 2), as_of_cutoff=CUTOFF)[0]
        got2 = cal.pit_query(db, market="SSE", start=date(2026, 1, 2),
                             end=date(2026, 1, 2), as_of_cutoff=CUTOFF)[0]
        assert rows == 1 and got1.version == got2.version == "v1"
        assert got1.available_at == T0  # canonical = earliest identical


def test_j_trading_rules_real_calendar_execution(db_session_factory):
    with db_session_factory() as db:
        for market, source in (("SSE", "sse_official_notice"),
                               ("SZSE", "szse_official_notice")):
            jan2026(db, market=market, source=source)
        # BSE unverified -> authoritative CN_A blocked; use SSE ETF product.
        calendar = cal.build_trading_calendar(
            db, product="etf_sse", start=date(2026, 1, 1),
            end=date(2026, 1, 6), as_of_cutoff=CUTOFF)
        # Signal Thu 2026-01-01 (holiday) 10:00 -> Fri NAV, Mon confirm
        # (Sat/Sun makeup closed).
        t = execution_for_signal(datetime(2026, 1, 1, 10, 0, tzinfo=SH),
                                 calendar=calendar)
        assert t.trade_date == date(2026, 1, 2)
        assert t.confirm_date == date(2026, 1, 5)
        assert t.calendar_status == "OK"
        assert "pit_calendar:etf_sse" in t.calendar_basis


def test_k_unknown_day_blocked_not_weekday_fallback(db_session_factory):
    with db_session_factory() as db:
        jan2026(db)
        calendar = cal.build_trading_calendar(
            db, product="etf_sse", start=date(2026, 1, 1),
            end=date(2026, 1, 6), as_of_cutoff=CUTOFF)
        with pytest.raises(CalendarBlockedError) as exc:
            timing_for_submission(datetime(2026, 1, 6, 16, 0, tzinfo=SH),
                                  calendar=calendar)  # next day unknown
        assert exc.value.status == "BLOCKED"
        # Bare default is explicitly CONDITIONAL, never claimed correct.
        t = timing_for_submission(datetime(2026, 1, 2, 10, 0, tzinfo=SH))
        assert t.calendar_status == "CONDITIONAL"
        assert t.calendar_basis == "weekday_only_holidays_not_configured"


def test_l_1500_strict_boundary_ms_and_as_of_parsing(db_session_factory):
    before = timing_for_submission(
        datetime(2026, 1, 2, 14, 59, 59, 999000, tzinfo=SH))
    at = timing_for_submission(datetime(2026, 1, 2, 15, 0, 0, 0, tzinfo=SH))
    assert before.nav_date == date(2026, 1, 2)   # t < 15:00:00.000
    assert at.nav_date == date(2026, 1, 5)       # t >= cutoff rolls (Mon)
    # Date-only as_of = 15:00 market-local; HKEX uses Asia/Hong_Kong.
    cutoff, mode = cal.parse_as_of("2026-01-02", market="HKEX")
    assert mode == "pit_date"
    assert cutoff.utcoffset() == timedelta(hours=8)
    assert (cutoff.hour, cutoff.minute) == (15, 0)
    with pytest.raises(ValueError):
        cal.parse_as_of("2026-01-02T10:00:00", market="SSE")  # naive rejected
    # Cross-timezone equivalence: 07:00Z == 15:00 Shanghai cutoff instant.
    z, _ = cal.parse_as_of("2026-01-02T07:00:00Z", market="SSE")
    assert z == cutoff
