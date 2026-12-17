"""S02.3-E: news reliability (E01), T+1 time engine (E02), event
direction (E03), fund impact propagation (E04).

No real external API in unit tests: fetch functions are fakes with a
fake clock; DB assertions check rows written. Real collection evidence
is recorded separately in the E report.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models import (Quant2Fund, Quant2FundHolding, Quant2NewsEntityLink,
                        Quant2NewsEvent, Quant2NewsFetchRun,
                        Quant2NewsFundImpact, Quant2NewsItem, Quant2NewsSource)
from app.quant2.providers.base import ProviderUnavailable
from app.quant2.providers.news_providers import NewsRecord
from app.quant2.services import news_service, time_engine
from app.quant2.services.news_fetch_queue import (NewsFetchQueue,
                                                  parse_retry_after)
from app.trading_rules import TradingCalendar

UTC = timezone.utc


class FakeClock:
    def __init__(self):
        self.t = 1000.0
        self.sleeps = []

    def __call__(self):
        return self.t

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.t += seconds


def _queue(clock, **kw):
    kw.setdefault("min_interval_seconds", 0)
    kw.setdefault("jitter", lambda cap: 0.0)
    return NewsFetchQueue(clock=clock, sleeper=clock.sleep, **kw)


# --- E01: 429 / retry / isolation -------------------------------------
def test_429_cooldown_fail_fast_and_recovery():
    clock = FakeClock()
    q = _queue(clock, cooldown_seconds=900, max_retries=3)
    calls = []

    def limited():
        calls.append(1)
        raise ProviderUnavailable("HTTP 429", status_code=429,
                                  retry_after_seconds=600)

    with pytest.raises(ProviderUnavailable) as ei:
        q.execute("google_news_rss", limited)
    assert len(calls) == 1  # no retry through a 429
    assert ei.value.outcome.rate_limited
    assert ei.value.outcome.cooldown_until is not None
    # during cooldown: fail fast, upstream NOT contacted again
    with pytest.raises(ProviderUnavailable):
        q.execute("google_news_rss", limited)
    assert len(calls) == 1
    # other provider unaffected (isolation)
    assert q.execute("gdelt", lambda: ["ok"]).value == ["ok"]
    # after cooldown expires the run is recoverable
    clock.t += 601
    assert q.execute("google_news_rss", lambda: ["recovered"]).value == ["recovered"]


def test_retry_after_parsing():
    assert parse_retry_after("120") == 120
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    assert parse_retry_after("Thu, 17 Dec 2026 12:02:00 GMT", now) == 120
    assert parse_retry_after("garbage") is None
    assert parse_retry_after(None) is None


def test_bounded_exponential_backoff_retry():
    clock = FakeClock()
    q = _queue(clock, max_retries=3, retry_base_seconds=2, retry_max_seconds=100)
    attempts = {"n": 0}

    def flaky():
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise ProviderUnavailable("HTTP 502", status_code=502)
        return "ok"

    out = q.execute("gdelt", flaky)
    assert out.value == "ok" and out.attempts == 3 and out.retries == 2
    assert clock.sleeps == [2, 4]  # exponential, jitter pinned to 0
    assert len(out.failures) == 2

    # bounded: persistent failure stops after max_retries+1 attempts
    clock2 = FakeClock()
    q2 = _queue(clock2, max_retries=2, retry_base_seconds=1)
    n = {"n": 0}

    def always():
        n["n"] += 1
        raise ProviderUnavailable("HTTP 500", status_code=500)

    with pytest.raises(ProviderUnavailable) as ei:
        q2.execute("gdelt", always)
    assert n["n"] == 3 and ei.value.outcome.retries == 2


def test_provider_pacing_min_interval():
    clock = FakeClock()
    q = _queue(clock, min_interval_seconds=5)
    q.execute("google_news_rss", lambda: 1)
    q.execute("google_news_rss", lambda: 2)
    assert clock.sleeps == [5]  # second request paced
    q.execute("gdelt", lambda: 3)  # other provider not paced by google
    assert clock.sleeps == [5]


# --- E02: time engine ---------------------------------------------------
def test_realtime_vs_backfill_availability():
    fetched = datetime(2026, 12, 17, 10, 0, tzinfo=UTC)
    rt = time_engine.classify_availability(
        fetched - timedelta(hours=2), fetched)
    assert rt.ingestion_mode == "realtime"
    assert rt.available_at == fetched and rt.basis == "FIRST_OBSERVED"
    # historical backfill: never fabricates historical availability
    bf = time_engine.classify_availability(
        datetime(2025, 1, 1, 10, 0, tzinfo=UTC), fetched)
    assert bf.ingestion_mode == "backfill"
    assert bf.available_at == fetched
    assert bf.basis == "BACKFILL_FIRST_OBSERVED"
    assert not time_engine.usable_at(bf.available_at,
                                     datetime(2025, 6, 1, tzinfo=UTC))
    unk = time_engine.classify_availability(None, fetched)
    assert unk.basis == "FIRST_OBSERVED_PUBLISHED_UNKNOWN"
    assert unk.available_at == fetched and unk.credibility < rt.credibility


def test_t1_execution_cutoff_weekend_holiday():
    # Thu 2026-12-17 14:00 Shanghai (=06:00 UTC): before cutoff -> same
    # trade date, confirm next trading day.
    st = time_engine.signal_timing(datetime(2026, 12, 17, 6, 0, tzinfo=UTC),
                                   "FIRST_OBSERVED")
    assert st.execution_date == date(2026, 12, 17)
    assert st.confirm_date == date(2026, 12, 18)
    assert st.calendar_basis == "weekday_only_holidays_not_configured"
    # after 15:00 Shanghai (07:30 UTC): rolls to next trading day
    st = time_engine.signal_timing(datetime(2026, 12, 17, 7, 30, tzinfo=UTC),
                                   "FIRST_OBSERVED")
    assert st.execution_date == date(2026, 12, 18)
    # Friday after cutoff -> Monday (weekend, not natural +1)
    st = time_engine.signal_timing(datetime(2026, 12, 18, 8, 0, tzinfo=UTC),
                                   "FIRST_OBSERVED")
    assert st.execution_date == date(2026, 12, 21)
    # injected holiday Monday -> Tuesday
    cal = TradingCalendar(holidays=frozenset({date(2026, 12, 21)}),
                          basis="injected_holidays")
    st = time_engine.signal_timing(datetime(2026, 12, 18, 8, 0, tzinfo=UTC),
                                   "FIRST_OBSERVED", calendar=cal)
    assert st.execution_date == date(2026, 12, 22)
    assert st.calendar_basis == "injected_holidays"


def test_unknown_disclosed_on_never_usable():
    avail, basis = time_engine.holding_link_availability(
        datetime(2026, 12, 17, tzinfo=UTC), None)
    assert avail is None and basis == "UNKNOWN_DISCLOSED_ON"
    st = time_engine.signal_timing(None, basis)
    assert not st.backtest_usable and st.execution_date is None
    # known disclosure after news: availability waits for disclosure
    avail, basis = time_engine.holding_link_availability(
        datetime(2026, 1, 10, tzinfo=UTC), date(2026, 1, 20))
    # disclosed_on is an Asia/Shanghai calendar date: available from
    # Shanghai midnight of that date (2026-01-19 16:00 UTC)
    assert basis == "disclosed_on"
    assert avail == datetime(2026, 1, 19, 16, 0, tzinfo=UTC)


# --- DB-backed: ingest / dedup / legacy repair / impact ----------------
def _seed_fund_holding(db, disclosed=date(2026, 1, 20), market="CN_SH",
                       code="688981", name="中芯国际", weight="5.0"):
    if db.get(Quant2Fund, "012650") is None:
        db.add(Quant2Fund(code="012650", name="博时半导体主题混合A",
                          source="akshare", quality_status="PASS"))
    db.add(Quant2FundHolding(
        fund_code="012650", report_period="2025年4季度",
        disclosed_on=disclosed, security_code=code, raw_security_code=code,
        market=market, exchange="SSE" if market == "CN_SH" else "UNKNOWN",
        security_id=f"{market}:{code}", security_name=name,
        weight_pct=Decimal(weight), source="akshare",
        quality_status="PASS" if disclosed else "WARNING"))
    db.commit()


def _run(db):
    if db.get(Quant2NewsSource, "google_news_rss") is None:
        news_service.ensure_source(db, "google_news_rss", "Google News RSS",
                                   "google_news_rss", "rss")
    run = Quant2NewsFetchRun(source_id="google_news_rss", status="RUNNING")
    db.add(run); db.commit()
    return run


def _rec(title, url, published):
    return NewsRecord(source_id="google_news_rss", title=title, url=url,
                      summary=None, external_id=url, language="zh",
                      published_at=published)


def test_ingest_idempotent_dedup_and_impact(db_session_factory):
    with db_session_factory() as db:
        _seed_fund_holding(db)
        pub = datetime.now(UTC) - timedelta(hours=1)
        recs = [_rec("中芯国际(688981)业绩增长创新高 公告披露订单突破",
                     "https://a.example/1", pub),
                _rec("中芯国际(688981)业绩增长创新高 公告披露订单突破",
                     "https://b.example/2", pub)]  # duplicate event
        stats = news_service.ingest(db, recs, _run(db))
        assert stats["inserted"] == 2 and stats["duplicates"] == 1
        items = list(db.scalars(select(Quant2NewsItem)))
        assert all(i.available_at == i.fetched_at for i in items)
        assert all(i.available_at_basis == "FIRST_OBSERVED" for i in items)
        # links: mentions carry first-observed availability (not NULL)
        links = list(db.scalars(select(Quant2NewsEntityLink)))
        assert links and all(l.available_at is not None for l in links)
        # events carry direction/intensity; announcement recognized
        events = list(db.scalars(select(Quant2NewsEvent)))
        assert any(e.event_type == "company_announcement" for e in events)
        assert all(e.direction in ("positive", "negative", "neutral")
                   for e in events)
        assert any(float(e.intensity) > 0 for e in events)
        # impact: exactly one (duplicate news produces none), eligible,
        # execution recorded, components explainable
        impacts = list(db.scalars(select(Quant2NewsFundImpact)))
        assert len(impacts) == 1
        imp = impacts[0]
        assert imp.fund_code == "012650" and imp.security_id == "CN_SH:688981"
        assert imp.signal_eligible and imp.execution_date is not None
        assert imp.components["weight_pct"] == 5.0
        assert imp.components["research_only"] is True
        # idempotent re-ingest: nothing new, no duplicate impact/link
        stats2 = news_service.ingest(db, recs, _run(db))
        assert stats2["inserted"] == 0
        assert db.scalar(select(func.count()).select_from(
            Quant2NewsFundImpact)) == 1


def test_backfill_ingest_no_leakage(db_session_factory):
    with db_session_factory() as db:
        _seed_fund_holding(db)
        old = datetime(2025, 2, 1, tzinfo=UTC)  # historical backfill
        news_service.ingest(db, [_rec("中芯国际业绩增长", "https://a.example/old",
                                      old)], _run(db))
        item = db.scalar(select(Quant2NewsItem))
        assert item.ingestion_mode == "backfill"
        assert item.available_at == item.fetched_at
        assert item.available_at_basis == "BACKFILL_FIRST_OBSERVED"
        # backtest in 2025 must not see it
        assert not time_engine.usable_at(
            item.available_at, datetime(2025, 3, 1, tzinfo=UTC))
        imp = db.scalar(select(Quant2NewsFundImpact))
        if imp is not None:  # execution only after actual collection
            assert imp.execution_date is None or \
                imp.execution_date >= item.fetched_at.date()


def test_unknown_disclosure_impact_ineligible(db_session_factory):
    with db_session_factory() as db:
        _seed_fund_holding(db, disclosed=None)
        pub = datetime.now(UTC) - timedelta(hours=1)
        news_service.ingest(db, [_rec("中芯国际(688981)业绩增长创新高",
                                      "https://a.example/u", pub)], _run(db))
        link = db.scalar(select(Quant2NewsEntityLink).where(
            Quant2NewsEntityLink.relation_type == "holds_mentioned_company"))
        assert link is not None
        assert link.available_at is None
        assert link.available_at_basis == "UNKNOWN_DISCLOSED_ON"
        imp = db.scalar(select(Quant2NewsFundImpact))
        assert imp is not None and not imp.signal_eligible
        assert imp.available_at is None and imp.execution_date is None


def test_ah_same_name_not_merged_and_unknown_blocked(db_session_factory):
    with db_session_factory() as db:
        # A+H same name 中芯国际: CN_SH:688981 and HK:00981
        _seed_fund_holding(db)
        db.add(Quant2FundHolding(
            fund_code="012650", report_period="2025年4季度",
            disclosed_on=date(2026, 1, 20), security_code="00981",
            raw_security_code="00981", market="HK", exchange="HKEX",
            security_id="HK:00981", security_name="中芯国际",
            weight_pct=Decimal("3.0"), source="akshare",
            quality_status="PASS"))
        # legacy UNKNOWN-market holding (polluted identity pending repair)
        db.add(Quant2FundHolding(
            fund_code="012650", report_period="2025年4季度",
            disclosed_on=date(2026, 1, 20), security_code="000175",
            raw_security_code=None, market="UNKNOWN", exchange="UNKNOWN",
            security_id="UNKNOWN:000175", security_name="吉利汽车",
            weight_pct=Decimal("2.0"), source="akshare",
            quality_status="WARNING"))
        db.commit()
        pub = datetime.now(UTC) - timedelta(hours=1)
        news_service.ingest(db, [
            _rec("中芯国际业绩增长", "https://a.example/ah", pub),
            _rec("吉利汽车销量增长", "https://a.example/unk", pub)], _run(db))
        company = {l.entity_id: l for l in db.scalars(
            select(Quant2NewsEntityLink).where(
                Quant2NewsEntityLink.entity_type == "company"))}
        # same name across markets: two entities, not merged, downgraded
        assert "CN_SH:688981" in company and "HK:00981" in company
        assert float(company["CN_SH:688981"].confidence) <= 0.6
        assert "AMBIGUOUS" in company["CN_SH:688981"].evidence
        # UNKNOWN identity: low confidence, impact capped + ineligible
        assert float(company["UNKNOWN:000175"].confidence) <= 0.5
        impacts = list(db.scalars(select(Quant2NewsFundImpact)))
        assert impacts and all(not i.signal_eligible for i in impacts)
        assert all(float(i.confidence) <= 0.6 for i in impacts)


def test_legacy_link_backfill_rule(db_session_factory):
    with db_session_factory() as db:
        news_service.ensure_source(db, "google_news_rss", "G",
                                   "google_news_rss", "rss")
        fetched = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)
        item = Quant2NewsItem(
            source_id="google_news_rss", title="旧新闻", url="https://a.example/legacy",
            canonical_url="https://a.example/legacy",
            published_at=fetched - timedelta(hours=1), fetched_at=fetched,
            content_hash="y" * 64)
        db.add(item); db.flush()
        db.add_all([
            Quant2NewsEntityLink(news_id=item.id, entity_type="industry",
                                 entity_id="半导体", relation_type="industry_keyword",
                                 confidence=Decimal("0.7"),
                                 evidence_source="taxonomy_alias",
                                 available_at=None, available_at_basis="UNKNOWN"),
            Quant2NewsEntityLink(news_id=item.id, entity_type="fund",
                                 entity_id="012650",
                                 relation_type="holds_mentioned_company",
                                 confidence=Decimal("0.6"),
                                 evidence_source="quant2_fund_holdings",
                                 available_at=None,
                                 available_at_basis="UNKNOWN_DISCLOSED_ON"),
        ])
        db.commit()
        stats = time_engine.backfill_legacy_link_availability(db)
        assert stats["repaired_first_observed"] == 1
        assert stats["kept_null_unknown_disclosed_on"] == 1
        links = {l.entity_type: l for l in db.scalars(
            select(Quant2NewsEntityLink))}
        assert links["industry"].available_at is not None
        assert links["industry"].available_at_basis == "FIRST_OBSERVED"
        assert links["fund"].available_at is None  # never fabricated
        # idempotent
        assert time_engine.backfill_legacy_link_availability(
            db)["repaired_first_observed"] == 0
        q = time_engine.time_quality_stats(db)
        assert q["entity_links_available_at_null"] == 1

def test_status_reentrant_provider_lock_does_not_deadlock():
    import threading

    clock = FakeClock()
    q = _queue(clock)
    q.execute("google_news_rss", lambda: "ok")

    result = {}
    errors = []

    def read_status():
        try:
            result.update(q.status("google_news_rss"))
        except Exception as exc:
            errors.append(exc)

    worker = threading.Thread(target=read_status, daemon=True)
    worker.start()
    worker.join(timeout=2.0)

    assert not worker.is_alive(), "Provider status deadlocked"
    assert not errors
    assert result["provider_id"] == "google_news_rss"
    assert "cooldown_remaining_seconds" in result


def test_time_quality_route_not_shadowed_by_news_detail(client, monkeypatch):
    """Regression: GET /quant2/news/time-quality was defined after
    /quant2/news/{news_id}, so FastAPI captured "time-quality" as a news
    id and the endpoint always returned 404 "news not found"."""
    from app.config import settings
    from tests.conftest import login

    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "news_enabled", True)

    login(client)

    r = client.get("/api/v1/quant2/news/time-quality")
    assert r.status_code == 200

    body = r.json()
    assert body["calendar_basis"] == "weekday_only_holidays_not_configured"
    assert "entity_links_available_at_null" in body

    # Detail route still returns 404 for a genuinely unknown ID.
    assert client.get("/api/v1/quant2/news/no-such-id").status_code == 404
