"""Record of every message sent from the follow-up queue, and the limit of one per customer per 24 hours."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, update
from sqlalchemy.orm import Session

from ..care.models import PROMO_KINDS, CareJob
from ..models import ShopConversation
from ..plans import aware
from .models import CrmCustomer, CrmFollowupSend, CrmIdentity

EVERY = timedelta(hours=24)
STUCK_AFTER = timedelta(minutes=10)
OUT = ("sending", "sent")  # "sending" counts too: the customer may already have it


def messaged_customers(db: Session, shop_id: int, now: datetime, *, care: bool = True) -> set[int]:
    """Customers who got a follow-up in the last 24 hours. With `care`, also the follow-up steps, bulk messages and
    vouchers sent by app.shop.care, so one customer is not chased from two places."""
    since = now - EVERY
    out = {cid for (cid,) in db.query(CrmFollowupSend.customer_id).filter(
        CrmFollowupSend.shop_id == shop_id, CrmFollowupSend.status.in_(OUT), CrmFollowupSend.reason != "waiting",
        CrmFollowupSend.created_at > since)}
    if care:
        q = db.query(CrmIdentity.customer_id).join(ShopConversation, and_(
            ShopConversation.shop_id == CrmIdentity.shop_id, ShopConversation.psid == CrmIdentity.value,
            func.lower(ShopConversation.channel) == CrmIdentity.channel)).join(
            CareJob, CareJob.conversation_id == ShopConversation.id)
        out |= {cid for (cid,) in q.filter(
            CrmIdentity.shop_id == shop_id, CrmIdentity.kind == "handle", CareJob.shop_id == shop_id,
            CareJob.kind.in_(PROMO_KINDS), CareJob.status.in_(OUT), CareJob.updated_at > since)}
    return out


def auto_sent(db: Session, conversation_id: int) -> bool:
    return db.query(CrmFollowupSend.id).filter(
        CrmFollowupSend.conversation_id == conversation_id, CrmFollowupSend.mode == "auto",
        CrmFollowupSend.status.in_(OUT)).first() is not None


def record(db: Session, shop_id: int, customer_id: int, conversation_id: int | None, key: str, reason: str, *,
           mode: str, approved_by: str, text: str, now: datetime, status: str = "sending", detail: str = "") -> CrmFollowupSend:
    row = CrmFollowupSend(shop_id=shop_id, customer_id=customer_id, conversation_id=conversation_id, key=key, reason=reason,
                          mode=mode, approved_by=approved_by[:120], text=text, status=status, detail=detail[:255], created_at=now)
    db.add(row)
    db.commit()
    return row


def reserve(db: Session, shop_id: int, customer_id: int, conversation_id: int, key: str, reason: str, *,
            mode: str, approved_by: str, text: str, now: datetime) -> CrmFollowupSend | None:
    """Take the customer's one follow-up for these 24 hours before sending. None when it is already taken."""
    # Writing the customer row locks it until the commit, so two sends at the same moment cannot both pass the check.
    db.execute(update(CrmCustomer).where(CrmCustomer.id == customer_id).values(updated_at=CrmCustomer.updated_at)
               .execution_options(synchronize_session=False))
    if reason != "waiting" and customer_id in messaged_customers(db, shop_id, now):
        db.rollback()
        return None
    return record(db, shop_id, customer_id, conversation_id, key, reason, mode=mode, approved_by=approved_by, text=text, now=now)


def finish(db: Session, row: CrmFollowupSend, status: str, detail: str = "") -> None:
    row.status, row.detail = status, detail[:255]
    db.commit()


def history(db: Session, shop_id: int, now: datetime, limit: int) -> list[dict[str, Any]]:
    rows = db.query(CrmFollowupSend, CrmCustomer.display_name).outerjoin(
        CrmCustomer, CrmCustomer.id == CrmFollowupSend.customer_id).filter(CrmFollowupSend.shop_id == shop_id)
    out = []
    for r, name in rows.order_by(CrmFollowupSend.id.desc()).limit(limit):
        lost = r.status == "sending" and now - aware(r.created_at) > STUCK_AFTER
        out.append({"id": r.id, "customer_id": r.customer_id, "name": name or f"Khách #{r.customer_id}", "reason": r.reason,
                    "mode": r.mode, "approved_by": r.approved_by, "text": r.text, "status": "unknown" if lost else r.status,
                    "detail": "Máy chủ dừng khi đang gửi, không rõ khách đã nhận chưa" if lost else r.detail,
                    "at": aware(r.created_at).isoformat()})
    return out
