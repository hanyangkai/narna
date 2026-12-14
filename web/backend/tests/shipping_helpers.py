"""Shared fixtures/helpers for the shipping tests. Everything runs in mock mode with network access hard-blocked."""

from __future__ import annotations

import urllib.request

import pytest
from conftest import fb_post, msg_event

from app.shop.shipping import registry, service
from app.shop.shipping.mock import get_mock, reset_mocks

PAGE = "100069381623482"  # BEBE STORE
ORDER_TEXT = ("Mình lấy 2 bịch tã quần size XXL nhé. Tên Nguyễn Thị Lan, sđt 0912 345 678, "
              "địa chỉ: {address}")
ADDRESS = "12 ngõ 5 Ruby City 3, Phúc Lợi, Long Biên, Hà Nội"
ADDRESS_PREFIXED = "12 ngõ 5 Ruby City 3, phường Phúc Lợi, quận Long Biên, Hà Nội"


@pytest.fixture(autouse=True)
def reset_shipping(monkeypatch):
    reset_mocks()
    service.clear_master_cache()
    for k in ("ghn", "ghtk"):
        registry.set_transport(k, None)

    def _no_network(*a, **kw):
        raise AssertionError("shipping tests must never touch the network")

    monkeypatch.setattr(urllib.request, "urlopen", _no_network)
    yield
    reset_mocks()


def make_order(client, make_shop, address: str = ADDRESS, psid: str = "buyer1"):
    shop = make_shop("bebe")
    shop.connect_page(PAGE)
    r = fb_post(client, msg_event(PAGE, psid, ORDER_TEXT.format(address=address)))
    assert r.status_code == 200, r.text
    order_id = r.json()["results"][0]["order_id"]
    assert order_id
    return shop, order_id


def connect_ghn(shop, **settings):
    r = shop.c.put(shop.url("/shipping/connections/ghn"), headers=shop.h,
                   json={"token": "ghn-token-secret-1234", "shop_ref": "196560", "settings": settings})
    assert r.status_code == 200, r.text
    return r.json()["connection"]


PICKUP = {"name": "Shop BEBE", "phone": "0987654321", "address": "1 Lê Lợi", "province": "Hà Nội",
          "ward": "Phường Ba Đình"}


def connect_ghtk(shop, **settings):
    settings.setdefault("pickup", PICKUP)
    r = shop.c.put(shop.url("/shipping/connections/ghtk"), headers=shop.h,
                   json={"token": "ghtk-token-secret-5678", "shop_ref": "S308157", "settings": settings})
    assert r.status_code == 200, r.text
    return r.json()["connection"]


def webhook(client, conn: dict, payload=None, hash_: str | None = None, data=None, headers=None):
    from urllib.parse import parse_qs, urlparse

    u = urlparse(conn["webhook_url"])
    secret = parse_qs(u.query)["hash"][0] if hash_ is None else hash_
    path = f"{u.path}?hash={secret}" if secret else u.path
    if data is not None:
        return client.post(path, data=data, headers=headers or {})
    return client.post(path, json=payload, headers=headers or {})


__all__ = ["ADDRESS_PREFIXED", "get_mock", "make_order", "connect_ghn", "connect_ghtk", "webhook", "reset_shipping", "ADDRESS", "PAGE"]
