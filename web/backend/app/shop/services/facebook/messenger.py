"""Messenger inbox service: `messages` / `messaging_postbacks` webhook events -> reply engine."""

from __future__ import annotations

from typing import Any, Callable

from ... import security
from ...engine import handle_customer_message
from ...models import ShopPage
from .graph import FacebookGraph
from .registry import AVAILABLE, FacebookService, ServiceSpec, WebhookContext, registry

ATTACHMENT_TEXT = "[Khách gửi tệp đính kèm]"


def page_sender(graph: FacebookGraph, page: ShopPage, psid: str) -> Callable[[str], Any]:
    token = security.decrypt(page.token_enc)

    def send(text: str) -> Any:
        return graph.send_message(token, psid, text)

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
        if ctx.page.status != "connected":
            return {"status": "ignored", "reason": "page_not_connected"}
        res = handle_customer_message(
            ctx.db, ctx.shop, page=ctx.page, psid=sender, text=text, mid=mid,
            send=page_sender(ctx.graph, ctx.page, sender), now=ctx.now, force_handoff=force,
        )
        return {"status": res.status, "conversation_id": res.conversation_id, "order_id": res.order_id,
                "reason": res.reason}


registry.register(MessengerService())
