"""Provider catalog + transport selection (mock fixtures unless `NANA_SHOP_MODE=live`)."""

from __future__ import annotations

from .. import config
from ..http import Transport, urllib_transport
from .base import Credentials, ProviderError, ShippingProvider
from .ghn import GHNProvider
from .ghtk import GHTKProvider
from .mock import mock_transport
from .stubs import JTExpressProvider, ViettelPostProvider

PROVIDERS: dict[str, type[ShippingProvider]] = {
    p.key: p for p in (GHNProvider, GHTKProvider, ViettelPostProvider, JTExpressProvider)
}

_transport_override: dict[str, Transport] = {}


def set_transport(provider: str, t: Transport | None) -> None:
    """Test hook: force a transport for one provider key."""
    if t is None:
        _transport_override.pop(provider, None)
    else:
        _transport_override[provider] = t


def get_transport(provider: str) -> Transport:
    if provider in _transport_override:
        return _transport_override[provider]
    return urllib_transport if config.is_live() else mock_transport(provider)


def catalog() -> list[dict]:
    return [cls.describe() for cls in PROVIDERS.values()]


def build_provider(key: str, creds: Credentials) -> ShippingProvider:
    cls = PROVIDERS.get(key)
    if cls is None:
        raise ProviderError(f"Nhà vận chuyển không hợp lệ: {key}", code="unknown_provider", status=404)
    return cls(creds, get_transport(key))
