"""Bring back customers who have not bought for a while: one personal voucher each.

Facebook only lets a shop message people who wrote in the last 24 hours, so most old customers cannot be messaged
by NARNA. They still get a voucher: Nana tells them when they write again, and the owner gets the text to send by hand.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from .. import page_profiles
from ..care import audience, text
from ..care.jobs import add_job
from ..care.models import CareJob
from ..models import Shop, ShopConversation
from ..plans import aware
from . import vouchers
from .models import LoyaltyBatch, LoyaltyVoucher

MAX_CUSTOMERS = 500
VOUCHER_DAYS = 14
TEXT = "Dạ {ten} ơi, lâu rồi mình chưa ghé {shop}. Shop tặng riêng mình voucher {uu_dai}, mã {ma}, dùng đến {han}. Xem voucher: {link}"
OPT_OUT = "Mình không muốn nhận ưu đãi nữa thì nhắn lại «đừng nhắn», shop sẽ dừng ạ."  # texts the owner sends by hand
OFFER_KEYS = ("kind", "value", "gift", "max_discount", "min_order", "ends_at")


def audience_for(db: Session, shop: Shop, days: int, now: datetime) -> list[dict[str, Any]]:
    """Customers whose last order is older than `days`, who did not ask to be left alone and hold no unused invitation."""
    from ..crm.customers import _phone_of, load_ctx
    from ..crm.followups import MARKETPLACES

    ctx = load_ctx(db, shop.id)
    direct = {o.customer_id for o in ctx.orders if o.status != "canceled" and o.channel not in MARKETPLACES}
    holding = {v.customer_id for v in db.query(LoyaltyVoucher).filter(
        LoyaltyVoucher.shop_id == shop.id, LoyaltyVoucher.source == "winback", LoyaltyVoucher.status == "active")
        if vouchers.problem(db, v, now) is None}
    out = []
    for cid, st in ctx.stats.items():
        if cid not in direct or cid in holding or st.last_order_at is None or st.last_order_at > now - timedelta(days=days):
            continue
        convs = [c for c in ctx.convs_by_customer.get(cid, []) if c.channel not in MARKETPLACES]
        tags = audience.tags_of(ctx.customers[cid])
        if audience.has_tag(tags, "Không nhắn") or any(audience.refuses(db, c, tags) for c in convs):
            continue
        conv = max((c for c in convs), key=lambda c: (c.channel in audience.PROMO_CHANNELS, c.last_customer_at is not None,
                                                      c.last_customer_at or c.created_at, c.id), default=None)
        phone = _phone_of(ctx, cid)
        if conv is None and not phone:
            continue
        out.append({"customer_id": cid, "conv": conv, "phone": phone, "last": st.last_order_at,
                    "why": audience.can_send(db, shop, conv, now, promo=True)})
    out.sort(key=lambda r: (r["why"] is not None, -r["last"].timestamp()))
    return out[:MAX_CUSTOMERS]


def draft(db: Session, shop: Shop, days: int, offer: dict[str, Any], now: datetime) -> tuple[LoyaltyBatch, list[dict[str, Any]]]:
    """Prepare an invitation. A new draft replaces the previous one."""
    people = audience_for(db, shop, days, now)
    db.query(LoyaltyBatch).filter(LoyaltyBatch.shop_id == shop.id, LoyaltyBatch.status == "draft").update({"status": "canceled"})
    offer = {k: offer[k] for k in OFFER_KEYS if offer.get(k)}
    check = vouchers.create(db, shop, **offer, source="winback")  # same checks as a real one
    db.delete(check)
    if offer.get("ends_at"):
        offer["ends_at"] = offer["ends_at"].isoformat()
    b = LoyaltyBatch(shop_id=shop.id, days=days, offer_json=json.dumps(offer, ensure_ascii=False), text=TEXT, status="draft")
    db.add(b)
    db.commit()
    return b, people


def send(db: Session, shop: Shop, b: LoyaltyBatch, now: datetime) -> dict[str, int]:
    """Make the vouchers and queue the messages that may go out. A batch is sent once."""
    offer = json.loads(b.offer_json or "{}")
    if offer.get("ends_at"):
        offer["ends_at"] = datetime.fromisoformat(offer["ends_at"])
        if offer["ends_at"] <= now:
            raise vouchers.VoucherError("Hạn dùng của voucher này đã qua, anh/chị ra lệnh lại nhé")
    if not db.query(LoyaltyBatch).filter(LoyaltyBatch.id == b.id, LoyaltyBatch.status == "draft").update({"status": "sent"}):
        db.rollback()
        raise vouchers.VoucherError("Đợt này đã gửi hoặc đã hủy")
    people = audience_for(db, shop, b.days, now)
    queued = 0
    for p in people:
        conv = p["conv"]
        v = vouchers.create(db, shop, **offer, source="winback", customer_id=p["customer_id"], batch_id=b.id,
                            conversation_id=conv.id if conv else None)
        if p["why"] is None:
            queued += add_job(db, shop.id, f"voucher:{v.id}", "voucher", v.id, conv.id, b.text, now)
    db.commit()
    return {"total": len(people), "queued": queued, "by_hand": len(people) - queued}


def cancel(db: Session, b: LoyaltyBatch) -> None:
    """Stops what has not gone out and switches off the unused vouchers."""
    ids = [i for (i,) in db.query(LoyaltyVoucher.id).filter(LoyaltyVoucher.batch_id == b.id)]
    b.status = "canceled"
    db.query(LoyaltyVoucher).filter(LoyaltyVoucher.batch_id == b.id).update({"status": "off"})
    db.query(CareJob).filter(CareJob.shop_id == b.shop_id, CareJob.kind == "voucher", CareJob.status == "scheduled",
                             CareJob.ref_id.in_(ids)).update({"status": "skipped", "detail": "Đợt gửi đã hủy"}, synchronize_session=False)
    db.commit()


def summary(db: Session, shop: Shop, b: LoyaltyBatch) -> dict[str, Any]:
    rows = db.query(LoyaltyVoucher).filter(LoyaltyVoucher.batch_id == b.id).all()
    used = vouchers.stats(db, rows).values()
    offer = json.loads(b.offer_json or "{}")
    offer.pop("ends_at", None)
    return {"id": b.id, "days": b.days, "status": b.status, "created_at": aware(b.created_at).isoformat(),
            "offer": vouchers.offer(LoyaltyVoucher(**{"value": 0, "gift": "", "max_discount": 0, **offer})),
            "customers": len(rows), "told": sum(1 for v in rows if v.told_at), "came_back": sum(1 for u in used if u["uses"]),
            "revenue": sum(u["revenue"] for u in used), "pending": sum(u["pending"] for u in used), "discount": sum(u["discount"] for u in used)}


def people(db: Session, shop: Shop, b: LoyaltyBatch) -> list[dict[str, Any]]:
    """Each customer of a sent batch, with the text ready to copy."""
    from ..crm.models import CrmCustomer, CrmIdentity

    rows = db.query(LoyaltyVoucher).filter(LoyaltyVoucher.batch_id == b.id).order_by(LoyaltyVoucher.id).all()
    ids = [v.customer_id for v in rows if v.customer_id]
    names = dict(db.query(CrmCustomer.id, CrmCustomer.display_name).filter(CrmCustomer.id.in_(ids)))
    phones = dict(db.query(CrmIdentity.customer_id, CrmIdentity.value).filter(CrmIdentity.kind == "phone", CrmIdentity.customer_id.in_(ids)))
    convs = {c.id: c for c in db.query(ShopConversation).filter(
        ShopConversation.id.in_([v.conversation_id for v in rows if v.conversation_id]))}
    page_pks = {c.page_pk for c in convs.values()}
    known_as = {pk: page_profiles.name_for(db, shop, next((c for c in convs.values() if c.page_pk == pk), None))
                for pk in page_pks | {None}}
    jobs = {j.ref_id: j for j in db.query(CareJob).filter(CareJob.shop_id == shop.id, CareJob.kind == "voucher",
                                                       CareJob.ref_id.in_([v.id for v in rows]))}
    used = vouchers.stats(db, rows)
    out = []
    for v in rows:
        job = jobs.get(v.id)
        state = ("used" if used[v.id]["uses"] else "told" if v.told_at else
                 "waiting" if job is not None and job.status in ("scheduled", "sending") else "by_hand")
        name = names.get(v.customer_id) or ""
        out.append({"voucher_id": v.id, "customer_id": v.customer_id, "name": name or phones.get(v.customer_id) or "Khách",
                    "phone": phones.get(v.customer_id, ""), "channel": convs[v.conversation_id].channel if v.conversation_id in convs else "", "code": v.code,
                    "state": state, "detail": job.detail if job is not None else "",
                    "text": text.render(b.text, {"ten": text.customer_name(name), "shop": known_as[convs[v.conversation_id].page_pk if v.conversation_id in convs else None], **vouchers.values(shop, v)}) + "\n" + OPT_OUT})
    return out
