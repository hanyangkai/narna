"""Points: earned when an order is completed, taken back when it stops being completed, spent on a personal voucher."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..care.audience import customer_of
from ..models import Shop, ShopConversation, ShopOrder
from ..plans import aware
from ..textutil import format_vnd
from . import vouchers
from .models import LoyaltyPoint, LoyaltyProgram, LoyaltyVoucher

VOUCHER_DAYS = 30


def program(db: Session, shop_id: int) -> LoyaltyProgram:
    return db.get(LoyaltyProgram, shop_id) or LoyaltyProgram(
        shop_id=shop_id, enabled=False, vnd_per_point=10_000, point_value=300, min_redeem=50, include_past=False)


def configure(db: Session, shop: Shop, now: datetime, **changes: Any) -> LoyaltyProgram:
    p = program(db, shop.id)
    was_on = p.enabled
    for key, value in changes.items():
        if value is not None:
            setattr(p, key, value)
    if not (100 <= p.vnd_per_point <= 100_000_000 and 1 <= p.point_value <= p.vnd_per_point and 1 <= p.min_redeem <= 100_000):
        db.rollback()
        raise vouchers.VoucherError("Mức điểm chưa hợp lý: giá trị 1 điểm phải nhỏ hơn số tiền cần mua để có 1 điểm")
    if p.enabled and not was_on:
        p.started_at = now
    db.add(p)
    db.commit()
    sync(db, shop.id)
    return p


def describe(p: LoyaltyProgram) -> str:
    return (f"mua {format_vnd(p.vnd_per_point)} được 1 điểm, 1 điểm đổi được {format_vnd(p.point_value)} "
            f"(hoàn {p.point_value * 100 / p.vnd_per_point:.1f}%), đổi từ {p.min_redeem} điểm").replace(".0%", "%")


def sync(db: Session, shop_id: int) -> int:
    """Bring the ledger in line with the orders, whichever screen or carrier changed them."""
    from ..crm.customers import load_ctx
    from ..crm.followups import MARKETPLACES

    p = program(db, shop_id)
    if not p.enabled:
        return 0
    db.query(LoyaltyProgram.shop_id).filter(LoyaltyProgram.shop_id == shop_id).with_for_update().first()  # one at a time
    net, rows = func.sum(LoyaltyPoint.points), func.count(LoyaltyPoint.id)
    held = db.query(LoyaltyPoint.order_id, net, rows).filter(LoyaltyPoint.shop_id == shop_id, LoyaltyPoint.order_id.isnot(None)).group_by(
        LoyaltyPoint.order_id)
    in_debt = set()
    for order_id, have, n in held.join(ShopOrder, ShopOrder.id == LoyaltyPoint.order_id).filter(
            ShopOrder.status != "completed").having(net > 0).all():
        earned = db.query(LoyaltyPoint).filter(LoyaltyPoint.shop_id == shop_id, LoyaltyPoint.order_id == order_id).order_by(
            LoyaltyPoint.id.desc()).first()
        # Rows alternate: earned, taken back, earned again...
        db.add(LoyaltyPoint(shop_id=shop_id, customer_id=earned.customer_id, conversation_id=earned.conversation_id, order_id=order_id,
                            points=-have, key=f"reverse:{order_id}:{(n + 1) // 2}", note=f"Đơn #{order_id} không còn hoàn thành"))
        in_debt.add(earned.customer_id)
    db.flush()
    for customer_id in in_debt:
        if balance(db, shop_id, customer_id) < 0:
            _switch_off_unused(db, shop_id, customer_id)
    ledger = {order_id: (have, n) for order_id, have, n in held}
    q = db.query(ShopOrder).filter(
        ShopOrder.shop_id == shop_id, ShopOrder.status == "completed", ShopOrder.total_amount >= p.vnd_per_point,
        ShopOrder.source.notin_([*MARKETPLACES, "playground"]))
    orders = [o for o in q.order_by(ShopOrder.id) if ledger.get(o.id, (0, 0))[0] <= 0
              and (p.include_past or p.started_at is None or aware(o.updated_at) >= aware(p.started_at))]
    owner = {o.id: o.customer_id for o in load_ctx(db, shop_id).orders} if orders else {}
    count = 0
    for o in orders:
        if owner.get(o.id):
            again = ledger.get(o.id, (0, 0))[1] // 2
            db.add(LoyaltyPoint(shop_id=shop_id, customer_id=owner[o.id], conversation_id=o.conversation_id, order_id=o.id,
                                points=o.total_amount // p.vnd_per_point, key=f"order:{o.id}" + (f":{again + 1}" if again else ""),
                                note=f"Đơn #{o.id}"))
            count += 1
    db.commit()
    return count


def _switch_off_unused(db: Session, shop_id: int, customer_id: int) -> None:
    """Vouchers bought with points the customer no longer has, giving back what they cost. One already on an order stays."""
    mine = db.query(LoyaltyVoucher).filter(LoyaltyVoucher.shop_id == shop_id, LoyaltyVoucher.customer_id == customer_id,
                                           LoyaltyVoucher.source == "points", LoyaltyVoucher.status == "active").all()
    used = vouchers.stats(db, mine)
    for v in mine:
        if not used[v.id]["uses"]:
            v.status = "off"
            spent = db.query(LoyaltyPoint).filter(LoyaltyPoint.shop_id == shop_id, LoyaltyPoint.key == f"redeem:{v.id}").first()
            if spent is not None:
                db.add(LoyaltyPoint(shop_id=shop_id, customer_id=customer_id, conversation_id=spent.conversation_id, points=-spent.points,
                                    key=f"refund:{v.id}", note=f"Hoàn điểm voucher {v.code}"))


def sync_all(db: Session) -> None:
    for (shop_id,) in db.query(LoyaltyProgram.shop_id).filter(LoyaltyProgram.enabled.is_(True)).all():
        sync(db, shop_id)


def balance(db: Session, shop_id: int, customer_id: int) -> int:
    return int(db.query(func.sum(LoyaltyPoint.points)).filter(
        LoyaltyPoint.shop_id == shop_id, LoyaltyPoint.customer_id == customer_id).scalar() or 0)


def chat_balance(db: Session, conv: ShopConversation) -> int:
    """Points this chat may see and spend: those earned here. Anyone can type someone else's phone number in an
    order and be joined to that profile, so points from elsewhere are left to a person."""
    c = customer_of(db, conv)
    if c is None:
        return 0
    here = int(db.query(func.sum(LoyaltyPoint.points)).filter(
        LoyaltyPoint.shop_id == conv.shop_id, LoyaltyPoint.conversation_id == conv.id).scalar() or 0)
    return max(min(here, balance(db, conv.shop_id, c.id)), 0)


def adjust(db: Session, shop_id: int, customer_id: int, points: int, now: datetime, conversation_id: int | None = None) -> int:
    """The owner adds or takes points by hand. Returns the new balance."""
    have = balance(db, shop_id, customer_id)
    if not points or abs(points) > 1_000_000 or points < 0 and have + points < 0:
        raise vouchers.VoucherError(f"Khách đang có {have} điểm, không trừ quá số này được" if points < 0 else "Số điểm không hợp lệ")
    db.add(LoyaltyPoint(shop_id=shop_id, customer_id=customer_id, conversation_id=conversation_id, points=points,
                        key=f"hand:{customer_id}:{now.timestamp()}", note="Shop chỉnh tay"))
    db.commit()
    return have + points


def redeem(db: Session, shop: Shop, conv: ShopConversation, points: int, now: datetime) -> LoyaltyVoucher:
    """Turn the chat's own points into a personal voucher. The caller commits."""
    p = program(db, shop.id)
    db.query(LoyaltyProgram.shop_id).filter(LoyaltyProgram.shop_id == shop.id).with_for_update().first()  # one at a time
    have = chat_balance(db, conv)
    if points < p.min_redeem:
        raise vouchers.VoucherError(f"Shop đổi từ {p.min_redeem} điểm trở lên")
    if points > have:
        raise vouchers.VoucherError(f"Mình đang có {have} điểm, chưa đủ {points} điểm")
    c = customer_of(db, conv)
    v = vouchers.create(db, shop, kind="amount", value=max(points * p.point_value, 1000), source="points",
                        customer_id=c.id, conversation_id=conv.id, ends_at=vouchers.end_of_day(shop, now, VOUCHER_DAYS))
    v.told_at = now
    db.add(LoyaltyPoint(shop_id=shop.id, customer_id=c.id, conversation_id=conv.id, points=-points, key=f"redeem:{v.id}",
                        note=f"Đổi voucher {v.code}"))
    db.flush()
    return v


def members(db: Session, shop_id: int, limit: int = 100) -> list[dict[str, Any]]:
    from ..crm.models import CrmCustomer, CrmIdentity

    total = func.sum(LoyaltyPoint.points)
    rows = db.query(CrmCustomer, total).join(LoyaltyPoint, LoyaltyPoint.customer_id == CrmCustomer.id).filter(
        LoyaltyPoint.shop_id == shop_id, CrmCustomer.shop_id == shop_id).group_by(CrmCustomer.id).order_by(total.desc()).limit(limit).all()
    phones = dict(db.query(CrmIdentity.customer_id, CrmIdentity.value).filter(
        CrmIdentity.shop_id == shop_id, CrmIdentity.kind == "phone", CrmIdentity.customer_id.in_([c.id for c, _ in rows])))
    return [{"customer_id": c.id, "name": c.display_name or phones.get(c.id) or f"Khách #{c.id}", "phone": phones.get(c.id, ""),
             "points": int(n or 0)} for c, n in rows]


def program_dict(p: LoyaltyProgram) -> dict[str, Any]:
    return {k: getattr(p, k) for k in ("enabled", "vnd_per_point", "point_value", "min_redeem", "include_past")} | {"summary": describe(p)}
