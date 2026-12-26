"""Agency / multi-shop view. Isolation is the existing org_id on Shop — data never crosses orgs."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ...models import Organization
from ..models import Shop
from . import registry


def workspaces(db: Session, org: Organization) -> dict[str, Any]:
    shops = db.query(Shop).filter(Shop.org_id == org.id).order_by(Shop.id).all()
    items = []
    for shop in shops:
        connected = [c["key"] for c in registry.manifest(db, shop) if c.get("status") == "connected"]
        items.append({
            "shop_id": shop.id, "name": shop.name, "plan": shop.plan,
            "connected_channels": connected, "org_id": shop.org_id,
        })
    return {
        "organization": {"id": org.id, "name": org.name},
        "shops": items,
        "isolation": "Mọi truy vấn lọc theo org_id của API key. Không trộn credential giữa các shop.",
        "agency": {
            "multi_shop": True,
            "separate_knowledge": True,
            "shared_agents": True,
            "billing": "per_account_balance",
        },
    }
