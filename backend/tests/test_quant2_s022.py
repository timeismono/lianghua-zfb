"""S02.2 factor research tests. Fixed synthetic series only (CI logic tests;
NOT real-data acceptance). Covers registry inventory, IC/FDR/bootstrap/
quintiles/correlation/VIF/standardization/missing/regime/future-label/
availability/purge units, synthetic-DB research integration, API gates and
migration 0008 round-trip."""
import math
import os
import sqlite3
import subprocess
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from app.config import settings
from app.models import (Quant2FactorExperiment, Quant2FactorIcResult,
                        Quant2FactorRegistry, Quant2Fund, Quant2FundNav)
from app.quant2.services import factor_research_service as fr
from app.quant2.services import screener_service as svc
from tests.conftest import login
import pytest
from app.quant2.services import research_gate_service as gate

BACKEND = Path(__file__).resolve().parents[1]


def _series(n=1600, drift=0.0004, vol=0.01, start=date(2019, 1, 2), phase=0.0):
    dates, values, v, d, i = [], [], 1.0, start, 0
    while len(dates) < n:
        if d.weekday() < 5:
            v *= 1 + drift + vol * math.sin(i / 7.0 + phase)
            dates.append(d); values.append(v); i += 1
        d += timedelta(days=1)
    return dates, values


def _seed(db, count=24, n=1600):
    last = None
    for i in range(count):
        ftype = "混合型" if i < 14 else "债券型"
        kw = {}
        if i % 3 == 0:  # sparse fees on purpose
            kw = dict(management_fee_pct=Decimal("1.2"),
                      custody_fee_pct=Decimal("0.2"))
        db.add(Quant2Fund(code=f"{200000 + i:06d}", name=f"因子测试{i}号{ftype}A",
                          fund_type=ftype, company=f"公司{i % 5}基金管理有限公司",
                          share_class="A", source="akshare", **kw))
        drift = 0.0001 + i * 0.00004 if i < 14 else 0.00008 + (i - 14) * 0.00002
        dates, values = _series(n=n, drift=drift,
                                vol=0.012 if i < 14 else 0.003, phase=i)
        last = dates[-1]
        for d, v in zip(dates, values):
            db.add(Quant2FundNav(fund_code=f"{200000 + i:06d}", nav_date=d,
                                 unit_nav=Decimal(str(round(v, 6))),
                                 accumulated_nav=Decimal(str(round(v, 6))),
                                 source="akshare", quality_status="PASS"))
    db.commit()
    return last


# --- registry inventory ---
def test_registry_inventory_matches_code():
    scored = {k for specs in svc._DIM_FACTORS.values() for k, _ in specs}
    assert len(scored) == 13
    by_id = {e["factor_id"]: e for e in fr.FACTOR_REGISTRY}
    for fid in scored:
        assert by_id[fid]["implementation_status"] == "IMPLEMENTED"
        assert by_id[fid]["participates_in_scoring"] is True
    for fid in ("return_1m", "return_3m", "return_6m", "annualized_return",
                "return_since_inception", "downside_volatility", "var_95_daily",
                "positive_quarter_ratio", "drawdown_recovery_days"):
        assert by_id[fid]["implementation_status"] == "IMPLEMENTED"
        assert by_id[fid]["participates_in_scoring"] is False
    for fid in ("benchmark_correlation", "beta", "alpha", "tracking_error",
                "information_ratio", "peer_correlation", "holdings_overlap",
                "industry_concentration", "management_fee_pct",
                "subscription_fee_pct"):
        assert by_id[fid]["implementation_status"] == "NOT_COMPUTABLE"
        assert fid not in fr.RESEARCH_FACTORS
    assert len(fr.RESEARCH_FACTORS) == 22
    for e in fr.FACTOR_REGISTRY:
        for key in ("factor_id", "name", "category", "calculation_method",
                    "input_fields", "required_data", "frequency", "lookback",
                    "normalization", "applicable_types", "missing_policy",
                    "event_time", "available_at", "version",
                    "implementation_status", "direction"):
            assert e[key] not in (None, ""), (e["factor_id"], key)
        assert "ASSUMED" in e["available_at"] and "T+2" in e["available_at"]
        assert e["direction"] in (1, -1)
    assert by_id["annualized_volatility"]["direction"] == -1
    assert by_id["max_drawdown"]["direction"] == 1  # less negative is better


