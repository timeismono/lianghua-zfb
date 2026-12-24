"""C04 observation wiring into collection paths.

Mock collection -> observation rows exist; repeat collection is
idempotent; switch default off registers nothing; collection failure
registers nothing; registration failure never rolls back collection.
"""
import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.config import settings
from app.models import (Quant2Fund, Quant2FundNav, Quant2NewsFetchRun,
                        Quant2NewsItem, Quant2ObservationLog)
from app.quant2.providers.base import (DailyBar, DataProvider, EtfRecord,
                                       FundRecord, HoldingRecord, NavRecord)
from app.quant2.providers.news_providers import NewsRecord
from app.quant2.services import news_service, observation_service, sync_service


class FakeProvider(DataProvider):
    name = "fake"

    def get_fund_list(self):
        return [FundRecord("110011", "易方达优质精选混合", "混合型"),
                FundRecord("000001", "华夏成长混合A", "混合型",
                           share_class="A")]

    def get_fund_info(self, code):
        return FundRecord(code, "易方达优质精选混合", "混合型")

    def get_fund_nav(self, code, start=None):
        rows = [NavRecord(code, date(2026, 12, 14), Decimal("4.10"),
                          Decimal("5.90"), Decimal("0.5")),
                NavRecord(code, date(2026, 12, 15), Decimal("4.15"),
                          Decimal("5.94"), Decimal("1.2"))]
        return [r for r in rows if start is None or r.nav_date >= start]

    def get_etf_list(self):
        return [EtfRecord("510300", "沪深300ETF", Decimal("4.0"),
                          "000300", "trading")]

    def get_etf_daily(self, code, start, end):
        return [DailyBar(code, date(2026, 12, 15), Decimal("4.0"),
                         Decimal("4.1"), Decimal("3.9"), Decimal("4.05"),
                         Decimal("1000"), Decimal("4050"))]

    def get_index_daily(self, code, start, end):
        return [DailyBar(code, date(2026, 12, 15), close=Decimal("4000"),
                         change_pct=Decimal("0.5"),
                         amount_cny=Decimal("100000"))]

    def get_fund_holdings(self, code, year):
        return [HoldingRecord(code, "2026Q3", "stock", "600519",
                              "贵州茅台", Decimal("8.5"),
                              disclosed_on=date(2026, 10, 25),
                              market="SSE", exchange="SSE",
                              security_id="SSE:600519")]


@pytest.fixture()
def obs_on(monkeypatch):
    monkeypatch.setattr(settings, "quant2_observation_enabled", True)


def _obs(db, domain=None):
    q = db.query(Quant2ObservationLog)
    if domain:
        q = q.filter_by(domain=domain)
    return q.order_by(Quant2ObservationLog.domain,
                      Quant2ObservationLog.entity_key).all()


def test_wiring_default_off_registers_nothing(db_session_factory):
    assert settings.quant2_observation_enabled is False
    with db_session_factory() as db:
        run = sync_service.upsert_funds(db, FakeProvider())
        assert run.status == "succeeded"
        assert _obs(db) == []


def test_wiring_profile_and_nav_observed_idempotent(
        db_session_factory, obs_on):
    with db_session_factory() as db:
        p = FakeProvider()
        assert sync_service.upsert_funds(db, p).status == "succeeded"
        profiles = _obs(db, "fund_profile")
        assert [r.entity_key for r in profiles] == ["000001", "110011"]
        assert all(r.source == "fake" and r.change_kind == "NEW"
                   for r in profiles)
        # repeat collection: same content, no new rows, earliest stands
        first_ids = {r.id for r in profiles}
        sync_service.upsert_funds(db, p)
        assert {r.id for r in _obs(db, "fund_profile")} == first_ids

        run = sync_service.sync_nav(db, p, ["110011"], incremental=False)
        assert run.status == "succeeded" and run.inserted == 2
        nav = _obs(db, "fund_nav")
        assert [r.entity_key for r in nav] == [
            "110011:2026-12-14", "110011:2026-12-15"]
        # repeat NAV collection idempotent
        sync_service.sync_nav(db, p, ["110011"], incremental=False)
        assert len(_obs(db, "fund_nav")) == 2


