"""Zalo Notification Service (ZNS) order notifications: optional PAID add-on behind a flag.

Off unless ALL of: `NANA_ZALO_ZNS_ENABLED=1`, the shop's plan allows add-ons, a Zalo OA is connected, and
the owner enabled ZNS with an approved `template_id`. Zalo bills each ZNS message. The default mode is
`development` (Zalo delivers only to app/OA admin phones) until `NANA_ZALO_ZNS_MODE=production`.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy.orm import Session

from .. import config
from ..addons.registry import EXTRA_DISPATCHERS
from ..models import Shop
from ..plans import plan_allows
from .base import ChannelError
from .store import ChannelStoreError, accounts_of, load_meta, save_meta
from .zalo import get_zalo_client, with_token, zns_settings

logger = logging.getLogger("nana-shop")

ORDER_FIELDS = ("customer_name", "order_id", "total_amount", "phone", "address", "items_text", "shop_name")
DEFAULT_PARAM_MAP = {"customer_name": "customer_name", "order_code": "order_id", "total_amount": "total_amount"}
_TEMPLATE_ID = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
_PARAM_NAME = re.compile(r"^[A-Za-z0-9_]{1,40}$")


def normalize_phone(raw: str | None) -> str:
    """Vietnamese mobile -> international format without '+' (0912345678 -> 84912345678)."""
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("84") and len(digits) in (11, 12):
        return digits
    if digits.startswith("0") and len(digits) in (10, 11):
        return "84" + digits[1:]
    return ""


def build_template_data(param_map: dict[str, str], payload: dict[str, Any]) -> dict[str, str]:
    items = ", ".join(f"{i['qty']}x {i['name']}" for i in payload.get("items", []))
    source = {
        "customer_name": payload.get("customer_name") or "Quý khách",
        "order_id": str(payload.get("order_id") or ""),
        "total_amount": str(int(payload.get("total_amount") or 0)),
        "phone": str(payload.get("phone") or ""),
        "address": str(payload.get("address") or ""),
        "items_text": items,
        "shop_name": str(payload.get("shop_name") or ""),
    }
    return {name: source[field] for name, field in param_map.items() if field in source}


def configure_zns(db: Session, shop: Shop, enabled: bool, template_id: str, param_map: dict[str, str] | None,
                  account_id: str | None = None) -> dict[str, Any]:
    if not config.zalo_zns_enabled():
        raise ChannelStoreError("zns_disabled", "ZNS đang tắt trên máy chủ (NANA_ZALO_ZNS_ENABLED)")
    if not plan_allows(shop, "addons"):
        raise ChannelStoreError("plan_required", "ZNS mở trên gói Pro và Business. Nâng cấp giúp bạn nhé.")
    rows = accounts_of(db, shop.id, "zalo")
    row = next((r for r in rows if not account_id or r.external_id == account_id), None)
    if row is None:
        raise ChannelStoreError("no_account", "Hãy kết nối Zalo OA trước")
    template_id = (template_id or "").strip()
    if enabled and not _TEMPLATE_ID.match(template_id):
        raise ChannelStoreError("invalid_template", "template_id không hợp lệ (do Zalo cấp sau khi duyệt mẫu)")
    pm = dict(param_map or DEFAULT_PARAM_MAP)
    for name, field in pm.items():
        if not _PARAM_NAME.match(name) or field not in ORDER_FIELDS:
            raise ChannelStoreError("invalid_param_map", f"Tham số «{name}» → «{field}» không hợp lệ; trường hợp lệ: {', '.join(ORDER_FIELDS)}")
    meta = load_meta(row)
    meta["zns"] = {"enabled": bool(enabled), "template_id": template_id, "param_map": pm}
    save_meta(row, meta)
    if enabled:  # one OA sends the order notice, or the buyer gets it twice
        for other in rows:
            if other is not row and zns_settings(other).get("enabled"):
                other_meta = load_meta(other)
                other_meta["zns"] = {**zns_settings(other), "enabled": False}
                save_meta(other, other_meta)
    db.commit()
    return {"enabled": bool(enabled), "template_id": template_id, "param_map": pm, "mode": config.zalo_zns_mode()}


def dispatch_new_order(db: Session, shop: Shop, event: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    if event != "new_order" or not config.zalo_zns_enabled() or not plan_allows(shop, "addons"):
        return None
    row = next((r for r in accounts_of(db, shop.id, "zalo") if r.status == "connected"
                and zns_settings(r).get("enabled") and zns_settings(r).get("template_id")), None)
    if row is None:
        return None
    z = zns_settings(row)
    phone = normalize_phone(payload.get("phone"))
    if not phone:
        return {"addon": "zalo_zns", "ok": False, "error": "no_valid_phone"}
    data = build_template_data(z.get("param_map") or DEFAULT_PARAM_MAP, payload)
    tracking = f"nana{shop.id}o{payload.get('order_id')}"[:48]
    mode = config.zalo_zns_mode()
    try:
        out = with_token(db, row, lambda tok: get_zalo_client().send_zns(
            tok, phone, z["template_id"], data, tracking, mode))
    except ChannelError as e:
        logger.warning("ZNS failed for order %s: %s", payload.get("order_id"), e)
        return {"addon": "zalo_zns", "ok": False, "error": str(e)[:200]}
    return {"addon": "zalo_zns", "ok": True, "mode": mode, "msg_id": out.get("msg_id")}


EXTRA_DISPATCHERS.append(dispatch_new_order)
