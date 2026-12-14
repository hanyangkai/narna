"""Registry of marketplace adapters. Each channel subpackage registers itself on import."""

from __future__ import annotations

from typing import Callable

from .base import MarketplaceAdapter, MarketplaceError

_FACTORIES: dict[str, Callable[[], MarketplaceAdapter]] = {}
_OVERRIDES: dict[str, MarketplaceAdapter] = {}


def register_marketplace(channel: str, factory: Callable[[], MarketplaceAdapter]) -> None:
    _FACTORIES[channel] = factory


def set_adapter(channel: str, adapter: MarketplaceAdapter | None) -> None:
    """Test hook: pin an adapter instance (e.g. one built around a fake transport)."""
    if adapter is None:
        _OVERRIDES.pop(channel, None)
    else:
        _OVERRIDES[channel] = adapter


def channels() -> list[str]:
    return sorted(_FACTORIES)


def get_adapter(channel: str) -> MarketplaceAdapter:
    if channel in _OVERRIDES:
        return _OVERRIDES[channel]
    factory = _FACTORIES.get(channel)
    if factory is None:
        raise MarketplaceError(f"unknown marketplace channel '{channel}'", "unknown_channel", 404)
    return factory()
