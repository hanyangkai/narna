"""Add-on registry + event dispatcher.

`emit()` is the only thing core code calls. With no add-on enabled it is a no-op, so
Facebook operations work standalone.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable

from sqlalchemy.orm import Session

from .. import security
from ..models import Shop, ShopAddon
from ..plans import plan_allows
from .base import Addon
from .stubs import WebhookExportAddon, ZaloOAAddon
from .telegram import TelegramAddon

logger = logging.getLogger("nana-shop")

ADDONS: dict[str, Addon] = {}
# Extra event sinks that are not per-shop add-on rows (e.g. the Zalo ZNS channel feature). Each is
# `fn(db, shop, event, payload) -> dict | None`; errors are isolated exactly like add-ons.
EXTRA_DISPATCHERS: list[Callable[[Session, Shop, str, dict[str, Any]], dict[str, Any] | None]] = []


def register(addon: Addon) -> None:
    ADDONS[addon.key] = addon


for _a in (TelegramAddon(), ZaloOAAddon(), WebhookExportAddon()):
    register(_a)


def load_config(row: ShopAddon | None) -> dict[str, Any]:
    if row is None or not row.config_enc:
        return {}
    try:
        return json.loads(security.decrypt(row.config_enc) or "{}")
    except json.JSONDecodeError:
        return {}


def masked_config(addon: Addon, cfg: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for f in addon.config_fields:
        v = str(cfg.get(f["name"], ""))
        out[f["name"]] = security.mask(v) if f.get("secret") else v
    return out


def _plan_ok(shop: Shop, addon: Addon) -> bool:
    return addon.plan_feature is None or plan_allows(shop, addon.plan_feature)


def list_for_shop(db: Session, shop: Shop) -> list[dict[str, Any]]:
    rows = {r.addon_key: r for r in db.query(ShopAddon).filter(ShopAddon.shop_id == shop.id)}
    out = []
    for addon in ADDONS.values():
        row = rows.get(addon.key)
        d = addon.describe()
        d.update({
            "enabled": bool(row and row.enabled),
            "configured": bool(row and row.config_enc),
            "config": masked_config(addon, load_config(row)),
            "plan_allowed": _plan_ok(shop, addon),
        })
        out.append(d)
    return out


def configure(db: Session, shop: Shop, key: str, enabled: bool, config: dict[str, Any] | None) -> dict[str, Any]:
    addon = ADDONS.get(key)
    if addon is None:
        raise KeyError(key)
    if not addon.implemented:
        raise PermissionError("not_implemented")
    if not _plan_ok(shop, addon):
        raise PermissionError("plan_required")
    row = db.query(ShopAddon).filter(ShopAddon.shop_id == shop.id, ShopAddon.addon_key == key).first()
    if row is None:
        row = ShopAddon(shop_id=shop.id, addon_key=key)
        db.add(row)
    existing = load_config(row)
    if config is not None:
        merged = {**existing}
        for f in addon.config_fields:
            v = config.get(f["name"])
            # masked secrets echoed back by the UI keep the stored value
            if v and not (f.get("secret") and str(v).startswith("*")):
                merged[f["name"]] = v
        row.config_enc = security.encrypt(json.dumps(addon.validate_config(merged)))
    if enabled and not row.config_enc:
        raise ValueError("Cần cấu hình trước khi bật")
    row.enabled = enabled
    db.commit()
    return next(d for d in list_for_shop(db, shop) if d["key"] == key)


def emit(db: Session, shop: Shop, event: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Fan an event out to enabled add-ons. Never raises."""
    results: list[dict[str, Any]] = []
    rows = db.query(ShopAddon).filter(ShopAddon.shop_id == shop.id, ShopAddon.enabled.is_(True)).all()
    for row in rows:
        addon = ADDONS.get(row.addon_key)
        if addon is None or not addon.implemented or event not in addon.events or not _plan_ok(shop, addon):
            continue
        try:
            res = addon.dispatch(load_config(row), event, {"shop_name": shop.name, **payload})
            results.append({"addon": row.addon_key, "ok": True, **res})
        except Exception as e:  # noqa: BLE001 - add-ons must never break core flows
            logger.warning("addon %s failed for event %s: %s", row.addon_key, event, e)
            results.append({"addon": row.addon_key, "ok": False, "error": str(e)[:200]})
    for fn in EXTRA_DISPATCHERS:
        try:
            res = fn(db, shop, event, {"shop_name": shop.name, **payload})
            if res:
                results.append(res)
        except Exception as e:  # noqa: BLE001
            logger.warning("event dispatcher %s failed for %s: %s", getattr(fn, "__name__", fn), event, e)
    return results
