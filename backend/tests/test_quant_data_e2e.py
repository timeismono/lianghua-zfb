"""End-to-end disclosure-time paths: CSV/JSON import -> quant_data.series.

All rows are synthetic engineering fixtures, never real fund history.
"""
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from app.api import daily_quotes
from app.models import DailyQuote, Fund
from app.quant_data import adapt, series
from tests.conftest import login

START = date(2024, 1, 2)
CUTOFF = datetime(2024, 2, 20, tzinfo=timezone.utc)


def _csv(base, days=40, jump_at=None, disclose=True):
    header = "净值日期,单位净值,累计净值" + (",披露时间" if disclose else "")
    lines = [header]
    for i in range(days):
        day = START + timedelta(days=i)
        value = base * (1 + 0.001 * i)
        if jump_at is not None and i >= jump_at:
            value *= 2  # >50% single-step jump must be rejected downstream
        row = f"{day.isoformat()},{value:.6f},{value:.6f}"
        if disclose:
            row += f",{day.isoformat()}T20:00:00+08:00"
        lines.append(row)
    return "\n".join(lines)


def _make_fund(client, headers, share):
    return client.post("/api/v1/funds", headers=headers, json={
        "market": "CN", "code": "000001", "share_class": share, "name": f"Synthetic {share}",
    }).json()["id"]


def _import_csv(client, headers, fund_id, share, content):
    return client.post("/api/v1/daily-quotes/csv", headers=headers, json=dict(
        fund_id=fund_id, code="000001", share_class=share, source="fixture",
        content=content, confirm=True))


def test_csv_disclosure_time_end_to_end_share_isolation(client, db_session_factory, monkeypatch):
    login(client)
    headers = {"X-CSRF-Token": client.cookies.get("pfm_csrf")}
    ids = {}
    for share, base in (("A", 1.0), ("C", 2.0)):
        ids[share] = _make_fund(client, headers, share)
        response = _import_csv(client, headers, ids[share], share, _csv(base))
        assert response.status_code == 200 and response.json()["imported"] == 40
    # Whitespace in the operator whitelist must not silently disable a fund.
    monkeypatch.setenv("QUANT_FUNDS", f"{ids['A']}, {ids['C']}")
    monkeypatch.setenv("QUANT_SOURCES", "fixture")
    with db_session_factory() as db:
        a = series(db, ids["A"], CUTOFF, "daily")
        c = series(db, ids["C"], CUTOFF, "daily")
    assert len(a) == len(c) == 40
    assert {p["share_class"] for p in a} == {"A"} and {p["share_class"] for p in c} == {"C"}
    assert float(a[0]["unit_nav"]) == pytest.approx(1.0)
    assert float(c[0]["unit_nav"]) == pytest.approx(2.0)
    assert all(p["available_at"] and p["quality_status"] == "ok" for p in a)
    # Cutoff before the last disclosure excludes exactly that observation.
    last_disclosed = datetime.fromisoformat(a[-1]["available_at"])
    with db_session_factory() as db:
        assert len(series(db, ids["A"], last_disclosed - timedelta(seconds=1), "daily")) == 39
        with pytest.raises(ValueError):  # stale: cutoff far beyond the last NAV
            series(db, ids["A"], CUTOFF + timedelta(days=60), "daily")
        with pytest.raises(ValueError):  # naive cutoff is ambiguous, fail closed
            series(db, ids["A"], datetime(2024, 2, 20), "daily")
        with pytest.raises(ValueError):  # unknown cadence, not a KeyError leak
            series(db, ids["A"], CUTOFF, "hourly")


def test_csv_missing_disclosure_imports_but_quant_rejects(client, db_session_factory, monkeypatch):
    login(client)
    headers = {"X-CSRF-Token": client.cookies.get("pfm_csrf")}
    fund_id = _make_fund(client, headers, "A")
    assert _import_csv(client, headers, fund_id, "A", _csv(1.0, disclose=False)).status_code == 200
    monkeypatch.setenv("QUANT_FUNDS", fund_id)
    monkeypatch.setenv("QUANT_SOURCES", "fixture")
    with db_session_factory() as db:
        with pytest.raises(ValueError, match="disclosure"):
            series(db, fund_id, CUTOFF, "daily")


