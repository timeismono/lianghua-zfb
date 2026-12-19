"""D02-B02 ETF foundation tests.

Real execution: SQLite service/API tests + embedded PostgreSQL (pgserver,
NOT Docker) constraint tests; Docker acceptance reuses the same nodes via
D02B02_PG_TEST_URL. Covers security-identity uniqueness/collision,
UNKNOWN mapping never guessed, historical mapping PIT reproduction,
conflicting mapping isolation, adjustment-basis isolation, revision
idempotency/A->B->A, strict cutoff, premium correctness, invalid/missing
NAV blockers, future-NAV leakage, IOPV isolation, cross-border
currency/timezone, calendar-missing coverage, legacy non-upgrade,
default-off API + auth/CSRF, migration downgrade guard, PG constraints,
and acceptance-script statics (business DB never connected)."""
from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import (Quant2Etf, Quant2EtfDaily, Quant2EtfDailyVersion,
                        Quant2EtfIndexMapping, Quant2Fund)
from app.quant2.services import etf_foundation_service as svc
from app.quant2.services import fund_foundation_service as fund_svc
from app.quant2.services import index_foundation_service as idx_svc
from tests.conftest import login

UTC = timezone.utc
T0 = datetime(2026, 12, 18, 3, 0, tzinfo=UTC)  # 11:00 Shanghai
ETF = "CN_SH:510300"
CSI300 = "CSI:000300"


def _seed_index(db):
    idx_svc.seed_profiles(db, observed_at=T0)


def _bar(d, close="4.000", **kw):
    c = Decimal(close)
    base = {"trade_date": d, "open": c - Decimal("0.01"),
            "high": c + Decimal("0.02"), "low": c - Decimal("0.02"),
            "close": c, "volume": Decimal("1000000"),
            "amount": Decimal("4000000"), "change_pct": Decimal("0.5")}
    base.update(kw)
    return base


def _known_mapping(db, etf=ETF, source="evidence_a", **kw):
    args = dict(index_id=CSI300, relation_type="FULL_REPLICATION",
                evidence_source="fund_prospectus", source=source,
                observed_at=T0)
    args.update(kw)
    return svc.register_mapping(db, etf, **args)


# --- identity / mapping -------------------------------------------------------
def test_b02_identity_unique_and_collision(db_session_factory):
    with db_session_factory() as db:
        _seed_index(db)
        # bare code / UNKNOWN market / non-canonical identity rejected
        for bad in ("510300", "UNKNOWN:510300", "CN_SH:51030", "SH:510300"):
            with pytest.raises(ValueError):
                svc.register_mapping(
                    db, bad, index_id=None, relation_type="UNKNOWN",
                    evidence_source="none", source="t", observed_at=T0)
        # same digits, different markets stay distinct identities
        _known_mapping(db, etf="CN_SH:510300")
        svc.register_mapping(db, "HK:51030", index_id=None,
                             relation_type="UNKNOWN",
                             evidence_source="none", source="t",
                             observed_at=T0)
        ids = {r.etf_security_id for r in db.scalars(
            select(Quant2EtfIndexMapping)).all()}
        assert ids == {"CN_SH:510300", "HK:51030"}
        # known relation to unregistered index refused (no placeholder)
        with pytest.raises(ValueError, match="no B01 index profile"):
            svc.register_mapping(db, ETF, index_id="CSI:999999",
                                 relation_type="SAMPLING",
                                 evidence_source="x", source="t",
                                 observed_at=T0)
        # UNKNOWN <=> index_id NULL enforced at service layer
        with pytest.raises(ValueError, match="UNKNOWN relation"):
            svc.register_mapping(db, ETF, index_id=CSI300,
                                 relation_type="UNKNOWN",
                                 evidence_source="x", source="t",
                                 observed_at=T0)
        with pytest.raises(ValueError, match="UNKNOWN relation"):
            svc.register_mapping(db, ETF, index_id=None,
                                 relation_type="SAMPLING",
                                 evidence_source="x", source="t",
                                 observed_at=T0)


def test_b02_mapping_unknown_not_guessed_and_no_backfill(db_session_factory):
    with db_session_factory() as db:
        _seed_index(db)
        svc.register_mapping(db, ETF, index_id=None,
                             relation_type="UNKNOWN",
                             evidence_source="unverified", source="probe",
                             observed_at=T0)
        out = svc.mapping_pit(db, ETF, date(2026, 12, 18),
                              T0 + timedelta(days=1))
        assert out["status"] == "UNKNOWN" and out["index_id"] is None
        # before the evidence was available: MISSING, never UNKNOWN-now
        out = svc.mapping_pit(db, ETF, date(2026, 12, 18), T0)
        assert out["status"] == "MISSING"  # strict available < cutoff
        # current relation must not be backfilled into history
        with pytest.raises(ValueError, match="backfilled"):
            _known_mapping(db, valid_from=date(2020, 1, 1))
        # legacy free-text tracking_index is never upgraded
        db.add(Quant2Etf(code="510300", name="沪深300ETF",
                         tracking_index="沪深300", source="akshare"))
        db.commit()
        out = svc.mapping_pit(db, "CN_SZ:159919", date(2026, 12, 18),
                              T0 + timedelta(days=1))
        assert out["status"] == "MISSING"


