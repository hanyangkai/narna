"""Messenger inbox service: `messages` / `messaging_postbacks` webhook events -> reply engine."""

from __future__ import annotations

import logging
from typing import Any, Callable

from ... import security
from ...care import buttons as care_buttons
from ...engine import handle_customer_message
from ...models import ShopPage
from .graph import FacebookGraph
from .registry import AVAILABLE, FacebookService, ServiceSpec, WebhookContext, registry

logger = logging.getLogger("nana-shop")

ATTACHMENT_TEXT = "[Khách gửi tệp đính kèm]"


def page_sender(graph: FacebookGraph, page: ShopPage, psid: str, db=None) -> Callable[[str], Any]:
    token = security.decrypt(page.token_enc)

    def send(text: str) -> Any:
        from .graph import GraphError
        from .pages import note_graph_error

        try:
            return graph.send_message(token, psid, text)
        except GraphError as e:
            if db is not None:
                note_graph_error(db, page, e)
            raise

    return send


def button_sender(graph: FacebookGraph, page: ShopPage, psid: str, db=None) -> care_buttons.ButtonSender:
    """Sends a reply with buttons. If Facebook refuses the buttons (code 100), the customer still gets the text."""
    token, plain = security.decrypt(page.token_enc), page_sender(graph, page, psid, db=db)

    def send(text: str, style: str, items: list[dict[str, Any]]) -> Any:
        from .graph import GraphError
        from .pages import note_graph_error

        if style == care_buttons.QUICK:
            made = [{"content_type": "text", "title": b["title"], "payload": care_buttons.payload_of(b)} for b in items]
        else:
            made = [{"type": "web_url", "title": b["title"], "url": b["url"]} if b["type"] == "url"
                    else {"type": "postback", "title": b["title"], "payload": care_buttons.payload_of(b)} for b in items]
        split = style == care_buttons.TEMPLATE and len(text) > care_buttons.MAX_TEMPLATE_TEXT
        if split:  # the template has room for 640 characters: the reply goes first, the buttons right under it
            plain(text)
        try:
            return graph.send_buttons(token, psid, care_buttons.PICK_ONE if split else text, style, made)
        except GraphError as e:
            if e.code == 100:
                logger.warning("buttons refused on page %s: %s", page.page_id, e)
                return None if split else plain(care_buttons.as_text(text, items))
            if db is not None:
                note_graph_error(db, page, e)
            raise

    return send


class MessengerService(FacebookService):
    spec = ServiceSpec(
        key="messenger",
        title="Messenger Inbox",
        description="Trợ lý AI trả lời tin nhắn Messenger, chốt đơn, chuyển nhân viên khi cần.",
        status=AVAILABLE,
        permissions=("pages_messaging", "pages_manage_metadata", "pages_show_list"),
        webhook_fields=("messages", "messaging_postbacks"),
        requires="page",
    )

    def handle_webhook(self, ctx: WebhookContext, field: str, ev: dict[str, Any]) -> dict[str, Any]:
        sender = str((ev.get("sender") or {}).get("id") or "")
        if not sender or sender == ctx.page.page_id:
            return {"status": "ignored", "reason": "no_sender_or_self"}
        msg = ev.get("message") or {}
        force = None
        mid = msg.get("mid")
        payload = str((msg.get("quick_reply") or {}).get("payload") or "")
        if field == "messaging_postbacks":
            pb = ev.get("postback") or {}
            payload = str(pb.get("payload") or "")
            text = "xin chào" if payload.upper() == "GET_STARTED" else str(pb.get("title") or payload)
            mid = pb.get("mid") or (f"pb:{sender}:{ev.get('timestamp')}" if ev.get("timestamp") else None)
        else:
            if msg.get("is_echo"):
                return {"status": "ignored", "reason": "echo"}
            text = str(msg.get("text") or "").strip()
            if not text:
                if not msg.get("attachments"):
                    return {"status": "ignored", "reason": "empty"}
                text, force = ATTACHMENT_TEXT, "attachment"
        if ctx.page.status == "needs_reauth":
            return {"status": "ignored", "reason": "page_needs_reauth"}
        if ctx.page.status != "connected":
            return {"status": "ignored", "reason": "page_not_connected"}
        res = handle_customer_message(
            ctx.db, ctx.shop, page=ctx.page, psid=sender, text=text, mid=mid,
            send=page_sender(ctx.graph, ctx.page, sender, db=ctx.db), now=ctx.now, force_handoff=force,
            payload=payload, send_buttons=button_sender(ctx.graph, ctx.page, sender, db=ctx.db),
        )
        return {"status": res.status, "conversation_id": res.conversation_id, "order_id": res.order_id,
                "reason": res.reason}


registry.register(MessengerService())
