"""The outbox: one row per message to one customer. Every rule is checked again at the moment of sending."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import event, func, insert, inspect, select
from sqlalchemy.orm import Session

from .. import config, page_profiles
from ..models import Shop, ShopConversation, ShopMessage, ShopOrder
from ..plans import aware
from ..textutil import format_vnd
from . import audience, text
from . import settings as care_settings
from .models import PROMO_KINDS, CareAppointment, CareCampaign, CareJob, CareSequence, CareSettings

logger = logging.getLogger("nana-shop")

ORDER_DELAY = timedelta(minutes=1)  # lets the owner undo a wrong tap
LATE_AFTER = timedelta(hours=3)  # an order or appointment message this late is worse than none
STUCK_AFTER = timedelta(minutes=10)
MAX_ERROR = 200


def _now() -> datetime:
    return datetime.now(timezone.utc)


def add_job(db: Session, shop_id: int, key: str, kind: str, ref_id: int, conversation_id: int | None, body: str,
            run_at: datetime, data: dict[str, Any] | None = None) -> bool:
    if db.query(CareJob.id).filter(CareJob.shop_id == shop_id, CareJob.key == key).first():
        return False
    db.add(CareJob(shop_id=shop_id, key=key, kind=kind, ref_id=ref_id, conversation_id=conversation_id, text=body,
                   run_at=run_at, data_json=json.dumps(data or {})))
    return True


def drop_waiting(db: Session, shop_id: int, kind: str, ref_id: int, why: str) -> int:
    return db.query(CareJob).filter(
        CareJob.shop_id == shop_id, CareJob.kind == kind, CareJob.ref_id == ref_id, CareJob.status == "scheduled",
    ).update({"status": "skipped", "detail": why, "updated_at": _now()}, synchronize_session=False)


def purge_conversation(db: Session, conversation_id: int) -> None:
    """Customer erasure: drop waiting and sent care messages, and the personal data on appointments."""
    db.query(CareJob).filter(CareJob.conversation_id == conversation_id).delete(synchronize_session=False)
    db.query(CareAppointment).filter(CareAppointment.conversation_id == conversation_id).delete(synchronize_session=False)


# ------------------------------------------------------------------------------- order status
@event.listens_for(ShopOrder, "after_update")
def _order_changed(_mapper: Any, connection: Any, order: ShopOrder) -> None:
    """Queue the owner's message whenever a status changes, whichever screen or carrier changed it."""
    history = inspect(order).attrs.status.history
    if not history.has_changes() or order.conversation_id is None or order.status not in care_settings.ORDER_EVENTS:
        return
    raw = connection.execute(select(CareSettings.data_json).where(CareSettings.shop_id == order.shop_id)).scalar()
    item = care_settings.parse(raw)["orders"][order.status]
    if raw is None or not item["on"]:
        return
    key = f"order:{order.id}:{order.status}"
    table = CareJob.__table__
    found = connection.execute(select(table.c.id, table.c.status).where(
        table.c.shop_id == order.shop_id, table.c.key == key)).first()
    values = {"text": item["text"], "run_at": _now() + ORDER_DELAY, "status": "scheduled", "detail": "", "updated_at": _now()}
    if found is None:
        connection.execute(insert(table).values(
            shop_id=order.shop_id, key=key, kind="order", ref_id=order.id, conversation_id=order.conversation_id,
            data_json=json.dumps({"status": order.status}), sent_text="", created_at=_now(), **values))
    elif found.status == "skipped":  # moved back and forth before anything was sent
        connection.execute(table.update().where(table.c.id == found.id).values(**values))


