"""Order extraction from Vietnamese chat text + draft merging."""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

from sqlalchemy.orm import Session

from .channels.registry import platform_of
from .knowledge import match_products
from .models import ShopConversation, ShopOrder
from .textutil import normalize, strip_accents

ORDER_STATUSES = ("new", "confirmed", "shipping", "completed", "canceled")

_PHONE = re.compile(r"(?<!\d)(\+?84|0)((?:[\s.\-]?\d){8,9})(?!\d)")
_ORDER_VERB = re.compile(r"\b(lay|mua|dat|order|chot|len don|dat hang|gui cho)\b")
_QTY_UNIT = re.compile(r"(?<![\d.,])(\d{1,3})\s*(?:bich|goi|hop|cai|chiec|bo|combo|sp|thung)\b")
_QTY_PREFIX = re.compile(r"\b(?:lay|mua|dat|order|chot|x)\s*(\d{1,3})(?!\s*(?:k|d|tr|nghin|\d))\b")
_NAME = re.compile(
    r"\b(?:ten(?: toi| em| minh)? la|ten|em la|minh la|chi la|anh la|toi la|nguoi nhan)\s*[:\-]?\s*"
    r"([a-z][a-z ]{1,38}?)(?=\s*(?:[,.;\n]|sdt|so dt|so dien thoai|dt\b|dia chi|d/c|dc\b|$))"
)
_ADDR = re.compile(
    r"\b(?:dia chi|d/c|dc|giao (?:toi|den|ve|qua|cho))\s*[:\-]?\s*(.+?)(?=\n|\s+(?:sdt|so dt|so dien thoai|dt)\b|$)"
)


def clean_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("84") and len(digits) == 11:
        digits = "0" + digits[2:]
    return digits


def has_order_intent(text: str) -> bool:
    return bool(_ORDER_VERB.search(normalize(text)))


def extract_contact(text: str) -> dict[str, str]:
    """Phone / name / address found in one message."""
    t = unicodedata.normalize("NFC", text)
    folded = strip_accents(t).lower()
    out: dict[str, str] = {}
    m = _PHONE.search(folded)
    if m:
        phone = clean_phone(m.group(0))
        if len(phone) in (10, 11):
            out["phone"] = phone
    m = _NAME.search(folded)
    if m:
        out["customer_name"] = t[m.start(1):m.end(1)].strip().title()
    m = _ADDR.search(folded)
    if m:
        addr = t[m.start(1):m.end(1)].strip(" ,.;")
        addr = re.sub(r"(?<!\d)(\+?84|0)(?:[\s.\-]?\d){8,9}(?!\d)", "", addr).strip(" ,.;")
        if len(addr) >= 6:
            out["address"] = addr
    return out


def extract_items(k: dict[str, Any], text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """(items, ambiguous_candidates). Items: {name, qty, unit_price}."""
    if not has_order_intent(text):
        return [], []
    segments = [s for s in re.split(r"\n|;|\bva\b|\+(?!\s*\d)", strip_accents(text).lower()) if s.strip()]
    raw_segments = re.split(r"\n|;|\s+và\s+|\s+Và\s+", text)
    if len(raw_segments) != len(segments):
        raw_segments = segments
    items: list[dict[str, Any]] = []
    ambiguous: list[str] = []
    for seg, raw in zip(segments, raw_segments):
        matches, amb = match_products(k, raw)
        if not matches:
            continue
        if amb:
            ambiguous.extend(p["name"] for p in matches)
            continue
        qty = 1
        qm = _QTY_UNIT.search(seg) or _QTY_PREFIX.search(seg)
        if qm:
            qty = max(1, int(qm.group(1)))
        p = matches[0]
        existing = next((i for i in items if i["name"] == p["name"]), None)
        if existing:
            existing["qty"] += qty
        else:
            items.append({"name": p["name"], "qty": qty, "unit_price": p.get("price")})
    return items, ambiguous


def load_draft(conv: ShopConversation) -> dict[str, Any]:
    try:
        d = json.loads(conv.order_draft_json or "{}")
        return d if isinstance(d, dict) else {}
    except json.JSONDecodeError:
        return {}


def merge_draft(draft: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    out = dict(draft)
    for key in ("customer_name", "phone", "address", "notes"):
        v = new.get(key)
        if v:
            out[key] = v
    items = new.get("items")
    if items:
        out["items"] = items
    return out


def compute_total(items: list[dict[str, Any]]) -> int:
    return sum(int(i.get("unit_price") or 0) * int(i.get("qty") or 1) for i in items)


def draft_missing(draft: dict[str, Any]) -> list[str]:
    missing = []
    if not draft.get("items"):
        missing.append("sản phẩm/số lượng")
    if not draft.get("customer_name"):
        missing.append("họ tên")
    if not draft.get("phone"):
        missing.append("số điện thoại")
    if not draft.get("address"):
        missing.append("địa chỉ nhận hàng")
    return missing


def order_dict(o: ShopOrder) -> dict[str, Any]:
    return {
        "id": o.id,
        "customer_name": o.customer_name,
        "phone": o.phone,
        "address": o.address,
        "items": json.loads(o.items_json or "[]"),
        "total_amount": o.total_amount,
        "discount_amount": o.discount_amount or 0,
        "voucher_code": o.voucher_code or "",
        "notes": o.notes,
        "status": o.status,
        "source": o.source,
        "channel": platform_of(o.source),
        "conversation_id": o.conversation_id,
        "created_at": o.created_at.isoformat() if o.created_at else None,
    }


def upsert_order_from_draft(db: Session, conv: ShopConversation, draft: dict[str, Any]) -> tuple[ShopOrder | None, bool]:
    """Create the order once phone+items exist; later turns enrich the same open order.

    Returns (order, created).
    """
    order: ShopOrder | None = None
    if conv.active_order_id:
        order = db.get(ShopOrder, conv.active_order_id)
        if order is not None and order.status != "new":
            order = None
            conv.active_order_id = None
    items = draft.get("items") or []
    total = compute_total(items)
    if order is None:
        if not (draft.get("phone") and items):
            return None, False
        order = ShopOrder(
            shop_id=conv.shop_id, conversation_id=conv.id, source=conv.channel,
            customer_name=draft.get("customer_name", ""), phone=draft["phone"],
            address=draft.get("address", ""), items_json=json.dumps(items, ensure_ascii=False),
            total_amount=total, notes=draft.get("notes", ""),
        )
        db.add(order)
        db.flush()
        conv.active_order_id = order.id
        return order, True
    order.customer_name = draft.get("customer_name") or order.customer_name
    order.phone = draft.get("phone") or order.phone
    order.address = draft.get("address") or order.address
    order.notes = draft.get("notes") or order.notes
    if items:
        order.items_json = json.dumps(items, ensure_ascii=False)
        order.total_amount = max(total - (order.discount_amount or 0), 0)  # loyalty.vouchers.on_order works it out again
    return order, False
