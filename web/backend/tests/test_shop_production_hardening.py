"""Production hardening: rate-limit exemptions, Page token health, public URL default."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json

from app.rate_limit import InMemoryRateLimiter
from app.shop import config
from app.shop.models import ShopPage
from app.shop.services.facebook.graph import GraphError
from app.shop.services.facebook.pages import mark_needs_reauth, note_graph_error, page_dict
from conftest import APP_SECRET, fb_post, msg_event


def _signed_request(payload: dict, secret: str = APP_SECRET) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"algorithm": "HMAC-SHA256", **payload}).encode()).decode().rstrip("=")
    sig = hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(sig).decode().rstrip("=") + "." + body


def test_public_base_url_defaults_to_narna_org(monkeypatch):
    monkeypatch.delenv("NANA_SHOP_PUBLIC_URL", raising=False)
    assert config.public_base_url() == "https://narna.org"


def test_data_deletion_status_url_uses_narna_org_default(monkeypatch, client):
    monkeypatch.delenv("NANA_SHOP_PUBLIC_URL", raising=False)
    monkeypatch.setenv("NANA_FB_APP_SECRET", APP_SECRET)
    r = client.post(
        "/v1/shop/data-deletion",
        data={"signed_request": _signed_request({"user_id": "FBUSER_DEFAULT_URL"})},
    )
    assert r.status_code == 200
    url = r.json()["url"]
    assert url.startswith("https://narna.org/data-deletion?code=")
    assert "shop.narna.org" not in url


def test_facebook_and_billing_webhooks_are_rate_limit_exempt():
    from app.main import _WEBHOOK_RATE_LIMIT_EXEMPT

    assert "/v1/shop/facebook/webhook" in _WEBHOOK_RATE_LIMIT_EXEMPT
    assert "/v1/shop/billing/webhooks/sepay" in _WEBHOOK_RATE_LIMIT_EXEMPT
    assert "/v1/shop/billing/webhooks/casso" in _WEBHOOK_RATE_LIMIT_EXEMPT


def test_rate_limit_middleware_skips_facebook_webhook(client, make_shop, monkeypatch):
    """Even with a tiny limit, signed Facebook webhooks must not 429."""
    from app import main as main_mod

    shop = make_shop("huyenco")
    shop.connect_page("1524703890722861")
    tight = InMemoryRateLimiter(limit_per_min=1)
    monkeypatch.setattr(main_mod, "limiter", tight)
    assert client.get("/v1/shop/plans").status_code == 200
    assert client.get("/v1/shop/plans").status_code == 429
    r = fb_post(client, msg_event("1524703890722861", "u1", "xin chào"))
    assert r.status_code == 200
    assert r.json()["accepted"] is True


def test_mark_needs_reauth_surfaces_in_channels_status(client, make_shop, owner, db):
    shop = make_shop("huyenco")
    shop.connect_page("1425226490677560")
    page = db.query(ShopPage).filter(ShopPage.page_id == "1425226490677560").one()
    mark_needs_reauth(db, page, "Token hết hạn")
    db.refresh(page)
    assert page.status == "needs_reauth"
    assert "hết hạn" in page.last_error

    r = client.get(f"/v1/shop/shops/{shop.id}/channels", headers=owner["headers"])
    assert r.status_code == 200
    fb = next(c for c in r.json()["channels"] if c["key"] == "facebook")
    assert fb["status"] == "needs_reauth"
    assert fb["accounts"][0]["status"] == "needs_reauth"
    assert fb["accounts"][0]["last_error"]


def test_note_graph_error_detects_code_190(db, make_shop):
    shop = make_shop("huyenco")
    shop.connect_page("999")
    page = db.query(ShopPage).filter(ShopPage.page_id == "999").one()
    err = GraphError("Error validating access token", code=190, subcode=463)
    assert note_graph_error(db, page, err) is True
    db.refresh(page)
    assert page.status == "needs_reauth"
    assert page_dict(page)["status"] == "needs_reauth"


def test_send_failure_with_code_190_marks_page(client, make_shop, graph, db):
    shop = make_shop("huyenco")
    shop.connect_page("1524703890722861")

    def boom(token, psid, text):
        raise GraphError("Session has expired", code=190)

    graph.send_message = boom
    r = fb_post(client, msg_event("1524703890722861", "u1", "xin chào", mid="m190"))
    assert r.status_code == 200
    db.expire_all()
    page = db.query(ShopPage).filter(ShopPage.page_id == "1524703890722861").one()
    assert page.status == "needs_reauth"


def test_six_facebook_page_scopes_still_include_manage_posts():
    from app.shop.channels.facebook import FacebookAdapter
    from app.shop.services.facebook.oauth import PERMISSIONS

    assert "pages_manage_posts" in PERMISSIONS
    assert list(PERMISSIONS) == list(FacebookAdapter.permissions)
    assert len(PERMISSIONS) == 6
