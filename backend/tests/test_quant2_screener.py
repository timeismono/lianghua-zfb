"""S02 screener tests. CI-safe fixed synthetic series (labelled as such);
real-data acceptance recorded separately in S02 report."""
import math
from datetime import date, timedelta
from decimal import Decimal
import pytest
from app.config import settings
from app.models import Quant2Fund, Quant2FundNav
from app.quant2.services import screener_service as svc
from tests.conftest import login


def _series(n=800, drift=0.0004, vol=0.01, start=date(2022, 1, 3)):
    dates, values, v = [], [], 1.0
    d = start
    i = 0
    while len(dates) < n:
        if d.weekday() < 5:
            v *= 1 + drift + vol * math.sin(i / 7.0)
            dates.append(d); values.append(v); i += 1
        d += timedelta(days=1)
    return dates, values


def _fund(code="110011", ftype="混合型", share="A", **kw):
    return Quant2Fund(code=code, name=f"测试基金{share or ''}", fund_type=ftype,
                      company="测试公司", share_class=share, source="akshare", **kw)


def test_classification_and_unknown():
    assert svc.classify(_fund(ftype="股票型"))[0] == "股票型"
    assert svc.classify(_fund(ftype="债券型-长债"))[0] == "债券型"
    assert svc.classify(_fund(ftype="货币型"))[0] == "货币型"
    assert svc.classify(_fund(ftype="QDII-混合"))[0] == "QDII"
    assert svc.classify(_fund(ftype=None))[0] == "UNKNOWN"


def test_factors_known_values():
    dates, values = _series()
    f = svc.compute_factors(dates, values, _fund(management_fee_pct=Decimal("1.5"),
                                                 custody_fee_pct=Decimal("0.25")))
    assert f["samples"] == 799
    assert f["annualized_return"] > 0 and f["annualized_volatility"] > 0
    assert f["max_drawdown"] <= 0 and f["sharpe"] is not None
    assert f["annual_fee_pct"] == 1.75
    assert f["beta"] is None and "NOT_COMPUTABLE" in f["market_linkage_note"]
    # flat series: zero vol, zero drawdown
    flat = svc.compute_factors(dates, [1.0] * len(dates))
    assert flat["annualized_volatility"] == 0 and flat["max_drawdown"] == 0


def test_total_return_basis_and_dividend():
    rows = [Quant2FundNav(fund_code="000001", nav_date=date(2026, 1, d),
                          unit_nav=Decimal("1.0"), accumulated_nav=Decimal(str(1 + d / 100)),
                          source="akshare") for d in range(1, 20)]
    dates, values, basis = svc.total_return_series(rows)
    assert basis == "accumulated_nav_total_return" and values[-1] > values[0]
    rows[3].accumulated_nav = None
    _, _, basis2 = svc.total_return_series(rows)
    assert basis2.startswith("WARNING")


def test_coverage_gates():
    as_of = date(2026, 12, 16)
    cov = svc.coverage(_fund(), 0, None, None, False, 0, as_of)
    # C01: coverage grade is diagnostic only, never formal eligibility.
    assert cov["grade"] == "D" and not cov["eligible"]
    assert cov["formal_research_eligible"] is False
    assert any("INSUFFICIENT_DATA" in r for r in cov["exclusion_reasons"])
    cov2 = svc.coverage(_fund(), 800, date(2023, 10, 2), date(2026, 12, 15), True, 0, as_of)
    assert cov2["legacy_coverage_eligible"] and not cov2["eligible"]
    assert cov2["grade"] in ("A", "B")
    stale = svc.coverage(_fund(), 800, date(2022, 10, 2), date(2026, 1, 1), True, 0, as_of)
    assert not stale["legacy_coverage_eligible"] and not stale["eligible"]


