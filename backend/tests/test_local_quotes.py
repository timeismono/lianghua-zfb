import json

from app.api import local_quotes
from tests.conftest import login


def test_snapshot(client, tmp_path, monkeypatch):
    path = tmp_path / "latest.json"
    monkeypatch.setattr(local_quotes, "SNAPSHOT", path)
    url = "/api/v1/local-quotes"
    assert client.get(url).status_code == 401
    login(client)
    assert client.get(url).json() == []
    base = dict(code="000001", market="CN", share_class="A", source="test")
    nav = dict(base, kind="nav", nav="1.0123", nav_date="2025-01-01")
    trade = dict(base, code="510000", kind="etf", exchange="SSE",
                 traded_at="2025-01-02T09:31:00+08:00", price="2.123")
    rows = [nav, dict(nav, share_class="C"), trade]
    path.write_text(json.dumps(rows))
    result = client.get(url)
    assert result.json() == rows
    assert result.headers["cache-control"] == "no-store"
    for invalid in [[nav, nav], [dict(nav, nav_date="2099-01-01")],
                    [dict(trade, price="-1")], [dict(trade, traded_at="2025-01-02T09:31:00")]]:
        path.write_text(json.dumps(invalid))
        assert client.get(url).status_code == 503
    path.write_text("{")
    assert client.get(url).status_code == 503
