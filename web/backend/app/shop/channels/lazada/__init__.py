"""Lazada Open Platform channel (orders, products, IM chat behind NANA_LAZADA_IM_ENABLED, push)."""

from __future__ import annotations

from ... import config as core
from ..marketplace.registry import register_marketplace
from . import config
from .adapter import LazadaAdapter
from .client import LazadaClient
from .mock import MockLazadaClient

_MOCK = MockLazadaClient()


def mock_client() -> MockLazadaClient:
    return _MOCK


def build_adapter() -> LazadaAdapter:
    if not core.is_live():
        return LazadaAdapter(_MOCK, live=False)
    return LazadaAdapter(LazadaClient(config.app_key(), config.app_secret()), live=True)


register_marketplace("lazada", build_adapter)
