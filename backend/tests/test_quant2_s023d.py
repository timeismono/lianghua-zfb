"""S02.3-D: security identity standardization & cross-market holdings.

Raw-code fixtures mirror the real AKShare fund_portfolio_hold_em probe
(2026-12-17, fund 012650/2025, 183 rows): HK codes arrive as 5-digit
strings ('00981'/'00175'/'00425'), mainland as 6-digit strings. No test
here calls a real external API; DB assertions check rows written."""
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models import (Quant2Fund, Quant2FundHolding, Quant2NewsEntityLink,
                        Quant2NewsItem, Quant2NewsSource)
from app.quant2.providers.akshare_provider import AkshareProvider
from app.quant2.providers.base import HoldingRecord
from app.quant2.security_identity import (classify_legacy_stored_code,
                                          extract_code_mentions,
                                          identity_from_stored,
                                          normalize_security)
from app.quant2.services import news_service, sync_service

PUB = datetime(2026, 2, 1, tzinfo=timezone.utc)


# --- D01/D06: identity mapping (raw form is market metadata) ---
@pytest.mark.parametrize("raw,security_id,exchange", [
    ("00175", "HK:00175", "HKEX"),      # 吉利汽车 raw eastmoney form
    ("00425", "HK:00425", "HKEX"),      # 敏实集团
    ("00981", "HK:00981", "HKEX"),      # 中芯国际 H
    ("175", "HK:00175", "HKEX"),
    ("000021", "CN_SZ:000021", "SZSE"),  # 深科技
    ("000063", "CN_SZ:000063", "SZSE"),  # 中兴通讯
    ("000988", "CN_SZ:000988", "SZSE"),  # 华工科技
    ("688981", "CN_SH:688981", "SSE"),   # 中芯国际 A (same name, other market)
    ("600519", "CN_SH:600519", "SSE"),
    ("300054", "CN_SZ:300054", "SZSE"),
    ("920001", "CN_BJ:920001", "BSE"),   # Beijing current prefix
    ("830799", "CN_BJ:830799", "BSE"),   # Beijing legacy prefix
    ("AAPL", "US:AAPL", "UNKNOWN"),
    ("BRK.B", "US:BRK.B", "UNKNOWN"),
    ("US:AAPL", "US:AAPL", "UNKNOWN"),
    ("HK:00175", "HK:00175", "HKEX"),
    ("CN_SZ:000021", "CN_SZ:000021", "SZSE"),
    ("688981.SH", "CN_SH:688981", "SSE"),
])
def test_identity_mapping(raw, security_id, exchange):
    ident = normalize_security(raw)
    assert ident.security_id == security_id
    assert ident.exchange == exchange


def test_identity_unknown_and_garbage():
    assert normalize_security("700001").market == "UNKNOWN"  # no such board
    assert normalize_security("12ab34") is None
    assert normalize_security("") is None
    assert normalize_security(None) is None
    # name never determines market: identity API takes codes only
    assert normalize_security("吉利汽车") is None


def test_legacy_stored_classification():
    # unambiguous stored forms
    assert classify_legacy_stored_code("00981").security_id == "HK:00981"
    assert classify_legacy_stored_code("688981").security_id == "CN_SH:688981"
    assert classify_legacy_stored_code("300054").security_id == "CN_SZ:300054"
    # ambiguous: Shenzhen vs zfill-polluted HK -> UNKNOWN, never guessed
    for code in ("000175", "000425", "000981", "000021", "000063", "000988"):
        assert classify_legacy_stored_code(code).market == "UNKNOWN", code
    # stored UNKNOWN stays unknown for ambiguous, resolves unambiguous
    assert identity_from_stored("UNKNOWN", "000175").market == "UNKNOWN"
    assert identity_from_stored("UNKNOWN", "688981").security_id == "CN_SH:688981"
    assert identity_from_stored("HK", "00175", "HK:00175").security_id == "HK:00175"


