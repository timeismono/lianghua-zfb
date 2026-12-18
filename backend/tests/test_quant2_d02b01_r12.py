"""D02-B01-R1.2 boundary tests: duplicate-conflict isolation persistence,
authoritative-calendar historical PIT ratio, and no A-level upgrade from
current cross-source agreement alone."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select

from app.models import Quant2IndexDailyVersion
from app.quant2.services import index_foundation_service as svc
from app.quant2.services.calendar_service import PitDay

UTC = timezone.utc
T0 = datetime(2026, 12, 18, 3, 0, tzinfo=UTC)
CSI300 = "CSI:000300"


def _bar(d, close="4000", **kw):
    c = Decimal(close)
    base = {"trade_date": d, "open": c - 10, "high": c + 10,
            "low": c - 20, "close": c, "volume": Decimal("1000000"),
            "amount": Decimal("123456789"), "change_pct": Decimal("0.25"),
            "volume_unit": "SHARES", "amount_unit": "CNY"}
    base.update(kw)
    return base


def test_r12_duplicate_conflict_isolation_persists_third_and_more():
    d = date(2026, 12, 17)
    # second row conflicts -> date isolated; third identical to first and
    # fourth conflicting again must not crash on None nor re-admit date
    primary = [_bar(d), _bar(d, "4100"), _bar(d), _bar(d, "4200"),
               _bar(d)]
    secondary = [_bar(d), _bar(d, "4300"), _bar(d, "4400"), _bar(d)]
    ev = svc.cross_source_evidence(
        primary, secondary, primary_source="akshare_sina",
        secondary_source="akshare_csindex")
    assert ev["common_dates"] == 0
    assert ev["agreed_dates"] == 0
    assert len(ev["duplicate_conflicts"]) == 7  # 4 primary + 3 secondary
    assert {c["side"] for c in ev["duplicate_conflicts"]} == {
        "primary", "secondary"}


def test_r12_historical_authoritative_ratio_intersection_partial(
        db_session_factory, monkeypatch):
    def fake_pit_query(db, *, market, start, end, as_of_cutoff,
                       authoritative_only=False):
        out, cur = [], start
        while cur <= end:
            if cur == date(2026, 12, 17):  # no formal evidence: UNKNOWN
                out.append(PitDay(trade_date=cur, is_open=None,
                                  status="MISSING"))
            else:
                out.append(PitDay(
                    trade_date=cur, is_open=cur != date(2026, 12, 15),
                    status="OK", authority_level="OFFICIAL_VERIFIED",
                    verification_status="VERIFIED", authority_admitted=True))
            cur += timedelta(days=1)
        return out

    monkeypatch.setattr(svc, "pit_query", fake_pit_query)
    with db_session_factory() as db:
        svc.seed_profiles(db, observed_at=T0)
        for td in (date(2026, 12, 14), date(2026, 12, 16),
                   date(2026, 12, 17)):
            svc.ingest_index_daily(
                db, CSI300, [_bar(td)], source="akshare_sina",
                fetched_at=datetime(td.year, td.month, td.day, 3, 0,
                                    tzinfo=UTC) + timedelta(days=1))
        rep = svc.coverage_report(db, cutoff=T0 + timedelta(days=1))
        item = next(i for i in rep["indices"] if i["index_id"] == CSI300)
        hist = item["coverage_bases"]["HISTORICAL_PIT_COVERAGE"]
        assert item["historical_pit_dates"] == 3
        # denominator: authoritative confirmed trading days {14, 16};
        # numerator: intersection only (17 unknown) -> 2/2, never 3/2
        assert hist["authoritative_expected_trading_days"] == 2
        assert hist["authoritative_numerator"] == 2
        assert hist["authoritative_ratio"] == 1.0
        assert hist["authoritative_coverage_status"] == "PARTIAL"
        assert item["calendar_reconciliation"]["unknown_days"] == 1


def test_r12_current_cross_agreement_never_upgrades_historical_a(
        db_session_factory):
    with db_session_factory() as db:
        svc.seed_profiles(db, observed_at=T0)
        d = date(2019, 6, 3)
        # even explicit cross_verified_dates cannot backfill A/MARKET_CLOSE
        svc.ingest_index_daily(
            db, CSI300, [_bar(d)], source="akshare_sina", fetched_at=T0,
            volume_unit="SHARES", amount_unit="CNY",
            cross_verified_dates={d})
        row = db.scalar(select(Quant2IndexDailyVersion))
        assert row.evidence_class == "BACKFILL_UNVERIFIED"
        assert row.basis_level == "B"
        assert row.available_at_basis == "BACKFILL_FIRST_OBSERVED"
        assert row.available_at.replace(tzinfo=UTC) == T0
        assert row.detail["cross_source_current_agreement"] is True
        # collect_index with independent full-agreement cross rows: same
        class Provider:
            def get_index_daily_sina(self, code):
                return [_bar(date(2019, 6, 4))]

        out = svc.collect_index(
            db, Provider(), CSI300,
            cross_rows=[_bar(date(2019, 6, 4))],
            cross_source="akshare_csindex")
        assert out["status"] == "SUCCESS"
        row2 = db.scalar(select(Quant2IndexDailyVersion).where(
            Quant2IndexDailyVersion.trade_date == date(2019, 6, 4)))
        assert row2.basis_level == "B"
        assert row2.evidence_class == "BACKFILL_UNVERIFIED"
