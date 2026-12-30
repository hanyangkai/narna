"""Shop-scoped tools the customer agent may call. Never invent prices; never touch other chats."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

from sqlalchemy.orm import Session

from .. import order_lookup
from ..crm import leads
from ..knowledge import match_products, product_price_line, public_products
from ..loyalty import points as loyalty_points
from ..loyalty import vouchers as loyalty_vouchers
from ..models import Shop, ShopConversation, ShopOrder
from ..orders import (
    compute_total,
    draft_missing,
    load_draft,
    merge_draft,
    order_dict,
    upsert_order_from_draft,
)
from .. import payout as shop_payout
from ..plans import plan_allows
from ..textutil import format_vnd

LOYALTY_LOCKED = "Voucher và điểm mở trên gói Pro và Business. Nâng cấp giúp bạn nhé."
LOYALTY_TOOL_NAMES = frozenset({"check_voucher", "apply_voucher", "get_points"})

# OpenAI-style tool definitions (Gemini maps these to function_declarations).
TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_products",
            "description": "Tìm sản phẩm/dịch vụ trong danh mục shop theo từ khóa khách.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Từ khóa hoặc tên gần đúng"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_product",
            "description": "Chi tiết một sản phẩm: giá, biến thể/combo, tồn kho nếu có.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_shipping_fee",
            "description": "Phí vận chuyển theo chính sách shop hoặc báo chưa có số cụ thể.",
            "parameters": {
                "type": "object",
                "properties": {
                    "address": {"type": "string", "description": "Địa chỉ nhận nếu khách đã cho"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_or_update_order_draft",
            "description": "Ghi/ cập nhật nháp đơn trong hội thoại này (tên, SĐT, địa chỉ, món).",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_name": {"type": "string"},
                    "phone": {"type": "string"},
                    "address": {"type": "string"},
                    "notes": {"type": "string"},
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "qty": {"type": "integer"},
                            },
                            "required": ["name"],
                        },
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "confirm_order",
            "description": "Tạo/ cập nhật đơn thật từ nháp khi đã có SĐT và sản phẩm. Không bịa giá.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_order_status",
            "description": "Trạng thái đơn của chính hội thoại này (không xem đơn khách khác).",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Câu khách hỏi về đơn"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_voucher",
            "description": "Kiểm tra mã voucher có dùng được không.",
            "parameters": {
                "type": "object",
                "properties": {"code": {"type": "string"}},
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "apply_voucher",
            "description": "Áp mã voucher vào đơn đang mở của hội thoại này.",
            "parameters": {
                "type": "object",
                "properties": {"code": {"type": "string"}},
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_points",
            "description": "Số điểm tích lũy của khách trong chat này.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "capture_lead",
            "description": "Lưu SĐT/email khách để shop gọi lại (CRM).",
            "parameters": {
                "type": "object",
                "properties": {
                    "phone": {"type": "string"},
                    "email": {"type": "string"},
                    "name": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_payment_qr",
            "description": "Tạo VietQR thanh toán theo tổng đơn đã lưu (số tiền do server tính).",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "integer", "description": "Để trống = đơn đang mở của chat"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "handoff_to_human",
            "description": "Chuyển nhân viên thật. Dùng khi khiếu nại, ngoài kiến thức, hoặc khách yêu cầu.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {"type": "string"},
                    "reply": {"type": "string", "description": "Tin nhắn tạm cho khách (tuỳ chọn)"},
                },
                "required": ["reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_buttons",
            "description": "Gắn nút trả lời nhanh / template dưới tin nhắn cuối (Messenger).",
            "parameters": {
                "type": "object",
                "properties": {
                    "style": {"type": "string", "enum": ["quick", "template"]},
                    "buttons": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "type": {"type": "string", "enum": ["text", "url", "human"]},
                                "url": {"type": "string"},
                            },
                            "required": ["title"],
                        },
                    },
                },
                "required": ["buttons"],
            },
        },
    },
]


def openai_tools_schema(allowed: frozenset[str] | None = None) -> list[dict[str, Any]]:
    if allowed is None:
        return TOOL_SPECS
    return [s for s in TOOL_SPECS if s["function"]["name"] in allowed]


def gemini_function_declarations() -> list[dict[str, Any]]:
    """Gemini functionDeclarations from OpenAI-style TOOL_SPECS."""
    out = []
    for spec in TOOL_SPECS:
        fn = spec["function"]
        out.append({
            "name": fn["name"],
            "description": fn.get("description") or "",
            "parameters": fn.get("parameters") or {"type": "object", "properties": {}},
        })
    return out


@dataclass
class ToolTrace:
    name: str
    args_summary: str
    result_summary: str
    ms: int
    ok: bool = True


# Service / creator pages: no order writes, payment QR, or lead capture.
SERVICE_READ_TOOLS = frozenset({
    "search_products", "get_product", "get_shipping_fee", "lookup_order_status",
    "check_voucher", "get_points", "handoff_to_human", "send_buttons",
})


@dataclass
class ToolContext:
    db: Session
    shop: Shop
    conv: ShopConversation
    knowledge: dict[str, Any]
    now: datetime
    user_text: str = ""
    allowed_amounts: set[int] = field(default_factory=set)
    allowed_links: set[str] = field(default_factory=set)
    traces: list[ToolTrace] = field(default_factory=list)
    handoff: bool = False
    handoff_reason: str = ""
    handoff_reply: str = ""
    order: ShopOrder | None = None
    order_created: bool = False
    loyal_note: str = ""
    buttons: list[dict[str, Any]] = field(default_factory=list)
    button_style: str = "quick"
    payment_qr_url: str = ""
    payment_qr_amount: int = 0
    payment_qr_order_id: int = 0  # order id the QR was minted for
    stop: bool = False  # handoff or hard stop
    allowed_tool_names: frozenset[str] | None = None  # None = all handlers


def _summarize(obj: Any, limit: int = 180) -> str:
    try:
        text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = str(obj)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _product_public(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": p.get("name"),
        "price": p.get("price"),
        "old_price": p.get("old_price"),
        "unit": p.get("unit") or "",
        "note": p.get("note") or "",
        "combos": p.get("combos") or [],
        "stock": p.get("stock"),
        "line": product_price_line(p),
    }


def _remember_price(ctx: ToolContext, p: dict[str, Any]) -> None:
    if p.get("price"):
        ctx.allowed_amounts.add(int(p["price"]))
    if p.get("old_price"):
        ctx.allowed_amounts.add(int(p["old_price"]))
    for c in p.get("combos") or []:
        if c.get("price"):
            ctx.allowed_amounts.add(int(c["price"]))


def _resolve_items(ctx: ToolContext, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for it in items or []:
        if not isinstance(it, dict) or not it.get("name"):
            continue
        name = str(it["name"])
        try:
            qty = max(1, int(it.get("qty") or 1))
        except (TypeError, ValueError):
            qty = 1
        matches, amb = match_products(ctx.knowledge, name)
        if matches and not amb:
            p = matches[0]
            _remember_price(ctx, p)
            out.append({"name": p["name"], "qty": qty, "unit_price": p.get("price")})
        else:
            out.append({"name": name, "qty": qty, "unit_price": None})
    return out


def search_products(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query") or "").strip()
    if not query:
        return {"matches": [], "ambiguous": False, "message": "Thiếu từ khóa"}
    matches, amb = match_products(ctx.knowledge, query)
    for p in matches:
        _remember_price(ctx, p)
    if not matches:
        catalog = public_products(ctx.knowledge)
        if not catalog:
            return {"matches": [], "ambiguous": False, "message": "Danh mục đang trống"}
        return {"matches": [], "ambiguous": False, "message": f"Không thấy «{query}» trong danh mục"}
    return {
        "matches": [_product_public(p) for p in matches],
        "ambiguous": amb,
        "message": "Có nhiều món gần giống, hỏi khách chọn" if amb else "ok",
    }


def get_product(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    name = str(args.get("name") or "").strip()
    matches, amb = match_products(ctx.knowledge, name)
    if not matches:
        return {"found": False, "message": f"Không có sản phẩm «{name}»"}
    if amb:
        return {"found": False, "ambiguous": True, "candidates": [p["name"] for p in matches]}
    p = matches[0]
    _remember_price(ctx, p)
    return {"found": True, "product": _product_public(p)}


def get_shipping_fee(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    policy = (ctx.knowledge.get("shipping_policy") or "").strip()
    address = str(args.get("address") or load_draft(ctx.conv).get("address") or "").strip()
    # Live carrier quote needs a confirmed order + resolved address; for chat we surface policy.
    if policy:
        return {
            "known": True,
            "source": "shipping_policy",
            "policy": policy,
            "address": address or None,
            "message": "Dùng đúng nội dung chính sách; không tự bịa số phí ngoài chính sách.",
        }
    return {
        "known": False,
        "source": None,
        "message": "Shop chưa có phí ship cụ thể trong kiến thức — nói chưa rõ hoặc chuyển nhân viên.",
    }


def _invalidate_payment_qr(ctx: ToolContext) -> None:
    """Order/total may have changed — drop any previously generated QR so the engine does not send a stale one."""
    if ctx.payment_qr_url:
        ctx.allowed_links.discard(ctx.payment_qr_url)
    ctx.payment_qr_url = ""
    ctx.payment_qr_amount = 0
    ctx.payment_qr_order_id = 0


def create_or_update_order_draft(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    draft = load_draft(ctx.conv)
    new = {k: str(args[k]).strip() for k in ("customer_name", "phone", "address", "notes") if args.get(k)}
    if args.get("items"):
        new["items"] = _resolve_items(ctx, list(args["items"]))
    merged = merge_draft(draft, new)
    ctx.conv.order_draft_json = json.dumps(merged, ensure_ascii=False)
    if merged.get("customer_name") and not ctx.conv.customer_name:
        ctx.conv.customer_name = merged["customer_name"]
    total = compute_total(merged.get("items") or [])
    if total:
        ctx.allowed_amounts.add(total)
    for i in merged.get("items") or []:
        if i.get("unit_price"):
            ctx.allowed_amounts.add(int(i["unit_price"]) * int(i.get("qty") or 1))
    _invalidate_payment_qr(ctx)
    missing = draft_missing(merged)
    return {
        "draft": {
            "customer_name": merged.get("customer_name") or "",
            "phone": merged.get("phone") or "",
            "address": merged.get("address") or "",
            "items": merged.get("items") or [],
            "notes": merged.get("notes") or "",
            "subtotal": total,
            "subtotal_text": format_vnd(total) if total else "",
        },
        "missing": missing,
        "message": ("Còn thiếu: " + ", ".join(missing)) if missing else "Nháp đủ trường cơ bản",
    }


def confirm_order(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    draft = load_draft(ctx.conv)
    if not draft.get("items"):
        return {"ok": False, "message": "Chưa có sản phẩm trong nháp — cập nhật nháp trước"}
    if not draft.get("phone"):
        return {"ok": False, "message": "Thiếu số điện thoại — hỏi khách rồi cập nhật nháp"}
    # Resolve any items still missing prices from catalog
    draft = {**draft, "items": _resolve_items(ctx, draft.get("items") or [])}
    ctx.conv.order_draft_json = json.dumps(draft, ensure_ascii=False)
    order, created = upsert_order_from_draft(ctx.db, ctx.conv, draft)
    if order is None:
        return {"ok": False, "message": "Không tạo được đơn", "missing": draft_missing(draft)}
    ctx.order, ctx.order_created = order, created or ctx.order_created
    ctx.allowed_amounts.add(int(order.total_amount or 0))
    note = ""
    if plan_allows(ctx.shop, "vouchers"):
        note = loyalty_vouchers.on_order(ctx.db, ctx.conv, order, ctx.now) or ""
        if note:
            ctx.loyal_note = note
    missing = draft_missing(draft)
    d = order_dict(order)
    return {
        "ok": True,
        "created": created,
        "order_id": order.id,
        "total_amount": order.total_amount,
        "total_text": format_vnd(order.total_amount),
        "missing": missing,
        "items": d["items"],
        "phone": order.phone,
        "address": order.address or "",
        "customer_name": order.customer_name or "",
        "loyalty_note": note,
        "message": f"Đã {'tạo' if created else 'cập nhật'} đơn #{order.id}",
    }


def lookup_order_status(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query") or ctx.user_text or "")
    if not order_lookup.asks_order_status(query) and not query.strip():
        query = "đơn hàng của mình"
    found = order_lookup.status_reply(ctx.db, ctx.conv, query)
    if found is None:
        return {"found": False, "message": order_lookup.NOT_FOUND}
    # Allow amounts mentioned in the status text via order totals already stored
    if ctx.conv.active_order_id:
        o = ctx.db.get(ShopOrder, ctx.conv.active_order_id)
        if o is not None:
            ctx.allowed_amounts.add(int(o.total_amount or 0))
    return {"found": True, "reply": found}


def check_voucher(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if not plan_allows(ctx.shop, "vouchers"):
        return {"ok": False, "message": LOYALTY_LOCKED}
    code = str(args.get("code") or "").strip().upper()
    if not code:
        return {"ok": False, "message": "Thiếu mã"}
    v = loyalty_vouchers.by_code(ctx.db, ctx.shop.id, code)
    if v is None:
        return {"ok": False, "message": "Không tìm thấy mã này"}
    phone = ""
    if ctx.conv.active_order_id:
        order = ctx.db.get(ShopOrder, ctx.conv.active_order_id)
        if order is not None:
            phone = order.phone or ""
    why = loyalty_vouchers.problem(ctx.db, v, ctx.now, conversation_id=ctx.conv.id, phone=phone)
    if why:
        return {"ok": False, "code": v.code, "message": why}
    line = loyalty_vouchers.line(ctx.shop, v)
    return {"ok": True, "code": v.code, "offer": loyalty_vouchers.offer(v), "line": line, "message": line}


def apply_voucher(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if not plan_allows(ctx.shop, "vouchers"):
        return {"ok": False, "message": LOYALTY_LOCKED}
    code = str(args.get("code") or "").strip().upper()
    v = loyalty_vouchers.by_code(ctx.db, ctx.shop.id, code)
    if v is None:
        return {"ok": False, "message": "Không tìm thấy mã"}
    order = ctx.db.get(ShopOrder, ctx.conv.active_order_id) if ctx.conv.active_order_id else None
    if order is None or order.status != "new":
        ctx.conv.held_voucher_id = v.id
        return {"ok": True, "held": True, "message": f"Đã giữ mã {v.code} — sẽ trừ khi có đơn"}
    try:
        loyalty_vouchers.apply(ctx.db, order, v, ctx.now)
    except loyalty_vouchers.VoucherError as e:
        return {"ok": False, "message": str(e)}
    ctx.order = order
    ctx.allowed_amounts.add(int(order.total_amount or 0))
    if order.discount_amount:
        ctx.allowed_amounts.add(int(order.discount_amount))
    _invalidate_payment_qr(ctx)
    msg = loyalty_vouchers.applied_line(order, v)
    return {"ok": True, "order_id": order.id, "total_amount": order.total_amount,
            "total_text": format_vnd(order.total_amount), "message": msg}


def get_points(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if not plan_allows(ctx.shop, "points"):
        return {"ok": False, "enabled": False, "message": LOYALTY_LOCKED}
    p = loyalty_points.program(ctx.db, ctx.shop.id)
    if not p.enabled:
        return {"enabled": False, "message": "Shop chưa bật tích điểm"}
    loyalty_points.sync(ctx.db, ctx.shop.id)
    have = loyalty_points.chat_balance(ctx.db, ctx.conv)
    return {
        "enabled": True,
        "points": have,
        "how": loyalty_points.describe(p),
        "min_redeem": p.min_redeem,
        "message": f"Khách đang có {have} điểm. {loyalty_points.describe(p)}",
    }


def capture_lead(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    contacts: list[tuple[str, str]] = []
    phone = str(args.get("phone") or "").strip()
    email = str(args.get("email") or "").strip()
    if phone:
        contacts.append(("phone", phone))
    if email:
        contacts.append(("email", email))
    if not contacts:
        # Fall back to contacts in the latest customer text
        contacts = leads.find_contacts(ctx.user_text)
    if not contacts:
        return {"ok": False, "message": "Chưa có SĐT/email để lưu"}
    channel = ctx.conv.channel or "messenger"
    if channel not in leads.CHANNELS:
        return {"ok": False, "message": f"Kênh {channel} không lưu lead tự động"}
    saved = leads.save_contacts(
        ctx.db, ctx.shop, contacts, channel=channel, handle=ctx.conv.psid,
        name=str(args.get("name") or ctx.conv.customer_name or ""),
        conversation_id=ctx.conv.id, source="agent", now=ctx.now,
    )
    return {
        "ok": True,
        "saved": [{"kind": k, "value": leads.mask(v)} for k, v in saved],
        "message": "Đã lưu" if saved else "Đã có trên hồ sơ hoặc không lưu mới",
    }


def create_payment_qr(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """VietQR for the shop's own payout account only — never NARNA platform top-up bank.

    The QR URL is stored on the context for the engine to attach; it is not returned to the model
    so the model cannot invent or mishandle a different link.
    """
    payout = shop_payout.load_payout(ctx.db, ctx.shop.id)
    if not shop_payout.payout_configured(payout):
        ctx.handoff = True
        ctx.handoff_reason = "no_shop_payout"
        ctx.stop = True
        return {
            "ok": False,
            "handoff": True,
            "message": (
                "Shop chưa cấu hình tài khoản nhận VietQR. "
                "Nói khách nhân viên sẽ gửi thông tin thanh toán, rồi chuyển nhân viên."
            ),
        }
    order_id = args.get("order_id")
    order = None
    if order_id:
        order = ctx.db.get(ShopOrder, int(order_id))
        if order is None or order.shop_id != ctx.shop.id or order.conversation_id != ctx.conv.id:
            return {"ok": False, "message": "Không tìm thấy đơn của hội thoại này"}
    elif ctx.conv.active_order_id:
        order = ctx.db.get(ShopOrder, ctx.conv.active_order_id)
    if order is None:
        return {"ok": False, "message": "Chưa có đơn để lấy tổng tiền — confirm_order trước"}
    ok, reason, amount, ship_note = shop_payout.order_payment_eligibility(ctx.db, order, payout)
    if not ok:
        # Paid / empty remaining → stop; other eligibility failures suggest handoff
        if "đã thanh toán" in reason.lower() or "hoàn tiền" in reason.lower():
            return {"ok": False, "message": reason}
        if "không còn số tiền" in reason.lower():
            ctx.handoff = True
            ctx.handoff_reason = "already_paid"
            ctx.stop = True
            return {"ok": False, "handoff": True, "message": reason}
        return {"ok": False, "message": reason, "handoff_suggested": True}
    ctx.allowed_amounts.add(amount)
    # Partial payments: amount is remaining; also allow stating the order total.
    if int(order.total_amount or 0) > 0:
        ctx.allowed_amounts.add(int(order.total_amount))
    ref = f"DH{order.id}"
    try:
        url = shop_payout.shop_vietqr_url(payout, amount, ref)
    except ValueError:
        ctx.handoff = True
        ctx.handoff_reason = "no_shop_payout"
        ctx.stop = True
        return {"ok": False, "handoff": True, "message": "Không tạo được QR — chuyển nhân viên gửi thông tin thanh toán"}
    ctx.order = order
    ctx.payment_qr_url = url
    ctx.payment_qr_amount = amount
    ctx.payment_qr_order_id = order.id
    ctx.allowed_links.add(url)
    return {
        "ok": True,
        "order_id": order.id,
        "amount": amount,
        "amount_text": format_vnd(amount),
        "shipping_note": ship_note,
        "ref": ref,
        "qr_ready": True,
        "message": (
            f"QR thanh toán {format_vnd(amount)} cho đơn #{order.id} đã sẵn sàng"
            f" ({ship_note}). Hệ thống sẽ gửi link QR cho khách — không tự bịa link."
        ),
    }


def handoff_to_human(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """Stop the loop. Customer-visible handoff copy comes from shop settings, not the model."""
    ctx.handoff = True
    ctx.handoff_reason = str(args.get("reason") or "agent_handoff")[:120]
    ctx.handoff_reply = ""  # engine prefers knowledge.handoff_message
    ctx.stop = True
    return {"ok": True, "reason": ctx.handoff_reason, "message": "Sẽ chuyển nhân viên"}


def send_buttons(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """Queue buttons for the final reply. Engine validates via care.buttons.check + reply_check."""
    from ..care import buttons as care_buttons

    style = str(args.get("style") or "quick")
    if style not in ("quick", "template"):
        style = "quick"
    raw = args.get("buttons") or []
    proposed: list[dict[str, Any]] = []
    for b in raw[:13]:
        if not isinstance(b, dict):
            continue
        title = str(b.get("title") or "").strip()[:20]
        if not title:
            continue
        kind = str(b.get("type") or "human")
        if kind == "rule" and b.get("rule_id") is not None:
            try:
                proposed.append({"title": title, "type": "rule", "rule_id": int(b["rule_id"])})
            except (TypeError, ValueError):
                continue
        elif kind == "url" and b.get("url"):
            proposed.append({"title": title, "type": "url", "url": str(b["url"]).strip()})
        else:
            proposed.append({"title": title, "type": "human"})
    max_items = care_buttons.MAX_BUTTONS.get(style, care_buttons.MAX_BUTTONS[care_buttons.QUICK])
    cleaned, why = care_buttons.check(
        ctx.db, ctx.shop, proposed, ctx.conv.page_pk,
        max_items=max_items, max_title=care_buttons.MAX_TITLE,
        urls=(style == care_buttons.TEMPLATE),
    )
    if why or not cleaned:
        return {"ok": False, "message": why or "Không có nút hợp lệ"}
    ctx.buttons = cleaned
    ctx.button_style = style
    return {"ok": True, "style": style, "titles": [b["title"] for b in cleaned]}


HANDLERS: dict[str, Callable[[ToolContext, dict[str, Any]], dict[str, Any]]] = {
    "search_products": search_products,
    "get_product": get_product,
    "get_shipping_fee": get_shipping_fee,
    "create_or_update_order_draft": create_or_update_order_draft,
    "confirm_order": confirm_order,
    "lookup_order_status": lookup_order_status,
    "check_voucher": check_voucher,
    "apply_voucher": apply_voucher,
    "get_points": get_points,
    "capture_lead": capture_lead,
    "create_payment_qr": create_payment_qr,
    "handoff_to_human": handoff_to_human,
    "send_buttons": send_buttons,
}


def call_tool(ctx: ToolContext, name: str, args: dict[str, Any] | None) -> dict[str, Any]:
    """Execute one tool; always scoped to ctx.shop / ctx.conv."""
    args = args if isinstance(args, dict) else {}
    started = time.monotonic()
    if ctx.allowed_tool_names is not None and name not in ctx.allowed_tool_names:
        if name in LOYALTY_TOOL_NAMES:
            result = {"ok": False, "error": "tool_not_allowed", "message": LOYALTY_LOCKED}
        else:
            result = {"ok": False, "error": "tool_not_allowed", "message": f"Tool {name} không dùng trên page dịch vụ"}
        ok = False
        ms = int((time.monotonic() - started) * 1000)
        ctx.traces.append(ToolTrace(
            name=name, args_summary=_summarize(args), result_summary=_summarize(result), ms=ms, ok=ok,
        ))
        return result
    handler = HANDLERS.get(name)
    if handler is None:
        result = {"ok": False, "error": f"unknown_tool:{name}"}
        ok = False
    else:
        try:
            result = handler(ctx, args)
            ok = True
        except Exception as e:  # noqa: BLE001
            result = {"ok": False, "error": type(e).__name__, "message": str(e)[:200]}
            ok = False
    ms = int((time.monotonic() - started) * 1000)
    # Never put raw PII beyond masks already in handlers into the owner-visible summary
    safe_args = {k: ("***" if k in ("phone", "email") and v else v) for k, v in args.items()}
    ctx.traces.append(ToolTrace(
        name=name, args_summary=_summarize(safe_args), result_summary=_summarize(result), ms=ms, ok=ok,
    ))
    return result if isinstance(result, dict) else {"result": result}