def _order_values(db: Session, order: ShopOrder) -> dict[str, str]:
    from ..shipping.models import ShopShipment

    try:
        items = json.loads(order.items_json or "[]")
    except json.JSONDecodeError:
        items = []
    ship = db.query(ShopShipment).filter(ShopShipment.order_id == order.id, ShopShipment.tracking_code != "").order_by(
        ShopShipment.id.desc()).first()
    return {"ma_don": str(order.id), "tong": format_vnd(order.total_amount or 0) if order.total_amount else "shop báo sau",
            "san_pham": ", ".join(f"{i.get('qty') or 1} x {i['name']}" for i in items if i.get("name")) or "đơn hàng",
            "ma_van_don": ship.tracking_code if ship else "shop báo sau"}


def _carrier_told(db: Session, order: ShopOrder, now: datetime) -> bool:
    """Shipping settings can already message the buyer: do not say the same thing twice."""
    from ..shipping.models import ShopShipment

    sent = db.query(func.max(ShopShipment.notify_sent_at)).filter(ShopShipment.order_id == order.id).scalar()
    return sent is not None and now - aware(sent) < timedelta(hours=1)


# ------------------------------------------------------------------------------- sending
def _values(db: Session, shop: Shop, job: CareJob, conv: ShopConversation | None, now: datetime) -> tuple[dict[str, str], str | None]:
    """(variables, reason to drop the message)."""
    base = {"shop": page_profiles.name_for(db, shop, conv), "ten": text.customer_name(conv.customer_name if conv else "")}
    data = json.loads(job.data_json or "{}")
    late = now - aware(job.run_at) > LATE_AFTER
    if job.kind == "order":
        order = db.get(ShopOrder, job.ref_id)
        if order is None or order.status != data.get("status"):
            return base, "Đơn đã đổi trạng thái"
        if late:
            return base, "Quá trễ để gửi"
        if _carrier_told(db, order, now):
            return base, "Phần vận chuyển đã nhắn khách rồi"
        return {**base, **_order_values(db, order), "ten": text.customer_name(order.customer_name or base["ten"])}, None
    if job.kind == "appointment":
        appt = db.get(CareAppointment, job.ref_id)
        if appt is None or appt.status != "booked" or int(aware(appt.start_at).timestamp()) != data.get("start"):
            return base, "Lịch đã đổi hoặc đã hủy"
        if late or aware(appt.start_at) <= now:
            return base, "Quá trễ để gửi"
        hour, day = text.clock(shop, aware(appt.start_at))
        return {**base, "ten": text.customer_name(appt.customer_name or base["ten"]), "dich_vu": appt.service or "hẹn",
                "gio": hour, "ngay": day}, None
    if job.kind == "voucher":
        from ..loyalty import vouchers

        v = db.get(vouchers.LoyaltyVoucher, job.ref_id)
        why = vouchers.problem(db, v, now) if v else "Voucher đã xóa"
        return ({**base, **vouchers.values(shop, v)} if v else base), why
    if job.kind == "sequence":
        seq = db.get(CareSequence, job.ref_id)
        if seq is None or not seq.enabled:
            return base, "Chuỗi đã tắt"
        since = datetime.fromtimestamp(data["since"], timezone.utc)
        wrote = conv is not None and db.query(ShopMessage.id).filter(
            ShopMessage.conversation_id == conv.id, ShopMessage.role.in_(("customer", "owner")),
            ShopMessage.created_at > since + timedelta(seconds=1)).first()
        if wrote:
            return base, "Hai bên đã nhắn tiếp"
        if seq.trigger == "quiet" and db.query(ShopOrder.id).filter(ShopOrder.conversation_id == job.conversation_id, ShopOrder.status != "canceled",
                                                                  ShopOrder.created_at > since - timedelta(days=1)).first():
            return base, "Khách đã đặt đơn"
        return base, None
    camp = db.get(CareCampaign, job.ref_id)
    return base, "Đợt gửi đã hủy" if camp is None or camp.status == "canceled" else None