def test_b02_historical_mapping_pit_reproduction(db_session_factory):
    with db_session_factory() as db:
        _seed_index(db)
        # historical evidence dated 2020, first observed 2026: B level,
        # valid_from = evidence date, available only from observation
        out = _known_mapping(db, evidence_on=date(2020, 1, 1),
                             valid_from=date(2020, 1, 1),
                             valid_to=date(2023, 1, 1))
        assert out["basis_level"] == "B"
        # a 2021 cutoff cannot know it: MISSING (no backdated available)
        pit = svc.mapping_pit(db, ETF, date(2021, 6, 1),
                              datetime(2021, 6, 2, tzinfo=UTC))
        assert pit["status"] == "MISSING"
        # after observation the historical interval reproduces
        pit = svc.mapping_pit(db, ETF, date(2021, 6, 1),
                              T0 + timedelta(days=1))
        assert pit["status"] == "KNOWN" and pit["index_id"] == CSI300
        # outside the valid interval: MISSING again
        pit = svc.mapping_pit(db, ETF, date(2024, 6, 1),
                              T0 + timedelta(days=1))
        assert pit["status"] == "MISSING"
        # no evidence time at all: D level, quarantined, never selected
        svc.register_mapping(db, "CN_SZ:159919", index_id=CSI300,
                             relation_type="FULL_REPLICATION",
                             evidence_source="undated", source="t",
                             observed_at=None, valid_from=date(2026, 1, 1))
        row = db.scalar(select(Quant2EtfIndexMapping).where(
            Quant2EtfIndexMapping.etf_security_id == "CN_SZ:159919"))
        assert row.basis_level == "D" and row.available_at is None
        pit = svc.mapping_pit(db, "CN_SZ:159919", date(2026, 6, 1),
                              T0 + timedelta(days=365))
        assert pit["status"] == "MISSING"


def test_b02_mapping_conflict_isolated_and_idempotent(db_session_factory):
    with db_session_factory() as db:
        _seed_index(db)
        _known_mapping(db, source="evidence_a")
        again = _known_mapping(db, source="evidence_a",
                               observed_at=T0 + timedelta(days=1))
        assert again["outcome"] == "UNCHANGED"
        assert len(db.scalars(select(Quant2EtfIndexMapping)).all()) == 1
        # conflicting evidenced claim from another source: isolated,
        # no winner auto-decided; UNKNOWN claim does not resolve it
        svc.register_mapping(db, ETF, index_id="SSE:000016",
                             relation_type="FULL_REPLICATION",
                             evidence_source="other_doc", source="evidence_b",
                             observed_at=T0)
        svc.register_mapping(db, ETF, index_id=None,
                             relation_type="UNKNOWN",
                             evidence_source="unverified", source="probe",
                             observed_at=T0)
        out = svc.mapping_pit(db, ETF, date(2026, 12, 18),
                              T0 + timedelta(days=1))
        assert out["status"] == "DATA_SOURCE_CONFLICT"
        assert out["index_id"] is None and len(out["claims"]) == 2
        # A->B->A same-source revisions all retained
        with db_session_factory() as db2:
            _seed_index(db2)
            _known_mapping(db2, etf="CN_SZ:159919", source="s")
            svc.register_mapping(db2, "CN_SZ:159919", index_id="SSE:000016",
                                 relation_type="SAMPLING",
                                 evidence_source="doc2", source="s",
                                 observed_at=T0 + timedelta(days=1),
                                 valid_from=date(2026, 12, 19))
            svc.register_mapping(db2, "CN_SZ:159919", index_id=CSI300,
                                 relation_type="FULL_REPLICATION",
                                 evidence_source="doc3", source="s",
                                 observed_at=T0 + timedelta(days=2),
                                 valid_from=date(2026, 12, 20))
            rows = db2.scalars(select(Quant2EtfIndexMapping).where(
                Quant2EtfIndexMapping.source == "s")).all()
            assert len(rows) == 3
            pit = svc.mapping_pit(db2, "CN_SZ:159919", date(2026, 12, 20),
                                  T0 + timedelta(days=3))
            assert pit["status"] == "KNOWN" and pit["index_id"] == CSI300


