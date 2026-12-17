"""S01.1-04 NAV batch collection tests. CI-safe fake provider, no network."""
from datetime import date, timedelta
from decimal import Decimal
from app.models import Quant2FundNav
from app.quant2.providers.base import DataProvider, FundRecord, NavRecord, ProviderUnavailable
from app.quant2.services import nav_batch_service as batch


class BatchProvider(DataProvider):
    name = "akshare"
    def __init__(self, fail_codes=()):
        self.fail_codes = set(fail_codes)
        self.calls = []
    def get_fund_info(self, code):
        return FundRecord(code, f"基金{code}", "混合型")
    def get_fund_nav(self, code, start=None):
        self.calls.append(code)
        if code in self.fail_codes:
            raise ProviderUnavailable(f"upstream down for {code}")
        rows = [NavRecord(code, date(2026, 12, 14), Decimal("1.10"), Decimal("1.20")),
                NavRecord(code, date(2026, 12, 15), Decimal("1.12"), Decimal("1.22"))]
        return [r for r in rows if start is None or r.nav_date >= start]


def test_priority_order_dedupe_and_reject(db_session_factory):
    with db_session_factory() as db:
        r = batch.enqueue(db, [
            {"code": "000003", "priority": "P3"},
            {"code": "000001", "priority": "P0"},
            {"code": "000002", "priority": "P1"},
            {"code": "000001", "priority": "P0"},   # duplicate
            {"code": "bad", "priority": "P0"},      # invalid code
            {"code": "000004", "priority": "P9"},   # invalid priority
        ])
        assert r["added"] == 3 and len(r["rejected"]) == 2
        assert [q["code"] for q in r["queue_head"]] == ["000001", "000002", "000003"]


def test_batch_run_incremental_repeat_and_resume(db_session_factory):
    p = BatchProvider()
    with db_session_factory() as db:
        batch.enqueue(db, [{"code": "000001", "priority": "P0"},
                           {"code": "000002", "priority": "P2"}])
        r1 = batch.run_batch(db, p, batch_size=1)  # interrupt after one fund
        assert r1["processed"] == 1 and r1["done"] == 1 and r1["queue"] == 1
        assert r1["reason"] == "batch_size"
        r2 = batch.run_batch(db, p, batch_size=10)  # resume from checkpoint
        assert r2["processed"] == 1 and r2["done"] == 2 and r2["queue"] == 0
        assert db.query(Quant2FundNav).count() == 4
        # repeat enqueue of done fund is deduped; re-run inserts nothing
        r3 = batch.enqueue(db, [{"code": "000001", "priority": "P0"}])
        assert r3["added"] == 0
        assert db.query(Quant2FundNav).count() == 4


def test_pause_resume_and_daily_limit(db_session_factory):
    p = BatchProvider()
    with db_session_factory() as db:
        batch.enqueue(db, [{"code": f"00000{i}", "priority": "P1"} for i in (1, 2, 3)])
        batch.set_paused(db, True)
        r = batch.run_batch(db, p, batch_size=10)
        assert r["processed"] == 0 and r["reason"] == "paused" and p.calls == []
        batch.set_paused(db, False)
        r = batch.run_batch(db, p, batch_size=10, daily_limit=2)
        assert r["processed"] == 2 and r["reason"] == "daily_limit" and r["queue"] == 1
        r = batch.run_batch(db, p, batch_size=10, daily_limit=2)  # same day: capped
        assert r["processed"] == 0 and r["reason"] == "daily_limit"
        r = batch.run_batch(db, p, batch_size=10, daily_limit=2,
                            today=date.today() + timedelta(days=1))  # next day: quota resets (relative: was a hardcoded-date time bomb)
        assert r["processed"] == 1 and r["queue"] == 0


def test_failure_retry_then_exhausted(db_session_factory, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "quant2_max_retries", 2)
    p = BatchProvider(fail_codes={"000009"})
    with db_session_factory() as db:
        batch.enqueue(db, [{"code": "000009", "priority": "P0"},
                           {"code": "000001", "priority": "P1"}])
        r = batch.run_batch(db, p, batch_size=10)
        # good fund still collected; failing fund retried to cap then dropped
        assert r["done"] == 1 and r["queue"] == 0
        assert r["failed"]["000009"]["attempts"] == 2
        assert db.query(Quant2FundNav).count() == 2