def test_csv_naive_or_premature_disclosure_rejected(client):
    login(client)
    headers = {"X-CSRF-Token": client.cookies.get("pfm_csrf")}
    fund_id = _make_fund(client, headers, "A")
    naive = "净值日期,单位净值,披露时间\n2024-01-02,1.0,2024-01-02T20:00:00"
    premature = "净值日期,单位净值,披露时间\n2024-01-02,1.0,2024-01-01T20:00:00+08:00"
    duplicate = _csv(1.0, days=2) + "\n" + _csv(1.0, days=1).splitlines()[1]
    for content in (naive, premature, duplicate):
        assert _import_csv(client, headers, fund_id, "A", content).status_code == 422


def test_json_disclosure_time_end_to_end(client, db_session_factory, tmp_path, monkeypatch):
    login(client)
    headers = {"X-CSRF-Token": client.cookies.get("pfm_csrf")}
    fund_id = _make_fund(client, headers, "A")
    rows = []
    for i in range(40):
        day = START + timedelta(days=i)
        rows.append(dict(market="CN", code="000001", share_class="A", kind="nav",
                         date=day.isoformat(), source="fixture", value=f"{1 + 0.001 * i:.6f}",
                         accumulated_nav=f"{1 + 0.001 * i:.6f}",
                         available_at=f"{day.isoformat()}T20:00:00+08:00"))
    path = tmp_path / "daily.json"
    monkeypatch.setattr(daily_quotes, "DAILY", path)
    path.write_text(json.dumps(rows))
    assert client.post("/api/v1/daily-quotes/sync", headers=headers).json() == {"imported": 40}
    # Duplicate identity inside one JSON batch is rejected as a whole.
    path.write_text(json.dumps(rows[:1] + rows[:1]))
    assert client.post("/api/v1/daily-quotes/sync", headers=headers).status_code == 422
    monkeypatch.setenv("QUANT_FUNDS", fund_id)
    monkeypatch.setenv("QUANT_SOURCES", "fixture")
    with db_session_factory() as db:
        points = series(db, fund_id, CUTOFF, "daily")
    assert len(points) == 40 and points[0]["available_at"].endswith("+00:00")


def test_extreme_jump_and_disorder_rejected(db_session_factory, monkeypatch):
    monkeypatch.setenv("QUANT_FUNDS", "A")
    monkeypatch.setenv("QUANT_SOURCES", "fixture")
    with db_session_factory() as db:
        db.add(Fund(id="A", market="CN", code="000001", share_class="A", name="Synthetic"))
        for i in range(40):
            day = START + timedelta(days=i)
            value = "1" if i < 20 else "2"  # +100% step
            db.add(DailyQuote(market="CN", code="000001", share_class="A", kind="nav", day=day,
                              payload=dict(market="CN", code="000001", share_class="A", kind="nav",
                                           date=day.isoformat(), source="fixture", value=value,
                                           available_at=f"{day.isoformat()}T20:00:00+08:00")))
        db.commit()
        with pytest.raises(ValueError, match="extreme"):
            series(db, "A", CUTOFF, "daily")
        rows = db.query(DailyQuote).order_by(DailyQuote.day).all()
        with pytest.raises(ValueError):  # disordered input to the adapter
            adapt(db.get(Fund, "A"), rows[::-1], CUTOFF, "daily")


def test_dividend_day_total_return_basis_not_rejected(monkeypatch):
    """Unit NAV halves on a distribution day, accumulated flat: the
    extreme-jump gate must use total return and label the basis."""
    from types import SimpleNamespace
    monkeypatch.setenv("QUANT_SOURCES", "fixture")
    fund = SimpleNamespace(id="F1", market="CN", code="000001", share_class="A")
    rows, unit, acc = [], 1.0, 1.0
    for i in range(40):
        if i == 20:
            unit *= 0.4
        elif i:
            unit *= 1.001
            acc *= 1.001
        day = START + timedelta(days=i)
        rows.append(SimpleNamespace(day=day, payload=dict(
            market="CN", code="000001", share_class="A", kind="nav",
            date=day.isoformat(), source="fixture", value=f"{unit:.6f}",
            accumulated_nav=f"{acc:.6f}",
            available_at=f"{day.isoformat()}T20:00:00+08:00")))
    points = adapt(fund, rows, CUTOFF, "daily")
    assert len(points) == 40
    assert all(p["nav_basis"] == "total_return" for p in points)
