"""Buyer customer-service chat: inbound `NEW_MESSAGE` -> Nana engine -> TikTok reply, with human takeover.

Needs the separately approved `seller.customer_service` scope. Everything else (guardrails, quota,
handoff, 10-turn memory, price guard) is the shared channel-agnostic engine in `shop/engine.py`;
this module only adds the TikTok-specific rules:

* our own replies come back as `NEW_MESSAGE` events and are never answered (loop guard);
* a human replying in Seller Center (`CUSTOMER_SERVICE` / unknown `SHOP` message) pauses the bot;
* buyers check out on TikTok, so order-intent messages are redirected to the product page instead of
  collecting name / phone / address in chat;
* AI replies containing links, phone numbers, e-mail or other-app handles are never sent (precaution
  against steering buyers off-platform) and the chat is handed to a human.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ...addons import emit
from ...engine import (
    add_message, get_or_create_conversation, handle_customer_message, is_paused, owner_reply, set_takeover,
)
from ...models import Shop, ShopConversation, ShopMessage
from ...orders import has_order_intent
from ...textutil import strip_accents
from .client import TikTokClient
from .connection import call_with_token, cs_available
from .errors import OffPlatformContent
from .mapping import parse_text_content
from .models import CHANNEL, TikTokConnection

logger = logging.getLogger("nana-shop.tiktok")

MAX_TEXT = 2000  # Send Message: TEXT content is capped at 2,000 characters
ATTACHMENT_TEXT = "[Khách gửi hình ảnh/video]"
ORDER_ON_PLATFORM_REPLY = (
    "Dạ bạn vui lòng đặt hàng trực tiếp trên TikTok Shop (vào trang sản phẩm rồi bấm Mua ngay) giúp shop nhé, "
    "đơn lên là shop xử lý ngay ạ."
)
# Context / system messages TikTok injects into the thread: never answered.
IGNORED_TYPES = {
    "ALLOCATED_SERVICE", "NOTIFICATION", "BUYER_ENTER_FROM_TRANSFER", "BUYER_ENTER_FROM_PRODUCT",
    "BUYER_ENTER_FROM_ORDER", "PRODUCT_CARD", "ORDER_CARD", "EMOTICONS", "COUPON_CARD", "LOGISTICS_CARD", "OTHER",
}
BOT_ROLES = {"ROBOT", "SYSTEM"}
STAFF_ROLES = {"CUSTOMER_SERVICE", "SHOP"}

_URL = re.compile(r"(https?://|www\.|\b[a-z0-9-]+\.(com|net|vn|org|xyz|top|club|cc|me|io|app)\b)")
_EMAIL = re.compile(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}")
_PHONE = re.compile(r"(?<!\d)(\+?84|0)(?:[\s.\-]?\d){8,9}(?!\d)")
_OTHER_APPS = re.compile(r"\b(zalo|telegram|whatsapp|viber|messenger|facebook|fb\.com|instagram|shopee|lazada)\b")


def offplatform_reason(text: str) -> str | None:
    """Why `text` must not be sent to a TikTok buyer, or None."""
    folded = strip_accents(text or "").lower()
    if _EMAIL.search(folded):
        return "email"
    if _URL.search(folded):
        return "link"
    if _PHONE.search(folded):
        return "phone"
    if _OTHER_APPS.search(folded):
        return "other_app"
    return None


@dataclass
class Inbound:
    """A normalised `NEW_MESSAGE` event."""

    kind: str  # buyer_text | buyer_attachment | staff_message | ignore
    conversation_id: str = ""
    message_id: str = ""
    text: str = ""
    sender_role: str = ""
    buyer_im_id: str = ""
    reason: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


def classify(data: dict[str, Any]) -> Inbound:
    """Pure: decide what a `NEW_MESSAGE` payload (`data` object) means for Nana."""
    sender = data.get("sender") or {}
    role = str(sender.get("role") or "").upper()
    conv_id = str(data.get("conversation_id") or "")
    msg_id = str(data.get("message_id") or "")
    base = {"conversation_id": conv_id, "message_id": msg_id, "sender_role": role,
            "buyer_im_id": str(sender.get("im_user_id") or ""), "raw": data}
    if not conv_id:
        return Inbound("ignore", reason="no_conversation", **base)
    if data.get("is_visible") is False:
        return Inbound("ignore", reason="not_visible", **base)
    mtype = str(data.get("type") or "").upper()
    if role in BOT_ROLES:
        return Inbound("ignore", reason="own_or_system_message", **base)
    if role in STAFF_ROLES:
        return Inbound("staff_message", text=parse_text_content(data.get("content")), **base)
    if role != "BUYER":
        return Inbound("ignore", reason=f"unknown_sender_role:{role or '-'}", **base)
    if mtype == "TEXT":
        text = parse_text_content(data.get("content"))
        return Inbound("buyer_text", text=text, **base) if text else Inbound("ignore", reason="empty", **base)
    if mtype in ("IMAGE", "VIDEO"):
        return Inbound("buyer_attachment", text=ATTACHMENT_TEXT, **base)
    return Inbound("ignore", reason=f"unsupported_type:{mtype or '-'}", **base)


def mid_for(message_id: str) -> str | None:
    return f"tts:{message_id}" if message_id else None


class TikTokSender:
    """`Callable[[str], Any]` for the engine: sends one text message into one conversation."""

    def __init__(self, db: Session, conn: TikTokConnection, client: TikTokClient, conversation_id: str,
                 role: str = "ROBOT", now: datetime | None = None) -> None:
        self.db, self.conn, self.client = db, conn, client
        self.conversation_id, self.role, self.now = conversation_id, role, now
        self.blocked: str | None = None
        self.message_id: str = ""

    def __call__(self, text: str) -> dict[str, Any]:
        if self.role == "ROBOT":
            reason = offplatform_reason(text)
            if reason:
                self.blocked = reason
                raise OffPlatformContent(f"AI reply blocked: contains {reason}")
        res = call_with_token(
            self.db, self.conn, self.client,
            lambda tok: self.client.send_message(tok, self.conn.shop_cipher, self.conversation_id, text[:MAX_TEXT],
                                                 self.role),
            self.now,
        )
        self.message_id = str(res.get("message_id") or "")
        return res


def _stamp_mid(db: Session, conv_id: int | None, role: str, message_id: str) -> None:
    """Remember TikTok's id on the stored reply so its echo webhook can be recognised."""
    if not (conv_id and message_id):
        return
    row = (db.query(ShopMessage)
           .filter(ShopMessage.conversation_id == conv_id, ShopMessage.role == role, ShopMessage.mid.is_(None))
           .order_by(ShopMessage.id.desc()).first())
    if row is not None:
        row.mid = mid_for(message_id)
        db.commit()