def test_code_mentions_cross_market():
    ms = extract_code_mentions("中芯国际(00981.HK)与中芯国际(688981)及苹果(AAPL.US)")
    assert {m.identity.security_id for m in ms} == {
        "HK:00981", "CN_SH:688981", "US:AAPL"}
    # bare HK digits / bare ticker not extracted from text
    assert extract_code_mentions("代码00175成交，AAPL大涨") == []


# --- D03: AKShare adapter preserves raw + standardizes (mock df) ---
class _FakeDF:
    columns = ["序号", "股票代码", "股票名称", "占净值比例", "持股数",
               "持仓市值", "季度"]

    def __init__(self, rows):
        self._rows = rows

    def iterrows(self):
        return enumerate(self._rows)


class _FakeAK:
    __version__ = "1.20.81"

    def fund_portfolio_hold_em(self, symbol, date):
        # raw forms exactly as probed from eastmoney 2026-12-17
        return _FakeDF([
            {"股票代码": "00981", "股票名称": "中芯国际", "占净值比例": 4.79,
             "持股数": 171.15, "持仓市值": 7281.14, "季度": "2025年1季度股票投资明细"},
            {"股票代码": "688981", "股票名称": "中芯国际", "占净值比例": 4.43,
             "持股数": 75.48, "持仓市值": 6742.77, "季度": "2025年1季度股票投资明细"},
            {"股票代码": "00175", "股票名称": "吉利汽车", "占净值比例": 1.0,
             "持股数": 10.0, "持仓市值": 100.0, "季度": "2025年2季度股票投资明细"},
            {"股票代码": "000021", "股票名称": "深科技", "占净值比例": 1.0,
             "持股数": 10.0, "持仓市值": 100.0, "季度": "2025年4季度股票投资明细"},
        ])


def test_akshare_adapter_raw_and_identity():
    prov = AkshareProvider(ak_module=_FakeAK(), interval=0, retries=1)
    rows = prov.get_fund_holdings("012650", "2025")
    by_id = {r.security_id: r for r in rows}
    assert set(by_id) == {"HK:00981", "CN_SH:688981", "HK:00175", "CN_SZ:000021"}
    hk = by_id["HK:00981"]
    assert hk.raw_security_code == "00981" and hk.security_code == "00981"
    assert hk.market == "HK" and hk.exchange == "HKEX"
    assert hk.disclosed_on is None  # upstream has no disclosure column
    # same name, two markets: distinct records, never merged
    assert by_id["CN_SH:688981"].security_name == hk.security_name == "中芯国际"


# --- D02/D03: sync idempotency, legacy repair, cross-market uniqueness ---
class _Prov:
    name = "akshare"

    def __init__(self, rows):
        self.rows = rows

    def get_fund_holdings(self, code, year):
        return self.rows


def _rec(raw, name, period="2025年4季度股票投资明细", disclosed=None):
    ident = normalize_security(raw)
    return HoldingRecord(
        fund_code="012650", report_period=period, raw_security_code=raw,
        security_code=ident.code, market=ident.market, exchange=ident.exchange,
        security_id=ident.security_id, security_name=name,
        weight_pct=Decimal("2.0"), shares=Decimal("10"),
        market_value_cny=Decimal("100"), disclosed_on=disclosed)


def _seed_fund(db):
    db.add(Quant2Fund(code="012650", name="博时半导体主题混合A",
                      source="akshare", quality_status="PASS"))
    db.commit()


def test_sync_cross_market_same_name_and_idempotent(db_session_factory):
    with db_session_factory() as db:
        _seed_fund(db)
        rows = [_rec("00981", "中芯国际"), _rec("688981", "中芯国际"),
                _rec("00175", "吉利汽车"), _rec("000021", "深科技")]
        run = sync_service.sync_holdings(db, _Prov(rows), "012650", "2025")
        assert run.status == "succeeded" and run.inserted == 4
        run2 = sync_service.sync_holdings(db, _Prov(rows), "012650", "2025")
        assert run2.inserted == 0 and run2.skipped == 4  # idempotent
        stored = {h.security_id: h for h in db.scalars(select(Quant2FundHolding))}
        assert set(stored) == {"HK:00981", "CN_SH:688981", "HK:00175",
                               "CN_SZ:000021"}
        assert stored["HK:00175"].raw_security_code == "00175"
        assert stored["HK:00175"].security_code == "00175"  # never 000175
        assert all(h.disclosed_on is None and h.quality_status == "WARNING"
                   for h in stored.values())


