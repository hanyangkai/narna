"""Central Connector Registry. Shop core talks only to this module."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..models import Shop
from .platforms import live_connectors, pending_connectors
from .sdk import Connector, ConnectorError

_CONNECTORS: dict[str, Connector] = {}
_loaded = False


def register(connector: Connector) -> Connector:
    _CONNECTORS[connector.key] = connector
    return connector


def ensure_loaded() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    from ..channels import registry as channel_registry
    channel_registry.ensure_loaded()
    for c in live_connectors() + pending_connectors():
        register(c)


def reset_for_tests() -> None:
    global _loaded
    _CONNECTORS.clear()
    _loaded = False


def get(key: str) -> Connector:
    ensure_loaded()
    c = _CONNECTORS.get(key)
    if c is None:
        raise ConnectorError(f"unknown connector '{key}'", "unknown_connector", 404)
    return c


def all_connectors() -> list[Connector]:
    ensure_loaded()
    order = [c.key for c in live_connectors() + pending_connectors()]
    rank = {k: i for i, k in enumerate(order)}
    return sorted(_CONNECTORS.values(), key=lambda c: rank.get(c.key, 99))


def catalog() -> list[dict[str, Any]]:
    return [c.describe() for c in all_connectors()]


def capability_matrix() -> dict[str, Any]:
    rows = []
    for c in all_connectors():
        desc = c.describe()
        rows.append({
            "key": c.key, "title": c.title, "category": c.category,
            "implementation": desc.get("implementation", "unknown"),
            "capabilities": desc["capabilities"],
        })
    return {"connectors": rows}


def manifest(db: Session, shop: Shop) -> list[dict[str, Any]]:
    out = []
    for c in all_connectors():
        d = c.describe()
        health = c.health(db, shop)
        d["health"] = health.as_dict()
        d["status"] = health.status
        out.append(d)
    return out
