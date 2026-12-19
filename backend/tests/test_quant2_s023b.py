"""S02.3-B: ETF placeholder transaction fix, holdings sync API + disclosure
quality, news entity linking. All providers here are MOCK (in-memory fakes);
nothing in this file is a real AKShare/API verification."""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models import (Quant2Etf, Quant2EtfDaily, Quant2Fund, Quant2FundHolding,
                        Quant2NewsEntityLink, Quant2NewsItem, Quant2NewsSource)
from app.quant2.providers.base import (DailyBar, EtfRecord, FundRecord,
                                       HoldingRecord, NavRecord, ProviderUnavailable)
from app.quant2.services import news_service, sync_service
from tests.conftest import login


class FakeProvider:
    name = "fake"

    def __init__(self, etf_list=None, etf_daily=None, holdings=None, fund_info=None):
        self._etf_list, self._etf_daily = etf_list, etf_daily
        self._holdings, self._fund_info = holdings, fund_info

    def get_etf_list(self):
        if isinstance(self._etf_list, Exception):
            raise self._etf_list
        return self._etf_list or []

    def get_etf_daily(self, code, start, end):
        if isinstance(self._etf_daily, Exception):
            raise self._etf_daily
        return self._etf_daily or []

    def get_fund_holdings(self, code, year):
        if isinstance(self._holdings, Exception):
            raise self._holdings
        return self._holdings or []

    def get_fund_info(self, code):
        if isinstance(self._fund_info, Exception):
            raise self._fund_info
        return self._fund_info

    def get_fund_nav(self, code, start=None):
        return [NavRecord(fund_code=code, nav_date=date(2026, 12, 15),
                          unit_nav=Decimal("1.0"))]


def _db(factory):
    return factory()


# --- Stage 2: ETF sync transaction ---
def test_etf_metadata_failure_creates_no_placeholder(db_session_factory):
    with _db(db_session_factory) as db:
        run = sync_service.sync_market(
            db, FakeProvider(etf_list=ProviderUnavailable("rate limited")),
            ["561980"], [], date(2026, 1, 1), date(2026, 12, 1))
        assert db.get(Quant2Etf, "561980") is None
        assert run.status == "failed" and "561980" in (run.error or "")


def test_etf_daily_failure_rolls_back_no_placeholder(db_session_factory):
    with _db(db_session_factory) as db:
        # metadata succeeds but does not contain the requested code
        run = sync_service.sync_market(
            db, FakeProvider(etf_list=[EtfRecord(code="510300", name="沪深300ETF")],
                             etf_daily=ProviderUnavailable("boom")),
            ["561980"], [], date(2026, 1, 1), date(2026, 12, 1))
        assert db.get(Quant2Etf, "561980") is None
        assert db.scalar(select(func.count()).select_from(Quant2EtfDaily)) == 0
        assert "no valid ETF profile" in (run.error or "")


def test_etf_placeholder_repaired_by_real_metadata_and_retry_idempotent(db_session_factory):
    with _db(db_session_factory) as db:
        db.add(Quant2Etf(code="561980", name="561980", source="akshare",
                         quality_status="UNKNOWN"))
        db.commit()
        prov = FakeProvider(
            etf_list=[EtfRecord(code="561980", name="石油ETF")],
            etf_daily=[DailyBar(code="561980", trade_date=date(2026, 12, 15),
                                close=Decimal("1.01"))])
        for _ in range(2):  # retry must not duplicate profile or daily rows
            run = sync_service.sync_market(db, prov, ["561980"], [],
                                           date(2026, 1, 1), date(2026, 12, 31))
            assert run.status == "succeeded"
        etf = db.get(Quant2Etf, "561980")
        assert etf.name == "石油ETF" and etf.quality_status == "PASS"
        assert db.scalar(select(func.count()).select_from(Quant2Etf)) == 1
        assert db.scalar(select(func.count()).select_from(Quant2EtfDaily)) == 1


