from app.models import DailyQuote
from tests.conftest import login
from datetime import date

URL = "/api/v1/portfolio"
LOTS = URL + "/entries"


def setup(client):
    login(client)
    h = {"X-CSRF-Token": client.cookies.get("pfm_csrf")}
    a = client.post("/api/v1/accounts", headers=h, json={"platform":"manual","account_label":"A"}).json()
    f = client.post("/api/v1/funds", headers=h, json={
        "market":"CN","code":"000001","name":"Test","share_class":"A"
    }).json()
    lot = dict(account_id=a["id"], fund_id=f["id"], kind="nav", date="2025-01-02",
               shares="10", cost="9.50", recurring=True)
    return h, lot


def test_value_and_missing_quote(client, db_session_factory):
    h, lot = setup(client)
    assert client.post(LOTS, json=lot, headers=h).status_code == 201
    assert client.get(URL).json()["totals"]["value"] is None
    with db_session_factory() as db:
        for kind, share, price in [("nav","A","1.2455"),("etf","A","9"),("nav","C","5")]:
            db.add(DailyQuote(market="CN", code="000001", share_class=share, kind=kind,
                              day=date(2025,1,3), payload={"value":price}))
        db.commit()
    result = client.get(URL).json()
    assert result["totals"] == {"value":"12.46","cost":"9.50","profit":"2.96"}
    assert result["entries"][0]["recurring"] and result["entries"][0]["profit"] == "2.96"
    assert client.post(LOTS, json=dict(lot, cost="10", recurring=False), headers=h).status_code == 201
    result = client.get(URL).json()
    assert result["positions"][0]["average"] == "0.975000"
    assert result["totals"]["profit"] == "5.41"
    client.post(LOTS, json=dict(lot, date="2025-01-04"), headers=h)
    assert client.get(URL).json()["totals"]["profit"] is None


def test_ownership_and_references(client, other_account_id):
    assert client.get(URL).status_code == 401
    h, lot = setup(client)
    assert client.post(LOTS, json=lot).status_code == 403
    assert client.post(LOTS, json=dict(lot,account_id=other_account_id),headers=h).status_code == 404
    for invalid in [dict(cost="0"),dict(shares="-1"),dict(date="2099-01-01")]:
        assert client.post(LOTS, json={**lot, **invalid}, headers=h).status_code == 422
    entry = client.post(LOTS, json=lot, headers=h).json()["id"]
    fund = "/api/v1/funds/" + lot["fund_id"]
    assert client.delete(fund,headers=h).status_code == 409
    assert client.put(fund,headers=h,json={"market":"CN","code":"000002","name":"XY"}).status_code == 409
    assert client.delete("/api/v1/accounts/"+lot["account_id"],headers=h).status_code == 409
    assert client.delete(LOTS+"/"+entry).status_code == 403
    assert client.delete(LOTS+"/"+entry,headers=h).status_code == 204
    assert client.get(URL).json()["entries"] == []


def test_inactive_account_keeps_existing_holdings(client):
    headers, lot = setup(client)
    assert client.post(LOTS, json=lot, headers=headers).status_code == 201
    url = "/api/v1/accounts/" + lot["account_id"]
    data = dict(platform="manual", account_label="Retired", status="inactive")
    assert client.patch(url, json=data, headers=headers).status_code == 200
    assert client.post(LOTS, json=lot, headers=headers).status_code == 409
    assert client.get(URL).json()["totals"]["cost"] == "9.50"
    assert client.patch(url, json={**data, "currency": "USD"}, headers=headers).status_code == 409
    assert client.patch(url, json={**data, "currency": "xx "}, headers=headers).status_code == 422


def test_second_user_cannot_read_or_delete_holdings(client):
    headers, lot = setup(client)
    entry_id = client.post(LOTS, json=lot, headers=headers).json()["id"]
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.post("/api/v1/auth/login", json={
        "username": "other", "password": "OtherPassword!2026"
    }).status_code == 200
    other = {"X-CSRF-Token": client.cookies.get("pfm_csrf")}
    assert client.get(URL).json()["entries"] == []
    assert client.delete(f"{LOTS}/{entry_id}", headers=other).status_code == 404
    assert client.post(LOTS, json=lot, headers=other).status_code == 404
