"""Tools a skill is allowed to call. Every call stays on local data (mock mode never hits the network)."""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy.orm import Session

from .. import billing
from ..knowledge import load_knowledge
from ..models import Shop, ShopConversation, ShopMessage, ShopOrder
from ..orders import compute_total, extract_contact, extract_items
from ..shipping.base import STATUS_LABELS
from ..shipping.models import ShopShipment
from ..textutil import format_vnd

ORDER_LABELS = {
    "new": "Mới",
    "confirmed": "Đã xác nhận",
    "shipping": "Đang giao",
    "completed": "Hoàn thành",
    "canceled": "Đã hủy",
}


class ToolLog:
    def __init__(self) -> None:
        self.used: list[str] = []

    def mark(self, name: str) -> None:
        if name not in self.used:
            self.used.append(name)


def knowledge_of(db: Session, shop: Shop) -> dict[str, Any]:
    return load_knowledge(db, shop.id)


def find_order(db: Session, shop: Shop, text: str, log: ToolLog) -> ShopOrder | None:
    log.mark("orders")
    order_id = _order_id(text)
    if order_id is not None:
        row = db.get(ShopOrder, order_id)
        if row is not None and row.shop_id == shop.id:
            return row
    phone = extract_contact(text).get("phone", "")
    if not phone:
        return None
    return (
        db.query(ShopOrder)
        .filter(ShopOrder.shop_id == shop.id, ShopOrder.phone == phone)
        .order_by(ShopOrder.id.desc())
        .first()
    )


def create_order(db: Session, shop: Shop, draft: dict[str, Any], log: ToolLog) -> ShopOrder:
    log.mark("orders")
    items = draft.get("items") or []
    order = ShopOrder(
        shop_id=shop.id,
        customer_name=draft.get("customer_name") or "",
        phone=draft.get("phone") or "",
        address=draft.get("address") or "",
        items_json=json.dumps(items, ensure_ascii=False),
        total_amount=compute_total(items),
        notes=draft.get("notes") or "",
        status="new",
        source="skill",
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return order


def customer_name(db: Session, shop: Shop, phone: str, fallback: str, log: ToolLog) -> str:
    log.mark("crm")
    if not phone:
        return fallback
    from ..crm.models import CrmCustomer, CrmIdentity

    ident = (
        db.query(CrmIdentity)
        .filter(CrmIdentity.shop_id == shop.id, CrmIdentity.kind == "phone", CrmIdentity.value == phone)
        .first()
    )
    if ident is None:
        return fallback
    cust = db.get(CrmCustomer, ident.customer_id)
    return (cust.display_name if cust and cust.display_name else fallback) or fallback


def shipment_status(db: Session, shop: Shop, order: ShopOrder, log: ToolLog) -> dict[str, str]:
    log.mark("shipping")
    row = (
        db.query(ShopShipment)
        .filter(ShopShipment.shop_id == shop.id, ShopShipment.order_id == order.id)
        .order_by(ShopShipment.id.desc())
        .first()
    )
    if row is None:
        return {"carrier": "chưa có", "tracking": "chưa có", "shipping_status": "chưa tạo vận đơn"}
    return {
        "carrier": row.provider.upper(),
        "tracking": row.tracking_code or "chưa có",
        "shipping_status": STATUS_LABELS.get(row.status, row.status or "chưa rõ"),
    }


def vietqr_for(amount: int, ref: str, log: ToolLog) -> str:
    log.mark("vietqr")
    if amount <= 0:
        return ""
    return billing.vietqr_url(amount, ref)


def abandoned_chats(db: Session, shop: Shop, log: ToolLog) -> list[dict[str, str]]:
    log.mark("orders")
    convs = (
        db.query(ShopConversation)
        .filter(ShopConversation.shop_id == shop.id, ShopConversation.channel != "playground", ShopConversation.status == "open")
        .order_by(ShopConversation.id)
        .all()
    )
    out: list[dict[str, str]] = []
    for conv in convs:
        last = (
            db.query(ShopMessage)
            .filter(ShopMessage.conversation_id == conv.id)
            .order_by(ShopMessage.id.desc())
            .first()
        )
        if last is None or last.role != "customer":
            continue
        summary = _summary_for_conversation(db, conv, last.text)
        phone = ""
        if conv.active_order_id:
            order = db.get(ShopOrder, conv.active_order_id)
            if order is not None and order.shop_id == shop.id:
                phone = order.phone
        name = customer_name(db, shop, phone, conv.customer_name or "mình", log)
        out.append({"name": name or "mình", "summary": summary or "tin nhắn vừa rồi"})
    return out


def completed_orders(db: Session, shop: Shop, log: ToolLog) -> list[ShopOrder]:
    log.mark("orders")
    return (
        db.query(ShopOrder)
        .filter(ShopOrder.shop_id == shop.id, ShopOrder.status == "completed")
        .order_by(ShopOrder.id.desc())
        .all()
    )


def order_bits(order: ShopOrder) -> dict[str, str]:
    items = json.loads(order.items_json or "[]")
    product = items[0]["name"] if items else "sản phẩm lần trước"
    return {
        "order_id": str(order.id),
        "name": order.customer_name or "mình",
        "status_label": ORDER_LABELS.get(order.status, order.status),
        "product": product,
        "total": format_vnd(order.total_amount),
        "phone": order.phone,
    }


def draft_from_message(db: Session, shop: Shop, text: str) -> dict[str, Any]:
    k = knowledge_of(db, shop)
    items, _ambiguous = extract_items(k, text)
    contact = extract_contact(text)
    return {**contact, "items": items}


def _order_id(text: str) -> int | None:
    m = re.search(r"(?:#|đơn\s+)(\d{1,9})", text, flags=re.IGNORECASE)
    return int(m.group(1)) if m else None


def _summary_for_conversation(db: Session, conv: ShopConversation, last_text: str) -> str:
    if conv.active_order_id:
        order = db.get(ShopOrder, conv.active_order_id)
        if order is not None and order.shop_id == conv.shop_id:
            return order_bits(order)["product"]
    try:
        draft = json.loads(conv.order_draft_json or "{}")
    except json.JSONDecodeError:
        draft = {}
    items = draft.get("items") if isinstance(draft, dict) else None
    if items:
        return str(items[0].get("name") or "đơn đang soạn")
    text = (last_text or "").strip()
    return text[:80] if text else ""