def test_sync_repairs_legacy_polluted_row_in_place(db_session_factory):
    with db_session_factory() as db:
        _seed_fund(db)
        # owner-DB legacy state: HK rows zfill(6)-polluted, market UNKNOWN
        legacy = []
        for code, name in [("000175", "吉利汽车"), ("000981", "中芯国际"),
                           ("000021", "深科技")]:
            h = Quant2FundHolding(
                fund_code="012650", report_period="2025年4季度股票投资明细",
                security_code=code, market="UNKNOWN", exchange="UNKNOWN",
                security_id=f"UNKNOWN:{code}", security_name=name,
                weight_pct=Decimal("1.0"), source="akshare",
                quality_status="WARNING")
            db.add(h); legacy.append(h)
        db.commit()
        legacy_ids = {h.security_name: h.id for h in legacy}
        rows = [_rec("00175", "吉利汽车"), _rec("00981", "中芯国际"),
                _rec("000021", "深科技")]
        run = sync_service.sync_holdings(db, _Prov(rows), "012650", "2025")
        assert run.inserted == 0 and run.updated == 3  # repaired, no dupes
        stored = list(db.scalars(select(Quant2FundHolding)))
        assert len(stored) == 3  # history preserved, count unchanged
        by_name = {h.security_name: h for h in stored}
        assert by_name["吉利汽车"].security_id == "HK:00175"
        assert by_name["吉利汽车"].raw_security_code == "00175"
        assert by_name["中芯国际"].security_id == "HK:00981"
        assert by_name["深科技"].security_id == "CN_SZ:000021"
        assert all(by_name[n].id == legacy_ids[n] for n in legacy_ids)
        # re-sync after repair: fully idempotent
        run2 = sync_service.sync_holdings(db, _Prov(rows), "012650", "2025")
        assert run2.inserted == 0 and run2.updated == 0 and run2.skipped == 3


def test_legacy_repair_requires_name_match(db_session_factory):
    with db_session_factory() as db:
        _seed_fund(db)
        # UNKNOWN 000175 but a DIFFERENT company: must not be claimed as HK
        db.add(Quant2FundHolding(
            fund_code="012650", report_period="2025年4季度股票投资明细",
            security_code="000175", market="UNKNOWN", security_id="UNKNOWN:000175",
            security_name="某深市公司", source="akshare", quality_status="WARNING"))
        db.commit()
        run = sync_service.sync_holdings(
            db, _Prov([_rec("00175", "吉利汽车")]), "012650", "2025")
        assert run.inserted == 1 and run.updated == 0
        assert db.scalar(select(func.count()).select_from(Quant2FundHolding)) == 2


def test_cross_market_unique_constraint(db_session_factory):
    with db_session_factory() as db:
        _seed_fund(db)
        base = dict(fund_code="012650", report_period="2025年4季度",
                    asset_type="stock", source="akshare")
        db.add(Quant2FundHolding(security_code="00981", market="HK",
                                 security_id="HK:00981", **base))
        db.add(Quant2FundHolding(security_code="00981", market="UNKNOWN",
                                 security_id="UNKNOWN:00981", **base))
        db.commit()  # same code, different market: allowed
        db.add(Quant2FundHolding(security_code="00981", market="HK",
                                 security_id="HK:00981", **base))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


