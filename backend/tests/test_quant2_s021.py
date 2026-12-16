"""S02.1 tests. Fixed synthetic series only (CI logic tests; NOT real-data
acceptance). Covers entity normalization, confidence caps, weight
perturbation, Spearman/RankIC, walk-forward no-lookahead, bootstrap
reproducibility, cost non-double-counting, API gates, migration round-trip."""
import math
import os
import sqlite3
import subprocess
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from app.config import settings
from app.models import Quant2Fund, Quant2FundNav
from app.quant2.services import screener_service as svc
from app.quant2.services import validation_service as vsvc
from tests.conftest import login

BACKEND = Path(__file__).resolve().parents[1]


def _series(n=1100, drift=0.0004, vol=0.01, start=date(2022, 1, 3), phase=0.0):
    dates, values, v, d, i = [], [], 1.0, start, 0
    while len(dates) < n:
        if d.weekday() < 5:
            v *= 1 + drift + vol * math.sin(i / 7.0 + phase)
            dates.append(d); values.append(v); i += 1
        d += timedelta(days=1)
    return dates, values


def _fund(code, name, company="测试基金管理有限公司", ftype="混合型", share="A", **kw):
    return Quant2Fund(code=code, name=name, fund_type=ftype, company=company,
                      share_class=share, source="akshare", **kw)


def _seed_many(db, count=12, n=1100, fees=True):
    last = None
    for i in range(count):
        kw = {}
        if fees:
            kw = dict(management_fee_pct=Decimal("1.2"), custody_fee_pct=Decimal("0.2"))
            if i % 2 == 0:  # half have investor-paid fees, half missing
                kw.update(subscription_fee_pct=Decimal("1.5"),
                          redemption_fee_pct=Decimal("0.5"))
        db.add(_fund(f"{100000 + i:06d}", f"测试成长{i}号混合A", **kw))
        dates, values = _series(n=n, drift=0.0002 + i * 0.00008, phase=i)
        last = dates[-1]
        for d, v in zip(dates, values):
            db.add(Quant2FundNav(fund_code=f"{100000 + i:06d}", nav_date=d,
                                 unit_nav=Decimal(str(round(v, 6))),
                                 accumulated_nav=Decimal(str(round(v, 6))),
                                 source="akshare", quality_status="PASS"))
    db.commit()
    return last


# --- entity normalization ---
def test_entity_key_share_classes_dedupe():
    a = _fund("110011", "易方达中小盘混合A", company="易方达基金管理有限公司")
    c = _fund("110012", "易方达中小盘混合C", company="易方达基金管理有限公司", share="C")
    e = _fund("110013", "易方达中小盘混合（E类）", company="易方达基金管理有限公司", share="E")
    assert vsvc.fund_entity_key(a) == vsvc.fund_entity_key(c) == vsvc.fund_entity_key(e)
    other = _fund("000001", "华夏成长混合A", company="华夏基金管理有限公司")
    assert vsvc.fund_entity_key(other) != vsvc.fund_entity_key(a)
    same_name_diff_company = _fund("000002", "易方达中小盘混合A",
                                   company="另一家基金管理有限公司")
    assert vsvc.fund_entity_key(same_name_diff_company) != vsvc.fund_entity_key(a)
    etf = _fund("510300", "沪深300ETF", ftype="指数型-股票", share=None)
    assert vsvc.fund_entity_key(etf).endswith("沪深300ETF")  # ETF suffix kept


# --- confidence rules ---
def _cov(samples=900, completeness=0.995, stale=2, eligible=True, grade="A"):
    return {"samples": samples, "completeness": completeness, "stale_days": stale,
            "eligible": eligible, "grade": grade, "exclusion_reasons": []}


def test_confidence_caps():
    # peer entity = 1 -> at most LOW even with perfect data + validation
    out = vsvc.confidence_for(_cov(), peer_entity_count=1, factor_count_=12,
                              stability=0.95, validation_status="COMPLETED")
    assert out["level"] == "LOW" and any("独立主体=1" in c for c in out["caps"])
    # no validation evidence -> at most MEDIUM
    out = vsvc.confidence_for(_cov(), 40, 12, stability=0.95, validation_status=None)
    assert out["level"] == "MEDIUM"
    # everything strong -> HIGH
    out = vsvc.confidence_for(_cov(), 40, 12, stability=0.95,
                              validation_status="COMPLETED")
    assert out["level"] == "HIGH" and out["reasons"]
    # ineligible / short sample -> INSUFFICIENT
    assert vsvc.confidence_for(_cov(samples=100, eligible=False), 40, 12)["level"] == "INSUFFICIENT"
    assert vsvc.confidence_for(_cov(samples=300), 40, 12,
                               validation_status="COMPLETED")["level"] in ("LOW", "MEDIUM")


