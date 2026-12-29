"""Identity resolution: one customer profile per person across channels (phone + per-channel handle)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from ..models import ShopConversation, ShopOrder
from .models import CrmCustomer, CrmFollowupDone, CrmFollowupSend, CrmIdentity, CrmLead, CrmNote, CrmReminder
from .records import norm_phone


@dataclass
class IdentityIndex:
    handles: dict[tuple[str, str], int] = field(default_factory=dict)
    phones: dict[str, int] = field(default_factory=dict)
    emails: dict[str, int] = field(default_factory=dict)

    def customer_for(self, phone: str = "", channel: str = "", handle: str = "") -> int | None:
        if handle and (channel, handle) in self.handles:
            return self.handles[(channel, handle)]
        return self.phones.get(phone) if phone else None


def build_index(db: Session, shop_id: int) -> IdentityIndex:
    idx = IdentityIndex()
    for i in db.query(CrmIdentity).filter(CrmIdentity.shop_id == shop_id):
        if i.kind == "phone":
            idx.phones[i.value] = i.customer_id
        elif i.kind == "email":
            idx.emails[i.value] = i.customer_id
        else:
            idx.handles[(i.channel, i.value)] = i.customer_id
    return idx


def _loads_list(raw: str) -> list:
    try:
        v = json.loads(raw or "[]")
        return v if isinstance(v, list) else []
    except json.JSONDecodeError:
        return []


def merge_customers(db: Session, shop_id: int, target_id: int, source_id: int) -> CrmCustomer:
    """Fold `source` into `target`: identities, notes, reminders and manual tags move over."""
    if target_id == source_id:
        raise ValueError("same_customer")
    target = db.get(CrmCustomer, target_id)
    source = db.get(CrmCustomer, source_id)
    if target is None or source is None or target.shop_id != shop_id or source.shop_id != shop_id:
        raise LookupError("customer")
    db.query(CrmIdentity).filter(CrmIdentity.customer_id == source.id).update({"customer_id": target.id})
    db.query(CrmNote).filter(CrmNote.customer_id == source.id).update({"customer_id": target.id})
    db.query(CrmReminder).filter(CrmReminder.customer_id == source.id).update({"customer_id": target.id})
    db.query(CrmLead).filter(CrmLead.customer_id == source.id).update({"customer_id": target.id})
    db.query(CrmFollowupSend).filter(CrmFollowupSend.customer_id == source.id).update({"customer_id": target.id})
    from ..loyalty.models import LoyaltyPoint, LoyaltyVoucher

    for model in (LoyaltyPoint, LoyaltyVoucher):
        db.query(model).filter(model.customer_id == source.id).update({"customer_id": target.id})
    handled = {k for (k,) in db.query(CrmFollowupDone.key).filter(CrmFollowupDone.customer_id == target.id)}
    for row in db.query(CrmFollowupDone).filter(CrmFollowupDone.customer_id == source.id).all():
        if row.key in handled:
            db.delete(row)
        else:
            row.customer_id = target.id
    tags = _loads_list(target.tags_json)
    for t in _loads_list(source.tags_json):
        if t not in tags:
            tags.append(t)
    target.tags_json = json.dumps(tags, ensure_ascii=False)
    merged = _loads_list(target.merged_from_json) + [source.id] + _loads_list(source.merged_from_json)
    target.merged_from_json = json.dumps(merged)
    if not target.display_name:
        target.display_name = source.display_name
    db.delete(source)
    db.flush()
    return target


def _attach(db: Session, shop_id: int, idx: IdentityIndex, redirect: dict[int, int], customer_id: int, kind: str,
            channel: str, value: str) -> int:
    """Link identity to `customer_id`; if it already belongs to another profile, merge (older id wins)."""
    table = {"phone": idx.phones, "email": idx.emails}.get(kind, idx.handles)
    key = (channel, value) if kind == "handle" else value
    owner = table.get(key)  # type: ignore[call-overload]
    if owner is None:
        db.add(CrmIdentity(shop_id=shop_id, customer_id=customer_id, kind=kind, channel=channel, value=value))
        db.flush()
        table[key] = customer_id  # type: ignore[index]
        return customer_id
    if owner == customer_id:
        return customer_id
    keep, drop = (owner, customer_id) if owner < customer_id else (customer_id, owner)
    merge_customers(db, shop_id, keep, drop)
    redirect[drop] = keep
    for t in (idx.phones, idx.emails, idx.handles):
        for k, v in list(t.items()):  # type: ignore[arg-type]
            if v == drop:
                t[k] = keep  # type: ignore[index]
    return keep


def _new_customer(db: Session, shop_id: int, name: str) -> CrmCustomer:
    c = CrmCustomer(shop_id=shop_id, display_name=name or "")
    db.add(c)
    db.flush()
    return c


def sync_shop(db: Session, shop_id: int) -> IdentityIndex:
    """Idempotently derive CRM profiles from conversations and orders (playground excluded).

    Same phone anywhere => same profile. Handles that only ever talked (no phone yet) stay separate
    until a phone shows up in an order, or the owner merges them by hand.
    """
    idx = build_index(db, shop_id)
    redirect: dict[int, int] = {}

    def canon(cid: int) -> int:
        while cid in redirect:
            cid = redirect[cid]
        return cid

    convs = db.query(ShopConversation).filter(
        ShopConversation.shop_id == shop_id, ShopConversation.channel != "playground").all()
    conv_cust: dict[int, int] = {}
    for conv in convs:
        ch = (conv.channel or "unknown").lower()
        cid = idx.handles.get((ch, conv.psid))
        if cid is None:
            cid = _new_customer(db, shop_id, conv.customer_name).id
            cid = _attach(db, shop_id, idx, redirect, cid, "handle", ch, conv.psid)
        conv_cust[conv.id] = cid
    for o in db.query(ShopOrder).filter(ShopOrder.shop_id == shop_id, ShopOrder.source != "playground").order_by(ShopOrder.id):
        phone = norm_phone(o.phone)
        cid = conv_cust.get(o.conversation_id) if o.conversation_id else None
        if cid is not None:
            cid = canon(cid)
        if phone:
            if cid is None:
                cid = idx.phones.get(phone)
            if cid is None:
                cid = _new_customer(db, shop_id, o.customer_name).id
            cid = _attach(db, shop_id, idx, redirect, cid, "phone", "", phone)
        if cid is not None and o.conversation_id:
            conv_cust[o.conversation_id] = cid
        if cid is not None:
            cust = db.get(CrmCustomer, cid)
            if cust is not None and not cust.display_name and o.customer_name:
                cust.display_name = o.customer_name
    for conv in convs:
        cust = db.get(CrmCustomer, canon(conv_cust[conv.id]))
        if cust is not None and not cust.display_name and conv.customer_name:
            cust.display_name = conv.customer_name
    db.commit()
    return build_index(db, shop_id)
