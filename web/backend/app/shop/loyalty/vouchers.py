"""Voucher rules: who may use one, how much it takes off, and putting it on an order."""

from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import config
from ..care.audience import customer_of
from ..care.text import zone
from ..crm.identity import sync_shop
from ..crm.models import CrmIdentity
from ..crm.records import norm_phone
from ..models import Shop, ShopConversation, ShopOrder
from ..orders import compute_total, order_dict
from ..plans import aware
from ..textutil import format_vnd
from .models import LoyaltyPoint, LoyaltyVoucher

CODE = re.compile(r"[A-Z0-9]{4,20}")
_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L
MAX_ACTIVE = 200  # vouchers the shop makes for everyone; personal ones are not counted
OPEN_ORDER = ("new", "confirmed")  # later the parcel already carries the amount to collect


class VoucherError(ValueError):
    pass


def new_code(db: Session, shop_id: int, prefix: str = "NN") -> str:
    while True:
        code = prefix + "".join(secrets.choice(_LETTERS) for _ in range(6))
        if by_code(db, shop_id, code) is None:
            return code


def by_code(db: Session, shop_id: int, code: str) -> LoyaltyVoucher | None:
    return db.query(LoyaltyVoucher).filter(
        LoyaltyVoucher.shop_id == shop_id, LoyaltyVoucher.code == code.strip().upper()).first()


def create(db: Session, shop: Shop, *, kind: str, value: int = 0, gift: str = "", code: str = "", max_discount: int = 0,
           min_order: int = 0, max_uses: int = 0, per_customer: int = 1, ends_at: datetime | None = None, listed: bool = True,
           source: str = "owner", customer_id: int | None = None, conversation_id: int | None = None,
           batch_id: int | None = None, status: str = "active") -> LoyaltyVoucher:
    """Validates and adds the voucher. The caller commits."""
    if kind == "percent" and not 1 <= value <= 100:
        raise VoucherError("Phần trăm giảm phải từ 1 đến 100")
    if kind == "amount" and not 1000 <= value <= 100_000_000:
        raise VoucherError("Số tiền giảm phải từ 1.000đ đến 100 triệu")
    if kind == "gift" and not gift.strip():
        raise VoucherError("Nhập món quà tặng")
    if min(max_discount, min_order, max_uses, per_customer) < 0 or max(max_discount, min_order, max_uses, per_customer) > 1_000_000_000:
        raise VoucherError("Số không hợp lệ")
    if kind == "amount" and min_order and value > min_order:
        raise VoucherError("Mức giảm đang lớn hơn đơn tối thiểu")
    if ends_at is not None and aware(ends_at) <= datetime.now(timezone.utc):
        raise VoucherError("Hạn dùng đã qua")
    code = code.strip().upper()
    if code:
        if not CODE.fullmatch(code):
            raise VoucherError("Mã gồm 4 đến 20 chữ cái không dấu hoặc số, viết liền")
        taken = by_code(db, shop.id, code)
        if taken is not None and taken.status == "pending":  # a draft holds nothing
            db.delete(taken)
            db.flush()
        elif taken is not None:
            raise VoucherError(f"Mã {code} đã có rồi, anh/chị chọn mã khác nhé")
    personal = source != "owner"
    if not personal:
        _check_room(db, shop.id)
    v = LoyaltyVoucher(
        shop_id=shop.id, code=code or new_code(db, shop.id), token=secrets.token_urlsafe(12), kind=kind,
        value=value if kind in ("percent", "amount") else 0, gift=gift.strip()[:120] if kind == "gift" else "",
        max_discount=max_discount if kind == "percent" else 0, min_order=min_order, max_uses=1 if personal else max_uses,
        per_customer=1 if personal else per_customer, ends_at=ends_at, status=status, listed=listed and not personal,
        source=source, customer_id=customer_id, conversation_id=conversation_id, batch_id=batch_id)
    db.add(v)
    db.flush()
    return v