# --- weight scenarios ---
def test_weight_scenarios_normalized_and_category_tilt_kept():
    scenarios = vsvc.weight_scenarios()
    assert len(scenarios) == 10 + 8 + 5
    for sc in scenarios:
        assert abs(sum(sc["weights"].values()) - 100) < 0.01
        for cw in sc["category_weights"].values():
            assert abs(sum(cw.values()) - 100) < 0.01
        # bond tilt (risk_control heavier than base) preserved
        assert sc["category_weights"]["债券型"]["risk_control"] > sc["weights"]["risk_control"]


def test_spearman_known():
    assert svc._spearman([1, 2, 3, 4], [10, 20, 30, 40]) == 1.0
    assert svc._spearman([1, 2, 3, 4], [40, 30, 20, 10]) == -1.0
    assert svc._spearman([1, 2], [1, 2]) is None


# --- cost ---
def test_cost_no_double_count_and_incomplete():
    f = _fund("110011", "测试混合A", management_fee_pct=Decimal("1.5"),
              custody_fee_pct=Decimal("0.25"), subscription_fee_pct=Decimal("1.5"),
              redemption_fee_pct=Decimal("0.5"))
    out = vsvc.cost_analysis(f, gross_return=0.10)
    assert out["status"] == "COMPLETE"
    assert abs(out["net_return"] - (0.985 * 1.10 * 0.995 - 1)) < 1e-6
    # management fee change must NOT change net (already in NAV)
    f.management_fee_pct = Decimal("3.0")
    assert vsvc.cost_analysis(f, gross_return=0.10)["net_return"] == out["net_return"]
    g = _fund("110012", "测试混合C", share="C", management_fee_pct=Decimal("1.5"))
    out2 = vsvc.cost_analysis(g, gross_return=0.10)
    assert out2["status"] == "COST_DATA_INCOMPLETE" and out2["net_return"] is None
    assert out2["gross_return"] == 0.10


# --- stability + validation on synthetic universe ---
def test_stability_and_validation_v2(db_session_factory):
    with db_session_factory() as db:
        last = _seed_many(db)
        # A/C pair of fund 0: must not inflate entity count
        db.add(_fund("100099", "测试成长0号混合C", share="C",
                     management_fee_pct=Decimal("1.2"), custody_fee_pct=Decimal("0.2")))
        dates, values = _series(n=1100, drift=0.0002, phase=0)
        for d, v in zip(dates, values):
            db.add(Quant2FundNav(fund_code="100099", nav_date=d,
                                 unit_nav=Decimal(str(round(v, 6))),
                                 accumulated_nav=Decimal(str(round(v, 6))),
                                 source="akshare", quality_status="PASS"))
        db.commit()
        stab = vsvc.stability_analysis(db, as_of=last)
        assert stab["status"] in ("COMPLETED", "PARTIAL")
        assert stab["eligible_funds"] == 13 and stab["eligible_entities"] == 12
        assert len(stab["scenarios"]) == 23
        for sc in stab["scenarios"]:
            assert sc["top10_overlap"] is None or 0 <= sc["top10_overlap"] <= 1
            assert sc["top20_overlap"] is None or 0 <= sc["top20_overlap"] <= 1
        assert stab["fund_rank_intervals"]
        assert set(stab["time_windows"]) == {"1y", "2y", "3y", "5y"}
        assert "anomalies" in stab and "market_regimes" in stab

        val = vsvc.validation_v2(db, lags=(2, 3, 5), bootstrap_iterations=100)
        assert val["status"] in ("PARTIAL", "COMPLETED"), val.get("reason")
        assert val["eligible_entities"] == 12
        assert val["survivorship"]["status"] == "SURVIVORSHIP_BIAS_UNRESOLVED"
        assert set(val["lag_sensitivity"]) == {"2", "3", "5"}
        w = val["windows"][0]
        assert w["entities"] == w["funds"] <= 12  # deduped per entity
        assert "benchmarks" in w and "C_simple_return_1y" in w["benchmarks"]
        assert val["summary"]["mean_rank_ic"] is not None
        assert val["bootstrap"]["status"] == "COMPLETED"
        assert val["cost_status"] == "COST_DATA_INCOMPLETE"  # half missing fees


