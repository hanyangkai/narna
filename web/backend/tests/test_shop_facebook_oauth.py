"""Mock Facebook Login: code → token → Page list → choose → connect_page."""

from urllib.parse import parse_qs, urlparse

from app.shop.models import ShopPage
from app.shop.security import decrypt


def test_mock_facebook_login_connects_the_chosen_page(client, owner, graph, db):
    created = client.post("/v1/shop/shops", json={"name": "Shop OAuth"}, headers=owner["headers"])
    shop_id = created.json()["shop"]["id"]
    headers = owner["headers"]

    started = client.post(f"/v1/shop/shops/{shop_id}/facebook/oauth/login", headers=headers)
    assert started.status_code == 200, started.text
    authorize = started.json()["authorize_url"]
    assert authorize.startswith("/v1/shop/facebook/oauth/callback?")

    callback = client.get(authorize, follow_redirects=False)
    assert callback.status_code == 302, callback.text
    location = callback.headers["location"]
    assert location.startswith("https://narna.org/social-business?")
    pick = parse_qs(urlparse(location).query)["fb_pick"][0]

    listed = client.get(f"/v1/shop/shops/{shop_id}/facebook/oauth/pages", params={"pick": pick}, headers=headers)
    assert listed.status_code == 200, listed.text
    pages = listed.json()["pages"]
    assert [page["name"] for page in pages] == ["Page Cửa hàng Một", "Page Cửa hàng Hai"]
    assert all("access_token" not in page for page in pages)

    chosen = client.post(
        f"/v1/shop/shops/{shop_id}/facebook/oauth/pages",
        params={"pick": pick},
        json={"page_id": "222222222222222"},
        headers=headers,
    )
    assert chosen.status_code == 200, chosen.text
    body = chosen.json()["page"]
    assert body["page_id"] == "222222222222222"
    assert body["status"] == "connected"
    assert body["token_last4"] == "2222"
    assert "access_token" not in body

    row = db.query(ShopPage).filter(ShopPage.shop_id == shop_id).one()
    assert decrypt(row.token_enc) == "mock-page-token-2222"
    assert graph.of("get_page")[-1]["page_id"] == "222222222222222"
    assert graph.of("subscribe_page")[-1]["page_id"] == "222222222222222"

    # Free allows only 1 Page for *new* connections (existing Pages stay grandfathered).
    from app.shop.models import Shop as ShopModel

    s = db.get(ShopModel, shop_id)
    s.plan, s.plan_expires_at, s.is_trial = "free", None, False
    db.commit()
    blocked = client.post(
        f"/v1/shop/shops/{shop_id}/facebook/oauth/pages",
        params={"pick": pick},
        json={"page_id": "111111111111111"},
        headers=headers,
    )
    assert blocked.status_code == 402 and blocked.json()["code"] == "plan_limit"
    assert db.query(ShopPage).filter(ShopPage.shop_id == shop_id, ShopPage.status == "connected").count() == 1
    # Same OAuth pick can still connect the remaining Page after upgrading to Pro.
    s.plan = "pro"
    db.commit()
    again = client.post(
        f"/v1/shop/shops/{shop_id}/facebook/oauth/pages",
        params={"pick": pick},
        json={"page_id": "111111111111111"},
        headers=headers,
    )
    assert again.status_code == 200, again.text
    assert db.query(ShopPage).filter(ShopPage.shop_id == shop_id, ShopPage.status == "connected").count() == 2
    spent = client.get(f"/v1/shop/shops/{shop_id}/facebook/oauth/pages", params={"pick": pick}, headers=headers)
    assert spent.status_code == 400


def test_page_picker_says_which_pages_are_connected_expired_or_taken(client, owner, graph, db):
    headers = owner["headers"]

    def login(shop_id):
        started = client.post(f"/v1/shop/shops/{shop_id}/facebook/oauth/login", headers=headers).json()
        location = client.get(started["authorize_url"], follow_redirects=False).headers["location"]
        return {"pick": parse_qs(urlparse(location).query)["fb_pick"][0]}

    def states(shop_id):
        url = f"/v1/shop/shops/{shop_id}/facebook/oauth/pages"
        return [p["state"] for p in client.get(url, params=login(shop_id), headers=headers).json()["pages"]]

    first = client.post("/v1/shop/shops", json={"name": "Shop A"}, headers=headers).json()["shop"]["id"]
    assert states(first) == ["new", "new"]
    done = client.post(f"/v1/shop/shops/{first}/facebook/oauth/pages", params=login(first),
                       json={"page_id": "111111111111111"}, headers=headers)
    assert done.status_code == 200, done.text
    assert states(first) == ["connected", "new"]

    row = db.query(ShopPage).filter(ShopPage.shop_id == first).one()
    for status, shown in (("needs_reauth", "reconnect"), ("disabled", "new")):
        row.status = status
        db.commit()
        assert states(first) == [shown, "new"]

    row.shop_id = first + 1000
    db.commit()
    assert states(first) == ["taken", "new"]