# --- daily versions -------------------------------------------------------------
def test_b02_daily_pit_strict_cutoff_and_missing(db_session_factory):
    with db_session_factory() as db:
        # timely mainland bar: ORIGINAL_RULE, MARKET_CLOSE A 16:00 SH
        svc.ingest_etf_daily(db, ETF, [_bar(date(2026, 12, 17))],
                             source="akshare_em", fetched_at=T0,
                             adjustment="NONE")
        row = db.scalar(select(Quant2EtfDailyVersion))
        assert row.evidence_class == "ORIGINAL_RULE"
        assert row.basis_level == "A"
        assert row.available_at.replace(tzinfo=UTC) == datetime(
            2026, 12, 17, 8, 0, tzinfo=UTC)  # 16:00 Asia/Shanghai
        # strict cutoff: available == cutoff is leakage, excluded
        pit = svc.etf_pit(db, ETF, datetime(2026, 12, 17, 8, 0, tzinfo=UTC),
                          start=date(2026, 12, 16), end=date(2026, 12, 17))
        assert pit["items"] == []
        assert {m["trade_date"] for m in pit["missing"]} == {
            "2026-12-16", "2026-12-17"}
        pit = svc.etf_pit(db, ETF, T0, start=date(2026, 12, 16),
                          end=date(2026, 12, 17))
        assert [i["row"].trade_date for i in pit["items"]] == [
            date(2026, 12, 17)]
        assert pit["missing"][0]["status"] == "MISSING"
        # backfill is B first-observed, never backfilled to 16:00
        svc.ingest_etf_daily(db, ETF, [_bar(date(2020, 6, 1))],
                             source="akshare_em", fetched_at=T0,
                             adjustment="NONE")
        old = db.scalar(select(Quant2EtfDailyVersion).where(
            Quant2EtfDailyVersion.trade_date == date(2020, 6, 1)))
        assert old.evidence_class == "BACKFILL_UNVERIFIED"
        assert old.basis_level == "B"
        assert old.available_at.replace(tzinfo=UTC) == T0
        pit = svc.etf_pit(db, ETF, datetime(2020, 6, 2, tzinfo=UTC))
        assert pit["items"] == []
        # no evidence: D level NULL, quarantined, never selected
        svc.ingest_etf_daily(db, ETF, [_bar(date(2019, 6, 3))],
                             source="unknown", fetched_at=None,
                             adjustment="NONE")
        d = db.scalar(select(Quant2EtfDailyVersion).where(
            Quant2EtfDailyVersion.trade_date == date(2019, 6, 3)))
        assert d.basis_level == "D" and d.available_at is None
        pit = svc.etf_pit(db, ETF, T0 + timedelta(days=365))
        assert date(2019, 6, 3) not in {
            i["row"].trade_date for i in pit["items"]}


def test_b02_daily_leakage_whole_batch_and_legacy(db_session_factory):
    with db_session_factory() as db:
        # final bar fetched before its market close: whole batch fails
        before_close = datetime(2026, 12, 17, 6, 0, tzinfo=UTC)  # 14:00 SH
        with pytest.raises(ValueError, match="time leakage"):
            svc.ingest_etf_daily(
                db, ETF, [_bar(date(2026, 12, 16)),
                          _bar(date(2026, 12, 17))],
                source="akshare_em", fetched_at=before_close,
                adjustment="NONE")
        assert db.scalars(select(Quant2EtfDailyVersion)).all() == []
        # legacy daily rows are never upgraded to PIT data
        db.add(Quant2Etf(code="510300", name="沪深300ETF", source="akshare"))
        db.flush()
        db.add(Quant2EtfDaily(etf_code="510300",
                              trade_date=date(2026, 12, 17),
                              close=Decimal("4"), source="akshare"))
        db.commit()
        pit = svc.etf_pit(db, ETF, T0 + timedelta(days=1),
                          start=date(2026, 12, 17), end=date(2026, 12, 17))
        assert pit["items"] == [] and pit["missing"][0]["status"] == "MISSING"


def test_b02_adjustment_isolation(db_session_factory):
    with db_session_factory() as db:
        d = date(2026, 12, 17)
        svc.ingest_etf_daily(db, ETF, [_bar(d, "4.000")],
                             source="akshare_em", fetched_at=T0,
                             adjustment="NONE")
        svc.ingest_etf_daily(db, ETF, [_bar(d, "3.500")],
                             source="akshare_em", fetched_at=T0,
                             adjustment="FORWARD")
        svc.ingest_etf_daily(db, ETF, [_bar(d, "4.100")],
                             source="akshare_sina", fetched_at=T0,
                             adjustment="UNKNOWN")
        for adj, close in (("NONE", "4.000"), ("FORWARD", "3.500"),
                           ("UNKNOWN", "4.100")):
            pit = svc.etf_pit(db, ETF, T0 + timedelta(days=1),
                              adjustment=adj)
            assert len(pit["items"]) == 1
            assert pit["items"][0]["row"].close == Decimal(close)
        # BACKWARD has no version: MISSING/ADJUSTMENT_ONLY, no substitute
        pit = svc.etf_pit(db, ETF, T0 + timedelta(days=1),
                          adjustment="BACKWARD", start=d, end=d)
        assert pit["items"] == []
        assert pit["missing"][0]["reason"] == "ADJUSTMENT_ONLY"


