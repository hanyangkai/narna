"""Buyer chat for marketplaces that allow it (Lazada IM, behind a feature flag).

Policy: inbound messages are stored, the AI only *drafts*, and nothing is sent without the owner's
explicit send call. Shopee has no implementation here by design (third-party chat is closed and
chatbot replies are prohibited) - see `docs/channels/SHOPEE.md`.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from ...knowledge import load_knowledge
from ...models import Shop
from ...plans import aware
from ...usage import consume, quota_status
from . import drafting
from .base import ChatMessageItem, ChatSessionItem, MarketplaceAdapter, MarketplaceError, NotSupported
from .models import ShopMpAccount, ShopMpChatMessage, ShopMpChatSession
from .service import call_with_tokens, utcnow

logger = logging.getLogger("nana-shop")

# Lazada: "do not poll /im/session/list and /im/message/list ... API permission is reclaimed"; use the push
# channel and one history pull after authorization. Manual re-sync is therefore rate limited.
HISTORY_SYNC_MIN_INTERVAL = timedelta(minutes=15)


def require_chat(adapter: MarketplaceAdapter) -> None:
    cap = adapter.capabilities().get("chat")
    if cap is None:
        raise NotSupported(f"{adapter.display_name} chat is not available", "chat_not_supported")
    if cap.status == "not_possible":
        raise NotSupported(cap.reason, "chat_not_supported")
    if not cap.enabled:
        raise NotSupported(cap.reason, "chat_disabled")


def session_dict(s: ShopMpChatSession) -> dict[str, Any]:
    return {
        "id": s.id, "account_id": s.account_id, "channel": s.channel, "session_id": s.session_id,
        "buyer_id": s.buyer_id, "title": s.title, "unread": s.unread, "needs_human": s.needs_human,
        "draft_text": s.draft_text, "draft_for_message_id": s.draft_for_message_id,
        "last_message_at": aware(s.last_message_at).isoformat() if s.last_message_at else None,
    }


def message_dict(m: ShopMpChatMessage) -> dict[str, Any]:
    return {
        "id": m.id, "message_id": m.message_id, "direction": m.direction, "text": m.text,
        "template_id": m.template_id, "auto_reply": m.auto_reply,
        "sent_at": aware(m.sent_at).isoformat() if m.sent_at else None,
    }


def upsert_session(db: Session, acc: ShopMpAccount, item: ChatSessionItem) -> ShopMpChatSession:
    s = db.query(ShopMpChatSession).filter(
        ShopMpChatSession.account_id == acc.id, ShopMpChatSession.session_id == item.session_id).first()
    if s is None:
        s = ShopMpChatSession(account_id=acc.id, shop_id=acc.shop_id, channel=acc.channel, session_id=item.session_id)
        db.add(s)
    if item.buyer_id:
        s.buyer_id = item.buyer_id
    if item.title:
        s.title = item.title
    s.unread = item.unread if item.unread is not None else s.unread
    if item.last_message_at:
        s.last_message_at = item.last_message_at
    db.flush()
    return s


def ingest_message(db: Session, s: ShopMpChatSession, m: ChatMessageItem) -> tuple[ShopMpChatMessage, bool]:
    row = db.query(ShopMpChatMessage).filter(
        ShopMpChatMessage.session_pk == s.id, ShopMpChatMessage.message_id == m.message_id).first()
    if row is not None:
        return row, False
    row = ShopMpChatMessage(
        session_pk=s.id, message_id=m.message_id, direction="in" if m.from_buyer else "out", text=m.text,
        template_id=m.template_id, auto_reply=m.auto_reply, sent_at=m.sent_at)
    db.add(row)
    if m.sent_at and (s.last_message_at is None or aware(m.sent_at) > aware(s.last_message_at)):
        s.last_message_at = m.sent_at
    db.flush()
    return row, True


def sync_history(db: Session, acc: ShopMpAccount, adapter: MarketplaceAdapter, now: datetime | None = None,
                 force: bool = False) -> dict[str, int]:
    require_chat(adapter)
    now = now or utcnow()
    last = aware(acc.last_chat_sync_at)
    if not force and last is not None and now - last < HISTORY_SYNC_MIN_INTERVAL:
        raise MarketplaceError(
            "chat history was synced recently; Lazada asks ISVs not to poll IM APIs - rely on push",
            "sync_too_frequent", 429)
    counts = {"sessions": 0, "messages": 0}

    def run(t):
        for item in adapter.iter_chat_sessions(t):
            s = upsert_session(db, acc, item)
            counts["sessions"] += 1
            for m in adapter.iter_chat_messages(t, item.session_id):
                _, new = ingest_message(db, s, m)
                counts["messages"] += int(new)

    call_with_tokens(db, acc, adapter, run)
    acc.last_chat_sync_at = now
    db.commit()
    return counts


def _history(db: Session, s: ShopMpChatSession, limit: int = 10) -> list[dict[str, str]]:
    rows = (db.query(ShopMpChatMessage).filter(ShopMpChatMessage.session_pk == s.id)
            .order_by(ShopMpChatMessage.id.desc()).limit(limit).all())
    return [{"role": "customer" if r.direction == "in" else "owner", "text": r.text} for r in reversed(rows)]


def make_draft(db: Session, shop: Shop, s: ShopMpChatSession, channel_label: str) -> ShopMpChatSession:
    last_in = (db.query(ShopMpChatMessage)
               .filter(ShopMpChatMessage.session_pk == s.id, ShopMpChatMessage.direction == "in")
               .order_by(ShopMpChatMessage.id.desc()).first())
    if last_in is None:
        raise MarketplaceError("no buyer message to reply to", "no_message", 409)
    now = utcnow()
    if quota_status(db, shop, now)["exhausted"]:
        raise MarketplaceError("monthly AI reply quota exhausted", "quota_exhausted", 402)
    k = load_knowledge(db, shop.id)
    hist = _history(db, s)
    if hist and hist[-1]["role"] == "customer":
        hist = hist[:-1]
    out = drafting.draft_chat_reply(k, hist, last_in.text, channel_label)
    consume(db, shop, now)
    s.draft_text, s.draft_for_message_id, s.needs_human = out["text"], last_in.message_id, out["needs_human"]
    db.commit()
    return s


def send_reply(db: Session, acc: ShopMpAccount, adapter: MarketplaceAdapter, s: ShopMpChatSession,
               text: str) -> ShopMpChatMessage:
    """Owner-approved send. `text` is required: a draft is never sent implicitly."""
    require_chat(adapter)
    text = (text or "").strip()
    if not text:
        raise MarketplaceError("reply text required", "no_text", 422)
    if len(text) > drafting.MAX_CHAT_REPLY:
        raise MarketplaceError("reply too long", "too_long", 422)
    mid = call_with_tokens(db, acc, adapter, lambda t: adapter.send_chat_message(t, s.session_id, text))
    row = ShopMpChatMessage(
        session_pk=s.id, message_id=mid or f"out-{utcnow().timestamp()}", direction="out", text=text,
        template_id=1, sent_at=utcnow())
    db.add(row)
    s.draft_text, s.draft_for_message_id, s.needs_human, s.unread = "", "", False, 0
    db.commit()
    return row
