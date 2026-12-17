"""S02.3 news center tests. Mock/fixed samples only; real-source probes are
recorded separately in docs/quant/s02-3/ (never conflated)."""
from datetime import datetime, timezone
import pytest
from app.config import settings
from app.models import Quant2Fund, Quant2FundHolding, Quant2NewsFetchRun, Quant2NewsItem
from app.quant2.providers.news_providers import NewsRecord, parse_rss
from app.quant2.services import news_service as ns
from tests.conftest import login

@pytest.fixture()
def enabled(monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "news_enabled", True)

def _seed(db):
    ns.ensure_source(db, "google_news_rss", "Google News RSS", "google_news_rss", "rss")
    db.add(Quant2Fund(code="110011", name="易方达优质精选混合", fund_type="混合型",
                      source="akshare"))
    db.add(Quant2FundHolding(fund_code="110011", report_period="2025Q4",
                             security_code="600519", security_name="贵州茅台",
                             weight_pct=8.5, source="akshare"))
    db.commit()

def _rec(title, url, summary="半导体芯片需求增长，业绩超预期", pub=True):
    return NewsRecord(source_id="google_news_rss", title=title, url=url, summary=summary,
                      published_at=datetime(2026, 12, 16, tzinfo=timezone.utc) if pub else None)

def test_canonical_hash_sentiment_events():
    assert ns.canonicalize_url("HTTPS://Example.com/a/?utm_source=x&b=1") == "https://example.com/a?b=1"
    assert ns.content_hash("标题", "摘要") == ns.content_hash("标题", "摘要")
    s, c, pos, neg = ns.sentiment_of("业绩增长超预期，获批扩产")
    assert s > 0.5 and c > 0.4
    s2, *_ = ns.sentiment_of("公司被处罚，业绩亏损下滑")
    assert s2 < -0.5
    assert ns.sentiment_of("今日召开会议")[0] == 0.0
    ev = dict((e[0], e) for e in ns.classify_events("央行降准，利率下行，政策利好半导体"))
    assert "central_bank" in ev and "policy_change" in ev
    assert ("半导体", "半导体") in ns.match_industries("半导体芯片涨价")
    assert ns.clean_text("<script>alert(1)</script>标题") == "alert(1) 标题"

def test_parse_rss_fixture():
    body = b"""<?xml version="1.0"?><rss><channel><item><title>Test</title>
    <link>https://example.com/1</link><pubDate>Wed, 16 Dec 2026 01:00:00 GMT</pubDate>
    <description>sum</description><guid>g1</guid></item></channel></rss>"""
    rows = parse_rss(body, "google_news_rss")
    assert len(rows) == 1 and rows[0].published_at is not None

def test_ingest_dedup_linking_times(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        run = Quant2NewsFetchRun(source_id="google_news_rss", status="RUNNING")
        db.add(run); db.commit()
        recs = [_rec("半导体芯片需求增长 贵州茅台业绩超预期", "https://a.example/1?utm_source=x"),
                _rec("半导体芯片需求增长 贵州茅台业绩超预期", "https://b.example/2"),
                _rec("未知时间新闻", "https://a.example/3", summary="会议召开", pub=False)]
        stats = ns.ingest(db, recs, run)
        assert stats["inserted"] == 3 and stats["duplicates"] == 1
        items = list(db.query(Quant2NewsItem).all())
        dup = [i for i in items if i.duplicate_of]
        assert len(dup) == 1 and dup[0].event_cluster_id
        unknown = [i for i in items if i.title == "未知时间新闻"][0]
        assert unknown.published_at is None and unknown.published_at_basis == "UNKNOWN"
        # S02.3-E02: first system observation is the conservative
        # available_at even when published_at is unknown (labelled basis,
        # lower credibility) - never claimed at a fabricated publish time.
        assert unknown.available_at == unknown.fetched_at
        assert unknown.available_at_basis == "FIRST_OBSERVED_PUBLISHED_UNKNOWN"
        assert unknown.ingestion_mode == "published_unknown"
        # idempotent re-ingest
        run2 = Quant2NewsFetchRun(source_id="google_news_rss", status="RUNNING")
        db.add(run2); db.commit()
        assert ns.ingest(db, recs, run2)["inserted"] == 0

def test_api_disabled_404_and_enabled_flow(client, db_session_factory, enabled):
    login(client)
    with db_session_factory() as db:
        _seed(db)
        run = Quant2NewsFetchRun(source_id="google_news_rss", status="RUNNING")
        db.add(run); db.commit()
        ns.ingest(db, [_rec("半导体利好 贵州茅台增长", "https://a.example/9")], run)
    r = client.get("/api/v1/quant2/news")
    assert r.status_code == 200 and r.json()["total"] == 1
    item = r.json()["items"][0]
    assert item["sentiment"]["score"] > 0
    assert any(l["entity_type"] == "industry" for l in item["links"])
    assert any(l["entity_type"] == "fund" and l["entity_id"] == "110011" for l in item["links"])
    assert client.get("/api/v1/quant2/news/market-overview").status_code == 200
    assert client.get("/api/v1/quant2/data/providers").status_code == 200
    prov = {p["provider_id"]: p for p in client.get("/api/v1/quant2/data/providers").json()["items"]}
    assert prov["tushare"]["availability_status"] == "KEY_REQUIRED"
    assert prov["finnhub"]["availability_status"] == "KEY_REQUIRED"
    assert client.get("/api/v1/quant2/news/fund/110011").json()["news"]
    assert client.get("/api/v1/quant2/market/industries").status_code == 200

def test_api_404_when_quant2_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", False)
    login(client)
    assert client.get("/api/v1/quant2/news").status_code == 404
    assert client.get("/api/v1/quant2/data/providers").status_code == 404

def test_collection_requires_news_enabled_and_csrf(client, enabled, monkeypatch):
    login(client)
    monkeypatch.setattr(settings, "news_enabled", False)
    r = client.post("/api/v1/quant2/news/collection/run",
                    json={"source": "gdelt", "query": "chip"})
    assert r.status_code in (403, 409)  # CSRF first or disabled guard
