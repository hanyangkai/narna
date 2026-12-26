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

    again = client.post(
        f"/v1/shop/shops/{shop_id}/facebook/oauth/pages",
        params={"pick": pick},
        json={"page_id": "111111111111111"},
        headers=headers,
    )
    assert again.status_code == 400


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
    assert "email" not in query["scope"][0]


def test_facebook_login_scope_matches_the_existing_page_permissions():
    from app.shop.channels.facebook import FacebookAdapter
    from app.shop.services.facebook.oauth import PERMISSIONS

    assert PERMISSIONS == FacebookAdapter.permissions
    assert "pages_messaging" in PERMISSIONS


def test_live_login_without_an_app_id_says_so_without_server_details(client, owner, monkeypatch):
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.setenv("NANA_SHOP_SECRET_KEY", "unit-test-secret-key")
    monkeypatch.delenv("NANA_FB_APP_ID", raising=False)
    created = client.post("/v1/shop/shops", json={"name": "Shop chưa có app"}, headers=owner["headers"])
    shop_id = created.json()["shop"]["id"]
    started = client.post(f"/v1/shop/shops/{shop_id}/facebook/oauth/login", headers=owner["headers"])
    assert started.status_code == 503
    assert "NANA_FB" not in started.text


def _live_login(client, owner, monkeypatch, **env):
    for key, value in {"NANA_SHOP_MODE": "live", "NANA_FB_APP_ID": "1234567890", "NANA_FB_APP_SECRET": "test-app-secret",
                       "NANA_SHOP_SECRET_KEY": "unit-test-secret-key", **env}.items():
        monkeypatch.setenv(key, value)
    shop_id = client.post("/v1/shop/shops", json={"name": "Shop B"}, headers=owner["headers"]).json()["shop"]["id"]
    started = client.post(f"/v1/shop/shops/{shop_id}/facebook/oauth/login", headers=owner["headers"])
    assert started.status_code == 200, started.text
    return started.json()


def test_login_for_business_sends_the_configuration_instead_of_scope(client, owner, monkeypatch):
    query = parse_qs(urlparse(_live_login(client, owner, monkeypatch, NANA_FB_LOGIN_CONFIG_ID="987654")["authorize_url"]).query)
    assert query["config_id"] == ["987654"] and query["response_type"] == ["code"]
    assert "scope" not in query


def test_an_account_without_pages_gets_its_own_message(client, owner, monkeypatch):
    from app.shop.services.facebook import oauth

    monkeypatch.setattr(oauth, "_pages_for_code", lambda code: [])
    state = _live_login(client, owner, monkeypatch)["state"]
    back = client.get("/v1/shop/facebook/oauth/callback", params={"code": "x", "state": state}, follow_redirects=False)
    assert back.headers["location"].endswith("fb_oauth=no_pages")