def test_walk_forward_no_lookahead(db_session_factory):
    with db_session_factory() as db:
        _seed_many(db)
        val1 = vsvc.validation_v2(db, lags=(2,), bootstrap_iterations=50)
        assert val1["windows"], val1.get("reason")
        first = val1["windows"][0]
        cutoff = date.fromisoformat(first["cutoff"])
        # corrupt NAV far beyond first window's forward horizon
        rows = db.query(Quant2FundNav).filter(
            Quant2FundNav.nav_date > cutoff + timedelta(days=500)).all()
        for r in rows:
            r.unit_nav = r.unit_nav * 3
            r.accumulated_nav = r.accumulated_nav * 3
        db.commit()
        val2 = vsvc.validation_v2(db, lags=(2,), bootstrap_iterations=50)
        assert val2["windows"][0]["rank_ic"] == first["rank_ic"]
        assert val2["windows"][0]["top20_forward_return"] == first["top20_forward_return"]


def test_bootstrap_reproducible():
    obs = [{"entity_key": f"E{i % 8}", "score": float(i),
            "forward_return": i * 0.001} for i in range(40)]
    a = vsvc._bootstrap_entity_ic(obs, iterations=100, seed=7)
    b = vsvc._bootstrap_entity_ic(obs, iterations=100, seed=7)
    assert a == b and a["ci_95"][0] <= a["ci_95"][1]


def test_validation_blocked_few_entities(db_session_factory):
    with db_session_factory() as db:
        _seed_many(db, count=3)
        out = vsvc.validation_v2(db)
        assert out["status"] == "BLOCKED" and out["model_weights"] == {"qlib": 0, "chronos": 0}


# --- API gates / persistence ---
def test_api_s021(client, db_session_factory, monkeypatch):
    login(client)
    for path in ("/api/v1/quant2/screener/confidence", "/api/v1/quant2/screener/stability",
                 "/api/v1/quant2/screener/validation",
                 "/api/v1/quant2/data/coverage/detail",
                 "/api/v1/quant2/data/nav-batch/progress"):
        assert client.get(path).status_code == 404, path  # QUANT2 default off
    monkeypatch.setattr(settings, "quant2_enabled", True)
    with db_session_factory() as db:
        last = _seed_many(db)
    assert client.get("/api/v1/quant2/screener/validation").json()["status"] == "NOT_RUN"
    assert client.get("/api/v1/quant2/screener/stability").json()["status"] == "NOT_RUN"
    detail = client.get("/api/v1/quant2/data/coverage/detail").json()
    assert detail["total_funds"] == 12 and detail["independent_entities"] == 12
    assert detail["grades"]["A"] + detail["grades"]["B"] >= 12
    prog = client.get("/api/v1/quant2/data/nav-batch/progress").json()
    assert "progress_pct" in prog
    # POST without CSRF -> 403
    assert client.post("/api/v1/quant2/screener/stability/run", json={}).status_code == 403
    csrf = client.cookies.get("pfm_csrf")
    headers = {"X-CSRF-Token": csrf} if csrf else {}
    r = client.post("/api/v1/quant2/screener/run",
                    json={"criteria": {}, "as_of_date": str(last + timedelta(days=1))},
                    headers=headers)
    assert r.status_code == 200 and r.json()["scored"] == 12
    rank = client.get("/api/v1/quant2/screener/rankings").json()
    item = rank["items"][0]
    assert item["confidence_detail"]["peer_entity_count"] == 12
    assert item["confidence"] in ("LOW", "MEDIUM", "HIGH")
    conf = client.get("/api/v1/quant2/screener/confidence").json()
    assert conf["total"] == 12 and sum(conf["counts"].values()) == 12
    r = client.post("/api/v1/quant2/screener/stability/run", json={}, headers=headers)
    assert r.status_code == 200 and r.json()["result"]["scenarios"]
    # GET reads persisted, does not recompute (same id)
    assert client.get("/api/v1/quant2/screener/stability").json()["id"] == r.json()["id"]
    r = client.post("/api/v1/quant2/screener/validation/run",
                    json={"lags": [2, 3, 5], "bootstrap_iterations": 50}, headers=headers)
    assert r.status_code == 200 and r.json()["result"]["summary"]["mean_rank_ic"] is not None
    assert client.get("/api/v1/quant2/screener/validation").json()["id"] == r.json()["id"]


# --- migration 0007 round-trip ---
def _alembic(db_path, *args):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}"}
    result = subprocess.run([sys.executable, "-m", "alembic", *args],
                            cwd=BACKEND, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_migration_0007_round_trip(tmp_path):
    db_path = tmp_path / "migration_s021.db"
    new_tables = {"quant2_fund_confidence_snapshots", "quant2_factor_stability_runs",
                  "quant2_validation_runs"}

    def tables():
        with sqlite3.connect(db_path) as conn:
            return {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
    _alembic(db_path, "upgrade", "head")
    assert new_tables <= tables()
    _alembic(db_path, "downgrade", "0006_quant2_screener")
    assert not (new_tables & tables())
    assert "quant2_fund_screening_results" in tables()  # old tables untouched
    _alembic(db_path, "upgrade", "head")
    assert new_tables <= tables()
