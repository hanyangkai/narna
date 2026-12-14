"""Facebook Services Registry.

Every Facebook product NaNa covers (or will cover) is a `FacebookService` registered here with a
`ServiceSpec`. The registry provides:

* a per-shop *capability manifest* (what exists, what the shop can use, what is still planned),
* webhook dispatch by Meta field name (`messages`, `feed`, later `leadgen`, `ratings`, ...),
* the list of webhook fields a Page must be subscribed to.

Adding Insights / Lead Ads / CAPI / Catalog / Reels / Reviews later = implement the service class,
flip its spec status to `available`, register it. No router, webhook or manifest changes needed.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from ... import config
from ...models import Shop, ShopAdAccount, ShopPage
from ...plans import plan_allows
from .graph import FacebookGraph

logger = logging.getLogger("nana-shop")

AVAILABLE = "available"
PLANNED = "planned"


@dataclass(frozen=True)
class ServiceSpec:
    key: str
    title: str
    description: str
    status: str = AVAILABLE  # available | planned
    permissions: tuple[str, ...] = ()
    webhook_fields: tuple[str, ...] = ()
    plan_feature: str | None = None  # None = every plan
    requires: str | None = None  # "page" | "ad_account" | None


@dataclass
class WebhookContext:
    db: Session
    shop: Shop
    page: ShopPage
    graph: FacebookGraph
    now: datetime


class FacebookService:
    spec: ServiceSpec

    def handle_webhook(self, ctx: WebhookContext, field: str, event: dict[str, Any]) -> dict[str, Any]:
        """Handle one webhook event whose Meta field this service declared. Default: not handled."""
        return {"status": "unhandled", "field": field}


class PlannedService(FacebookService):
    """Placeholder for a capability on the roadmap: visible in the manifest, never active."""

    def __init__(self, spec: ServiceSpec) -> None:
        self.spec = spec

    def handle_webhook(self, ctx: WebhookContext, field: str, event: dict[str, Any]) -> dict[str, Any]:
        return {"status": "planned_not_implemented", "service": self.spec.key, "field": field}


class ServiceRegistry:
    def __init__(self) -> None:
        self._services: dict[str, FacebookService] = {}

    def register(self, service: FacebookService) -> FacebookService:
        self._services[service.spec.key] = service
        return service

    def get(self, key: str) -> FacebookService:
        return self._services[key]

    def all(self) -> list[FacebookService]:
        return list(self._services.values())

    def for_field(self, field_name: str) -> list[FacebookService]:
        return [s for s in self._services.values() if field_name in s.spec.webhook_fields]

    def subscribed_fields(self) -> list[str]:
        """Webhook fields to subscribe a Page to: only from services that are actually available."""
        seen: dict[str, None] = {}
        for s in self._services.values():
            if s.spec.status == AVAILABLE:
                for f in s.spec.webhook_fields:
                    seen[f] = None
        return list(seen)

    def manifest(self, db: Session, shop: Shop) -> list[dict[str, Any]]:
        has_page = db.query(ShopPage.id).filter(
            ShopPage.shop_id == shop.id, ShopPage.status == "connected").first() is not None
        has_ads = db.query(ShopAdAccount.id).filter(ShopAdAccount.shop_id == shop.id).first() is not None
        out = []
        for s in self._services.values():
            sp = s.spec
            plan_ok = plan_allows(shop, sp.plan_feature) if sp.plan_feature else True
            connected = {"page": has_page, "ad_account": has_ads, None: True}[sp.requires]
            available = sp.status == AVAILABLE
            out.append({
                "key": sp.key,
                "title": sp.title,
                "description": sp.description,
                "status": sp.status,
                "mode": config.shop_mode() if available else None,
                "permissions": list(sp.permissions),
                "webhook_fields": list(sp.webhook_fields),
                "plan_feature": sp.plan_feature,
                "plan_allowed": plan_ok,
                "requires": sp.requires,
                "connected": connected,
                "enabled": available and plan_ok and connected,
            })
        return out

    def dispatch_entry(self, ctx: WebhookContext, entry: dict[str, Any]) -> list[dict[str, Any]]:
        """Route one `entry[]` of a Meta webhook to services by field."""
        results: list[dict[str, Any]] = []
        events: list[tuple[str, dict[str, Any]]] = []
        for ev in entry.get("messaging") or []:
            events.append(("messaging_postbacks" if "postback" in ev else "messages", ev))
        for ch in entry.get("changes") or []:
            events.append((str(ch.get("field") or ""), ch.get("value") or {}))
        for field_name, ev in events:
            services = self.for_field(field_name)
            if not services:
                results.append({"status": "ignored_field", "field": field_name})
                continue
            for svc in services:
                try:
                    results.append(svc.handle_webhook(ctx, field_name, ev))
                except Exception as e:  # noqa: BLE001 - one bad event must not drop the batch
                    logger.exception("webhook handler %s failed", svc.spec.key)
                    ctx.db.rollback()
                    results.append({"status": "error", "service": svc.spec.key, "error": str(e)[:200]})
        return results


registry = ServiceRegistry()
