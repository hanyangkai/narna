"""Shared inbound pipeline: normalized `InboundEvent` -> shop engine (messages) / comment flow."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..engine import handle_customer_message
from ..models import Shop, ShopComment, ShopConversation
from .base import ChannelAdapter, ChannelAccountRef, InboundEvent
from .comments import CommentOps, process_comment

logger = logging.getLogger("nana-shop")

ATTACHMENT_TEXT = "[Khách gửi tệp đính kèm]"


def process_events(db: Session, adapter: ChannelAdapter, events: list[InboundEvent],
                   now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or datetime.now(timezone.utc)
    results: list[dict[str, Any]] = []
    for ev in events:
        try:
            res = process_event(db, adapter, ev, now)
        except Exception as e:  # noqa: BLE001 - one bad event must not drop the batch
            logger.exception("%s event failed", adapter.key)
            db.rollback()
            res = {"status": "error", "error": str(e)[:200]}
        results.append({"channel": adapter.key, **res})
    return results


def process_event(db: Session, adapter: ChannelAdapter, ev: InboundEvent, now: datetime) -> dict[str, Any]:
    if ev.kind in ("ignored", "follow", "unfollow"):
        return {"status": "ignored", "reason": ev.reason or ev.kind}
    ref = adapter.resolve_account(db, ev)
    if ref is None:
        return {"status": "ignored", "reason": "unknown_account", "account_id": ev.account_id}
    shop = db.get(Shop, ref.shop_id)
    if shop is None:
        return {"status": "ignored", "reason": "unknown_shop"}
    if ev.kind == "message":
        return _message(db, adapter, shop, ref, ev, now)
    if ev.kind == "comment":
        return _comment(db, adapter, shop, ref, ev, now)
    return {"status": "ignored", "reason": f"unhandled_kind:{ev.kind}"}


def _known_conversation(db: Session, shop: Shop, ref: ChannelAccountRef, psid: str) -> bool:
    return db.query(ShopConversation.id).filter(
        ShopConversation.shop_id == shop.id, ShopConversation.psid == psid,
        ShopConversation.page_pk == (ref.page.id if ref.page else None),
        func.coalesce(ShopConversation.account_id, "").in_(["", ref.external_id])).first() is not None


def _message(db: Session, adapter: ChannelAdapter, shop: Shop, ref: ChannelAccountRef, ev: InboundEvent,
             now: datetime) -> dict[str, Any]:
    text, force = ev.text.strip(), None
    if not text:
        if not ev.has_attachment:
            return {"status": "ignored", "reason": "empty"}
        text, force = ATTACHMENT_TEXT, "attachment"
    name = ev.sender_name
    if not name and not _known_conversation(db, shop, ref, ev.sender_id):
        name = adapter.sender_name(ref, ev.sender_id)
    mid = f"{adapter.id_prefix}{ev.message_id}" if ev.message_id else None
    res = handle_customer_message(
        db, shop, page=ref.page, psid=ev.sender_id, text=text, mid=mid,
        send=lambda t: adapter.send_text(ref, ev.sender_id, t), now=now,
        channel=adapter.conversation_channel, customer_name=name, force_handoff=force,
        account_id="" if ref.page else ref.external_id,
    )
    return {"status": res.status, "conversation_id": res.conversation_id, "order_id": res.order_id,
            "reason": res.reason}


def _comment(db: Session, adapter: ChannelAdapter, shop: Shop, ref: ChannelAccountRef, ev: InboundEvent,
             now: datetime) -> dict[str, Any]:
    if not ev.comment_id or not ev.text.strip():
        return {"status": "ignored", "reason": "empty"}
    if ev.sender_id in (ref.external_id, str(ref.meta.get("username") or "\0")):
        return {"status": "ignored", "reason": "own_comment"}
    if ev.parent_id and ev.parent_id != ev.media_id:
        return {"status": "ignored", "reason": "nested_reply"}
    stored_id = f"{adapter.id_prefix}{ev.comment_id}"
    if db.query(ShopComment.id).filter(ShopComment.comment_id == stored_id).first():
        return {"status": "duplicate"}
    row = ShopComment(shop_id=shop.id, page_pk=ref.page.id if ref.page else None, comment_id=stored_id,
                      post_id=ev.media_id, from_id=ev.sender_id, from_name=ev.sender_name,
                      message=ev.text.strip(), status="ignored")
    db.add(row)
    db.flush()
    caps = adapter.capabilities
    ops = CommentOps(
        private_reply=(lambda t: adapter.private_reply(ref, ev.comment_id, t)) if caps.private_reply else None,
        public_reply=(lambda t: adapter.reply_comment(ref, ev.comment_id, t)) if caps.reply_comments else None,
        conv_channel=adapter.conversation_channel,
        account_id="" if ref.page else ref.external_id,
        max_public_chars=caps.max_text_chars if not caps.private_reply else None,
    )
    return process_comment(db, shop, ref.page, row, ops, now)
