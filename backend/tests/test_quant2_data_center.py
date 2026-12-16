"""S01 data center tests. CI-safe: fake provider / fake ak module, no network.
Real AKShare acceptance is recorded separately in the S01 report."""
from datetime import date, timedelta
from decimal import Decimal
import pytest
from app.config import settings
from app.models import Quant2Fund, Quant2FundNav
from app.quant2.providers.akshare_provider import AkshareProvider
from app.quant2.providers.base import (DataProvider, FundRecord, NavRecord,
                                      UnsupportedCapability, infer_share_class, valid_fund_code)
from app.quant2.providers.official_provider import OfficialProvider
from app.quant2.providers.tushare_provider import TushareProvider
from app.quant2.services import sync_service
from app.quant2.services.quality_service import check_nav_series
from tests.conftest import login

class FakeProvider(DataProvider):
    name = "fake"
    def __init__(self, nav_rows=None):
        self.nav_rows = nav_rows or [
            NavRecord("110011", date(2026, 12, 14), Decimal("4.10"), Decimal("5.90"), Decimal("0.5")),
            NavRecord("110011", date(2026, 12, 15), Decimal("4.15"), Decimal("5.94"), Decimal("1.2")),
        ]
        self.nav_calls = []
    def get_fund_list(self):
        return [FundRecord("110011", "易方达优质精选混合", "混合型", share_class=None),
                FundRecord("000001", "华夏成长混合A", "混合型", share_class="A"),
                FundRecord("000002", "华夏成长混合C", "混合型", share_class="C")]
    def get_fund_info(self, code):
        return FundRecord(code, "易方达优质精选混合", "混合型")
    def get_fund_nav(self, code, start=None):
        self.nav_calls.append(start)
        return [r for r in self.nav_rows if start is None or r.nav_date >= start]

def test_code_and_share_class():
    assert valid_fund_code("000001") and not valid_fund_code("11001") and not valid_fund_code("ABCDEF")
    assert infer_share_class("华夏成长混合A") == "A"
    assert infer_share_class("某基金C类") == "C"
    assert infer_share_class("易方达优质精选混合") is None

def test_unsupported_and_tushare_unconfigured():
    with pytest.raises(UnsupportedCapability):
        OfficialProvider().get_fund_list()
    h = TushareProvider().health()
    assert h["status"] == "not_configured" and h["configured"] is False
    with pytest.raises(Exception):
        TushareProvider().get_fund_list()

def test_quality_checks():
    rows = [NavRecord("110011", date(2026, 12, 15), Decimal("4.15")),
            NavRecord("110011", date(2026, 12, 15), Decimal("4.15")),
            NavRecord("110011", date(2026, 12, 16), Decimal("-1")),
            NavRecord("110011", date(2099, 1, 1), Decimal("9.99")),
            NavRecord("110011", date(2026, 12, 17), Decimal("9.99"))]
    statuses = {(f["check"], f["status"]) for f in check_nav_series("110011", rows, today=date(2026, 12, 16))}
    assert ("duplicate", "WARNING") in statuses
    assert ("nav_positive", "INVALID") in statuses
    assert ("future_date", "INVALID") in statuses
    stale = check_nav_series("110011", [NavRecord("110011", date(2026, 1, 1), Decimal("1"))],
                             today=date(2026, 12, 16))
    assert any(f["status"] == "STALE" for f in stale)

def test_sync_funds_and_nav_idempotent(db_session_factory):
    with db_session_factory() as db:
        p = FakeProvider()
        r1 = sync_service.upsert_funds(db, p)
        assert r1.status == "succeeded" and r1.inserted == 3
        r2 = sync_service.upsert_funds(db, p)
        assert r2.inserted == 0 and db.query(Quant2Fund).count() == 3
        assert db.get(Quant2Fund, "000001").share_class == "A"
        assert db.get(Quant2Fund, "000002").share_class == "C"
        n1 = sync_service.sync_nav(db, p, ["110011"], incremental=False)
        assert n1.status == "succeeded" and n1.inserted == 2
        n2 = sync_service.sync_nav(db, p, ["110011"], incremental=True)
        assert n2.inserted == 0  # dedupe: repeat sync inserts nothing
        assert db.query(Quant2FundNav).count() == 2
        nav = db.query(Quant2FundNav).first()
        assert nav.available_at is None and nav.available_at_basis == "unknown"
        assert nav.source == "fake" and nav.fetched_at is not None

def test_sync_invalid_nav_rejected_and_recorded(db_session_factory):
    rows = [NavRecord("110011", date.today(), Decimal("-2")),
            NavRecord("110011", date.today() - timedelta(days=1), Decimal("4.0"))]
    with db_session_factory() as db:
        run = sync_service.sync_nav(db, FakeProvider(rows), ["110011"], incremental=False)
        assert run.invalid == 1 and run.inserted == 1
        assert db.query(Quant2FundNav).count() == 1

def test_sync_lock_and_failure_recovery(db_session_factory):
    class Boom(FakeProvider):
        def get_fund_list(self): raise RuntimeError("upstream down")
    with db_session_factory() as db:
        run = sync_service.upsert_funds(db, Boom())
        assert run.status == "failed" and "upstream down" in run.error
        ok = sync_service.upsert_funds(db, FakeProvider())  # retry after failure works
        assert ok.status == "succeeded"

def test_akshare_provider_parsing_and_retry():
    import pandas as pd
    class FakeAk:
        __version__ = "1.20.81"
        def __init__(self): self.calls = 0
        def fund_name_em(self):
            self.calls += 1
            if self.calls == 1: raise ConnectionError("flaky")
            return pd.DataFrame([{"基金代码": "000001", "基金简称": "华夏成长混合A", "基金类型": "混合型"}])
        def fund_open_fund_info_em(self, symbol, indicator):
            if indicator == "单位净值走势":
                return pd.DataFrame([{"净值日期": "2026-12-15", "单位净值": 4.1556, "日增长率": 1.2}])
            return pd.DataFrame([{"净值日期": "2026-12-15", "累计净值": 5.9456}])
    p = AkshareProvider(ak_module=FakeAk(), interval=0, retries=3, sleep=lambda s: None)
    funds = p.get_fund_list()
    assert funds[0].code == "000001" and funds[0].share_class == "A"
    nav = p.get_fund_nav("110011")
    assert nav[0].unit_nav == Decimal("4.1556") and nav[0].accumulated_nav == Decimal("5.9456")

def test_api_default_off_404_and_auth(client, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", False)
    assert client.get("/api/v1/quant2/data/status").status_code == 404
    monkeypatch.setattr(settings, "quant2_enabled", True)
    assert client.get("/api/v1/quant2/data/status").status_code == 401
    login(client)
    r = client.get("/api/v1/quant2/data/status")
    assert r.status_code == 200 and r.json()["funds"] == 0
    assert client.get("/api/v1/quant2/data/funds").json()["total"] == 0
    # sync requires CSRF + AKSHARE_ENABLED
    assert client.post("/api/v1/quant2/data/sync/funds", json={}).status_code == 403