def test_placeholder_audit_reports_dependencies_without_deleting(db_session_factory):
    with _db(db_session_factory) as db:
        db.add(Quant2Etf(code="561980", name="561980", source="akshare",
                         quality_status="UNKNOWN"))
        db.commit()
        audit = sync_service.audit_placeholder_profiles(db)
        assert audit["etfs"] == [{"code": "561980", "name": "561980",
                                  "quality_status": "UNKNOWN", "daily_rows": 0}]
        assert db.get(Quant2Etf, "561980") is not None  # audit never deletes


def test_nav_sync_no_placeholder_fund_on_metadata_failure(db_session_factory):
    with _db(db_session_factory) as db:
        run = sync_service.sync_nav(
            db, FakeProvider(fund_info=ProviderUnavailable("rate limited")), ["012650"])
        assert db.get(Quant2Fund, "012650") is None
        assert run.status == "failed"


# --- Stage 2: holdings disclosure quality ---
def _seed_fund(db, code="012650", name="测试基金A"):
    db.add(Quant2Fund(code=code, name=name, source="akshare", quality_status="PASS"))
    db.commit()


def test_holdings_unknown_disclosed_on_is_warning_not_pass(db_session_factory):
    with _db(db_session_factory) as db:
        _seed_fund(db)
        prov = FakeProvider(holdings=[HoldingRecord(
            fund_code="012650", report_period="2025年4季度", security_code="600519",
            security_name="贵州茅台", weight_pct=Decimal("8.78"), disclosed_on=None)])
        run = sync_service.sync_holdings(db, prov, "012650", "2025")
        assert run.status == "succeeded" and run.inserted == 1
        h = db.scalar(select(Quant2FundHolding))
        assert h.disclosed_on is None and h.quality_status == "WARNING"
        # idempotent re-sync
        run2 = sync_service.sync_holdings(db, prov, "012650", "2025")
        assert run2.inserted == 0 and run2.skipped == 1
        # later real disclosure date upgrades quality
        prov2 = FakeProvider(holdings=[HoldingRecord(
            fund_code="012650", report_period="2025年4季度", security_code="600519",
            security_name="贵州茅台", weight_pct=Decimal("8.78"),
            disclosed_on=date(2026, 1, 20))])
        run3 = sync_service.sync_holdings(db, prov2, "012650", "2025")
        assert run3.updated == 1
        db.refresh(h)
        assert h.disclosed_on == date(2026, 1, 20) and h.quality_status == "PASS"


def test_holdings_api_gates_and_validation(client, db_session_factory, monkeypatch):
    from app.config import settings
    # QUANT2 off (default) -> 404 even logged in
    login(client)
    r = client.post("/api/v1/quant2/data/sync/holdings",
                    json={"code": "012650", "year": 2025})
    assert r.status_code == 404
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quality_operator_usernames", "owner")  # C01
    # AKSHARE off -> 409 (after profile check: seed first)
    with _db(db_session_factory) as db:
        _seed_fund(db)
    csrf = client.cookies.get("pfm_csrf")
    r = client.post("/api/v1/quant2/data/sync/holdings",
                    json={"code": "012650", "year": 2025},
                    headers={"x-csrf-token": csrf})
    assert r.status_code == 409
    # invalid code -> 422; unknown fund -> 404; missing CSRF -> 403
    r = client.post("/api/v1/quant2/data/sync/holdings",
                    json={"code": "abc", "year": 2025}, headers={"x-csrf-token": csrf})
    assert r.status_code == 422
    r = client.post("/api/v1/quant2/data/sync/holdings",
                    json={"code": "019632", "year": 2025}, headers={"x-csrf-token": csrf})
    assert r.status_code == 404
    r = client.post("/api/v1/quant2/data/sync/holdings",
                    json={"code": "012650", "year": 2025})
    assert r.status_code == 403


# --- Stage 3: news entity linking ---
def _seed_news(db, title, published=None):
    if db.get(Quant2NewsSource, "test") is None:
        db.add(Quant2NewsSource(source_id="test", name="test", provider_id="test"))
        db.flush()
    item = Quant2NewsItem(source_id="test", title=title, summary="",
                          url=f"https://example.com/{abs(hash(title))}",
                          canonical_url=f"https://example.com/{abs(hash(title))}",
                          published_at=published, content_hash="x" * 64)
    db.add(item); db.commit(); db.refresh(item)
    return item


