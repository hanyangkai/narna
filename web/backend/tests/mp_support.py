"""Shared fixtures/helpers for the marketplace channel tests (Shopee / Lazada). Mock mode only: no network."""

from __future__ import annotations

import hashlib
import hmac
import json
import urllib.parse

import pytest

from app.shop.channels import lazada, shopee
from app.shop.channels.marketplace import registry
from app.shop.llm import set_provider

SHOPEE_PUSH_KEY = "shopee-push-key-test"
SHOPEE_PUSH_URL = "https://api.example.test/v1/shop/marketplaces/shopee/webhook"
LAZADA_KEY = "lz-app-key-123"
LAZADA_SECRET = "lz-app-secret-xyz"


@pytest.fixture(autouse=True)
def mp_env(monkeypatch):
    for k, v in {
        "NANA_SHOPEE_PUSH_KEY": SHOPEE_PUSH_KEY, "NANA_SHOPEE_PUSH_URL": SHOPEE_PUSH_URL,
        "NANA_LAZADA_APP_KEY": LAZADA_KEY, "NANA_LAZADA_APP_SECRET": LAZADA_SECRET,
        "NANA_SHOP_API_URL": "https://api.example.test", "NANA_SHOP_PUBLIC_URL": "https://shop.example.test",
    }.items():
        monkeypatch.setenv(k, v)
    for k in ("NANA_LAZADA_IM_ENABLED", "NANA_SHOPEE_PUSH_KEY_PREVIOUS", "NANA_SHOP_MODE"):
        monkeypatch.delenv(k, raising=False)
    shopee.mock_client().reset()
    lazada.mock_client().reset()
    registry.set_adapter("shopee", None)
    registry.set_adapter("lazada", None)
    yield
    set_provider(None)


def shopee_mock():
    return shopee.mock_client()


def lazada_mock():
    return lazada.mock_client()


def connect(client, shop, channel: str):
    """Drive the real authorize -> provider redirect -> callback flow (mock provider)."""
    r = shop.post(f"/marketplaces/{channel}/authorize")
    assert r.status_code == 200, r.text
    url = r.json()["authorize_url"]
    parsed = urllib.parse.urlparse(url)
    cb = client.get(f"{parsed.path}?{parsed.query}", follow_redirects=False)
    assert cb.status_code == 303, cb.text
    assert "status=connected" in cb.headers["location"], cb.headers["location"]
    r = shop.get("/marketplaces")
    ch = next(m for m in r.json()["marketplaces"] if m["channel"] == channel)
    assert len(ch["accounts"]) == 1
    return ch["accounts"][0]["id"]


def acc_url(channel: str, account_id: int, path: str) -> str:
    return f"/marketplaces/{channel}/accounts/{account_id}{path}"


def shopee_sign(body: bytes, key: str = SHOPEE_PUSH_KEY, url: str = SHOPEE_PUSH_URL) -> str:
    return hmac.new(key.encode(), url.encode() + b"|" + body, hashlib.sha256).hexdigest()


def shopee_push(client, payload: dict, key: str | None = SHOPEE_PUSH_KEY, headers: dict | None = None):
    body = json.dumps(payload).encode()
    h = {"Content-Type": "application/json", **(headers or {})}
    if key is not None:
        h["Authorization"] = shopee_sign(body, key)
    return client.post("/v1/shop/marketplaces/shopee/webhook", content=body, headers=h)


def lazada_sign(body: bytes, secret: str = LAZADA_SECRET, app_key: str = LAZADA_KEY) -> str:
    return hmac.new(secret.encode(), app_key.encode() + body, hashlib.sha256).hexdigest()


def lazada_push(client, payload: dict, secret: str | None = LAZADA_SECRET):
    body = json.dumps(payload).encode()
    h = {"Content-Type": "application/json"}
    if secret is not None:
        h["Authorization"] = lazada_sign(body, secret)
    return client.post("/v1/shop/marketplaces/lazada/webhook", content=body, headers=h)
