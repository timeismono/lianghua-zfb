"""C25: suspected-deterministic no-NAV-page failures exhaust after one
attempt instead of burning quant2_max_retries daily slots. Transient
failures keep the full retry cap; the failed record keeps the original
error; exhausted funds are skipped by default enqueue and re-queueable
only via the runner's explicit --include-failed. Classification is
suspected-deterministic, not proven -- it never excludes a fund or
upgrades any status. CI-safe fake provider, no network."""
import argparse
import importlib.util
import os
from pathlib import Path

from app.config import settings
from app.models import Quant2Fund, Quant2FundNav, Quant2SyncRun
from app.quant2.providers.base import ProviderUnavailable
from app.quant2.services import nav_batch_service as batch
from tests.test_quant2_nav_batch import BatchProvider

NO_PAGE_ERRORS = {
    "000009": "akshare.fund_open_fund_info_em failed after 1 tries: "
              "ReferenceError: Data_netWorthTrend is not defined",
    "000002": "akshare.fund_open_fund_info_em failed after 1 tries: "
              "<anonymous>:2: SyntaxError: Unexpected token '<'\n<!doctype html>",
}


class ErrorProvider(BatchProvider):
    def __init__(self, errors):
        super().__init__(fail_codes=set(errors))
        self.errors = dict(errors)

    def get_fund_nav(self, code, start=None):
        if code in self.errors:
            self.calls.append(code)
            raise ProviderUnavailable(self.errors[code])
        return super().get_fund_nav(code, start=start)