def _links(db, item):
    return {(l.entity_type, l.entity_id, l.relation_type): l for l in
            db.scalars(select(Quant2NewsEntityLink)
                       .where(Quant2NewsEntityLink.news_id == item.id)).all()}


def test_entity_linking_code_name_company_holding(db_session_factory):
    with _db(db_session_factory) as db:
        _seed_fund(db, "012650", "测试成长混合A")
        _seed_fund(db, "110011", "易方达蓝筹精选混合")
        db.add(Quant2Etf(code="510300", name="沪深300ETF华泰柏瑞", source="akshare",
                         quality_status="PASS"))
        db.add(Quant2Etf(code="561980", name="561980", source="akshare",
                         quality_status="UNKNOWN"))  # placeholder: never linked
        for fc, w in (("012650", "5.0"), ("110011", "8.78")):
            db.add(Quant2FundHolding(
                fund_code=fc, report_period="2025年4季度", disclosed_on=date(2026, 1, 20),
                security_code="600519", security_name="贵州茅台",
                weight_pct=Decimal(w), source="akshare", quality_status="PASS"))
        db.commit()
        item = _seed_news(db, "贵州茅台(600519)业绩增长 012650 510300 561980 999999 "
                              "易方达蓝筹精选混合 沪深300ETF华泰柏瑞",
                          published=datetime(2026, 2, 1, tzinfo=timezone.utc))
        news_service.analyze_and_link(db, item); db.commit()
        links = _links(db, item)
        assert ("company", "CN_SH:600519", "mentions") in links
        assert ("fund", "012650", "mentions_code") in links
        assert ("etf", "510300", "mentions_code") in links
        assert ("fund", "110011", "mentions_name") in links
        assert ("etf", "510300", "mentions_name") in links
        assert not any(k[1] in ("561980", "999999") for k in links)
        # both holding funds linked with evidence, disclosed basis
        for fc in ("012650", "110011"):
            l = links[("fund", fc, "holds_mentioned_company")]
            assert l.available_at_basis == "disclosed_on" and l.available_at is not None
            assert "report_period=2025年4季度" in l.evidence
        # duplicate re-run creates no duplicate links
        n = len(links)
        news_service.analyze_and_link(db, item); db.commit()
        assert len(_links(db, item)) == n


def test_entity_linking_time_validity(db_session_factory):
    with _db(db_session_factory) as db:
        _seed_fund(db, "012650", "测试成长混合A")
        # unknown disclosure, period 2025Q4
        db.add(Quant2FundHolding(
            fund_code="012650", report_period="2025年4季度", disclosed_on=None,
            security_code="600519", security_name="贵州茅台",
            weight_pct=Decimal("5.0"), source="akshare", quality_status="WARNING"))
        db.commit()
        # news before period end -> no fund link (no backfill), company still linked
        old = _seed_news(db, "贵州茅台旧闻", published=datetime(2025, 6, 1, tzinfo=timezone.utc))
        news_service.analyze_and_link(db, old); db.commit()
        links = _links(db, old)
        assert ("company", "CN_SH:600519", "mentions") in links
        assert ("fund", "012650", "holds_mentioned_company") not in links
        # news after period end, disclosure unknown -> clue-only link
        new = _seed_news(db, "贵州茅台新闻", published=datetime(2026, 2, 1, tzinfo=timezone.utc))
        news_service.analyze_and_link(db, new); db.commit()
        l = _links(db, new)[("fund", "012650", "holds_mentioned_company")]
        assert l.available_at is None and l.available_at_basis == "UNKNOWN_DISCLOSED_ON"
        assert "NOT backtest-usable" in l.evidence


def test_parse_report_period_end():
    assert news_service.parse_report_period_end("2025年4季度") == date(2025, 12, 31)
    assert news_service.parse_report_period_end("2025Q2") == date(2025, 6, 30)
    assert news_service.parse_report_period_end("2025") == date(2025, 12, 31)
    assert news_service.parse_report_period_end("unknown") is None
