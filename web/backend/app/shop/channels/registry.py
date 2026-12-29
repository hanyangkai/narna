"""Channel registry: adapters register themselves; the rest of the app only asks the registry."""

from __future__ import annotations

import importlib
from typing import Any

from sqlalchemy.orm import Session

from .. import config
from ..models import Shop
from .base import ChannelAdapter

ADAPTERS: dict[str, ChannelAdapter] = {}
_ADAPTER_MODULES = ("facebook", "instagram", "zalo", "threads")  # manifest order
_EXTRA_MODULES = ("zns",)  # register event sinks, not adapters
_loaded = False

# ShopConversation.channel / ShopOrder.source value -> adapter key / platform badge
_PLATFORM_OF = {
    "messenger": "facebook", "facebook": "facebook",
    "instagram": "instagram",
    "zalo": "zalo", "zalo_oa": "zalo",  # zalo_oa = legacy demo seed alias
    "threads": "threads",
    "tiktok_shop": "tiktok_shop",
}


def register(adapter: ChannelAdapter) -> ChannelAdapter:
    ADAPTERS[adapter.key] = adapter
    return adapter


def ensure_loaded() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    for mod in _ADAPTER_MODULES + _EXTRA_MODULES:
        importlib.import_module(f"{__package__}.{mod}")


def get(key: str) -> ChannelAdapter:
    ensure_loaded()
    return ADAPTERS[key]


def all_adapters() -> list[ChannelAdapter]:
    ensure_loaded()
    order = {k: i for i, k in enumerate(_ADAPTER_MODULES)}
    return sorted(ADAPTERS.values(), key=lambda a: order.get(a.key, 99))


def platform_of(channel: str | None) -> str:
    """Normalize a stored conversation channel / order source to a platform key ('' for playground)."""
    return _PLATFORM_OF.get(channel or "", channel or "")


def adapter_for_conversation_channel(channel: str) -> ChannelAdapter | None:
    ensure_loaded()
    return ADAPTERS.get(platform_of(channel))


def stored_channels(platform: str) -> list[str]:
    """DB values that belong to a platform (facebook -> messenger+facebook, zalo -> zalo+zalo_oa)."""
    matches = [c for c, p in _PLATFORM_OF.items() if p == platform]
    return matches or [platform]


def catalog() -> list[dict[str, Any]]:
    """Static capability catalogue (no shop data): what iOS/web render before anything is connected."""
    return [a.describe() for a in all_adapters()]


def status_of(db: Session, shop: Shop, adapter: ChannelAdapter) -> dict[str, Any]:
    from .store import account_dict, accounts_of

    live = config.is_live()
    out: dict[str, Any] = {"status": "not_connected", "accounts": []}
    if adapter.key == "facebook":
        from ..models import ShopPage
        from ..services.facebook.pages import ACTIVE_PAGE_STATUSES

        pages = (
            db.query(ShopPage)
            .filter(ShopPage.shop_id == shop.id, ShopPage.status.in_(ACTIVE_PAGE_STATUSES))
            .order_by(ShopPage.id)
            .all()
        )
        out["accounts"] = [{
            "id": p.id, "channel": "facebook", "external_id": p.page_id, "name": p.name,
            "status": p.status, "token_last4": p.token_last4,
            "last_error": getattr(p, "last_error", "") or "",
        } for p in pages]
        if any(p.status == "needs_reauth" for p in pages):
            out["status"] = "needs_reauth"
        else:
            out["status"] = "connected" if pages else "not_connected"
    else:
        rows = accounts_of(db, shop.id, adapter.key, include_disabled=False)
        out["accounts"] = [account_dict(r) for r in rows]
        if rows:
            out["status"] = "needs_reauth" if any(r.status == "needs_reauth" for r in rows) else "connected"
    missing = [e.name for e in adapter.env_vars if e.required_live and not _env_set(e.name)]
    out["live_ready"] = not missing
    out["coming_soon"] = live and config.report_missing(adapter.key, missing)
    return out


def _env_set(name: str) -> bool:
    return bool(config.env(name))


def manifest(db: Session, shop: Shop) -> list[dict[str, Any]]:
    out = []
    for a in all_adapters():
        d = a.describe()
        d.update(status_of(db, shop, a))
        d["mode"] = config.shop_mode()
        out.append(d)
    return out