def test_b02_daily_revision_idempotent_aba(db_session_factory):
    with db_session_factory() as db:
        d = date(2026, 12, 17)
        svc.ingest_etf_daily(db, ETF, [_bar(d, "4.000")],
                             source="akshare_em", fetched_at=T0,
                             adjustment="NONE")
        stats = svc.ingest_etf_daily(db, ETF, [_bar(d, "4.000")],
                                     source="akshare_em",
                                     fetched_at=T0 + timedelta(hours=1),
                                     adjustment="NONE")
        assert stats["duplicates"] == 1 and stats["inserted"] == 0
        rev_at = T0 + timedelta(days=2)
        stats = svc.ingest_etf_daily(db, ETF, [_bar(d, "4.050")],
                                     source="akshare_em", fetched_at=rev_at,
                                     adjustment="NONE")
        assert stats["revisions"] == 1
        # revision carries its own available_at, never inherits 16:00
        rows = db.scalars(select(Quant2EtfDailyVersion)
                          .order_by(Quant2EtfDailyVersion.version)).all()
        assert rows[-1].evidence_class == "REVISION"
        assert rows[-1].available_at.replace(tzinfo=UTC) == rev_at
        # PIT slice before revision reproduces the original
        pit = svc.etf_pit(db, ETF, T0 + timedelta(days=1))
        assert pit["items"][0]["row"].close == Decimal("4.000")
        pit = svc.etf_pit(db, ETF, rev_at + timedelta(days=1))
        assert pit["items"][0]["row"].close == Decimal("4.050")
        # A->B->A: returning to the original payload is a new version
        svc.ingest_etf_daily(db, ETF, [_bar(d, "4.000")],
                             source="akshare_em",
                             fetched_at=rev_at + timedelta(days=1),
                             adjustment="NONE")
        assert len(db.scalars(select(Quant2EtfDailyVersion)).all()) == 3


def test_b02_daily_cross_source_conflict_and_agreement(db_session_factory):
    with db_session_factory() as db:
        d = date(2026, 12, 17)
        svc.ingest_etf_daily(db, ETF, [_bar(d, "4.000")],
                             source="akshare_em", fetched_at=T0,
                             adjustment="NONE", volume_unit="SHARES",
                             amount_unit="CNY")
        svc.ingest_etf_daily(db, ETF, [_bar(d, "4.200")],
                             source="akshare_sina", fetched_at=T0,
                             adjustment="NONE", volume_unit="SHARES",
                             amount_unit="CNY")
        pit = svc.etf_pit(db, ETF, T0 + timedelta(days=1))
        assert pit["items"] == []
        assert pit["conflicts"][0]["reason"] == "DATA_SOURCE_CONFLICT"
        # agreeing independent upstreams, all fields compared: FULL
        d2 = date(2026, 12, 16)
        for src in ("akshare_em", "akshare_sina"):
            svc.ingest_etf_daily(db, ETF, [_bar(d2, "3.900")], source=src,
                                 fetched_at=T0, adjustment="NONE",
                                 volume_unit="SHARES", amount_unit="CNY")
        pit = svc.etf_pit(db, ETF, T0 + timedelta(days=1),
                          start=d2, end=d2)
        assert pit["items"][0]["cross_source_status"] == \
            "FULL_FIELDS_AGREED"
        assert pit["items"][0]["cross_source_agreed"] is True
        # OHLC invalid retained as INVALID; missing amount stays NULL
        svc.ingest_etf_daily(
            db, ETF, [_bar(date(2026, 12, 15), "4.000",
                           high=Decimal("3.900"), amount=None)],
            source="akshare_em", fetched_at=T0, adjustment="NONE")
        bad = db.scalar(select(Quant2EtfDailyVersion).where(
            Quant2EtfDailyVersion.trade_date == date(2026, 12, 15)))
        assert bad.quality_status == "INVALID" and bad.amount is None


# --- premium ---------------------------------------------------------------------
def _premium_args(**kw):
    args = dict(premium_kind="HISTORICAL_NAV",
                cutoff=datetime(2026, 12, 18, tzinfo=UTC),
                price=Decimal("4.04"), price_currency="CNY",
                price_date=date(2026, 12, 17),
                price_available_at=datetime(2026, 12, 17, 8, tzinfo=UTC),
                price_adjustment="NONE",
                nav=Decimal("4.00"), nav_kind="UNIT_NAV",
                nav_currency="CNY", nav_date=date(2026, 12, 17),
                nav_available_at=datetime(2026, 12, 17, 12, tzinfo=UTC))
    args.update(kw)
    return args


def test_b02_premium_correct_and_invalid_nav_blockers():
    out = svc.compute_premium(**_premium_args())
    assert out["status"] == "OK" and out["premium"] == Decimal("0.01")
    assert out["premium_kind"] == "HISTORICAL_NAV"
    for kw, blocker in (
            ({"nav": None}, "NAV_MISSING"),
            ({"nav": Decimal("0")}, "NAV_INVALID"),
            ({"nav": Decimal("-1")}, "NAV_INVALID"),
            ({"price": None}, "PRICE_MISSING"),
            ({"nav_kind": "ACCUMULATED_NAV"},
             "ACCUMULATED_NAV_NOT_COMPARABLE"),
            ({"price_adjustment": "FORWARD"},
             "ADJUSTED_PRICE_NOT_COMPARABLE"),
            ({"price_adjustment": "UNKNOWN"}, "ADJUSTMENT_UNKNOWN"),
            ({"nav_currency": "HKD"}, "CURRENCY_MISMATCH"),
            ({"nav_date": date(2026, 12, 18)}, "NAV_DATE_MISMATCH"),
            ({"nav_date": date(2026, 12, 16)}, "NAV_DATE_MISMATCH"),
            ({"nav_available_at": None}, "NAV_AVAILABILITY_UNKNOWN")):
        out = svc.compute_premium(**_premium_args(**kw))
        assert out["premium"] is None and blocker in out["blockers"], kw


