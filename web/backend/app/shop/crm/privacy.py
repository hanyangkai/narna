"""Privacy: purge CRM profiles together with the chat/order data they point at."""

from __future__ import annotations

from typing import Any, Callable

from sqlalchemy.orm import Session

from ..models import ShopOrder
from .models import CrmCustomer, CrmFollowupDone, CrmFollowupSend, CrmIdentity, CrmLead, CrmNote, CrmReminder
from .records import norm_phone


def purge_customers(db: Session, customer_ids: set[int]) -> dict[str, Any]:
    """Delete profiles, identities, leads, notes and reminders. Returns the handles/phones that were linked.

    Does not commit; the caller commits once.
    """
    out: dict[str, Any] = {"profiles": 0, "handles": set(), "phones": set()}
    if not customer_ids:
        return out
    for i in db.query(CrmIdentity).filter(CrmIdentity.customer_id.in_(customer_ids)):
        if i.kind != "email":  # nothing outside the profile is keyed by email
            out["phones" if i.kind == "phone" else "handles"].add((i.shop_id, i.value))
    db.query(CrmIdentity).filter(CrmIdentity.customer_id.in_(customer_ids)).delete(synchronize_session=False)
    db.query(CrmLead).filter(CrmLead.customer_id.in_(customer_ids)).delete(synchronize_session=False)
    db.query(CrmNote).filter(CrmNote.customer_id.in_(customer_ids)).delete(synchronize_session=False)
    db.query(CrmFollowupDone).filter(CrmFollowupDone.customer_id.in_(customer_ids)).delete(synchronize_session=False)
    db.query(CrmFollowupSend).filter(CrmFollowupSend.customer_id.in_(customer_ids)).delete(synchronize_session=False)
    db.query(CrmReminder).filter(CrmReminder.customer_id.in_(customer_ids)).delete(synchronize_session=False)
    from ..loyalty.models import LoyaltyPoint, LoyaltyVoucher

    db.query(LoyaltyPoint).filter(LoyaltyPoint.customer_id.in_(customer_ids)).delete(synchronize_session=False)
    db.query(LoyaltyVoucher).filter(LoyaltyVoucher.customer_id.in_(customer_ids), LoyaltyVoucher.status == "pending").delete(synchronize_session=False)
    db.query(LoyaltyVoucher).filter(LoyaltyVoucher.customer_id.in_(customer_ids)).update(
        {"customer_id": None, "conversation_id": None, "status": "off"}, synchronize_session=False)
    out["profiles"] = db.query(CrmCustomer).filter(CrmCustomer.id.in_(customer_ids)).delete(synchronize_session=False)
    return out


def purge_profiles(db: Session, psid: str, shop_id: int | None = None) -> dict[str, Any]:
    """Delete every CRM profile owning the handle `psid` (the whole merged profile: the person asked
    to be forgotten, so the phones/handles merged into it go too)."""
    q = db.query(CrmIdentity.customer_id).filter(CrmIdentity.kind == "handle", CrmIdentity.value == psid)
    if shop_id is not None:
        q = q.filter(CrmIdentity.shop_id == shop_id)
    return purge_customers(db, {r[0] for r in q})


def anonymize_phones(db: Session, phones: set[tuple[int, str]]) -> None:
    for sid, phone in phones:
        for o in db.query(ShopOrder).filter(ShopOrder.shop_id == sid, ShopOrder.phone != ""):
            if norm_phone(o.phone) == phone:
                o.customer_name, o.phone, o.address, o.notes, o.conversation_id = "[đã xóa]", "", "", "", None


def erase_linked(db: Session, psid: str, purged: dict[str, Any], erase_handle: Callable[..., int]) -> int:
    """Erase what a purged profile was linked to: its other channel handles and orders by its phones."""
    count = sum(erase_handle(db, h, sid) for sid, h in purged["handles"] if h != psid)
    anonymize_phones(db, purged["phones"])
    db.commit()
    return count


def erase_profile(db: Session, customer_id: int, erase_handle: Callable[..., int]) -> int:
    """Owner-initiated erasure of one CRM profile and everything linked to it."""
    purged = purge_customers(db, {customer_id})
    count = sum(erase_handle(db, h, sid) for sid, h in purged["handles"])
    anonymize_phones(db, purged["phones"])
    db.commit()
    return count