def turn_on(db: Session, v: LoyaltyVoucher) -> None:
    """Switch a voucher on again. The caller commits."""
    if db.query(LoyaltyPoint.id).filter(LoyaltyPoint.shop_id == v.shop_id, LoyaltyPoint.key == f"refund:{v.id}").first():
        raise VoucherError(f"Mã {v.code} đã được hoàn điểm cho khách nên không bật lại được")
    v.status = "active"


def _check_room(db: Session, shop_id: int) -> None:
    if db.query(LoyaltyVoucher.id).filter(
            LoyaltyVoucher.shop_id == shop_id, LoyaltyVoucher.source == "owner", LoyaltyVoucher.status == "active").count() >= MAX_ACTIVE:
        raise VoucherError(f"Đang có {MAX_ACTIVE} voucher bật, tắt bớt rồi tạo thêm nhé")


def risk(kind: str, value: int, min_order: int) -> str:
    """Why this voucher could cost the shop a lot, or "". The owner then has to confirm it by name."""
    if kind == "percent" and value > 50:
        return f"giảm tới {value}%"
    return "không có đơn tối thiểu, đơn nhỏ hơn mức giảm sẽ thành 0đ" if kind == "amount" and not min_order else ""


def draft(db: Session, shop: Shop, **fields: Any) -> LoyaltyVoucher:
    """A voucher nobody can use yet. The shop has one draft at a time. The caller commits."""
    db.query(LoyaltyVoucher).filter(LoyaltyVoucher.shop_id == shop.id, LoyaltyVoucher.status == "pending").delete()
    return create(db, shop, **fields, status="pending")


def confirm(db: Session, v: LoyaltyVoucher, now: datetime) -> None:
    """Make a draft usable, once. The caller commits."""
    if v.ends_at is not None and aware(v.ends_at) <= now:
        raise VoucherError("Hạn dùng đã qua, anh/chị ra lệnh lại nhé")
    if v.source == "owner":
        _check_room(db, v.shop_id)
    if not db.query(LoyaltyVoucher).filter(LoyaltyVoucher.id == v.id, LoyaltyVoucher.status == "pending").update({"status": "active"}):
        raise VoucherError("Voucher này không còn chờ xác nhận")


# ------------------------------------------------------------------------------- words
def offer(v: LoyaltyVoucher) -> str:
    if v.kind == "percent":
        return f"giảm {v.value}%" + (f" (tối đa {format_vnd(v.max_discount)})" if v.max_discount else "")
    if v.kind == "amount":
        return f"giảm {format_vnd(v.value)}"
    return "miễn phí ship" if v.kind == "freeship" else f"tặng {v.gift}"


def last_day(shop: Shop, v: LoyaltyVoucher) -> str:
    return aware(v.ends_at).astimezone(zone(shop)).strftime("%d/%m/%Y") if v.ends_at else ""


def terms(shop: Shop, v: LoyaltyVoucher) -> str:
    parts = [f"cho đơn từ {format_vnd(v.min_order)}"] if v.min_order else []
    parts.append(f"dùng đến hết {last_day(shop, v)}" if v.ends_at else "không giới hạn ngày")
    return ", ".join(parts)


def line(shop: Shop, v: LoyaltyVoucher) -> str:
    return f"Mã {v.code}: {offer(v)}, {terms(shop, v)}"


def link(v: LoyaltyVoucher) -> str:
    return f"{config.workspace_url()}/v/{v.token}"


def values(shop: Shop, v: LoyaltyVoucher) -> dict[str, str]:
    return {"uu_dai": offer(v) + (f" cho đơn từ {format_vnd(v.min_order)}" if v.min_order else ""), "ma": v.code,
            "han": last_day(shop, v) or "không giới hạn", "link": link(v)}


