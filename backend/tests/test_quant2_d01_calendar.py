"""D01 trading calendar: PIT selection, append-only versions, conflicts.

Independent in-memory test DB (conftest); no business data touched.
Covers owner D01 test list + A02 cases C/D/H/I at calendar scope.
"""
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.models import Quant2CalendarSnapshot, Quant2TradingCalendar
from app.quant2.providers.calendar_providers import (CalendarSourceBlocked,
                                                     OfficialNoticeAdapter,
                                                     SinaCalendarAdapter)
from app.quant2.services import calendar_service as cal

UTC = timezone.utc
T0 = datetime(2025, 12, 20, 2, 0, tzinfo=UTC)   # first observation
T1 = datetime(2025, 12, 22, 2, 0, tzinfo=UTC)   # revision observation


def day(d, is_open, **kw):
    return cal.CalendarDayInput(trade_date=d, is_open=is_open,
                                session_type="FULL" if is_open else "CLOSED",
                                day_type="TRADING" if is_open else "HOLIDAY",
                                **kw)


def ingest(db, *, market="SSE", source="akshare_sina_calendar",
           tier="THIRD_PARTY", basis="sina_calendar_unverified", days,
           fetched=T0, version="v1", raw="raw-1", quality="WARNING"):
    result = cal.ingest_snapshot(
        db, market=market, source=source, source_tier=tier,
        calendar_basis=basis, days=days, fetched_at=fetched,
        raw_payload=raw, version=version, quality_status=quality)
    db.commit()
    return result


def pit(db, market="SSE", start=date(2026, 1, 1), end=date(2026, 1, 5),
        cutoff=T1 + timedelta(days=1)):
    return cal.pit_query(db, market=market, start=start, end=end,
                         as_of_cutoff=cutoff)


def test_source_record_id_length_prefix_no_collision():
    # Freeze supplement I: logical components != colon-joined string.
    assert cal.encode_source_record_id(["SSE", "2026-01-05"]) == "3:SSE|10:2026-01-05"
    a = cal.encode_source_record_id(["a:b", "c"])
    b = cal.encode_source_record_id(["a", "b:c"])
    assert a != b
    assert cal.decode_source_record_id(a) == ["a:b", "c"]
    assert cal.decode_source_record_id(b) == ["a", "b:c"]


def test_pit_strict_less_than_and_revision_visibility(db_session_factory):
    # A02 case C at calendar scope: original available T0, revision T1.
    with db_session_factory() as db:
        ingest(db, days=[day(date(2026, 1, 2), True)], raw="orig")
        ingest(db, days=[day(date(2026, 1, 2), False)], fetched=T1,
               version="v2", raw="revised")
        # Before revision: original value.
        before = pit(db, cutoff=T1 - timedelta(hours=1))
        assert before[1].is_open is True and before[1].version == "v1"
        # Exactly at revision available_at: strict <, still original.
        at = pit(db, cutoff=T1)
        assert at[1].is_open is True
        # After: revision.
        after = pit(db, cutoff=T1 + timedelta(seconds=1))
        assert after[1].is_open is False and after[1].version == "v2"
        # History not overwritten: both rows remain.
        assert db.scalar(select(func.count()).select_from(
            Quant2TradingCalendar)) == 2


def test_identical_reingest_dedupes_but_audit_kept(db_session_factory):
    # Freeze supplement H.
    with db_session_factory() as db:
        ingest(db, days=[day(date(2026, 1, 2), True)], raw="same")
        again = ingest(db, days=[day(date(2026, 1, 2), True)],
                       fetched=T1, version="v2", raw="same")
        assert again.duplicate_snapshot is True
        assert db.scalar(select(func.count()).select_from(
            Quant2TradingCalendar)) == 1
        # Same payload under a different raw batch: per-date dedupe.
        third = ingest(db, days=[day(date(2026, 1, 2), True),
                                 day(date(2026, 1, 5), True)],
                       fetched=T1, version="v3", raw="batch-3")
        assert third.skipped_identical == 1 and third.inserted == 1
        days = pit(db)
        assert [d.trade_date for d in days if d.status == "OK"] == [
            date(2026, 1, 2), date(2026, 1, 5)]


