"""What Nana does with vouchers and points in a customer's chat. No model is involved: every figure is stored."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from ..models import Shop, ShopConversation, ShopOrder
from ..orders import extract_contact, has_order_intent
from ..textutil import format_vnd, normalize
from . import points, vouchers
from .models import LoyaltyVoucher

_REDEEM = re.compile(r"\bdoi (?:(\d{1,6})|het|tat ca|toan bo)(?: so)? diem\b")
_POINTS = re.compile(
    r"\b(?:tich|doi|cong|xem|kiem tra|check|con|may|bao nhieu|duoc|so)(?: (?!dia |thoi |dac |uu |quan |nhuoc )\w+){0,3} "
    r"(?<!dia )(?<!thoi )(?<!dac )(?<!uu )(?<!quan )(?<!nhuoc )diem\b(?! (?:giao|den|nhan|ban|hen|nao))")
_ASK = re.compile(r"\b(?:voucher|coupon|ma (?:giam|uu dai|khuyen mai|freeship|mien phi))\b")
_WORD = re.compile(r"(?<![\w@./-])[A-Za-z0-9]{4,20}(?![\w@/-])")
_SAID_CODE = re.compile(r"(?i)(?:mã|\bma|voucher|code|coupon)\s*(?:giảm giá|giam gia|là|la|:)?\s*$")


def _typed(db: Session, shop: Shop, text: str) -> LoyaltyVoucher | None:
    """The shop's voucher whose code is in the message. A plain word is only a code when written like one."""
    found = [m.group(0).upper() for m in _WORD.finditer(text)
             if m.group(0).isupper() or re.search(r"\d", m.group(0)) or _SAID_CODE.search(text[:m.start()])]
    if not found:
        return None
    return db.query(LoyaltyVoucher).filter(LoyaltyVoucher.shop_id == shop.id, LoyaltyVoucher.code.in_(found[:30])).first()


def detect(db: Session, shop: Shop, conv: ShopConversation, text: str, now: datetime) -> dict[str, Any] | None:
    """What the customer wants, or None. Changes nothing."""
    v = _typed(db, shop, text)
    ordering = has_order_intent(text) or bool(extract_contact(text))
    if v is not None:
        return {"do": "code", "voucher": v, "ordering": ordering}
    said = normalize(text)
    if points.program(db, shop.id).enabled:
        m = _REDEEM.search(said)
        if m:
            return {"do": "redeem", "points": int(m.group(1)) if m.group(1) else None}
        if _POINTS.search(said):
            return {"do": "points"}
    if _ASK.search(said) and not ordering and len(said.split()) <= 14:
        mine, public = vouchers.for_chat(db, conv, now)
        if mine or public:
            return {"do": "ask"}
    return None


def act(db: Session, shop: Shop, conv: ShopConversation, intent: dict[str, Any], now: datetime) -> tuple[str, str]:
    """(the whole answer, or "" to let Nana go on; a line to add to Nana's answer)."""
    if intent["do"] == "code":
        return _use_code(db, shop, conv, intent["voucher"], intent["ordering"], now)
    if intent["do"] == "ask":
        mine, public = vouchers.for_chat(db, conv, now)
        for v in mine:
            v.told_at = v.told_at or now
        return ("Dạ mình đang dùng được:\n" + "\n".join(f"• {vouchers.line(shop, v)}" for v in [*mine, *public])
                + "\nMình nhắn mã khi đặt hàng, em trừ vào đơn luôn nhé."), ""
    points.sync(db, shop.id)
    p = points.program(db, shop.id)
    have = points.chat_balance(db, conv)
    if intent["do"] == "redeem":
        try:
            v = points.redeem(db, shop, conv, have if intent["points"] is None else intent["points"], now)
        except vouchers.VoucherError as e:
            return f"Dạ {e} ạ. Cách tính: {points.describe(p)}.", ""
        return (f"Dạ em đã đổi điểm thành voucher cho mình.\n{vouchers.line(shop, v)}\nMình còn {points.chat_balance(db, conv)} điểm. "
                "Lần tới đặt hàng mình nhắn mã này để em trừ nhé."), ""
    said = f"Dạ mình đang có {have} điểm từ các đơn đặt trong chat này. Cách tính: {points.describe(p)}."
    if have >= p.min_redeem:
        said += f" Mình đổi được {format_vnd(have * p.point_value)}, nhắn «đổi {have} điểm» là em tạo voucher ngay ạ."
    return said + " Nếu mình từng mua ở nơi khác, nhắn «gặp nhân viên» để shop kiểm tra thêm nhé.", ""


def _use_code(db: Session, shop: Shop, conv: ShopConversation, v: LoyaltyVoucher, ordering: bool, now: datetime) -> tuple[str, str]:
    order = db.get(ShopOrder, conv.active_order_id) if conv.active_order_id else None
    if order is not None and order.status != "new":
        order = None
    already = order is not None and order.voucher_id == v.id
    why = None if already else vouchers.problem(db, v, now, conversation_id=conv.id, phone=order.phone if order else "")
    v.told_at = v.told_at or (now if v.conversation_id == conv.id else None)
    if why:
        return ("", f"{why} ạ.") if ordering else (f"Dạ {why} ạ. Mình cần em tư vấn sản phẩm nào không ạ?", "")
    if ordering:
        conv.held_voucher_id = v.id  # goes on the order this message creates or changes
        return "", ""
    if order is not None:
        try:
            vouchers.apply(db, order, v, now)
        except vouchers.VoucherError as e:
            conv.held_voucher_id = v.id
            return f"Dạ {e} ạ. Mình chọn thêm sản phẩm thì em trừ ngay nhé.", ""
        conv.held_voucher_id = None
        return f"Dạ {vouchers.applied_line(order, v)}", ""
    conv.held_voucher_id = v.id
    return (f"Dạ mã {v.code} dùng được ạ: {vouchers.offer(v)}, {vouchers.terms(shop, v)}. "
            "Mình cho em biết sản phẩm, số lượng, tên, số điện thoại và địa chỉ, em trừ vào đơn luôn nhé."), ""


def facts(db: Session, shop: Shop, conv: ShopConversation, now: datetime) -> list[str]:
    """Voucher facts the model may repeat; the reply check accepts exactly these."""
    mine, public = vouchers.for_chat(db, conv, now)
    out = [vouchers.line(shop, v) for v in public]
    out += [f"{vouchers.line(shop, v)} (riêng cho khách này)" for v in mine]
    order = db.get(ShopOrder, conv.active_order_id) if conv.active_order_id else None
    if order is not None and order.status == "new" and order.voucher_id:
        v = db.get(LoyaltyVoucher, order.voucher_id)
        if v is not None:
            out.append(f"Đơn #{order.id} của khách: {vouchers.applied_line(order, v)}")
    return out


def notice(db: Session, shop: Shop, conv: ShopConversation, now: datetime) -> str:
    """Tell a returning customer once about the voucher made for them while they could not be messaged."""
    if conv.held_voucher_id:
        return ""
    v = next((v for v in vouchers.for_chat(db, conv, now)[0] if v.told_at is None), None)
    if v is None:
        return ""
    v.told_at = now
    return f"Shop có voucher tặng riêng mình ạ. {vouchers.line(shop, v)}."
