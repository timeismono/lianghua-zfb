"""S02.3-C: security identity (market:code), alias/historical names,
multi-market distinction, metadata-only degradation, holding freshness.
Security names/codes below are the owner-listed real 012650 holdings and
real 561980 title; weights/periods in fixtures are MOCK test data, and no
test here calls a real external API. All assertions check DB rows written,
not just function returns."""
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models import (Quant2Etf, Quant2Fund, Quant2FundHolding,
                        Quant2NewsEntityLink, Quant2NewsItem, Quant2NewsSentiment,
                        Quant2NewsSource)
from app.quant2.providers.news_providers import NewsRecord
from app.quant2.security_identity import (canonical_storage_code,
                                          extract_code_mentions, normalize_security)
from app.quant2.services import news_service
from tests.conftest import login

PUB = datetime(2026, 2, 1, tzinfo=timezone.utc)
REAL_ETF_TITLE = ("MATCH落地又受阻？国产Fab迎设备采购、扩产缓冲期，"
                  "半导体设备ETF招商(561980)逆势走强！")


def _seed(db, etf_name="半导体设备ETF招商", etf_quality="PASS"):
    db.add(Quant2Fund(code="012650", name="测试成长混合A", source="akshare",
                      quality_status="PASS"))
    db.add(Quant2Etf(code="561980", name=etf_name, source="akshare",
                     quality_status=etf_quality))
    # owner-listed real 012650 holdings (names/codes); weight/period = fixture
    for code, name in [("688041", "海光信息"), ("688256", "寒武纪"),
                       ("603986", "兆易创新"), ("688012", "中微公司"),
                       ("688981", "中芯国际"), ("002371", "北方华创"),
                       ("603160", "汇顶科技")]:
        # post-S02.3-D standardized identity (raw upstream form preserved)
        market = "CN_SZ" if code.startswith("0") else "CN_SH"
        db.add(Quant2FundHolding(
            fund_code="012650", report_period="2025年4季度", disclosed_on=None,
            raw_security_code=code, security_code=code, market=market,
            exchange="SZSE" if market == "CN_SZ" else "SSE",
            security_id=f"{market}:{code}",
            security_name=name, weight_pct=Decimal("5.0"),
            source="akshare", quality_status="WARNING"))
    db.commit()


def _news(db, title, summary="", published=PUB):
    if db.get(Quant2NewsSource, "test") is None:
        db.add(Quant2NewsSource(source_id="test", name="test", provider_id="test"))
        db.flush()
    item = Quant2NewsItem(source_id="test", title=title, summary=summary,
                          url=f"https://example.com/{abs(hash(title))}",
                          canonical_url=f"https://example.com/{abs(hash(title))}",
                          published_at=published, fetched_at=PUB,
                          content_hash="y" * 64)
    db.add(item); db.commit(); db.refresh(item)
    news_service.analyze_and_link(db, item); db.commit()
    return item


def _links(db, item):
    return {(l.entity_type, l.entity_id, l.relation_type): l for l in
            db.scalars(select(Quant2NewsEntityLink)
                       .where(Quant2NewsEntityLink.news_id == item.id)).all()}


# --- security identity unit rules ---
def test_security_identity_markets_and_hk_padding():
    assert normalize_security("688041").qualified_id == "CN_SH:688041"
    assert normalize_security("002371").qualified_id == "CN_SZ:002371"
    assert normalize_security("830799").qualified_id == "CN_BJ:830799"
    assert normalize_security("00700").qualified_id == "HK:00700"
    assert normalize_security("700").qualified_id == "HK:00700"
    assert normalize_security("HK:00700").qualified_id == "HK:00700"
    assert normalize_security("688041.SH").qualified_id == "CN_SH:688041"
    assert normalize_security("sh688041").qualified_id == "CN_SH:688041"
    # A+H same issuer = two distinct securities, never merged
    assert normalize_security("601398").qualified_id != normalize_security("01398").qualified_id
    # storage canonicalisation never corrupts HK codes (old zfill(6) bug)
    assert canonical_storage_code("00700") == "00700"
    assert canonical_storage_code("700") == "00700"
    assert canonical_storage_code("688041") == "688041"
    assert normalize_security("not-a-code") is None
    # bare <=5-digit numbers in text are NOT extracted (dates/amounts)
    assert extract_code_mentions("成交额00700万元 2026年") == []
    ms = extract_code_mentions("海光信息(688041.SH)与腾讯控股(00700.HK)")
    assert {m.identity.qualified_id for m in ms} == {"CN_SH:688041", "HK:00700"}
    assert all(m.explicit_market for m in ms)


