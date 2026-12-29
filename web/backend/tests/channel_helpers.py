"""Shared fixtures for the multi-channel tests (import with `from channel_helpers import *`).

Everything runs with NANA_SHOP_MODE=mock: Instagram / Zalo / Threads use their in-memory mock clients.
"""

from __future__ import annotations

import json

import pytest

from app.shop.channels import instagram, threads
from app.shop.channels.instagram import MockInstagramClient, set_ig_client
from app.shop.channels.threads import MockThreadsClient, set_threads_client
from app.shop.channels.zalo import MockZaloClient, set_zalo_client

ZALO_APP_ID = "360846524940903967"
ZALO_OA_SECRET = "zalo-oa-secret-key-for-tests"
THREADS_SECRET = "threads-app-secret-for-tests"
PAGE = "100069381623482"  # BEBE STORE (preset with products + prices)


@pytest.fixture(autouse=True)
def channel_env(monkeypatch):
    monkeypatch.setenv("NANA_ZALO_APP_ID", ZALO_APP_ID)
    monkeypatch.setenv("NANA_ZALO_APP_SECRET", "zalo-app-secret")
    monkeypatch.setenv("NANA_ZALO_OA_SECRET_KEY", ZALO_OA_SECRET)
    monkeypatch.setenv("NANA_THREADS_APP_ID", "990602627938098")
    monkeypatch.setenv("NANA_THREADS_APP_SECRET", THREADS_SECRET)
    monkeypatch.setenv("NANA_THREADS_VERIFY_TOKEN", "threads-verify")
    for name in ("NANA_HUMAN_AGENT_ENABLED", "NANA_ZALO_PAID_CS_ENABLED", "NANA_ZALO_ZNS_ENABLED",
                 "NANA_ZALO_ZNS_MODE", "NANA_IG_APP_SECRET", "NANA_IG_VERIFY_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    ig, zl, th = MockInstagramClient(), MockZaloClient(), MockThreadsClient()
    set_ig_client(ig)
    set_zalo_client(zl)
    set_threads_client(th)
    instagram.set_sleep(lambda s: None)
    threads.set_sleep(lambda s: None)
    yield {"ig": ig, "zalo": zl, "threads": th}
    set_ig_client(None)
    set_zalo_client(None)
    set_threads_client(None)
    instagram.set_sleep(None)
    threads.set_sleep(None)


@pytest.fixture()
def ig(channel_env) -> MockInstagramClient:
    return channel_env["ig"]


@pytest.fixture()
def zl(channel_env) -> MockZaloClient:
    return channel_env["zalo"]


@pytest.fixture()
def th(channel_env) -> MockThreadsClient:
    return channel_env["threads"]


def post_json(client, path: str, payload, headers: dict | None = None, raw: bytes | None = None):
    body = raw if raw is not None else json.dumps(payload).encode()
    return client.post(path, content=body, headers={"Content-Type": "application/json", **(headers or {})})


def connect_instagram(shop, db=None) -> dict:
    """BEBE shop with a connected Page and its linked Instagram account (mock discovery)."""
    page = shop.connect_page(PAGE)
    r = shop.post("/channels/instagram/connect", {})
    assert r.status_code == 200, r.text
    return {"page": page, "account": r.json()["account"]}


def connect_zalo(client, shop, oa_id: str = "388613280878808645") -> dict:
    r = shop.post("/channels/zalo/oauth/connect-url")
    assert r.status_code == 200, r.text
    state = r.json()["state"]
    cb = client.get(f"/v1/shop/channels/zalo/oauth/callback?code=abc&oa_id={oa_id}&state={state}", follow_redirects=False)
    assert cb.status_code == 302 and "oauth=ok" in cb.headers["location"], cb.headers.get("location")
    return {"oa_id": oa_id, "state": state}


def connect_threads(client, shop, code: str = "abc") -> dict:
    r = shop.post("/channels/threads/oauth/connect-url")
    assert r.status_code == 200, r.text
    state = r.json()["state"]
    cb = client.get(f"/v1/shop/channels/threads/oauth/callback?code={code}&state={state}", follow_redirects=False)
    assert cb.status_code == 302 and "oauth=ok" in cb.headers["location"], cb.headers.get("location")
    return {"user_id": "17841400000000001"}
