"""Shopee Open Platform v2 channel (orders, products, review replies, push). No buyer chat - see adapter."""

from __future__ import annotations

from ... import config as core
from ..marketplace.registry import register_marketplace
from . import config
from .adapter import ShopeeAdapter
from .client import ShopeeClient
from .mock import MockShopeeClient

_MOCK = MockShopeeClient()


def mock_client() -> MockShopeeClient:
    return _MOCK


def build_adapter() -> ShopeeAdapter:
    if not core.is_live():
        return ShopeeAdapter(_MOCK, live=False)
    pid = config.partner_id() or 0
    return ShopeeAdapter(ShopeeClient(pid, config.partner_key(), config.api_host(), config.auth_url()), live=True)


register_marketplace("shopee", build_adapter)