def test_scoring_peer_percentile_and_missing_factor():
    items = []
    for i, drift in enumerate((0.001, 0.0005, 0.0, -0.0005)):
        dates, values = _series(drift=drift)
        items.append({"category": "混合型",
                      "factors": svc.compute_factors(dates, values)})  # no fees -> cost missing
    svc.score_peers(items, svc.DEFAULT_WEIGHTS)
    scores = [i["composite_score"] for i in items]
    assert scores[0] > scores[-1] and all(0 <= s <= 100 for s in scores)
    assert items[0]["category_rank"] == 1
    assert "cost" not in items[0]["weights_used"]  # renormalized, not zero-filled


def _seed(db, code, ftype="混合型", share="A", n=800, drift=0.0004):
    db.add(_fund(code, ftype, share, management_fee_pct=Decimal("1.2"),
                 custody_fee_pct=Decimal("0.2")))
    dates, values = _series(n=n, drift=drift, start=date(2023, 6, 1))
    # shift so latest NAV is recent relative to a fixed as_of in tests
    for d, v in zip(dates, values):
        db.add(Quant2FundNav(fund_code=code, nav_date=d, unit_nav=Decimal(str(round(v, 6))),
                             accumulated_nav=Decimal(str(round(v, 6))), source="akshare",
                             quality_status="PASS"))
    db.commit()
    return dates[-1]


def test_run_screening_and_exclusions(db_session_factory):
    # C01 expected change: formal screening hard-blocked at service
    # layer; no run/result/snapshot persisted (DB checked).
    from app.quant2.services import research_gate_service as gate
    from app.models import Quant2FundScreeningResult, Quant2ScreeningRun
    with db_session_factory() as db:
        last = _seed(db, "110011", drift=0.0006)
        _seed(db, "000001", drift=0.0001)
        db.add(_fund("999999"))  # archive only, no NAV
        db.commit()
        for _ in range(2):  # rerun/replay also blocked, reproducible
            with pytest.raises(gate.ResearchGateBlocked):
                svc.run_screening(db, {}, as_of=last + timedelta(days=1))
        assert db.query(Quant2ScreeningRun).count() == 0
        assert db.query(Quant2FundScreeningResult).count() == 0


def test_validation_blocked_with_few_funds(db_session_factory):
    from app.quant2.services import research_gate_service as gate
    with db_session_factory() as db:
        _seed(db, "110011")
        with pytest.raises(gate.ResearchGateBlocked) as exc:
            svc.walk_forward_validation(db)
        assert exc.value.gate["gate_status"] == "BLOCKED"


def test_api_disabled_and_enabled(client, db_session_factory, monkeypatch):
    login(client)
    assert client.get("/api/v1/quant2/screener/status").status_code == 404
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quality_operator_usernames", "owner")
    with db_session_factory() as db:
        last = _seed(db, "110011", drift=0.0006)
        _seed(db, "000001", drift=0.0001)
    r = client.get("/api/v1/quant2/screener/coverage")
    assert r.status_code == 200 and r.json()["total_funds"] == 2
    assert r.json()["eligible_for_scoring"] == 0  # C01 formal gate
    csrf = client.cookies.get("pfm_csrf")
    headers = {"X-CSRF-Token": csrf} if csrf else {}
    r = client.post("/api/v1/quant2/screener/run",
                    json={"criteria": {}, "as_of_date": str(last + timedelta(days=1))},
                    headers=headers)
    assert r.status_code == 403 and "FORMAL_RESEARCH_BLOCKED" in r.text
    rank = client.get("/api/v1/quant2/screener/rankings").json()
    assert rank["total"] == 0 and rank["items"] == []
    assert rank["archive_status"] == "LEGACY_UNVERIFIED"
    ana = client.get("/api/v1/quant2/screener/funds/110011/analysis").json()
    assert ana["factors"] is None and ana["nav_curve"]
    assert "research_report" not in ana or ana["research_report"] is None or \
        "LEGACY_UNVERIFIED" in str(ana.get("research_report"))
