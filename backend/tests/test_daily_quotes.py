import json

from app.api import daily_quotes
from tests.conftest import login


def test_daily_import(client, tmp_path, monkeypatch):
    path = tmp_path / "daily.json"
    monkeypatch.setattr(daily_quotes, "DAILY", path)
    url = "/api/v1/daily-quotes"
    assert client.get(url).status_code == 401
    login(client)
    assert client.post(url + "/sync").status_code == 403
    headers = {"X-CSRF-Token": client.cookies.get("pfm_csrf")}

    def sync():
        return client.post(url + "/sync", headers=headers)

    assert sync().status_code == 404
    a = dict(code="000001", market="CN", share_class="A", kind="nav",
             date="2025-01-02", source="test", value="1.0345", accumulated_nav="1.22")
    c = dict(a, share_class="C")
    etf = dict(code="510000", market="CN", share_class="DEFAULT", kind="etf",
               date="2025-01-03", source="test", value="3.45", exchange="SSE", volume=120)
    path.write_text(json.dumps([a, c, etf]))
    assert sync().json() == {"imported": 3}
    assert sync().json() == {"imported": 0}
    for bad in [dict(a, value="9"), dict(a, date="2099-01-01"), dict(etf, exchange=None),
                dict(a, value="-1"), dict(a, volume=3)]:
        path.write_text(json.dumps([dict(a, date="2025-01-01"), bad]))
        assert sync().status_code == 422
        result = client.get(url).json()
        assert len(result) == 3 and result[0] == etf and a in result and c in result