def test_missing_never_filled_and_markets_isolated(db_session_factory):
    with db_session_factory() as db:
        ingest(db, days=[day(date(2026, 1, 5), True)], raw="sse")
        sse = pit(db)
        assert sse[0].status == "MISSING" and sse[0].is_open is None
        hk = pit(db, market="HKEX")
        assert all(d.status == "MISSING" for d in hk)
        assert cal.is_trading_day_pit(db, market="SSE", day=date(2026, 1, 1),
                                      as_of_cutoff=T1) is None
        # Unknown date before an open day blocks next-day assertion.
        assert cal.next_trading_day_pit(db, market="SSE", day=date(2026, 1, 1),
                                        as_of_cutoff=T1) is None


def test_cross_source_priority_not_fetch_time(db_session_factory):
    # A02 case D: official (earlier fetch) beats third-party (later fetch);
    # disagreement recorded, not silent.
    with db_session_factory() as db:
        from tests.test_quant2_d011_calendar import verified_ingest
        verified_ingest(db, market="SSE", source="sse_official_notice",
                        days=[day(date(2026, 1, 2), False, holiday_name="元旦")],
                        fetched=T0, version="v1", raw="official")
        ingest(db, days=[day(date(2026, 1, 2), True)], fetched=T1, raw="sina")
        result = pit(db)[1]
        assert result.is_open is False
        assert result.source == "sse_official_notice"
        assert result.disagreements and \
            result.disagreements[0]["reason"] == "LOWER_PRIORITY_DISAGREES"


def test_equal_priority_conflict_quarantined(db_session_factory):
    with db_session_factory() as db:
        ingest(db, source="vendor_a", days=[day(date(2026, 1, 2), True)],
               raw="a")
        ingest(db, source="vendor_b", days=[day(date(2026, 1, 2), False)],
               fetched=T1, raw="b")
        result = pit(db)[1]
        assert result.status == "CONFLICT" and result.is_open is None


def test_same_available_at_different_payload_conflict(db_session_factory):
    with db_session_factory() as db:
        ingest(db, days=[day(date(2026, 1, 2), True)], raw="x")
        ingest(db, days=[day(date(2026, 1, 2), False)], raw="y")  # same T0
        result = pit(db)[1]
        assert result.status == "CONFLICT" and result.is_open is None


def test_unverified_date_quarantined_d_level(db_session_factory):
    with db_session_factory() as db:
        result = ingest(db, days=[cal.CalendarDayInput(
            trade_date=date(2026, 1, 2), is_open=None)], raw="unv")
        assert result.quarantined == 1
        row = db.scalar(select(Quant2TradingCalendar))
        assert row.quality_status == "QUARANTINED"
        assert row.basis_level == "D" and row.available_at is None
        assert pit(db)[1].status == "MISSING"  # never PIT-visible


def test_basis_historical_backfill_vs_future_first_observed(db_session_factory):
    with db_session_factory() as db:
        ingest(db, days=[day(date(2020, 1, 2), True),
                         day(date(2026, 6, 1), True)], raw="mix")
        rows = {r.trade_date: r for r in db.scalars(
            select(Quant2TradingCalendar)).all()}
        assert rows[date(2020, 1, 2)].available_at_basis == "BACKFILL_FIRST_OBSERVED"
        assert rows[date(2020, 1, 2)].basis_level == "B"
        assert rows[date(2026, 6, 1)].available_at_basis == "FIRST_OBSERVED"
        # Historical PIT before observation sees nothing (no backfill of
        # availability into the past).
        hist = cal.pit_query(db, market="SSE", start=date(2020, 1, 2),
                             end=date(2020, 1, 2),
                             as_of_cutoff=datetime(2020, 1, 3, tzinfo=UTC))
        assert hist[0].status == "MISSING"