def find_conversation(db: Session, shop: Shop, conversation_id: str) -> ShopConversation | None:
    return (db.query(ShopConversation)
            .filter(ShopConversation.shop_id == shop.id, ShopConversation.channel == CHANNEL,
                    ShopConversation.psid == conversation_id).first())


def _buyer_label(buyer_im_id: str) -> str:
    return f"Khách TikTok …{buyer_im_id[-4:]}" if buyer_im_id else "Khách TikTok"


def _handle_staff(db: Session, shop: Shop, ib: Inbound, now: datetime) -> dict[str, Any]:
    if ib.message_id and db.query(ShopMessage.id).filter(ShopMessage.mid == mid_for(ib.message_id)).first():
        return {"status": "ignored", "reason": "echo"}
    conv = find_conversation(db, shop, ib.conversation_id)
    if conv is None:
        return {"status": "ignored", "reason": "unknown_conversation"}
    add_message(db, conv, "owner", ib.text or "[tin nhắn từ nhân viên]", mid=mid_for(ib.message_id),
                meta={"via": "tiktok_seller_center"}, now=now)
    set_takeover(db, conv, True)
    return {"status": "human_takeover", "conversation_id": conv.id}


def _redirect_order_intent(db: Session, shop: Shop, conn: TikTokConnection, client: TikTokClient, ib: Inbound,
                           mid: str | None, now: datetime) -> dict[str, Any]:
    conv = get_or_create_conversation(db, shop, None, ib.conversation_id, CHANNEL, _buyer_label(ib.buyer_im_id),
                                      conn.tiktok_shop_id)
    add_message(db, conv, "customer", ib.text, mid=mid, now=now)
    conv.last_customer_at = now
    if is_paused(conv, now):
        db.commit()
        return {"status": "paused", "conversation_id": conv.id}
    sender = TikTokSender(db, conn, client, ib.conversation_id, "ROBOT", now)
    try:
        sender(ORDER_ON_PLATFORM_REPLY)
        add_message(db, conv, "bot", ORDER_ON_PLATFORM_REPLY, meta={"tiktok_policy": "order_on_platform"}, now=now)
        status = "replied"
    except Exception as e:  # noqa: BLE001 - mirror engine: a failed send is recorded, never raised
        logger.warning("tiktok redirect send failed: %s", e)
        add_message(db, conv, "bot", ORDER_ON_PLATFORM_REPLY, meta={"send_error": str(e)[:200]}, now=now)
        status = "send_failed"
    db.commit()
    _stamp_mid(db, conv.id, "bot", sender.message_id)
    return {"status": status, "conversation_id": conv.id, "reason": "order_on_platform"}