def test_b02_premium_future_nav_leakage_blocked():
    # NAV disclosed after the cutoff: leakage, however plausible
    out = svc.compute_premium(**_premium_args(
        cutoff=datetime(2026, 12, 17, 10, tzinfo=UTC)))
    assert out["premium"] is None
    assert "FUTURE_NAV_LEAKAGE" in out["blockers"]
    # available == cutoff is also leakage (strict <)
    out = svc.compute_premium(**_premium_args(
        cutoff=datetime(2026, 12, 17, 12, tzinfo=UTC)))
    assert "FUTURE_NAV_LEAKAGE" in out["blockers"]


def test_b02_premium_iopv_isolation():
    at = datetime(2026, 12, 17, 2, 0, tzinfo=UTC)  # 10:00 Shanghai
    base = _premium_args(premium_kind="IOPV", nav_kind="IOPV",
                         price_at=at, nav_at=at + timedelta(minutes=5),
                         price_available_at=at,
                         nav_available_at=at + timedelta(minutes=5),
                         price_session="2026-12-17-AM",
                         nav_session="2026-12-17-AM",
                         cutoff=datetime(2026, 12, 17, 3, tzinfo=UTC))
    out = svc.compute_premium(**base)
    assert out["status"] == "OK" and out["premium_kind"] == "IOPV"
    # unit NAV is not IOPV; IOPV is not historical NAV: kinds never mix
    out = svc.compute_premium(**{**base, "nav_kind": "UNIT_NAV"})
    assert "NAV_NOT_IOPV" in out["blockers"] and out["premium"] is None
    out = svc.compute_premium(**_premium_args(nav_kind="IOPV"))
    assert "IOPV_NOT_HISTORICAL_NAV" in out["blockers"]
    # stale IOPV timestamp vs price timestamp: not comparable
    out = svc.compute_premium(**{**base,
                                 "nav_at": at + timedelta(hours=3)})
    assert "IOPV_TIME_MISMATCH" in out["blockers"]
    out = svc.compute_premium(**{**base, "nav_at": None})
    assert "IOPV_TIME_UNKNOWN" in out["blockers"]


def test_b02_premium_for_query_service(db_session_factory):
    with db_session_factory() as db:
        d = date(2026, 12, 17)
        svc.ingest_etf_daily(db, ETF, [_bar(d, "4.040")],
                             source="akshare_em", fetched_at=T0,
                             adjustment="NONE")
        # no NAV versions yet: NAV_MISSING (accumulated never invented)
        out = svc.premium_for(db, ETF, d, T0 + timedelta(days=1))
        assert out["premium"] is None and "NAV_MISSING" in out["blockers"]
        db.add(Quant2Fund(code="510300", name="沪深300ETF华泰柏瑞",
                          fund_type="指数型-股票", source="test"))
        db.commit()
        svc.register_nav_identity_link(
            db, ETF, fund_code="510300", nav_currency="CNY",
            nav_currency_source="fund_prospectus_currency",
            evidence_source="fund_prospectus", source="evidence_a",
            observed_at=datetime(2026, 12, 17, 0, tzinfo=UTC),
            valid_from=d, evidence_on=d)
        fund_svc.ingest_nav_versions(
            db, "510300",
            [{"nav_date": d, "unit_nav": Decimal("4.000"),
              "accumulated_nav": Decimal("5.500"),
              "daily_growth_pct": Decimal("0.5")}],
            source="akshare",
            observed_at=datetime(2026, 12, 17, 12, tzinfo=UTC))
        out = svc.premium_for(db, ETF, d, T0)
        assert out["status"] == "OK"
        assert out["premium"] == Decimal("0.01")  # vs unit NAV, not accum.
        # cutoff after price (08:00Z) but before NAV disclosure (12:00Z):
        # future-NAV leakage blocked, premium withheld
        out = svc.premium_for(db, ETF, d,
                              datetime(2026, 12, 17, 10, tzinfo=UTC))
        assert out["premium"] is None
        assert "FUTURE_NAV_LEAKAGE" in out["blockers"]
        # IOPV without a governed source: BLOCKED, never faked from NAV
        out = svc.premium_for(db, ETF, d, T0, premium_kind="IOPV")
        assert out["premium"] is None
        assert "IOPV_SOURCE_MISSING" in out["blockers"]