def test_wiring_holdings_and_market_observed(db_session_factory, obs_on):
    with db_session_factory() as db:
        p = FakeProvider()
        sync_service.upsert_funds(db, p)
        run = sync_service.sync_holdings(db, p, "110011", "2026")
        assert run.status == "succeeded" and run.inserted == 1
        holds = _obs(db, "holdings")
        assert [r.entity_key for r in holds] == [
            "110011:2026Q3:SSE:600519"]
        sync_service.sync_holdings(db, p, "110011", "2026")
        assert len(_obs(db, "holdings")) == 1

        run = sync_service.sync_market(
            db, p, ["510300"], [], date(2026, 12, 15), date(2026, 12, 15))
        assert run.status == "succeeded"
        etf = _obs(db, "etf")
        assert [r.entity_key for r in etf] == [
            "510300", "510300:2026-12-15"]


def test_wiring_news_observed_idempotent(db_session_factory, obs_on):
    published = datetime.now(timezone.utc) - timedelta(hours=1)
    rec = NewsRecord(source_id="google_news_rss", title="央行开展逆回购",
                     url="https://example.com/a1", summary="摘要",
                     published_at=published)
    with db_session_factory() as db:
        run = Quant2NewsFetchRun(source_id="google_news_rss",
                                 status="running")
        db.add(run); db.commit(); db.refresh(run)
        stats = news_service.ingest(db, [rec], run)
        assert stats["inserted"] == 1
        rows = _obs(db, "news")
        assert len(rows) == 1
        assert rows[0].entity_key.startswith("google_news_rss:")
        assert rows[0].source == "google_news_rss"
        # claimed published stored for audit, availability = observed
        assert rows[0].claimed_published_at is not None
        # re-ingest same record: duplicate, no new observation
        run2 = Quant2NewsFetchRun(source_id="google_news_rss",
                                  status="running")
        db.add(run2); db.commit(); db.refresh(run2)
        news_service.ingest(db, [rec], run2)
        assert len(_obs(db, "news")) == 1
        assert db.query(Quant2NewsItem).count() == 1


def test_wiring_collection_failure_registers_nothing(
        db_session_factory, obs_on):
    class Boom(FakeProvider):
        def get_fund_list(self):
            raise RuntimeError("upstream down")

        def get_fund_nav(self, code, start=None):
            raise RuntimeError("upstream down")

    with db_session_factory() as db:
        run = sync_service.upsert_funds(db, Boom())
        assert run.status == "failed"
        run = sync_service.sync_nav(db, Boom(), ["110011"],
                                    incremental=False)
        assert run.status == "failed"
        assert _obs(db) == []
        assert db.query(Quant2FundNav).count() == 0


def test_wiring_registration_failure_keeps_collection(
        db_session_factory, obs_on, monkeypatch, caplog):
    def boom(*args, **kwargs):
        raise RuntimeError("registry down")

    monkeypatch.setattr(observation_service, "register_observation",
                        boom)
    with db_session_factory() as db:
        with caplog.at_level(logging.ERROR):
            run = sync_service.upsert_funds(db, FakeProvider())
        assert run.status == "succeeded" and run.inserted == 2
        assert db.query(Quant2Fund).count() == 2  # collection kept
        assert _obs(db) == []
        assert "observation registration failed" in caplog.text


def test_wiring_canonical_hash_content_only():
    h = observation_service.canonical_content_hash
    assert h({"a": Decimal("1.10"), "b": date(2026, 12, 15)}) == \
        h({"b": date(2026, 12, 15), "a": Decimal("1.1")})
    assert h({"a": Decimal("1.10")}) != h({"a": Decimal("1.11")})
    assert h({"a": None}) != h({})