def _runner():
    path = (Path(__file__).resolve().parents[1]
            / "scripts" / "nav_batch_controlled.py")
    spec = importlib.util.spec_from_file_location("nav_batch_controlled_c25", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_c25_no_nav_page_exhausts_after_one_attempt(db_session_factory, monkeypatch):
    monkeypatch.setattr(settings, "quant2_max_retries", 3)
    p = ErrorProvider(NO_PAGE_ERRORS)
    with db_session_factory() as db:
        batch.enqueue(db, [{"code": "000009", "priority": "P3"},
                           {"code": "000002", "priority": "P3"},
                           {"code": "000001", "priority": "P3"}])
        r = batch.run_batch(db, p, batch_size=10)
        # Both no-page variants leave the queue after ONE attempt each;
        # the good fund still collects. No second/third slot is burned.
        assert r["done"] == 1 and r["queue"] == 0 and r["processed"] == 3
        assert p.calls.count("000009") == 1 and p.calls.count("000002") == 1
        for code, err in NO_PAGE_ERRORS.items():
            rec = r["failed"][code]
            assert rec["attempts"] == 1 and rec["exhausted"] is True
            assert rec["failure_class"] == "upstream_no_nav_page"
            assert err in rec["error"]  # original error retained verbatim
        fails = {x["code"]: x for x in r["results"] if x["status"] == "failed"}
        assert fails["000009"]["exhausted"] is True
        assert fails["000009"]["failure_class"] == "upstream_no_nav_page"


def test_c25_transient_failure_rotates_and_retries_to_cap(db_session_factory, monkeypatch):
    monkeypatch.setattr(settings, "quant2_max_retries", 3)
    p = ErrorProvider({"000009": "connection to fund.eastmoney.com timed out"})
    with db_session_factory() as db:
        batch.enqueue(db, [{"code": "000009", "priority": "P3"},
                           {"code": "000001", "priority": "P3"}])
        r1 = batch.run_batch(db, p, batch_size=1)
        # Transient failure rotates to the queue tail, not exhausted.
        assert r1["queue"] == 2 and r1["failed"]["000009"]["attempts"] == 1
        assert r1["failed"]["000009"]["exhausted"] is False
        assert r1["failed"]["000009"]["failure_class"] == "other"
        assert [q["code"] for q in r1["queue_head"]] == ["000001", "000009"]
        r = batch.run_batch(db, p, batch_size=10)
        assert r["done"] == 1 and r["queue"] == 0
        assert r["failed"]["000009"]["attempts"] == 3  # full cap preserved
        assert p.calls.count("000009") == 3


def test_c25_preexisting_attempts1_exhausts_on_next_no_page_failure(db_session_factory, monkeypatch):
    """Queue state written before C25 (attempts=1, still queued) is not
    retroactively rewritten; the fund exhausts on its next failure."""
    monkeypatch.setattr(settings, "quant2_max_retries", 3)
    p = ErrorProvider({"000009": NO_PAGE_ERRORS["000009"]})
    with db_session_factory() as db:
        run = Quant2SyncRun(
            job_type=batch.JOB, provider="akshare", status="queued",
            params={"queue": [{"code": "000009", "priority": "P3", "attempts": 1}],
                    "done": [], "failed": {"000009": {"attempts": 1,
                                                      "error": "old error"}},
                    "paused": False, "day": None, "day_count": 0})
        db.add(run); db.commit()
        st = batch.status(db)
        assert st["queue"] == 1  # untouched before any run
        r = batch.run_batch(db, p, batch_size=10)
        assert r["queue"] == 0 and r["processed"] == 1
        assert r["failed"]["000009"]["attempts"] == 2
        assert r["failed"]["000009"]["exhausted"] is True
        assert "Data_netWorthTrend" in r["failed"]["000009"]["error"]


def test_c25_exhausted_enqueue_default_skip_include_failed_requeues(db_session_factory, monkeypatch):
    monkeypatch.setattr(settings, "quant2_max_retries", 3)
    runner = _runner()
    monkeypatch.setattr(runner, "_guard_collect", lambda: None)
    p = ErrorProvider({"000009": NO_PAGE_ERRORS["000009"]})
    with db_session_factory() as db:
        for code in ("000009", "000001"):
            db.add(Quant2Fund(code=code, name=f"基金{code}", source="test"))
        db.commit()
        batch.enqueue(db, [{"code": "000009", "priority": "P3"}])
        batch.run_batch(db, p, batch_size=10)  # exhausts, queue empty
        assert batch.status(db)["queue"] == 0
        # Default refill skips the exhausted fund (only 000001 selected).
        res = runner.cmd_enqueue(db, argparse.Namespace(limit=500,
                                                        include_failed=False))
        assert res["selected"] == 1 and res["added"] == 1
        assert [q["code"] for q in batch.status(db)["queue_head"]] == ["000001"]
        # Explicit --include-failed re-queues it with a fresh attempt count.
        res = runner.cmd_enqueue(db, argparse.Namespace(limit=500,
                                                        include_failed=True))
        assert res["added"] == 1
        head = {q["code"]: q for q in batch.status(db)["queue_head"]}
        assert head["000009"]["attempts"] == 0
        # Failed record (original error) survives re-queue in the prior
        # run's params; _known_codes scans all runs (status() shows only
        # the active run, existing semantics).
        _, _, failed = runner._known_codes(db)
        assert "Data_netWorthTrend" in failed["000009"]["error"]


def test_c25_success_path_unchanged(db_session_factory):
    p = BatchProvider()
    with db_session_factory() as db:
        batch.enqueue(db, [{"code": "000001", "priority": "P0"},
                           {"code": "000002", "priority": "P2"}])
        r = batch.run_batch(db, p, batch_size=10)
        assert r["processed"] == 2 and r["done"] == 2 and r["queue"] == 0
        assert r["failed"] == {}
        assert all(x["status"] == "succeeded" for x in r["results"])
        assert db.query(Quant2FundNav).count() == 4


def test_c25_classification_single_source_of_truth():
    runner = _runner()
    # Runner latch and service exhaustion share the identical objects.
    assert runner.NO_NAV_PAGE_RE is batch.NO_NAV_PAGE_RE
    assert runner.RATE_LIMIT_RE is batch.RATE_LIMIT_RE
    assert batch.classify_nav_failure(NO_PAGE_ERRORS["000009"]) == "upstream_no_nav_page"
    assert batch.classify_nav_failure(NO_PAGE_ERRORS["000002"]) == "upstream_no_nav_page"
    assert batch.classify_nav_failure("HTTP 429 too many requests") == "rate_limit"
    # Rate-limit precedence preserved from the runner latch order.
    assert batch.classify_nav_failure(
        "429 Data_netWorthTrend is not defined") == "rate_limit"
    assert batch.classify_nav_failure("connect timeout") == "other"
    assert batch.classify_nav_failure(None) == "other"
    assert batch.classify_nav_failure("") == "other"
    # Docker-layout regression (2026-12-27 acceptance FAIL 400/403):
    # the runner file must be whitelisted into the candidate manifest
    # and build context, or _runner() dies FileNotFound in the image.
    env_path = os.environ.get("D02BC02_ACCEPTANCE_SCRIPT")
    if env_path:
        script = Path(env_path).read_text(encoding="utf-8", errors="ignore")
    elif os.environ.get("D02BC02_DOCKER_ACCEPTANCE") == "1":
        raise AssertionError("D02BC02_ACCEPTANCE_SCRIPT required in "
                             "Docker acceptance; fallback forbidden")
    else:
        script = (Path(__file__).resolve().parents[2] / "docs" / "quant"
                  / "d02" / "D02-B-C02-Docker-PG-Acceptance.ps1").read_text(
                      encoding="utf-8", errors="ignore")
    assert '"backend/scripts/nav_batch_controlled.py"' in script
    assert 'StartsWith("backend/scripts/")' in script


def test_c25_no_page_spike_zero_success_trips_pause_latch(db_session_factory, monkeypatch):
    # Audit guard: a sub-batch of >=10 no-page failures with zero
    # successes looks like an upstream-wide HTML/WAF response, not
    # fund-specific page shape. Runner must stop + pause instead of
    # exhausting the whole night's 200 funds into silent skip.
    monkeypatch.setattr(settings, "quant2_max_retries", 3)
    runner = _runner()
    monkeypatch.setattr(runner, "_guard_collect", lambda: None)
    codes = [f"{i:06d}" for i in range(1, 31)]
    errors = {c: NO_PAGE_ERRORS["000002"] for c in codes}
    monkeypatch.setattr(runner, "AkshareProvider",
                        lambda **kw: ErrorProvider(errors))
    with db_session_factory() as db:
        batch.enqueue(db, [{"code": c, "priority": "P3"} for c in codes])
        out = runner.cmd_run(db, argparse.Namespace(batches=10, batch_size=20))
        assert out["stopped_reason"] == (
            "no_page_failures>=10_zero_success_in_batch")
        assert out["processed"] == 20  # bounded to first sub-batch
        st = batch.status(db)
        assert st["paused"] is True
        assert st["queue"] == 10  # remainder untouched, not exhausted
