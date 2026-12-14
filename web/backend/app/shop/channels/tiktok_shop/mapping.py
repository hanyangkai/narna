"""Pure translation between TikTok Shop payloads and Nana's order / knowledge shapes."""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from typing import Any

from ...orders import ORDER_STATUSES

# TikTok order status -> Nana order status (new | confirmed | shipping | completed | canceled).
# The webhook says CANCEL, Get Order Detail says CANCELLED; both are accepted.
ORDER_STATUS_MAP = {
    "UNPAID": "new",
    "ON_HOLD": "new",
    "AWAITING_SHIPMENT": "confirmed",
    "PARTIALLY_SHIPPING": "shipping",
    "AWAITING_COLLECTION": "confirmed",
    "IN_TRANSIT": "shipping",
    "DELIVERED": "shipping",
    "COMPLETED": "completed",
    "CANCEL": "canceled",
    "CANCELLED": "canceled",
}
OPEN_STATUSES = {"new", "confirmed"}


def to_nana_status(ext_status: str) -> str:
    status = ORDER_STATUS_MAP.get((ext_status or "").upper(), "new")
    assert status in ORDER_STATUSES
    return status


def money(value: Any) -> int:
    """TikTok money values are decimal strings in the shop currency; VND has no minor unit."""
    try:
        return int(Decimal(str(value)).quantize(Decimal(1)))
    except (InvalidOperation, ValueError, TypeError):
        return 0


def is_masked(value: str) -> bool:
    return "*" in (value or "")


def _line_name(li: dict[str, Any]) -> str:
    name = str(li.get("product_name") or "").strip() or "Sản phẩm TikTok Shop"
    sku = str(li.get("sku_name") or "").strip()
    return f"{name} - {sku}" if sku and sku.lower() not in name.lower() else name


def aggregate_items(line_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group line items by SKU. TikTok lists each unit as its own line item (`quantity` is honoured if present)."""
    grouped: dict[str, dict[str, Any]] = {}
    for li in line_items or []:
        if str(li.get("display_status") or "").upper() in ("CANCELLED", "CANCELED"):
            continue
        key = str(li.get("sku_id") or li.get("id") or _line_name(li))
        qty = li.get("quantity")
        qty = int(qty) if isinstance(qty, int) and qty > 0 else 1
        g = grouped.setdefault(key, {"name": _line_name(li), "qty": 0, "unit_price": money(li.get("sale_price"))})
        g["qty"] += qty
    return list(grouped.values())


def map_order(order: dict[str, Any]) -> dict[str, Any]:
    """TikTok order detail -> kwargs for `ShopOrder` (+ `ext_status` / `masked` for bookkeeping)."""
    items = aggregate_items(order.get("line_items") or [])
    pay = order.get("payment") or {}
    total = money(pay.get("total_amount")) or sum(i["unit_price"] * i["qty"] for i in items)
    addr = order.get("recipient_address") or {}
    name = str(addr.get("name") or "")
    phone = str(addr.get("phone_number") or "")
    address = str(addr.get("full_address") or "")
    masked = any(is_masked(v) for v in (name, phone, address))

    notes = [f"Đơn TikTok Shop #{order.get('id', '')}"]
    if order.get("is_cod"):
        notes.append("Thanh toán khi nhận hàng (COD)")
    if order.get("buyer_message"):
        notes.append(f"Khách ghi chú: {order['buyer_message']}")
    if masked:
        notes.append("Thông tin người nhận do TikTok che; xử lý giao hàng trong TikTok Seller Center")
    currency = str(pay.get("currency") or "VND").upper()
    if currency != "VND":
        notes.append(f"Đơn tính bằng {currency}, không phải VND")

    ext_status = str(order.get("status") or "")
    return {
        "customer_name": name, "phone": phone[:32], "address": address, "items": items, "total_amount": total,
        "notes": " · ".join(notes), "status": to_nana_status(ext_status), "ext_status": ext_status,
        "masked": masked, "create_time": int(order.get("create_time") or 0),
        "update_time": int(order.get("update_time") or 0),
    }


def _sku_stock(sku: dict[str, Any]) -> int:
    total = 0
    for inv in sku.get("inventory") or []:
        q = inv.get("quantity")
        if isinstance(q, int) and not isinstance(q, bool):
            total += max(q, 0)
    return total


def product_to_knowledge(product: dict[str, Any]) -> dict[str, Any] | None:
    """TikTok product -> a `knowledge.products[]` entry, or None when it is not sellable / has no price."""
    if str(product.get("status") or "").upper() != "ACTIVATE":
        return None
    name = str(product.get("title") or "").strip()
    skus = [s for s in product.get("skus") or [] if money((s.get("price") or {}).get("sale_price")) > 0]
    if not name or not skus:
        return None
    priced = sorted(((money(s["price"]["sale_price"]), s) for s in skus), key=lambda t: t[0])
    entry: dict[str, Any] = {
        "name": name,
        "price": priced[0][0],
        "stock": sum(_sku_stock(s) for s in skus),
    }
    if len({p for p, _ in priced}) > 1:
        entry["combos"] = [{"label": str(s.get("seller_sku") or s.get("id")), "price": p} for p, s in priced]
    return entry


def parse_text_content(content: str | dict[str, Any] | None) -> str:
    """Message `content` is a JSON-serialised string, e.g. '{"content": "hi"}'."""
    if isinstance(content, dict):
        return str(content.get("content") or "").strip()
    try:
        parsed = json.loads(content or "")
    except (TypeError, json.JSONDecodeError):
        return str(content or "").strip()
    return str(parsed.get("content") or "").strip() if isinstance(parsed, dict) else ""