def test_b02_cross_border_currency_and_timezone(db_session_factory):
    with db_session_factory() as db:
        # HK ETF: mainland 16:00 rule never reused; first-observed B
        svc.ingest_etf_daily(db, "HK:02800", [_bar(date(2026, 12, 17))],
                             source="hkex_manual_evidence", fetched_at=T0,
                             adjustment="NONE", currency="HKD")
        row = db.scalar(select(Quant2EtfDailyVersion))
        assert row.basis_level == "B"
        assert row.available_at.replace(tzinfo=UTC) == T0
        assert row.evidence_class == "BACKFILL_UNVERIFIED"
        # CNY price vs HKD NAV: not comparable, no invented FX conversion
        out = svc.compute_premium(**_premium_args(nav_currency="HKD"))
        assert out["premium"] is None
        assert "CURRENCY_MISMATCH" in out["blockers"]
        # US identity accepted; relation still UNKNOWN without evidence
        svc.register_mapping(db, "US:SPY", index_id=None,
                             relation_type="UNKNOWN",
                             evidence_source="unverified", source="probe",
                             observed_at=T0)
        out = svc.mapping_pit(db, "US:SPY", date(2026, 12, 18),
                              T0 + timedelta(days=1))
        assert out["status"] == "UNKNOWN"


# --- collect / coverage ------------------------------------------------------------
def test_b02_collect_records_run_and_failure(db_session_factory):
    class FakeSina:
        def get_etf_daily_sina(self, code):
            assert code == "sh510300"
            return [_bar(date(2026, 12, 16), amount=None,
                         change_pct=None),
                    _bar(date(2026, 12, 17), amount=None,
                         change_pct=None)]

    class Failing:
        def get_etf_daily_sina(self, code):
            raise RuntimeError("429 rate limited")

    with db_session_factory() as db:
        out = svc.collect_etf(db, FakeSina(), ETF,
                              source_kind="akshare_sina", limit_recent=1)
        assert out["status"] == "SUCCESS" and out["rows"] == 1
        assert out["raw_rows"] == 2
        row = db.scalar(select(Quant2EtfDailyVersion))
        # sina adjustment unverified: UNKNOWN, never NONE; amount NULL
        assert row.adjustment == "UNKNOWN" and row.amount is None
        out = svc.collect_etf(db, Failing(), ETF,
                              source_kind="akshare_sina")
        assert out["status"] == "FETCH_FAILED"
        assert "429" in out["error"]
        from app.models import Quant2EtfCollectionRun
        runs = db.scalars(select(Quant2EtfCollectionRun)).all()
        assert {r.status for r in runs} == {"SUCCESS", "FETCH_FAILED"}
        # incomplete (not-yet-closed) bar from upstream is excluded,
        # never ingested as a final daily bar (probed eastmoney)
        from app.quant2.providers.base import DailyBar

        class FakeEm:
            def get_etf_daily(self, code, start, end):
                tomorrow = datetime.now(UTC).date() + timedelta(days=1)
                return [DailyBar(code=code,
                                 trade_date=date(2026, 12, 17),
                                 open=Decimal("4"), high=Decimal("4.1"),
                                 low=Decimal("3.9"), close=Decimal("4"),
                                 volume=Decimal("1"),
                                 amount_cny=Decimal("4")),
                        DailyBar(code=code, trade_date=tomorrow,
                                 open=Decimal("4"), high=Decimal("4.1"),
                                 low=Decimal("3.9"), close=Decimal("4"),
                                 volume=Decimal("1"),
                                 amount_cny=Decimal("4"))]

        out = svc.collect_etf(db, FakeEm(), "CN_SZ:159919",
                              source_kind="akshare_em")
        assert out["status"] == "SUCCESS" and out["rows"] == 1
        run = db.scalars(select(Quant2EtfCollectionRun).where(
            Quant2EtfCollectionRun.etf_security_id == "CN_SZ:159919")
        ).one()
        assert run.detail["excluded_incomplete_rows"] == 1


def test_b02_coverage_five_bases_calendar_missing(db_session_factory):
    with db_session_factory() as db:
        _seed_index(db)
        # backfill-only history: current-visible yes, historical PIT no
        svc.ingest_etf_daily(
            db, ETF, [_bar(date(2026, 12, 14)), _bar(date(2026, 12, 15)),
                      _bar(date(2026, 12, 17))],
            source="akshare_em", fetched_at=T0 + timedelta(days=30),
            adjustment="NONE")
        svc.register_mapping(db, ETF, index_id=None,
                             relation_type="UNKNOWN",
                             evidence_source="unverified", source="probe",
                             observed_at=T0)
        rep = svc.coverage_report(db, cutoff=T0 + timedelta(days=31))
        assert rep["gate"] == "PARTIAL"
        item = rep["etfs"][0]
        bases = item["coverage_bases"]
        assert set(bases) == {"COLLECTED_COVERAGE",
                              "CURRENT_VISIBLE_COVERAGE",
                              "HISTORICAL_PIT_COVERAGE",
                              "AUTHORITATIVE_CALENDAR_COVERAGE",
                              "CROSS_SOURCE_VERIFIED_COVERAGE"}
        assert bases["COLLECTED_COVERAGE"]["dates"] == 3
        assert bases["CURRENT_VISIBLE_COVERAGE"]["dates"] == 3
        assert bases["HISTORICAL_PIT_COVERAGE"]["dates"] == 0
        # no authoritative calendar evidence: UNKNOWN, ratio withheld
        assert bases["HISTORICAL_PIT_COVERAGE"][
            "authoritative_coverage_status"] == "UNKNOWN"
        assert bases["HISTORICAL_PIT_COVERAGE"][
            "authoritative_ratio"] is None
        assert item["calendar_reconciliation"]["status"] in (
            "UNKNOWN", "PARTIAL_UNKNOWN")
        assert item["cross_validation"] == "INSUFFICIENT_SINGLE_SOURCE"
        assert rep["mapping_status_counts"] == {"UNKNOWN": 1}


