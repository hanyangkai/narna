"""What Nana does with vouchers and points in a customer's chat. No model is involved: every figure is stored."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from ..models import Shop, ShopConversation, ShopMessage, ShopOrder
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


MAX_WRONG, WRONG_WINDOW = 5, timedelta(hours=1)  # wrong codes one chat may type before codes are ignored for a while


def _words(text: str) -> tuple[list[str], list[str], bool]:
    """(tries at a code, plain words that may still name an open voucher, whether the customer said it is a code)."""
    tries, plain, said_any = [], [], False
    for m in _WORD.finditer(text):
        w = m.group(0)
        said, digit = bool(_SAID_CODE.search(text[:m.start()])), bool(re.search(r"\d", w))
        mixed = digit and bool(re.search(r"[A-Za-z]", w))
        if (w.isupper() or digit) and (said or mixed and (w.isupper() or w == text.strip())) or re.fullmatch(r"NN[A-Z2-9]{6}", w):
            tries.append(w.upper())
            said_any = said_any or said
        elif said or digit or w.isupper():
            plain.append(w.upper())
    return tries, plain, said_any


def _wrong_before(db: Session, conv: ShopConversation, now: datetime) -> int:
    rows = db.query(ShopMessage.meta_json).filter(
        ShopMessage.conversation_id == conv.id, ShopMessage.role == "customer", ShopMessage.created_at > now - WRONG_WINDOW,
        ShopMessage.meta_json.like('%"wrong_codes"%'))
    return sum(int(json.loads(raw).get("wrong_codes") or 0) for (raw,) in rows)


def _typed(db: Session, shop: Shop, conv: ShopConversation, msg: ShopMessage, text: str, now: datetime) -> tuple[LoyaltyVoucher | None, bool]:
    """(the shop's voucher named in the message, too many wrong codes). Wrong ones are noted on the message, so that nobody
    can find private codes by trying. A plain word only names a voucher that is open to everyone or made for this chat."""
    tries, plain, said = _words(text)
    if not tries and not plain:
        return None, False
    found = {v.code: v for v in db.query(LoyaltyVoucher).filter(
        LoyaltyVoucher.shop_id == shop.id, LoyaltyVoucher.status != "pending", LoyaltyVoucher.code.in_({*tries, *plain}))}
    open_ones = [v for c, v in found.items() if v.listed or v.conversation_id == conv.id]
    wrong = len({c for c in tries if c not in found})
    before = _wrong_before(db, conv, now) if tries else 0
    if wrong:
        msg.meta_json = json.dumps({**json.loads(msg.meta_json or "{}"), "wrong_codes": wrong}, ensure_ascii=False)
        db.flush()
    if tries and before + wrong > MAX_WRONG or before >= MAX_WRONG:
        return None, said  # the same answer for right and wrong codes; a code typed without saying so gets none
    return next((found[c] for c in tries if c in found), None) or next(iter(open_ones), None), False


def detect(db: Session, shop: Shop, conv: ShopConversation, msg: ShopMessage, text: str, now: datetime) -> dict[str, Any] | None:
    """What the customer wants, or None. Only counts wrong codes, changes nothing else."""
    v, locked = _typed(db, shop, conv, msg, text, now)
    ordering = has_order_intent(text) or bool(extract_contact(text))
    if locked:
        return {"do": "locked", "ordering": ordering}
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
    if intent["do"] == "locked":
        said = "Mình đã nhập sai mã nhiều lần nên shop tạm dừng nhận mã trong 1 giờ ạ."
        return ("", said) if intent["ordering"] else (f"{said} Mình cần gấp thì nhắn «gặp nhân viên» giúp em nhé.", "")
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
    if why and not vouchers.belongs_to(db, v, conv.id, order.phone if order else ""):
        # The customer may be writing from a new account: the phone number on the order settles it.
        if order is None and v.status == "active":
            conv.held_voucher_id = v.id
        said = f"{why}. Nếu là mã của mình thì đặt hàng bằng số điện thoại đã mua trước đây, em kiểm tra lại ạ."
        return ("", said) if ordering else (f"Dạ {said}", "")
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