def _deliver(db: Session, shop: Shop, conv: ShopConversation, body: str, job: CareJob, now: datetime) -> None:
    from ..channels import registry, service
    from ..engine import add_message

    if config.is_live() or not (conv.psid or "").startswith("demo-"):
        adapter, ref = registry.adapter_for_conversation_channel(conv.channel), service.ref_for_conversation(db, shop, conv)
        if adapter is None or ref is None:
            raise RuntimeError("Kênh của khách này chưa được kết nối")
        adapter.send_text(ref, conv.psid, body)
    add_message(db, conv, "bot", body, meta={"care": job.kind, "care_id": job.ref_id}, now=now)


def _ask_owner(db: Session, shop: Shop, job: CareJob, values: dict[str, str], why: str) -> None:
    """An order or appointment message that could not go: tell the shop so a person can call."""
    from ..workspace.models import ShopNotification

    what = f"đơn #{job.ref_id}" if job.kind == "order" else f"lịch hẹn {values.get('gio', '')} {values.get('ngay', '')}".strip()
    db.add(ShopNotification(shop_id=shop.id, kind="care", title=f"Chưa nhắn được {values['ten']} về {what}"[:255],
                            body=f"{why}. Anh/chị gọi hoặc nhắn khách giúp nhé.",
                            tab="sc-orders" if job.kind == "order" else "care-appointments"))


def send_job(db: Session, job: CareJob, now: datetime | None = None) -> str:
    """Send one claimed job. Returns its final status."""
    now = now or _now()
    shop = db.get(Shop, job.shop_id)
    conv = db.get(ShopConversation, job.conversation_id) if job.conversation_id else None
    if job.kind == "followup":
        from ..crm import autofollow

        return autofollow.send(db, job, shop, conv, now)
    promo = job.kind in PROMO_KINDS
    values, drop = _values(db, shop, job, conv, now)
    if drop is None and promo:
        morning = audience.quiet_until(shop, now)
        if morning is not None:
            job.status, job.run_at, job.detail = "scheduled", morning, "Chờ tới 8 giờ sáng"
            db.commit()
            return "scheduled"
    if drop is None:
        why = audience.can_send(db, shop, conv, now, promo=promo)
        if why:
            drop = why
            if not promo:
                _ask_owner(db, shop, job, values, why)
    if drop is not None:
        job.status, job.detail = "skipped", drop[:255]
        db.commit()
        return "skipped"
    body = text.render(job.text, values)
    try:
        _deliver(db, shop, conv, body, job, now)
        job.status, job.detail, job.sent_text, job.updated_at = "sent", "", body, now
        if job.kind == "voucher":
            from ..loyalty.models import LoyaltyVoucher

            db.query(LoyaltyVoucher).filter(LoyaltyVoucher.id == job.ref_id).update({"told_at": now})
    except Exception as e:  # noqa: BLE001 - one customer must not stop the others
        logger.warning("care job %s failed: %s", job.id, e)
        job.status, job.detail = "failed", f"Nền tảng không nhận tin: {str(e)[:MAX_ERROR]}"
        if not promo:
            _ask_owner(db, shop, job, values, "Nền tảng không nhận tin")
    db.commit()
    return job.status


def run_due(db: Session, now: datetime | None = None, limit: int = 20) -> int:
    """Send what is due. A job is claimed first, so two workers never send it twice; one that dies half-way is
    never sent again because the customer may already have it."""
    at = now or _now()
    db.query(CareJob).filter(CareJob.status == "sending", CareJob.updated_at < at - STUCK_AFTER).update(
        {"status": "failed", "detail": "Máy chủ khởi động lại khi đang gửi", "updated_at": at}, synchronize_session=False)
    db.commit()
    ids = [i for (i,) in db.query(CareJob.id).filter(CareJob.status == "scheduled", CareJob.run_at <= at)
           .order_by(CareJob.run_at, CareJob.id).limit(limit)]
    done = 0
    for job_id in ids:
        claimed = db.query(CareJob).filter(CareJob.id == job_id, CareJob.status == "scheduled").update(
            {"status": "sending", "updated_at": at}, synchronize_session=False)
        db.commit()
        if claimed:
            send_job(db, db.get(CareJob, job_id, populate_existing=True), at)
            done += 1
    return done