# --- API ----------------------------------------------------------------------------
def test_b02_api_default_off_and_auth(client, monkeypatch):
    # Deterministic clock in the exact window that used to fail:
    # 2026-12-18T16:30Z is 2026-12-19 00:30 Asia/Shanghai, so the
    # Shanghai business date (valid_from) is one day ahead of the UTC
    # date. Deriving query_date from UTC returned MISSING instead of
    # UNKNOWN whenever the suite ran 00:00-08:00 CST.
    fixed_now = datetime(2026, 12, 18, 16, 30, tzinfo=UTC)
    from app.quant2.api import etf_routes
    monkeypatch.setattr(etf_routes, "_now", lambda: fixed_now)
    business_day = svc.business_date(fixed_now)
    assert business_day == date(2026, 12, 19)
    assert fixed_now.date() == date(2026, 12, 18)  # UTC date differs
    login(client)
    r = client.get("/api/v1/quant2/etf-foundation/coverage")
    assert r.status_code == 404  # QUANT2_ENABLED default false
    from app.config import settings
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quality_operator_usernames", "owner")  # C01
    r = client.get("/api/v1/quant2/etf-foundation/coverage")
    assert r.status_code == 200 and r.json()["gate"] == "BLOCKED"
    # mapping POST requires CSRF; idempotent on repeat
    body = {"etf_security_id": ETF, "index_id": None,
            "relation_type": "UNKNOWN", "evidence_source": "unverified"}
    r = client.post("/api/v1/quant2/etf-foundation/mapping", json=body)
    assert r.status_code in (401, 403)
    csrf = client.cookies.get("pfm_csrf") or ""
    r = client.post("/api/v1/quant2/etf-foundation/mapping", json=body,
                    headers={"x-csrf-token": csrf})
    assert r.status_code == 200 and r.json()["outcome"] == "NEW_VERSION"
    r = client.post("/api/v1/quant2/etf-foundation/mapping", json=body,
                    headers={"x-csrf-token": csrf})
    assert r.status_code == 200 and r.json()["outcome"] == "UNCHANGED"
    # Explicit PIT cutoff after the fixed observation instant, and
    # the Asia/Shanghai business date as query/trade date.
    cutoff = (fixed_now + timedelta(days=1)).isoformat()
    today = business_day.isoformat()
    r = client.get(f"/api/v1/quant2/etf-foundation/{ETF}/mapping",
                   params={"query_date": today, "cutoff": cutoff})
    assert r.status_code == 200 and r.json()["status"] == "UNKNOWN"
    r = client.get(f"/api/v1/quant2/etf-foundation/{ETF}/pit",
                   params={"cutoff": cutoff})
    assert r.status_code == 200 and r.json()["items"] == []
    r = client.get(f"/api/v1/quant2/etf-foundation/{ETF}/premium",
                   params={"trade_date": today, "cutoff": cutoff})
    assert r.status_code == 200 and r.json()["premium"] is None
    assert "PRICE_MISSING" in r.json()["blockers"]
    # collect stays off without AKSHARE_ENABLED
    r = client.post("/api/v1/quant2/etf-foundation/collect",
                    json={"etf_security_id": ETF},
                    headers={"x-csrf-token": csrf})
    assert r.status_code == 409


# --- migration / PG / script ---------------------------------------------------------
def test_b02_0020_downgrade_blocked_nonempty():
    """Non-empty rollback boundary: 0020 downgrade guard raises before
    DDL when B02 evidence rows exist (real SQLite upgraded to head)."""
    import subprocess
    import sys
    env = dict(os.environ, DATABASE_URL="sqlite:////tmp/b02_down.db")
    subprocess.run(["rm", "-f", "/tmp/b02_down.db"], check=True)
    backend = os.path.join(os.path.dirname(__file__), "..")
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                   cwd=backend, env=env, check=True, capture_output=True)
    from sqlalchemy import create_engine
    eng = create_engine("sqlite:////tmp/b02_down.db")
    with eng.begin() as conn:
        conn.execute(text(
            "INSERT INTO quant2_etf_index_mappings (id,etf_security_id,"
            "market,etf_code,index_id,relation_type,evidence_source,"
            "valid_from,source,source_record_id,version,raw_payload_hash,"
            "available_at_basis,basis_level,quality_status,detail,"
            "created_at) VALUES ('x','CN_SH:510300','CN_SH','510300',"
            "NULL,'UNKNOWN','unverified','2026-12-18','t','srid','v1',"
            "'h','UNKNOWN','D','QUARANTINED','{}','2026-12-18 03:00:00')"))
    out = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade",
         "0019_quant2_d02b01_index"],
        cwd=backend, env=env, capture_output=True, text=True)
    assert out.returncode != 0
    assert "0020 downgrade blocked" in (out.stderr + out.stdout)
    with eng.connect() as conn:
        assert conn.execute(text(
            "SELECT count(*) FROM quant2_etf_index_mappings")).scalar() == 1