# --- A/B: stock code & name matching (DB rows) ---
def test_stock_code_and_name_matching(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        by_code = _news(db, "688041主力资金净卖出2.25亿元")
        links = _links(db, by_code)
        assert ("company", "CN_SH:688041", "mentions") in links
        assert links[("company", "CN_SH:688041", "mentions")].entity_name == "海光信息"
        fund = links[("fund", "012650", "holds_mentioned_company")]
        assert "CN_SH:688041" in fund.evidence and "holding_freshness=recent" in fund.evidence
        by_name = _news(db, "海光信息发布新一代DCU产品")
        links2 = _links(db, by_name)
        assert ("company", "CN_SH:688041", "mentions") in links2
        assert ("fund", "012650", "holds_mentioned_company") in links2
        # SZ market distinguished by prefix
        sz = _news(db, "北方华创(002371)盘中涨停")
        assert ("company", "CN_SZ:002371", "mentions") in _links(db, sz)


# --- C: historical name / alias = one entity ---
def test_historical_name_alias_single_entity(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        db.add(Quant2FundHolding(
            fund_code="012650", report_period="2025年2季度", disclosed_on=None,
            security_code="603501", security_name="韦尔股份",
            weight_pct=Decimal("6.47"), source="akshare", quality_status="WARNING"))
        db.add(Quant2FundHolding(
            fund_code="012650", report_period="2025年4季度", disclosed_on=None,
            security_code="603501", security_name="豪威集团",
            weight_pct=Decimal("5.10"), source="akshare", quality_status="WARNING"))
        db.commit()
        for title in ("韦尔股份发布年报", "豪威集团发布年报", "603501异动"):
            item = _news(db, title)
            companies = [k for k in _links(db, item) if k[0] == "company"]
            assert companies == [("company", "CN_SH:603501", "mentions")], title
            link = _links(db, item)[companies[0]]
            assert link.entity_name == "豪威集团"  # latest-period canonical name
            assert "韦尔股份" in link.evidence and "豪威集团" in link.evidence
            # fund evidence cites latest period weight, not the old quarter
            fund = _links(db, item)[("fund", "012650", "holds_mentioned_company")]
            assert "report_period=2025年4季度" in fund.evidence
            assert float(fund.exposure_weight) == 5.10


# --- D: ETF code in the real title; placeholder profile must NOT link ---
def test_etf_real_title_valid_vs_placeholder(db_session_factory):
    with db_session_factory() as db:
        _seed(db)  # valid profile 半导体设备ETF招商
        item = _news(db, REAL_ETF_TITLE)
        links = _links(db, item)
        assert ("etf", "561980", "mentions_code") in links
        assert ("industry", "半导体", "industry_keyword") in links


def test_etf_placeholder_profile_not_linked(db_session_factory):
    with db_session_factory() as db:
        _seed(db, etf_name="561980", etf_quality="UNKNOWN")  # owner DB state
        item = _news(db, REAL_ETF_TITLE)
        links = _links(db, item)
        assert not any(k[0] == "etf" for k in links)  # correct: repair first
        assert ("industry", "半导体", "industry_keyword") in links


# --- E: industry-only news links industry only ---
def test_industry_only_no_company_fund_etf(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        item = _news(db, "半导体芯片行业景气度回升，晶圆产能紧张")
        links = _links(db, item)
        assert ("industry", "半导体", "industry_keyword") in links
        assert not any(k[0] in ("company", "fund", "etf") for k in links)


# --- wrong-entity exclusion + multi-market distinction ---
def test_wrong_entity_exclusion_and_hk(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        db.add(Quant2FundHolding(
            fund_code="012650", report_period="2025年4季度", disclosed_on=None,
            security_code="00700", security_name="腾讯控股",
            weight_pct=Decimal("3.0"), source="akshare", quality_status="WARNING"))
        db.commit()
        # 7-digit number, unknown code, company with no holding evidence
        item = _news(db, "编号6880411与999999，比亚迪发布新车")
        assert not any(k[0] == "company" for k in _links(db, item))
        # bare HK code in text is ambiguous -> no code link
        item2 = _news(db, "代码00700成交活跃")
        assert ("company", "HK:00700", "mentions") not in _links(db, item2)
        # qualified HK form links the HK security, distinct from any A-share
        item3 = _news(db, "腾讯控股(00700.HK)回购股份")
        assert ("company", "HK:00700", "mentions") in _links(db, item3)
        assert ("fund", "012650", "holds_mentioned_company") in _links(db, item3)


def test_same_name_two_markets_not_merged(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        for code in ("601398", "01398"):  # 工商银行 A+H (real dual listing)
            db.add(Quant2FundHolding(
                fund_code="012650", report_period="2025年4季度", disclosed_on=None,
                security_code=code, security_name="工商银行",
                weight_pct=Decimal("2.0"), source="akshare", quality_status="WARNING"))
        db.commit()
        item = _news(db, "工商银行发布业绩")
        companies = {k[1] for k in _links(db, item) if k[0] == "company"}
        assert companies == {"CN_SH:601398", "HK:01398"}


# --- fund code matching ---
def test_fund_code_matching(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        item = _news(db, "基金012650净值更新")
        assert ("fund", "012650", "mentions_code") in _links(db, item)


# --- duplicate news idempotency + metadata-only degradation (ingest path) ---
def test_ingest_idempotent_and_metadata_only(db_session_factory):
    from app.models import Quant2NewsFetchRun
    with db_session_factory() as db:
        _seed(db)
        news_service.ensure_source(db, "google_news_rss", "Google News RSS",
                                   "google_news_rss", "rss")
        run = Quant2NewsFetchRun(source_id="google_news_rss")
        db.add(run); db.commit()
        # Google RSS description = HTML anchor repeating title+source
        rec = NewsRecord(
            source_id="google_news_rss", title="海光信息(688041)发布新产品 - 证券之星",
            url="https://news.google.com/rss/articles/xyz",
            summary='<a href="https://news.google.com/rss/articles/xyz">'
                    '海光信息(688041)发布新产品</a>&nbsp;&nbsp;<font>证券之星</font>',
            published_at=PUB)
        out1 = news_service.ingest(db, [rec], run)
        out2 = news_service.ingest(db, [rec], run)
        assert out1["inserted"] == 1 and out2["inserted"] == 0
        assert db.scalar(select(func.count()).select_from(Quant2NewsItem)) == 1
        item = db.scalar(select(Quant2NewsItem))
        assert item.raw["content_basis"] == "metadata_only"
        assert item.raw["has_full_text"] is False
        assert item.published_at is not None and item.fetched_at is not None
        sent = db.scalar(select(Quant2NewsSentiment).where(
            Quant2NewsSentiment.scope == "overall"))
        assert "content_basis=metadata_only" in sent.reasoning
        links = _links(db, item)
        assert ("company", "CN_SH:688041", "mentions") in links
        n = len(links)
        news_service.analyze_and_link(db, item); db.commit()
        assert len(_links(db, item)) == n  # re-analysis idempotent


def test_content_basis_summary_beyond_title():
    assert news_service.content_basis("海光信息发布新产品", None) == "metadata_only"
    assert news_service.content_basis("海光信息发布新产品", "海光信息发布新产品") == "metadata_only"
    assert news_service.content_basis(
        "海光信息发布新产品",
        "公司公告称新一代DCU已向重点客户送样验证，预计下半年量产，"
        "分析师认为将提升国产算力供应链份额。") == "summary"


# --- holding freshness: expired is not a current holding ---
def test_holding_freshness_expired_downgraded(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        old = _news(db, "海光信息旧闻回顾",
                    published=datetime(2027, 6, 1, tzinfo=timezone.utc))
        fund = _links(db, old)[("fund", "012650", "holds_mentioned_company")]
        assert "holding_freshness=expired" in fund.evidence
        assert float(fund.confidence) <= 0.5
        h = db.scalar(select(Quant2FundHolding).where(
            Quant2FundHolding.security_code == "688041"))
        assert h.disclosed_on is None and h.quality_status == "WARNING"  # unchanged


# --- company API accepts qualified + bare, rejects garbage ---
def test_company_api_qualified_symbol(client, db_session_factory, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "quant2_enabled", True)
    with db_session_factory() as db:
        _seed(db)
        _news(db, "海光信息(688041)发布新产品")
    login(client)
    for sym in ("688041", "CN_SH:688041", "SH:688041", "688041.SH"):
        r = client.get(f"/api/v1/quant2/news/company/{sym}")
        assert r.status_code == 200, sym
        body = r.json()
        assert body["qualified_id"] == "CN_SH:688041" and len(body["news"]) == 1
        assert body["news"][0]["content_basis"] == "metadata_only"
        assert body["news"][0]["has_full_text"] is False
    # bare US ticker is a valid identity now; true garbage still 422
    assert client.get("/api/v1/quant2/news/company/AAPL").json()["security_id"] == "US:AAPL"
    assert client.get("/api/v1/quant2/news/company/12ab34").status_code == 422