# --- D05: disclosure quality statistics ---
def test_holdings_quality_stats(db_session_factory):
    with db_session_factory() as db:
        _seed_fund(db)
        rows = [_rec("00981", "中芯国际"), _rec("688981", "中芯国际",
                                               disclosed=date(2026, 1, 20))]
        sync_service.sync_holdings(db, _Prov(rows), "012650", "2025")
        stats = sync_service.holdings_quality_stats(db, "012650")
        assert stats["total"] == 2
        assert stats["disclosed_on_missing"] == 1
        assert stats["disclosed_on_known"] == 1
        assert stats["by_market"] == {"HK": 1, "CN_SH": 1}
        h = db.scalar(select(Quant2FundHolding).where(
            Quant2FundHolding.security_id == "HK:00981"))
        # report_period/fetched_at never impersonate disclosed_on
        assert h.disclosed_on is None and h.quality_status == "WARNING"
        h2 = db.scalar(select(Quant2FundHolding).where(
            Quant2FundHolding.security_id == "CN_SH:688981"))
        assert h2.quality_status == "PASS"


# --- D04: news linking cross-market / UNKNOWN / same-name ---
def _news(db, title):
    if db.get(Quant2NewsSource, "test") is None:
        db.add(Quant2NewsSource(source_id="test", name="test", provider_id="test"))
        db.flush()
    item = Quant2NewsItem(source_id="test", title=title, summary="",
                          url=f"https://example.com/{abs(hash(title))}",
                          canonical_url=f"https://example.com/{abs(hash(title))}",
                          published_at=PUB, fetched_at=PUB, content_hash="z" * 64)
    db.add(item); db.commit(); db.refresh(item)
    news_service.analyze_and_link(db, item); db.commit()
    return {(l.entity_type, l.entity_id): l for l in db.scalars(
        select(Quant2NewsEntityLink).where(
            Quant2NewsEntityLink.news_id == item.id))}


def _seed_holdings(db):
    _seed_fund(db)
    sync_service.sync_holdings(db, _Prov([
        _rec("00981", "中芯国际"), _rec("688981", "中芯国际"),
        _rec("00175", "吉利汽车"), _rec("000021", "深科技")]), "012650", "2025")


def test_news_cross_market_code_and_name(db_session_factory):
    with db_session_factory() as db:
        _seed_holdings(db)
        links = _news(db, "中芯国际(00981.HK)港股走强")
        assert ("company", "HK:00981") in links
        assert ("company", "CN_SH:688981") not in links  # A-share not claimed
        assert float(links[("company", "HK:00981")].confidence) >= 0.85
        links2 = _news(db, "吉利汽车(00175.HK)发布销量数据，汽车行业回暖")
        assert ("company", "HK:00175") in links2
        assert ("industry", "汽车") in links2  # industry link preserved
        assert ("fund", "012650") in links2
        # name-only same-name across markets: both, downgraded, not merged
        links3 = _news(db, "中芯国际发布业绩预告")
        assert ("company", "HK:00981") in links3
        assert ("company", "CN_SH:688981") in links3
        for key in (("company", "HK:00981"), ("company", "CN_SH:688981")):
            assert float(links3[key].confidence) <= 0.6
            assert "AMBIGUOUS" in links3[key].evidence


def test_news_unknown_market_no_high_confidence_code_match(db_session_factory):
    with db_session_factory() as db:
        _seed_fund(db)
        db.add(Quant2FundHolding(
            fund_code="012650", report_period="2025年4季度股票投资明细",
            security_code="000175", market="UNKNOWN",
            security_id="UNKNOWN:000175", security_name="吉利汽车",
            weight_pct=Decimal("1.0"), source="akshare",
            quality_status="WARNING"))
        db.commit()
        # code mention 000175 must NOT high-confidence match the UNKNOWN row
        links = _news(db, "代码000175异动")
        assert ("company", "UNKNOWN:000175") not in links
        assert ("company", "CN_SZ:000175") not in links
        # name match: low confidence, explicitly flagged
        links2 = _news(db, "吉利汽车发布销量数据")
        link = links2[("company", "UNKNOWN:000175")]
        assert float(link.confidence) <= 0.5
        assert "UNKNOWN" in link.evidence