def test_live_facebook_login_asks_only_for_the_existing_permissions(client, owner, monkeypatch):
    from app.shop.channels.facebook import FacebookAdapter

    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.setenv("NANA_FB_APP_ID", "1234567890")
    monkeypatch.setenv("NANA_FB_APP_SECRET", "test-app-secret")
    monkeypatch.setenv("NANA_SHOP_SECRET_KEY", "unit-test-secret-key")
    monkeypatch.setenv("NANA_SHOP_API_URL", "https://api.example.test")
    created = client.post("/v1/shop/shops", json={"name": "Shop live"}, headers=owner["headers"])
    shop_id = created.json()["shop"]["id"]
    started = client.post(f"/v1/shop/shops/{shop_id}/facebook/oauth/login", headers=owner["headers"])
    assert started.status_code == 200, started.text
    url = started.json()["authorize_url"]
    assert url.startswith("https://www.facebook.com/")
    assert "/dialog/oauth?" in url
    query = parse_qs(urlparse(url).query)
    assert query["client_id"] == ["1234567890"]
    assert query["scope"] == [",".join(FacebookAdapter.permissions)]
    assert query["auth_type"] == ["rerequest"]
    assert query["enable_profile_selector"] == ["true"]
    assert "email" not in query["scope"][0]
    assert "pages_manage_posts" in query["scope"][0]


def test_facebook_login_scope_matches_the_existing_page_permissions():
    from app.shop.channels.facebook import FacebookAdapter
    from app.shop.services.facebook.oauth import PERMISSIONS

    assert PERMISSIONS == FacebookAdapter.permissions
    assert "pages_messaging" in PERMISSIONS
    assert "pages_manage_posts" in PERMISSIONS
    assert len(PERMISSIONS) == 6


def test_live_login_without_an_app_id_says_so_without_server_details(client, owner, monkeypatch):
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.setenv("NANA_SHOP_SECRET_KEY", "unit-test-secret-key")
    monkeypatch.delenv("NANA_FB_APP_ID", raising=False)
    created = client.post("/v1/shop/shops", json={"name": "Shop chưa có app"}, headers=owner["headers"])
    shop_id = created.json()["shop"]["id"]
    started = client.post(f"/v1/shop/shops/{shop_id}/facebook/oauth/login", headers=owner["headers"])
    assert started.status_code == 503
    assert "NANA_FB" not in started.text


def test_oauth_callback_surfaces_denied_reason(client):
    r = client.get(
        "/v1/shop/facebook/oauth/callback",
        params={"error": "access_denied", "error_reason": "user_denied", "state": "x"},
        follow_redirects=False,
    )
    assert r.status_code == 302
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["fb_oauth"] == ["error"]
    assert q["reason"] == ["denied"]


def test_oauth_callback_surfaces_missing_code_reason(client):
    r = client.get("/v1/shop/facebook/oauth/callback", params={"state": "abc"}, follow_redirects=False)
    assert r.status_code == 302
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["reason"] == ["missing_code"]


def test_oauth_callback_surfaces_bad_state_reason(client, owner):
    created = client.post("/v1/shop/shops", json={"name": "Shop state"}, headers=owner["headers"])
    assert created.status_code == 200
    r = client.get(
        "/v1/shop/facebook/oauth/callback",
        params={"code": "mock-facebook-code", "state": "not-a-real-state"},
        follow_redirects=False,
    )
    assert r.status_code == 302
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["fb_oauth"] == ["error"]
    assert q["reason"] == ["bad_state"]