# ------------------------------------------------------------------------------- rules
def _uses(db: Session, v: LoyaltyVoucher, skip_order: int | None = None) -> Any:
    """Orders holding the voucher. A canceled order gives it back; the owner's test chat never counts."""
    q = db.query(ShopOrder).filter(ShopOrder.voucher_id == v.id, ShopOrder.status != "canceled", ShopOrder.source != "playground")
    return q.filter(ShopOrder.id != skip_order) if skip_order else q


def belongs_to(db: Session, v: LoyaltyVoucher, conversation_id: int | None, phone: str) -> bool:
    """Whether a personal voucher was made for the customer of this chat or phone number."""
    if v.customer_id is None or conversation_id is not None and conversation_id == v.conversation_id:
        return True
    conv = db.get(ShopConversation, conversation_id) if conversation_id is not None else None
    if conv is not None:
        c = customer_of(db, conv)
        if c is None:
            db.flush()
            sync_shop(db, v.shop_id)
            c = customer_of(db, conv)
        if c is not None and c.id == v.customer_id:
            return True
    number = norm_phone(phone)
    return bool(number) and db.query(CrmIdentity.id).filter(
        CrmIdentity.shop_id == v.shop_id, CrmIdentity.kind == "phone", CrmIdentity.value == number,
        CrmIdentity.customer_id == v.customer_id).first() is not None


def problem(db: Session, v: LoyaltyVoucher, now: datetime, *, conversation_id: int | None = None, phone: str = "",
            skip_order: int | None = None) -> str | None:
    """Why the voucher cannot be used, or None."""
    if v.status != "active":
        return f"Mã {v.code} đã ngừng áp dụng"
    if v.ends_at is not None and aware(v.ends_at) < now:
        return f"Mã {v.code} đã hết hạn"
    if (conversation_id is not None or phone) and not belongs_to(db, v, conversation_id, phone):
        return f"Mã {v.code} tặng riêng cho khách khác"
    uses = _uses(db, v, skip_order)
    if v.max_uses and uses.count() >= v.max_uses:
        return f"Mã {v.code} đã hết lượt dùng"
    mine = [ShopOrder.conversation_id == conversation_id] if conversation_id else []
    if phone:
        mine.append(ShopOrder.phone == phone)
    if v.per_customer and mine and uses.filter(or_(*mine)).count() >= v.per_customer:
        return f"Mình đã dùng mã {v.code} rồi"
    return None


def subtotal(order: ShopOrder) -> int:
    """Before the discount. Orders typed in by hand may have a total and no item prices."""
    return compute_total(order_dict(order)["items"]) or (order.total_amount or 0) + (order.discount_amount or 0)


def discount(v: LoyaltyVoucher, amount: int) -> int:
    if v.kind == "amount":
        return min(v.value, amount)
    if v.kind == "percent":
        cut = amount * v.value // 100
        return min(cut, v.max_discount) if v.max_discount else cut
    return 0


def clear(order: ShopOrder) -> None:
    order.total_amount = (order.total_amount or 0) + (order.discount_amount or 0)
    order.discount_amount, order.voucher_id, order.voucher_code = 0, None, ""


def apply(db: Session, order: ShopOrder, v: LoyaltyVoucher, now: datetime) -> None:
    """Put the voucher on the order (replacing any other one) or raise. The caller commits."""
    # Two customers taking the last use at the same moment wait for each other here.
    db.query(LoyaltyVoucher.id).filter(LoyaltyVoucher.id == v.id).with_for_update().first()
    # A voucher already on the order was promised to the customer: only the order's size can take it off again.
    why = None if order.voucher_id == v.id else problem(db, v, now, conversation_id=order.conversation_id, phone=order.phone)
    if order.voucher_id != v.id and v.customer_id is not None and order.conversation_id is None and not order.phone:
        why = why or f"Mã {v.code} tặng riêng một khách, đơn cần có số điện thoại để kiểm tra"
    if why:
        raise VoucherError(why)
    before = subtotal(order)
    if v.kind in ("amount", "percent") and not before:
        raise VoucherError(f"Đơn chưa có tổng tiền nên chưa trừ được mã {v.code}")
    if before < v.min_order:
        raise VoucherError(f"Mã {v.code} dùng cho đơn từ {format_vnd(v.min_order)}, đơn này mới {format_vnd(before)}")
    order.discount_amount = discount(v, before)
    order.total_amount = before - order.discount_amount
    order.voucher_id, order.voucher_code = v.id, v.code
    db.flush()