def handle_inbound(db: Session, shop: Shop, conn: TikTokConnection, client: TikTokClient, data: dict[str, Any],
                   now: datetime | None = None) -> dict[str, Any]:
    """Process one `NEW_MESSAGE` webhook `data` object."""
    now = now or datetime.now(timezone.utc)
    if not cs_available(conn):
        return {"status": "ignored", "reason": "cs_scope_not_granted"}
    ib = classify(data)
    if ib.kind == "ignore":
        return {"status": "ignored", "reason": ib.reason}
    if ib.kind == "staff_message":
        return _handle_staff(db, shop, ib, now)

    mid = mid_for(ib.message_id)
    if mid and db.query(ShopMessage.id).filter(ShopMessage.mid == mid).first():
        return {"status": "duplicate"}
    if ib.kind == "buyer_text" and has_order_intent(ib.text):
        return _redirect_order_intent(db, shop, conn, client, ib, mid, now)

    sender = TikTokSender(db, conn, client, ib.conversation_id, "ROBOT", now)
    res = handle_customer_message(
        db, shop, page=None, psid=ib.conversation_id, text=ib.text, mid=mid, send=sender, now=now,
        channel=CHANNEL, customer_name=_buyer_label(ib.buyer_im_id),
        force_handoff="attachment" if ib.kind == "buyer_attachment" else None,
        account_id=conn.tiktok_shop_id,
    )
    if sender.blocked and res.conversation_id:
        conv = db.get(ShopConversation, res.conversation_id)
        if conv is not None and not conv.bot_paused:
            conv.status, conv.bot_paused, conv.handoff_reason = "needs_human", True, f"offplatform_{sender.blocked}"
            db.commit()
            emit(db, shop, "handoff", {"psid": conv.psid, "customer_name": conv.customer_name,
                                       "reason": conv.handoff_reason, "text": ib.text, "conversation_id": conv.id})
    _stamp_mid(db, res.conversation_id, "bot", sender.message_id)
    return {"status": res.status, "conversation_id": res.conversation_id, "order_id": res.order_id,
            "reason": res.reason}


def owner_send(db: Session, shop: Shop, conn: TikTokConnection, client: TikTokClient, conv: ShopConversation,
               text: str, now: datetime | None = None) -> None:
    """Human reply from the Nana inbox: sent as CUSTOMER_SERVICE, then the bot stays paused for this chat."""
    sender = TikTokSender(db, conn, client, conv.psid, "CUSTOMER_SERVICE", now)
    owner_reply(db, shop, conv, text, sender, now)
    _stamp_mid(db, conv.id, "owner", sender.message_id)