def test_oauth_callback_surfaces_no_pages_from_live_graph(client, owner, monkeypatch):
    from app.shop.services.facebook import oauth as facebook_oauth

    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.setenv("NANA_FB_APP_ID", "123")
    monkeypatch.setenv("NANA_FB_APP_SECRET", "secret")
    monkeypatch.setenv("NANA_SHOP_SECRET_KEY", "unit-test-secret-key")

    created = client.post("/v1/shop/shops", json={"name": "Shop empty pages"}, headers=owner["headers"])
    shop_id = created.json()["shop"]["id"]
    started = client.post(f"/v1/shop/shops/{shop_id}/facebook/oauth/login", headers=owner["headers"])
    state = parse_qs(urlparse(started.json()["authorize_url"]).query)["state"][0]

    calls = {"n": 0}

    def fake_graph(path, token, query, *, stage):
        calls["n"] += 1
        if path == "oauth/access_token":
            return {"access_token": "user-token"}
        if path == "me/accounts":
            return {"data": []}
        if path == "debug_token":
            return {"data": {"granular_scopes": []}}
        raise AssertionError(path)

    monkeypatch.setattr(facebook_oauth, "_graph_get", fake_graph)
    r = client.get(
        "/v1/shop/facebook/oauth/callback",
        params={"code": "real-code", "state": state},
        follow_redirects=False,
    )
    assert r.status_code == 302
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["reason"] == ["no_pages"]
    assert calls["n"] >= 2


def test_oauth_paginates_me_accounts(monkeypatch):
    from app.shop.services.facebook import oauth as facebook_oauth

    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.setenv("NANA_FB_GRAPH_VERSION", "v21.0")

    pages = {
        1: {
            "data": [{"id": "1", "name": "One", "access_token": "t1"}],
            "paging": {"next": "https://graph.facebook.com/v21.0/me/accounts?after=c1&limit=100"},
        },
        2: {
            "data": [{"id": "2", "name": "Two", "access_token": "t2"}],
            "paging": {},
        },
    }
    seen = []

    def fake_graph(path, token, query, *, stage):
        seen.append((path, query.get("after")))
        if query.get("after") == "c1":
            return pages[2]
        return pages[1]

    monkeypatch.setattr(facebook_oauth, "_graph_get", fake_graph)
    listed, bare = facebook_oauth._list_managed_pages("user")
    assert bare == 0
    assert [p["page_id"] for p in listed] == ["1", "2"]
    assert len(seen) == 2


def test_oauth_recovers_business_portfolio_page_via_granular_scopes(monkeypatch):
    """Production root cause: /me/accounts empty, Login dialog selected Page in granular_scopes."""
    from app.shop.services.facebook import oauth as facebook_oauth

    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.setenv("NANA_FB_APP_ID", "1234567890")
    monkeypatch.setenv("NANA_FB_APP_SECRET", "test-app-secret")
    monkeypatch.setenv("NANA_SHOP_SECRET_KEY", "unit-test-secret-key")

    page_id = "1425226490677560"
    calls = []

    def fake_graph(path, token, query, *, stage):
        calls.append((stage, path))
        if path == "oauth/access_token":
            return {"access_token": "long-lived-user-token"}
        if path == "me/accounts":
            return {"data": []}
        if path == "debug_token":
            assert "access_token" in query and "|" in query["access_token"]
            assert "test-app-secret" not in str(token)
            return {
                "data": {
                    "granular_scopes": [
                        {"scope": "pages_show_list", "target_ids": [page_id]},
                        {"scope": "pages_messaging", "target_ids": [page_id]},
                    ]
                }
            }
        if path == page_id:
            return {"id": page_id, "name": "Nana AI", "access_token": "page-token-nana"}
        raise AssertionError(path)

    monkeypatch.setattr(facebook_oauth, "_graph_get", fake_graph)
    pages = facebook_oauth._pages_for_code("auth-code")
    assert pages == [{"page_id": page_id, "name": "Nana AI", "access_token": "page-token-nana"}]
    assert ("debug_token", "debug_token") in calls
    assert ("page_token", page_id) in calls
    assert "test-app-secret" not in str(pages)


def test_token_exchange_failure_maps_reason_without_leaking_secret(monkeypatch):
    from app.shop.http import HttpError
    from app.shop.services.facebook import oauth as facebook_oauth
    from app.shop.services.facebook.oauth import FacebookOAuthError

    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.setenv("NANA_FB_APP_ID", "123")
    monkeypatch.setenv("NANA_FB_APP_SECRET", "super-secret-value")

    def boom(method, url, payload, headers):
        assert "super-secret-value" in url  # secret is in the request, must not leak out
        raise HttpError(400, '{"error":{"message":"Invalid redirect_uri","type":"OAuthException","code":100}}')

    monkeypatch.setattr(facebook_oauth, "urllib_transport", boom)
    try:
        facebook_oauth._pages_for_code("abc")
        assert False, "expected error"
    except FacebookOAuthError as exc:
        assert exc.code == "token_exchange_failed"
        assert "super-secret-value" not in str(exc)
        assert "abc" not in str(exc)
        assert "redirect" in str(exc).lower() or "Facebook" in str(exc)