def test_quality_report_and_market_compare(db_session_factory):
    with db_session_factory() as db:
        ingest(db, days=[day(date(2026, 1, 3), False),   # Saturday closed
                         day(date(2026, 1, 4), True),    # Sunday special open
                         day(date(2026, 1, 5), True),
                         day(date(2026, 1, 6), False)], raw="q")  # Tue holiday
        ingest(db, market="HKEX", source="hkex_official_notice",
               tier="OFFICIAL", basis="hkex_official_notice_2026",
               quality="PASS",
               days=[day(date(2026, 1, 5), True), day(date(2026, 1, 6), True)],
               raw="hk")
        report = cal.quality_report(db, market="SSE", start=date(2026, 1, 3),
                                    end=date(2026, 1, 6),
                                    as_of_cutoff=T1 + timedelta(days=1))
        assert report["weekend_open_days"] == ["2026-01-04"]
        assert report["weekday_closed_days"][0]["date"] == "2026-01-06"
        assert report["missing_days"] == []
        assert report["completeness"] == 1.0
        assert report["leakage_rows"] == 0
        assert report["duplicate_payload_rows"] == 0
        diff = cal.compare_markets(db, markets=["SSE", "HKEX"],
                                   start=date(2026, 1, 5), end=date(2026, 1, 6),
                                   as_of_cutoff=T1 + timedelta(days=1))
        assert [d["date"] for d in diff["differing_days"]] == ["2026-01-06"]


def test_official_notice_adapter_half_day_and_closed(db_session_factory):
    payload = {"market": "HKEX", "year": 2026, "published_on": "2025-06-02",
               "source_url": "https://www.hkex.com.hk/example",
               "closed": [{"start": "2026-01-01", "end": "2026-01-01",
                           "holiday_name": "一月一日"}],
               "half_days": ["2026-12-24"]}
    fetch = OfficialNoticeAdapter().parse(payload, fetched_at=T0)
    assert len(fetch.days) == 365
    by_date = {d.trade_date: d for d in fetch.days}
    assert by_date[date(2026, 1, 1)].is_open is False
    assert by_date[date(2026, 12, 24)].session_type == "HALF_DAY"
    assert by_date[date(2026, 1, 3)].day_type == "WEEKEND"  # Saturday
    with db_session_factory() as db:
        cal.ingest_snapshot(db, market=fetch.market, source=fetch.source,
                            source_tier=fetch.source_tier,
                            calendar_basis=fetch.calendar_basis,
                            days=fetch.days, fetched_at=fetch.fetched_at,
                            raw_payload=fetch.raw_payload,
                            version=fetch.version,
                            published_at=fetch.published_at,
                            quality_status=fetch.quality_status)
        db.commit()
        result = cal.pit_query(db, market="HKEX", start=date(2026, 1, 1),
                               end=date(2026, 1, 2),
                               as_of_cutoff=T0 + timedelta(days=1))
        assert result[0].is_open is False and result[1].is_open is True
        # R4-03: unreviewed official candidate, never PASS/formal
        assert result[0].quality_status == "WARNING"
        assert result[0].authority_level == "UNKNOWN"
        assert result[0].formal_use_allowed is False


def test_sina_adapter_blocked_for_unverified_markets():
    with pytest.raises(CalendarSourceBlocked):
        SinaCalendarAdapter(ak_module=object()).fetch("SZSE")


def test_api_gated_off_by_default(client):
    # QUANT2_ENABLED default false -> 404 (existing pattern).
    resp = client.get("/api/v1/quant2/calendar/SSE",
                      params={"start": "2026-01-01", "end": "2026-01-05"})
    assert resp.status_code == 404


def test_migration_0012_up_down_up(tmp_path):
    """Alembic 0011 -> 0012 -> 0011 -> 0012 on an isolated SQLite file."""
    import os
    import subprocess
    import sys

    backend = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    db_file = tmp_path / "mig.db"
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{db_file}")
    # Settings reads DATABASE_URL? config field database_url env name check:
    # pydantic-settings maps field name case-insensitively.
    def run(*args):
        proc = subprocess.run([sys.executable, "-m", "alembic", *args],
                              cwd=backend, env=env, capture_output=True,
                              text=True)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return proc.stdout

    run("upgrade", "0011_quant2_s023e")
    run("upgrade", "0012_quant2_d01_calendar")
    out = run("current")
    assert "0012_quant2_d01_calendar" in out
    run("downgrade", "0011_quant2_s023e")
    run("upgrade", "head")
    out = run("current")
    assert "0030_quant2_c07_c08_industry_commodity" in out  # D02-B03 head
