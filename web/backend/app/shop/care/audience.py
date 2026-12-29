"""Who may be messaged: tags, opt-out and the channel's own rules."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any

from sqlalchemy.orm import Session

from ..crm.identity import sync_shop
from ..crm.models import CrmCustomer, CrmIdentity
from ..models import Shop, ShopComment, ShopConversation, ShopMessage
from ..orders import extract_contact
from ..textutil import first_phrase, normalize
from .text import zone

# crm.customers and crm.followups load the channel adapters, which load the engine, which loads this module:
# they are imported where they are used.
MAX_TAG_LEN, MAX_TAGS = 32, 20  # same limits as crm.customers

# Zalo OA only lets a shop send advice inside the window, not offers; marketplaces ban outside selling.
PROMO_CHANNELS = ("messenger", "instagram")
SERVICE_CHANNELS = ("messenger", "instagram", "zalo")
MAX_AUDIENCE = 2000


def tags_of(c: CrmCustomer | None) -> list[str]:
    try:
        out = json.loads(c.tags_json or "[]") if c is not None else []
    except json.JSONDecodeError:
        return []
    return [str(t) for t in out] if isinstance(out, list) else []


def customer_of(db: Session, conv: ShopConversation) -> CrmCustomer | None:
    row = db.query(CrmIdentity).filter(
        CrmIdentity.shop_id == conv.shop_id, CrmIdentity.kind == "handle",
        CrmIdentity.channel == (conv.channel or "unknown").lower(), CrmIdentity.value == conv.psid).first()
    return db.get(CrmCustomer, row.customer_id) if row else None


def add_tag(db: Session, shop_id: int, conv: ShopConversation, tag: str) -> None:
    c = customer_of(db, conv)
    if c is None:
        sync_shop(db, shop_id)
        c = customer_of(db, conv)
    tags = tags_of(c)
    if c is not None and len(tags) < MAX_TAGS and not has_tag(tags, tag):
        c.tags_json = json.dumps([*tags, tag.strip()[:MAX_TAG_LEN]], ensure_ascii=False)
        db.commit()


def has_tag(tags: list[str], tag: str) -> bool:
    return normalize(tag) in {normalize(t) for t in tags}


def latest_conversation(db: Session, shop_id: int, channel: str, row: ShopComment) -> ShopConversation | None:
    msg = db.query(ShopMessage).join(ShopConversation, ShopConversation.id == ShopMessage.conversation_id).filter(
        ShopConversation.shop_id == shop_id, ShopConversation.channel == channel, ShopMessage.role == "customer",
        ShopMessage.meta_json.like(f'%"{row.comment_id}"%')).order_by(ShopMessage.id.desc()).first()
    return db.get(ShopConversation, msg.conversation_id) if msg else None


def _said(db: Session, conv: ShopConversation, limit: int = 30) -> list[str]:
    rows = db.query(ShopMessage.text).filter(ShopMessage.conversation_id == conv.id, ShopMessage.role == "customer")
    return [t or "" for (t,) in rows.order_by(ShopMessage.id.desc()).limit(limit)]


def refuses(db: Session, conv: ShopConversation, tags: list[str]) -> str | None:
    """Why this customer must not get an offer, or None."""
    from ..crm.followups import _DECLINED, _STOP, NO_CONTACT_TAG

    if has_tag(tags, NO_CONTACT_TAG):
        return f"Khách có thẻ “{NO_CONTACT_TAG}”"
    said = _said(db, conv)
    if any(first_phrase(t, _STOP) for t in said):
        return "Khách đã nói không muốn nhận tin"
    if any(first_phrase(t, _DECLINED) for t in said[:3]):
        return "Khách đã nói không mua"
    return None


def can_send(db: Session, shop: Shop, conv: ShopConversation | None, now: datetime, *, promo: bool) -> str | None:
    """Reason the message cannot go now, or None when it can."""
    from ..crm.followup_log import messaged_customers
    from ..crm.followups import CAPPED, _send_state

    if conv is None:
        return "Khách chưa từng nhắn tin cho shop"
    if conv.channel not in (PROMO_CHANNELS if promo else SERVICE_CHANNELS):
        return "Kênh này không cho gửi tin tự động"
    why = _send_state(db, shop, conv, now)["why"]
    if why or not promo:
        return why
    if conv.status != "open":
        return "Khách đang chờ nhân viên trả lời"
    customer = customer_of(db, conv)
    if customer is not None and customer.id in messaged_customers(db, shop.id, now, care=False):
        return CAPPED
    return refuses(db, conv, tags_of(customer))


def pick(db: Session, shop: Shop, filters: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """Customers a bulk message would reach right now, and why the others are left out."""
    from ..crm.customers import load_ctx

    now = now or datetime.now(timezone.utc)
    ctx = load_ctx(db, shop.id)
    tag, channel = str(filters.get("tag") or "").strip(), str(filters.get("channel") or "")
    bought = str(filters.get("bought") or "")
    reach: list[ShopConversation] = []
    left: dict[str, int] = {}
    for cid, convs in ctx.convs_by_customer.items():
        if cid not in ctx.customers or (tag and not has_tag(tags_of(ctx.customers[cid]), tag)):
            continue
        convs = [c for c in convs if c.channel in PROMO_CHANNELS and (not channel or c.channel == channel)]
        if not convs:
            continue
        has_order = ctx.stats[cid].orders > 0
        if (bought == "yes" and not has_order) or (bought == "no" and has_order):
            continue
        conv = max(convs, key=lambda c: (c.last_customer_at is not None, c.last_customer_at or c.created_at, c.id))
        why = can_send(db, shop, conv, now, promo=True)
        if why is None and len(reach) < MAX_AUDIENCE:
            reach.append(conv)
        else:
            why = why or f"Mỗi lần gửi tối đa {MAX_AUDIENCE} khách"
            left[why] = left.get(why, 0) + 1
    return {"conversations": reach, "left_out": left}


def filter_inbox(db: Session, convs: list[ShopConversation], view: str) -> list[ShopConversation]:
    """`unanswered`: the customer spoke last. `has_phone`: the customer gave a phone number."""
    ids = [c.id for c in convs]
    if not ids or view not in ("unanswered", "has_phone"):
        return convs
    rows = db.query(ShopMessage.conversation_id, ShopMessage.role, ShopMessage.text).filter(
        ShopMessage.conversation_id.in_(ids)).order_by(ShopMessage.id)
    keep: set[int] = set()
    if view == "unanswered":
        last = {cid: role for cid, role, _ in rows}
        keep = {cid for cid, role in last.items() if role == "customer"}
    else:
        keep = {cid for cid, role, t in rows if role == "customer" and extract_contact(t or "").get("phone")}
    return [c for c in convs if c.id in keep]


def quiet_until(shop: Shop, now: datetime, *, evening: int = 22, tz: tzinfo | None = None) -> datetime | None:
    """Offers wait for the morning between 22:00 (`evening`) and 08:00, shop time (or `tz`)."""
    local = now.astimezone(tz or zone(shop))
    if 8 <= local.hour < evening:
        return None
    morning = local.replace(hour=8, minute=0, second=0, microsecond=0)
    return (morning + timedelta(days=1) if local.hour >= evening else morning).astimezone(timezone.utc)