# --- statistics units ---
def test_ic_stats_and_fdr():
    assert fr.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == 1.0
    assert fr.pearson([1, 2, 3], [2, 4, 6]) == 1.0
    t = fr.ic_t_test([0.1, 0.12, 0.08, 0.11, 0.09, 0.1])
    assert t["t_stat"] > 0 and t["p_value"] < 0.01
    assert fr.ic_t_test([0.1])["p_value"] is None
    # BH: known example, monotonic q, None passthrough
    q = fr.bh_fdr([0.01, 0.04, 0.03, None, 0.005])
    assert q[3] is None and q[4] <= q[0] <= q[2] <= q[1] <= 1.0
    assert abs(q[4] - 0.02) < 1e-9  # 0.005*4/1
    assert fr.bh_fdr([None, None]) == [None, None]


def test_quintiles_zscore_missing():
    pairs = [(float(i), i * 0.01) for i in range(100)]
    out = fr.quintile_stats(pairs)
    assert out["monotonicity_spearman"] == 1.0
    assert out["adjacent_increases"] == "4/4" and out["q5_minus_q1"] > 0
    assert fr.quintile_stats(pairs[:10])["status"] == "INSUFFICIENT_SAMPLE"
    assert fr.zscore([5.0, 5.0]) == [0.0, 0.0]
    zs = fr.zscore([1.0, 2.0, 3.0])
    assert abs(sum(zs)) < 1e-9 and zs[0] < 0 < zs[2]
    # missing factor values are excluded, never zero-filled
    rows = [{"category": "混合型", "factors": {"sharpe": v}}
            for v in (1.0, None, 2.0, 3.0)]
    pct = fr._within_cat_percentiles(rows, "sharpe")
    assert len(pct) == 3 and id(rows[1]) not in pct


def test_correlation_vif_condition():
    # x2 = x1 (collinear), x3 independent-ish
    rows = []
    for i in range(60):
        x1 = math.sin(i / 3.0)
        rows.append([x1, x1, math.cos(i / 5.0)])
    rows = [fr.zscore([r[j] for r in rows]) for j in range(3)]
    mat = [[rows[j][i] for j in range(3)] for i in range(60)]
    vif = fr.vif_from_matrix(mat, ["a", "b", "c"])
    assert vif["a"]["status"] != "COMPLETED" or vif["a"]["vif"] > 10
    assert vif["c"]["vif"] is not None and vif["c"]["vif"] < 5
    eigs = fr.jacobi_eigenvalues([[2.0, 1.0], [1.0, 2.0]])
    assert abs(eigs[0] - 3.0) < 1e-9 and abs(eigs[1] - 1.0) < 1e-9
    assert fr._solve_linear([[2.0, 0.0], [0.0, 4.0]], [2.0, 8.0]) == [1.0, 2.0]
    assert fr._solve_linear([[1.0, 1.0], [1.0, 1.0]], [1.0, 1.0]) is None


def test_bootstrap_reproducible_and_purge():
    obs = [{"entity_key": f"E{i % 8}", "score": float(i), "label": i * 0.001}
           for i in range(80)]
    a = fr._bootstrap_score_ic(obs, iterations=100, seed=7)
    b = fr._bootstrap_score_ic(obs, iterations=100, seed=7)
    assert a == b and a["ci_95"][0] <= a["ci_95"][1]
    cutoffs = [date(2020, 6, 30), date(2020, 12, 31), date(2021, 6, 30),
               date(2021, 12, 31)]
    kept, purged = fr._purge(cutoffs, date(2022, 6, 30))
    assert kept == cutoffs[:3] and purged == [date(2021, 12, 31)]
    split = fr.split_cutoffs([date(2018 + i, 12, 31) for i in range(10)])
    assert len(split["train"]) == 6 and len(split["validation"]) == 2
    assert len(split["test"]) == 2
    assert fr.split_cutoffs(cutoffs)["status"] == "INSUFFICIENT_SAMPLE"


def test_regime_dependent_rule():
    regimes = {"by_trend": {
        "上涨": {"windows": 4, "factor_ic_12m_pooled":
                 {"sharpe": {"mean_rank_ic": 0.08}}},
        "下跌": {"windows": 3, "factor_ic_12m_pooled":
                 {"sharpe": {"mean_rank_ic": -0.04}}},
        "震荡": {"windows": 2, "factor_ic_12m_pooled":
                 {"sharpe": {"mean_rank_ic": 0.01}}}}}
    assert fr._regime_dependent(regimes, "sharpe")["dependent"] is True
    regimes["by_trend"]["下跌"]["factor_ic_12m_pooled"]["sharpe"]["mean_rank_ic"] = 0.02
    assert fr._regime_dependent(regimes, "sharpe")["dependent"] is False


