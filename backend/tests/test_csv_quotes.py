from tests.conftest import login

URL = "/api/v1/daily-quotes/csv"
HISTORY = "/api/v1/daily-quotes"


def setup_import(client):
    login(client)
    headers = {"X-CSRF-Token": client.cookies.get("pfm_csrf")}
    fund = client.post("/api/v1/funds", headers=headers, json={
        "market": "CN", "code": "000001", "share_class": "A", "name": "Test"
    }).json()
    data = dict(fund_id=fund["id"], code="000001", share_class="A", source="test",
                content="\ufeff净值日期,单位净值,日增长率\r\n2025-01-02,1.234,0.12%")
    return headers, data


def test_csv_preview_and_commit(client):
    assert client.post(URL, json={}).status_code == 401
    headers, data = setup_import(client)
    assert client.post(URL, json=data).status_code == 403
    assert client.post(URL, headers=headers, json=data).json()["new"] == 1
    assert client.get(HISTORY).json() == []
    assert client.post(URL, headers=headers, json=dict(data, confirm=True)).json()["imported"] == 1
    assert client.get(HISTORY).json()[0]["change_pct"] == "0.12"
    data["content"] = data["content"].replace("1.234", "1.2340")
    assert client.post(URL, headers=headers, json=data).json()["new"] == 0
    data.update(exchange="SSE", content="日期,收盘\n2025-01-02,2.34", confirm=True)
    assert client.post(URL, headers=headers, json=data).json()["imported"] == 1
    assert len(client.get(HISTORY).json()) == 2


def test_csv_fails_closed(client):
    headers, data = setup_import(client)
    data["confirm"] = True
    assert client.post(URL, headers=headers, json=dict(data, share_class="C")).status_code == 409
    for bad in ["净值日期,单位净值,代码\n2025-01-01,1,000002",
                "净值日期,单位净值,份额类别\n2025-01-01,1,C",
                "净值日期,单位净值\n2025-01-01,-1", "净值日期,单位净值\n2025-01-01,1\n2025-01-01,2"]:
        assert client.post(URL, headers=headers, json=dict(data, content=bad)).status_code == 422
    assert client.get(HISTORY).json() == []
    assert client.post(URL, headers=headers, json=data).status_code == 200
    data["content"] = "净值日期,单位净值\n2025-01-03,2\n2025-01-02,3"
    assert client.post(URL, headers=headers, json=data).status_code == 409
    assert len(client.get(HISTORY).json()) == 1
