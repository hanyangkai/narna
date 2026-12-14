"""Channel-agnostic pieces: adapter contract, registry, OAuth state, knowledge merge, docs guard."""

import time
from pathlib import Path

import pytest
from mp_support import mp_env  # noqa: F401

from app.shop.channels.marketplace import (
    AVAILABLE, NOT_POSSIBLE, MarketplaceAdapter, MarketplaceError, NormalizedProduct, NotSupported, TokenSet,
    get_adapter, register_marketplace, set_adapter,
)
from app.shop.channels.marketplace import state
from app.shop.channels.marketplace.service import merge_products_into_knowledge
from app.shop.knowledge import empty_knowledge

DOCS = Path(__file__).resolve().parents[3] / "docs" / "channels"


def test_registry_lists_both_channels_and_rejects_unknown(client, make_shop):
    from app.shop.channels.marketplace.registry import channels

    assert {"shopee", "lazada"} <= set(channels())
    with pytest.raises(MarketplaceError) as e:
        get_adapter("nope")
    assert e.value.status == 404
    shop = make_shop("bebe")
    assert shop.post("/marketplaces/nope/authorize").status_code == 404


def test_manifest_lists_capabilities_per_channel(client, make_shop):
    shop = make_shop("bebe")
    r = shop.get("/marketplaces").json()
    assert r["mode"] == "mock"
    by = {m["channel"]: m for m in r["marketplaces"]}
    assert by["shopee"]["configured"] and by["lazada"]["configured"]
    assert by["shopee"]["capabilities"]["orders"]["enabled"] and by["lazada"]["capabilities"]["orders"]["enabled"]
    assert by["shopee"]["capabilities"]["chat"]["status"] == NOT_POSSIBLE


def test_marketplace_routes_require_a_valid_api_key(client):
    assert client.get("/v1/shop/shops/1/marketplaces").status_code in (401, 403)
    assert client.post("/v1/shop/shops/1/marketplaces/shopee/authorize").status_code in (401, 403)


def test_other_tenants_shop_is_404(client, make_shop, other_owner):
    shop = make_shop("bebe")
    r = client.get(f"/v1/shop/shops/{shop.id}/marketplaces", headers=other_owner["headers"])
    assert r.status_code == 404


def test_oauth_state_roundtrip_expiry_and_channel_binding():
    st = state.make_state(7, "shopee")
    assert state.read_state(st, "shopee") == 7
    assert state.read_state(st, "lazada") is None
    assert state.read_state(st[:-4] + "AAAA", "shopee") is None
    assert state.read_state(state.make_state(7, "shopee", now=time.time() - 10_000), "shopee") is None
    assert state.read_state("", "shopee") is None


def test_new_marketplace_plugs_in_without_touching_core(client, make_shop):
    """The contract documented in docs/channels/PLUGGING-IN.md: subclass + register, nothing else."""

    class Toy(MarketplaceAdapter):
        channel = "toy"
        display_name = "Toy"

        def is_configured(self):
            return True

        def authorize_url(self, state, redirect_uri):
            return f"{redirect_uri}?code=c&state={state}"

        def exchange_callback(self, params):
            return [TokenSet("a", "r", "toy-1")]

        def refresh(self, tokens):
            return tokens

        def iter_orders(self, tokens, since, until):
            return iter(())

        def get_orders(self, tokens, ids):
            return []

        def iter_products(self, tokens):
            yield NormalizedProduct("1", "Toy product", price=1000, stock=2)

        def verify_webhook(self, *, url, headers, body):
            return True

        def parse_webhook(self, body):
            return []

        def capabilities(self):
            from app.shop.channels.marketplace import Capability

            return {"products": Capability(AVAILABLE, "toy")}

    from app.shop.channels.marketplace import registry

    register_marketplace("toy", Toy)
    try:
        shop = make_shop("bebe")
        listing = shop.get("/marketplaces").json()["marketplaces"]
        assert "toy" in {m["channel"] for m in listing}
        r = shop.post("/marketplaces/toy/authorize")
        assert r.status_code == 200
        with pytest.raises(NotSupported):
            Toy().iter_reviews(TokenSet("a", "r", "x"), None)
        with pytest.raises(NotSupported):
            Toy().send_chat_message(TokenSet("a", "r", "x"), "s", "hi")
    finally:
        registry._FACTORIES.pop("toy", None)
        set_adapter("toy", None)


def test_malformed_provider_token_response_redirects_with_error_not_500(client, make_shop, monkeypatch):
    from mp_support import shopee_mock

    shop = make_shop("bebe")
    state_token = state.make_state(shop.id, "shopee")
    monkeypatch.setattr(shopee_mock(), "get_token", lambda *a, **k: {"error": ""})
    r = client.get("/v1/shop/marketplaces/shopee/callback",
                   params={"code": "mock-code", "shop_id": "1", "state": state_token}, follow_redirects=False)
    assert r.status_code == 303 and "status=error" in r.headers["location"] and "bad_response" in r.headers["location"]


def test_order_listeners_get_created_and_updated_events_and_cannot_break_sync(client, make_shop):
    from mp_support import acc_url, connect, shopee_mock

    from app.shop.channels.marketplace import service

    seen = []

    def good(db, acc, order, change):
        seen.append((acc.channel, order.source, order.status, change))

    def bad(db, acc, order, change):
        raise RuntimeError("crm down")

    service.add_order_listener(bad)
    service.add_order_listener(good)
    try:
        shop = make_shop("bebe")
        aid = connect(client, shop, "shopee")
        r = shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 7})
        assert r.status_code == 200 and r.json()["orders"]["created"] == 4
        assert ("shopee", "shopee", "confirmed", "created") in seen and len(seen) == 4
        shopee_mock().set_order_status("2612140AAA111", "SHIPPED")
        shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 7})
        assert seen[-1] == ("shopee", "shopee", "shipping", "updated")
    finally:
        service.remove_order_listener(good)
        service.remove_order_listener(bad)


def test_merge_products_unit():
    k = empty_knowledge()
    k["products"] = [{"name": "Áo  Thun", "price": 100, "old_price": None, "unit": "", "note": "", "aliases": [], "combos": [], "stock": None}]
    mp = [NormalizedProduct("1", "áo thun", price=200, stock=5, sku="S1"),
          NormalizedProduct("2", "Mới", price=300, old_price=300, stock=1),
          NormalizedProduct("3", "Hết bán", price=1, sellable=False),
          NormalizedProduct("4", "", price=1)]
    k, counts = merge_products_into_knowledge(k, mp, "Shopee")
    assert counts == {"added": 1, "updated": 1, "skipped": 2}
    by = {p["name"]: p for p in k["products"]}
    assert by["Áo  Thun"]["price"] == 100 and by["Áo  Thun"]["stock"] == 5 and by["Áo  Thun"]["aliases"] == ["S1"]
    assert by["Mới"]["old_price"] is None and by["Mới"]["note"] == "Có bán trên Shopee"


def test_channel_docs_state_the_shopee_chat_ban_and_isv_requirements():
    shopee = (DOCS / "SHOPEE.md").read_text()
    assert "2024-11-18" in shopee and "chatbot" in shopee.lower() and "NO buyer chat" in shopee
    for needle in ("registered business", "penetration test", "open.shopee.com"):
        assert needle.lower() in shopee.lower()
    lazada = (DOCS / "LAZADA.md").read_text()
    for needle in ("ERP IM Chat", "Service Provider", "irreversible", "api.lazada.vn", "NANA_LAZADA_IM_ENABLED"):
        assert needle in lazada
    assert (DOCS / "PLUGGING-IN.md").exists()