def applied_line(order: ShopOrder, v: LoyaltyVoucher) -> str:
    if order.discount_amount:
        return f"Shop đã áp mã {v.code}: giảm {format_vnd(order.discount_amount)}, tổng còn {format_vnd(order.total_amount)}."
    return f"Shop đã ghi mã {v.code} ({offer(v)}) vào đơn."


def on_order(db: Session, conv: ShopConversation, order: ShopOrder, now: datetime) -> str:
    """After the chat created or changed the order: use the code typed earlier, or work the discount out again.
    Returns what to tell the customer, or "" when nothing changed."""
    held = db.get(LoyaltyVoucher, conv.held_voucher_id) if conv.held_voucher_id else None
    v = held or (db.get(LoyaltyVoucher, order.voucher_id) if order.voucher_id else None)
    if v is None:
        return ""
    before = (order.voucher_id, order.discount_amount, order.total_amount)
    try:
        apply(db, order, v, now)
    except VoucherError as e:
        if order.voucher_id == v.id:
            clear(order)
            conv.held_voucher_id = v.id  # adding one more item may bring it back
            return f"{e}, nên shop chưa trừ ạ."
        return ""
    conv.held_voucher_id = None
    return applied_line(order, v) if before != (order.voucher_id, order.discount_amount, order.total_amount) else ""


def for_chat(db: Session, conv: ShopConversation, now: datetime) -> tuple[list[LoyaltyVoucher], list[LoyaltyVoucher]]:
    """(vouchers made for this chat, vouchers open to everyone) that can be used now."""
    rows = db.query(LoyaltyVoucher).filter(
        LoyaltyVoucher.shop_id == conv.shop_id, LoyaltyVoucher.status == "active",
        or_(LoyaltyVoucher.ends_at.is_(None), LoyaltyVoucher.ends_at > now),
        or_(LoyaltyVoucher.conversation_id == conv.id, LoyaltyVoucher.listed.is_(True))).order_by(LoyaltyVoucher.id.desc()).limit(20)
    good = [v for v in rows if problem(db, v, now, conversation_id=conv.id) is None]
    return [v for v in good if v.conversation_id == conv.id][:5], [v for v in good if v.conversation_id != conv.id][:5]


def stats(db: Session, vouchers: list[LoyaltyVoucher]) -> dict[int, dict[str, int]]:
    """Uses, money given away and money brought in, per voucher. Only completed orders are revenue; the rest is `pending`."""
    out = {v.id: {"uses": 0, "discount": 0, "revenue": 0, "pending": 0} for v in vouchers}
    if out:
        rows = db.query(ShopOrder.voucher_id, ShopOrder.status, func.count(ShopOrder.id), func.sum(ShopOrder.discount_amount),
                        func.sum(ShopOrder.total_amount)).filter(
            ShopOrder.shop_id == vouchers[0].shop_id, ShopOrder.voucher_id.isnot(None), ShopOrder.status != "canceled",
            ShopOrder.source != "playground").group_by(ShopOrder.voucher_id, ShopOrder.status)
        for vid, status, n, cut, money in rows:
            if vid in out:
                out[vid]["uses"] += n
                out[vid]["discount"] += int(cut or 0)
                out[vid]["revenue" if status == "completed" else "pending"] += int(money or 0)
    return out


def end_of_day(shop: Shop, now: datetime, days: int) -> datetime:
    local = (now.astimezone(zone(shop)) + timedelta(days=days)).replace(hour=23, minute=59, second=59, microsecond=0)
    return local.astimezone(timezone.utc)