# --- panel: availability, labels, leakage ---
def test_panel_availability_labels_no_leakage(db_session_factory):
    # C01: legacy panel construction hard-blocked (ASSUMED T+2 is not
    # PIT); no factor/label rows can be produced or leaked.
    with db_session_factory() as db:
        _seed(db, count=12)
        with pytest.raises(gate.ResearchGateBlocked):
            fr.build_panel(db, lag_days=2)
        with pytest.raises(gate.ResearchGateBlocked):
            fr.research_universe(db)


def test_run_factor_research_synthetic(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        with pytest.raises(gate.ResearchGateBlocked):
            fr.run_factor_research(
                db, {"bootstrap_iterations": 50, "lags": [2, 3], "seed": 1},
                created_by="test")
        assert db.query(Quant2FactorExperiment).count() == 0
        assert db.query(Quant2FactorIcResult).count() == 0


def test_research_blocked_empty_db(db_session_factory):
    with db_session_factory() as db:
        with pytest.raises(gate.ResearchGateBlocked):
            fr.run_factor_research(db, {"bootstrap_iterations": 10})
        assert db.query(Quant2FactorExperiment).count() == 0


# --- API gates ---
def test_api_factor_routes(client, db_session_factory, monkeypatch):
    login(client)
    for path in ("/api/v1/quant2/factors", "/api/v1/quant2/factors/sharpe",
                 "/api/v1/quant2/factors/sharpe/ic",
                 "/api/v1/quant2/factors/correlation",
                 "/api/v1/quant2/factors/validation",
                 "/api/v1/quant2/factors/experiments"):
        assert client.get(path).status_code == 404, path  # QUANT2 default off
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quality_operator_usernames", "owner")
    with db_session_factory() as db:
        _seed(db, count=16)
    # C01: legacy IC/correlation/validation archive-only, registry browse ok.
    assert client.get("/api/v1/quant2/factors/correlation").json()["status"] == "BLOCKED"
    listing = client.get("/api/v1/quant2/factors").json()
    assert len(listing["items"]) == len(fr.FACTOR_REGISTRY)
    assert listing["gate"]["gate_status"] == "BLOCKED"
    assert client.get("/api/v1/quant2/factors/nope").status_code == 404
    assert client.post("/api/v1/quant2/factors/research/run",
                       json={}).status_code == 403  # CSRF
    csrf = client.cookies.get("pfm_csrf")
    headers = {"X-CSRF-Token": csrf} if csrf else {}
    for path in ("/api/v1/quant2/factors/research/run",
                 "/api/v1/quant2/factors/ablation/run",
                 "/api/v1/quant2/factors/experiments"):
        r = client.post(path, json={"bootstrap_iterations": 30, "lags": [2]},
                        headers=headers)
        assert r.status_code == 403, (path, r.text)
        assert "FORMAL_RESEARCH_BLOCKED" in r.text
    assert client.get("/api/v1/quant2/factors/sharpe/ic").json()["items"] == []
    assert client.get("/api/v1/quant2/factors/validation").json()["status"] == "BLOCKED"
    assert client.get("/api/v1/quant2/factors/experiments").json()["items"] == []
    assert client.get("/api/v1/quant2/factors/experiments/nope").status_code == 404


# --- migration 0008 round-trip ---
def _alembic(db_path, *args):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}"}
    result = subprocess.run([sys.executable, "-m", "alembic", *args],
                            cwd=BACKEND, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_migration_0008_round_trip(tmp_path):
    db_path = tmp_path / "migration_s022.db"
    new_tables = {"quant2_factor_registry", "quant2_factor_ic_results",
                  "quant2_factor_correlation_runs", "quant2_factor_ablation_runs",
                  "quant2_factor_experiments"}

    def tables():
        with sqlite3.connect(db_path) as conn:
            return {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
    _alembic(db_path, "upgrade", "head")
    assert new_tables <= tables()
    _alembic(db_path, "downgrade", "0007_quant2_s021")
    assert not (new_tables & tables())
    assert "quant2_validation_runs" in tables()  # old tables untouched
    _alembic(db_path, "upgrade", "head")
    assert new_tables <= tables()