def _pg_engine():
    url = os.environ.get("D02B02_PG_TEST_URL")
    if url:
        from sqlalchemy import create_engine
        return create_engine(url), None
    if os.environ.get("D02B02_DOCKER_ACCEPTANCE") == "1":
        raise RuntimeError("D02B02_PG_TEST_URL required in Docker acceptance")
    pgserver = pytest.importorskip(
        "pgserver", reason="BLOCKED: embedded PostgreSQL unavailable")
    import tempfile
    server = pgserver.get_server(tempfile.mkdtemp(prefix="b02-pg-"))
    from sqlalchemy import create_engine
    return create_engine(server.get_uri().replace(
        "postgresql://", "postgresql+psycopg://", 1)), server


def test_b02_pg_constraints_real():
    """Real PostgreSQL (embedded pgserver locally, NOT Docker; isolated
    Docker PG in owner acceptance): relation/UNKNOWN-index/adjustment/
    D-level/identity checks enforced by the database itself."""
    from app.database import Base
    eng, server = _pg_engine()
    try:
        Base.metadata.create_all(eng)
        from sqlalchemy.orm import sessionmaker
        Session = sessionmaker(bind=eng, expire_on_commit=False)
        with Session() as db:
            _seed_index(db)
            _known_mapping(db)
            base = dict(etf_security_id=ETF, market="CN_SH",
                        etf_code="510300", evidence_source="x",
                        valid_from=date(2026, 12, 18), source="t",
                        source_record_id="y", version="v9",
                        raw_payload_hash="h", fetched_at=T0,
                        available_at=T0,
                        available_at_basis="FIRST_OBSERVED",
                        basis_level="A", quality_status="WARNING")
            # UNKNOWN relation with an index_id: DB rejects
            db.add(Quant2EtfIndexMapping(
                index_id=CSI300, relation_type="UNKNOWN", **base))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            # identity mismatch market:code != security_id: DB rejects
            db.add(Quant2EtfIndexMapping(
                index_id=None, relation_type="UNKNOWN",
                **{**base, "etf_code": "159919"}))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            # D level with available_at: DB rejects
            db.add(Quant2EtfDailyVersion(
                etf_security_id=ETF, market="CN_SH", etf_code="510300",
                trade_date=date(2026, 12, 17), close=Decimal("4"),
                adjustment="NONE", source="t", source_record_id="z",
                version="v1", raw_payload_hash="h", fetched_at=T0,
                available_at=T0, available_at_basis="UNKNOWN",
                basis_level="D", evidence_class="D_UNKNOWN",
                quality_status="QUARANTINED"))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            # invalid adjustment basis: DB rejects
            db.add(Quant2EtfDailyVersion(
                etf_security_id=ETF, market="CN_SH", etf_code="510300",
                trade_date=date(2026, 12, 17), close=Decimal("4"),
                adjustment="ADJUSTED", source="t", source_record_id="z2",
                version="v1", raw_payload_hash="h", fetched_at=T0,
                available_at=T0, available_at_basis="FIRST_OBSERVED",
                basis_level="A", evidence_class="ORIGINAL_RULE",
                quality_status="PASS"))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
    finally:
        if server is not None:
            server.cleanup()


def _script() -> str:
    env_path = os.environ.get("D02B02_ACCEPTANCE_SCRIPT")
    if env_path:
        return Path(env_path).read_text(encoding="ascii")
    path = (Path(__file__).resolve().parents[2] / "docs" / "quant" / "d02"
            / "D02-B02-Docker-PG-Acceptance.ps1")
    return path.read_text(encoding="ascii")


def test_b02_script_business_db_protection_and_nodes():
    s = _script()
    assert s.isascii()
    # whitelist manifest from locked commit; untracked Python fails
    assert '"ls-tree", "-r", "--name-only", $ExpectedGitSha' in s
    assert "untracked Python file under candidate" in s
    # business database never connected; isolated temp PG only
    assert "Business database: never connected" in s
    assert "if ($script:MainOk -and $script:CleanupOk)" in s
    assert s.count("D02B02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS") == 1
    assert s.count("D02B02_DOCKER_POSTGRESQL_PREFLIGHT_PASS") == 1
    assert '[string]$ExpectedHead = "0020_quant2_d02b02_etf"' in s
    assert "D02B02_PG_TEST_URL" in s
    assert "D02B02_ACCEPTANCE_SCRIPT=/accept-script/" in s
    nodes = re.findall(r'"tests/test_quant2_d02b02_etf\.py::', s)
    assert len(nodes) >= 18
    for token in ("??", "?.", "&&", "||", "-AsHashtable"):
        assert token not in s
    assert not [ln for ln in s.splitlines() if ln.rstrip().endswith("\\")]
