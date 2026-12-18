from sqlalchemy import select

from app.models import UserSession
from app.security import digest_secret
from tests.conftest import login


def csrf(client):
    return {"X-CSRF-Token": client.cookies.get("pfm_csrf")}


def test_health_and_readiness(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"status": "ready"}


def test_login_me_and_logout_revokes_session(client):
    login(client)
    assert client.get("/api/v1/auth/me").status_code == 200
    response = client.post("/api/v1/auth/logout", headers=csrf(client))
    assert response.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401


def test_invalid_login_is_rejected(client):
    response = client.post("/api/v1/auth/login", json={"username": "owner", "password": "wrong"})
    assert response.status_code == 401
    assert "pfm_session" not in client.cookies


def test_mutation_requires_csrf(client):
    login(client)
    response = client.post("/api/v1/accounts", json={"platform": "manual", "account_label": "Main"})
    assert response.status_code == 403


def test_account_create_and_list(client):
    login(client)
    response = client.post("/api/v1/accounts", headers=csrf(client), json={
        "platform": "manual", "account_label": "Personal account", "currency": "cny"
    })
    assert response.status_code == 201
    assert response.json()["currency"] == "CNY"
    assert len(client.get("/api/v1/accounts").json()) == 1


def test_account_is_scoped_to_owner(client, other_account_id):
    login(client)
    response = client.post("/api/v1/accounts", headers=csrf(client), json={
        "platform": "manual", "account_label": "My account"
    })
    account_id = response.json()["id"]
    # A real account belonging to a different user must be invisible to this session.
    forbidden = client.patch(f"/api/v1/accounts/{other_account_id}", headers=csrf(client),
                             json={"platform": "manual", "account_label": "tamper"})
    assert forbidden.status_code == 404
    assert client.delete(f"/api/v1/accounts/{account_id}", headers=csrf(client)).status_code == 204


def test_fund_share_classes_are_distinct_and_duplicate_is_rejected(client):
    login(client)
    payload = {"market": "CN", "code": "000001", "share_class": "A", "name": "Test Fund A"}
    a = client.post("/api/v1/funds", headers=csrf(client), json=payload)
    assert a.status_code == 201
    c = client.post("/api/v1/funds", headers=csrf(client), json={**payload, "share_class": "C", "name": "Test Fund C"})
    assert c.status_code == 201
    duplicate = client.post("/api/v1/funds", headers=csrf(client), json=payload)
    assert duplicate.status_code == 409
    assert len(client.get("/api/v1/funds").json()) == 2


def test_no_trade_submission_routes_are_exposed(client):
    paths = set(client.get("/openapi.json").json()["paths"])
    assert not any(any(term in path.lower() for term in ("trade", "order", "redeem", "subscribe", "payment")) for path in paths)


def test_session_cookie_is_http_only_and_csrf_cookie_is_readable(client):
    response = login(client)
    cookies = response.headers.get_list("set-cookie")
    session_cookie = next(value for value in cookies if value.startswith("pfm_session="))
    csrf_cookie = next(value for value in cookies if value.startswith("pfm_csrf="))
    assert "httponly" in session_cookie.lower()
    assert "httponly" not in csrf_cookie.lower()
    assert "samesite=strict" in session_cookie.lower()


FUNDS = "/api/v1/funds"
FUND_A = {"market": "CN", "code": "000001", "share_class": "A", "name": "Fund A"}


def create_test_fund(client, share_class="A"):
    payload = {**FUND_A, "share_class": share_class, "name": f"Fund {share_class}"}
    response = client.post(FUNDS, headers=csrf(client), json=payload)
    assert response.status_code == 201
    return response.json()


def test_fund_update_persists_and_delete_preserves_other_share_class(client):
    login(client)
    a = create_test_fund(client)
    c = create_test_fund(client, "C")
    path = f"{FUNDS}/{a['id']}"
    changes = {**FUND_A, "name": "Updated A", "fund_type": "index", "currency": "USD"}
    response = client.put(path, headers=csrf(client), json=changes)
    assert response.status_code == 200
    expected = {**a, **changes}
    assert response.json() == expected
    assert client.get(FUNDS).json() == [expected, c]

    assert client.delete(path, headers=csrf(client)).status_code == 204
    assert client.get(FUNDS).json() == [c]


def test_fund_update_rejects_duplicate_identity_and_rolls_back(client):
    login(client)
    a = create_test_fund(client)
    c = create_test_fund(client, "C")
    path = f"{FUNDS}/{c['id']}"
    duplicate = {**FUND_A, "share_class": "a", "name": "Conflicting fund"}
    assert client.put(path, headers=csrf(client), json=duplicate).status_code == 409
    assert client.get(FUNDS).json() == [a, c]


def test_missing_fund_update_and_delete_return_404(client):
    login(client)
    path = f"{FUNDS}/00000000-0000-0000-0000-000000000000"
    assert client.put(path, headers=csrf(client), json=FUND_A).status_code == 404
    assert client.delete(path, headers=csrf(client)).status_code == 404


def test_fund_update_and_delete_require_csrf(client):
    login(client)
    fund = create_test_fund(client)
    path = f"{FUNDS}/{fund['id']}"
    assert client.put(path, json={**FUND_A, "name": "Unauthorized"}).status_code == 403
    assert client.delete(path).status_code == 403
    assert client.get(FUNDS).json() == [fund]


def test_fund_update_and_delete_require_login(client):
    path = f"{FUNDS}/00000000-0000-0000-0000-000000000000"
    assert client.put(path, json=FUND_A).status_code == 401
    assert client.delete(path).status_code == 401
