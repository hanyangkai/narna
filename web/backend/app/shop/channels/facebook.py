"""Facebook adapter: thin interface over the existing Facebook Services Registry + Graph client.

Live Facebook traffic keeps flowing through `services/facebook/*` (Messenger inbox, feed comment
automation, pages, ads). This adapter exposes the same capabilities through the channel interface so
the inbox, the replies endpoint, publishing and the capabilities manifest treat Facebook like any other
channel.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

from sqlalchemy.orm import Session

from .. import config, security
from ..models import ShopPage
from ..services.facebook.graph import GraphError, get_graph
from .base import (
    ChannelAccountRef, ChannelAdapter, ChannelCapabilities, EnvVar, InboundEvent, PublishRequest, PublishResult,
    Unsupported, WebhookAuthError,
)
from .registry import register
from .windows import MESSENGER_WINDOW_H


def check_meta_signature(secret: str, headers: Mapping[str, str], body: bytes, secret_name: str) -> None:
    """Shared by every Meta-signed webhook (Facebook, Instagram, Threads)."""
    if not secret:
        raise WebhookAuthError(503, f"{secret_name} not configured")
    sig = _header(headers, "X-Hub-Signature-256")
    if not sig:
        raise WebhookAuthError(401, "missing X-Hub-Signature-256")
    if not security.verify_meta_signature(secret, body, sig):
        raise WebhookAuthError(403, "invalid signature")


def _header(headers: Mapping[str, str], name: str) -> str | None:
    low = name.lower()
    for k, v in headers.items():
        if k.lower() == low:
            return v
    return None


def meta_challenge(query: Mapping[str, str], expected: str) -> str | None:
    if query.get("hub.mode") == "subscribe" and expected and security.safe_equals(query.get("hub.verify_token", ""), expected):
        return query.get("hub.challenge", "")
    return None


def _ref(page: ShopPage) -> ChannelAccountRef:
    return ChannelAccountRef(channel="facebook", shop_id=page.shop_id, external_id=page.page_id, name=page.name,
                             token=security.decrypt(page.token_enc), page=page)


class FacebookAdapter(ChannelAdapter):
    key = "facebook"
    title = "Facebook (Messenger + Page)"
    description = "Trả lời Messenger, bình luận → tin nhắn riêng, đăng bài/lên lịch, quảng cáo nháp trên Page."
    conversation_channel = "messenger"
    id_prefix = ""
    connect_mode = "page"
    capabilities = ChannelCapabilities(
        inbound_messages=True, reply_messages=True, inbound_comments=True, reply_comments=True, private_reply=True,
        publish_post=True, publish_kinds=("post", "video"), schedule_post=True, message_window_hours=MESSENGER_WINDOW_H,
        max_text_chars=2000,
    )
    unsupported = (
        Unsupported("send_outside_24h", "Messenger chỉ cho gửi tự do trong 24 giờ sau tin nhắn cuối của khách; "
                    "các thẻ tin nhắn cũ (CONFIRMED_EVENT_UPDATE, ACCOUNT_UPDATE, POST_PURCHASE_UPDATE) đã bị Meta chặn từ 27/04/2026."),
    )
    permissions = ("pages_messaging", "pages_manage_metadata", "pages_show_list", "pages_read_engagement",
                   "pages_manage_engagement", "pages_manage_posts")
    webhook_fields = ("messages", "messaging_postbacks", "feed")
    webhook_path = "/v1/shop/facebook/webhook"
    env_vars = (
        EnvVar("NANA_FB_APP_ID", "App ID của Meta app NARNA (Facebook Login)", required_live=False),
        EnvVar("NANA_FB_LOGIN_CONFIG_ID", "Mã cấu hình khi app dùng Facebook Login for Business", required_live=False),
        EnvVar("NANA_FB_APP_SECRET", "App secret của Meta app (ký webhook + data-deletion)", secret=True),
        EnvVar("NANA_FB_VERIFY_TOKEN", "Chuỗi verify webhook (tự đặt)"),
        EnvVar("NANA_FB_GRAPH_VERSION", "Phiên bản Graph API (mặc định v21.0)", required_live=False),
    )
    review_requirements = (
        "App Review + Advanced Access cho pages_messaging, pages_manage_engagement, pages_manage_posts, pages_read_engagement",
        "Business Verification khi phục vụ Page của khách hàng khác",
    )
    connect_steps = (
        "Bấm «Kết nối bằng Facebook» và đăng nhập tài khoản đang quản lý Page.",
        "Chọn Page của shop. Nana lưu kết nối và đăng ký nhận tin.",
        "Cách dán Page ID và token chỉ dành cho nhà phát triển.",
    )

    def verify_subscription(self, query: Mapping[str, str]) -> str | None:
        return meta_challenge(query, config.fb_verify_token())

    def check_webhook(self, headers: Mapping[str, str], body: bytes) -> None:
        check_meta_signature(config.fb_app_secret(), headers, body, "NANA_FB_APP_SECRET")

    def parse_inbound(self, payload: Any) -> list[InboundEvent]:
        out: list[InboundEvent] = []
        if not isinstance(payload, dict) or payload.get("object") != "page":
            return out
        for entry in payload.get("entry") or []:
            page_id = str(entry.get("id") or "")
            for ev in entry.get("messaging") or []:
                msg = ev.get("message") or {}
                sender = str((ev.get("sender") or {}).get("id") or "")
                if "postback" in ev:
                    pb = ev["postback"] or {}
                    payload_text = str(pb.get("payload") or "")
                    text = "xin chào" if payload_text.upper() == "GET_STARTED" else str(pb.get("title") or payload_text)
                    out.append(InboundEvent("message", page_id, sender, text=text, message_id=pb.get("mid"), raw=ev))
                elif msg.get("is_echo"):
                    out.append(InboundEvent("ignored", page_id, sender, reason="echo", raw=ev))
                else:
                    out.append(InboundEvent(
                        "message", page_id, sender, text=str(msg.get("text") or ""), message_id=msg.get("mid"),
                        has_attachment=bool(msg.get("attachments")), timestamp=ev.get("timestamp"), raw=ev))
            for ch in entry.get("changes") or []:
                v = ch.get("value") or {}
                if ch.get("field") == "feed" and v.get("item") == "comment" and v.get("verb") == "add":
                    frm = v.get("from") or {}
                    out.append(InboundEvent(
                        "comment", page_id, str(frm.get("id") or ""), str(frm.get("name") or ""),
                        text=str(v.get("message") or ""), comment_id=str(v.get("comment_id") or ""),
                        media_id=str(v.get("post_id") or ""), parent_id=str(v.get("parent_id") or ""), raw=v))
        return out

    def process_webhook(self, db: Session, payload: Any, now: datetime | None = None) -> list[dict[str, Any]]:
        from ..router import process_webhook_payload  # local: router imports this package

        return process_webhook_payload(db, payload, now) if isinstance(payload, dict) else []

    def resolve_account(self, db: Session, event: InboundEvent) -> ChannelAccountRef | None:
        page = db.query(ShopPage).filter(ShopPage.page_id == event.account_id, ShopPage.status == "connected").first()
        return _ref(page) if page else None

    def accounts(self, db: Session, shop_id: int) -> list[ChannelAccountRef]:
        pages = db.query(ShopPage).filter(ShopPage.shop_id == shop_id, ShopPage.status == "connected").all()
        return [_ref(p) for p in pages]

    def send_text(self, ref: ChannelAccountRef, recipient_id: str, text: str, tag: str | None = None) -> dict[str, Any]:
        if tag:
            from .base import UnsupportedCapability

            raise UnsupportedCapability(self.key, "gửi tin có thẻ (tag)")
        return get_graph().send_message(ref.token, recipient_id, text)

    def private_reply(self, ref: ChannelAccountRef, comment_id: str, text: str) -> dict[str, Any]:
        return get_graph().private_reply(ref.token, comment_id, text)

    def reply_comment(self, ref: ChannelAccountRef, comment_id: str, text: str) -> dict[str, Any]:
        return get_graph().reply_comment(ref.token, comment_id, text)

    def publish(self, ref: ChannelAccountRef, req: PublishRequest) -> PublishResult:
        if req.kind == "video":
            if not req.video_url:
                raise ChannelError("Bài video cần video_url", code="bad_request")
            video_id = str(_graph_call("publish_video", ref.token, ref.external_id, req.video_url, req.text).get("id") or "")
            return PublishResult(status="processing", container_id=video_id)
        out = get_graph().publish_post(ref.token, ref.external_id, req.text)
        return PublishResult(status="published", external_id=str(out.get("id") or ""))

    def refresh_publish(self, ref: ChannelAccountRef, container_id: str) -> PublishResult:
        status = _graph_call("video_status", ref.token, container_id)
        if status == "error":
            raise ChannelError("Facebook không xử lý được video này", code="error")
        if status != "ready":
            return PublishResult(status="processing", container_id=container_id)
        return PublishResult(status="published", external_id=container_id, container_id=container_id,
                             permalink=f"https://www.facebook.com/{ref.external_id}/videos/{container_id}")


def _graph_call(op: str, *args: Any) -> Any:
    try:
        return getattr(get_graph(), op)(*args)
    except GraphError as e:
        raise ChannelError(f"Facebook từ chối: {str(e)[:200]}", code="graph_error") from e


register(FacebookAdapter())
