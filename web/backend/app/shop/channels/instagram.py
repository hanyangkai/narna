"""Instagram adapter: Instagram professional account linked to a Facebook Page.

API setup: "Instagram API with Facebook Login" (host graph.facebook.com, Page access token, `instagram_*`
permissions). DMs use the Messenger-Platform Send API (`/<PAGE_ID>/messages`, IGSID as recipient); comment
replies and private replies use the Instagram Graph edges; publishing uses media containers.

Everything live is behind `NANA_SHOP_MODE=live`; mock mode records calls in `MockInstagramClient`.
Facts and doc links: docs/CHANNELS-RD.md.
"""

from __future__ import annotations

import logging
import re
import time
from abc import ABC, abstractmethod
from typing import Any, Callable, Mapping
from urllib.parse import urlencode, urlparse

from sqlalchemy.orm import Session

from .. import config, security
from ..http import Transport, urllib_transport
from ..models import ShopChannelAccount, ShopMessage, ShopPage
from .base import (
    ChannelAccountRef, ChannelAdapter, ChannelCapabilities, ChannelError, EnvVar, InboundEvent, PublishRequest,
    PublishResult, Unsupported, first_chunk, split_utf8,
)
from .facebook import check_meta_signature, meta_challenge
from .registry import register
from .store import ChannelStoreError, find_account, load_meta, ref_from_row
from .windows import INSTAGRAM_HUMAN_AGENT_H, INSTAGRAM_WINDOW_H

logger = logging.getLogger("nana-shop")

DM_LIMIT_BYTES = 1000  # Instagram text messages: UTF-8, <= 1000 bytes
CAPTION_MAX_CHARS = 2200
COMMENT_REPLY_MAX_CHARS = 2000
POLL_ATTEMPTS = 3
POLL_SECONDS = 2.0
_sleep: Callable[[float], None] = time.sleep
_JPEG = re.compile(r"\.jpe?g$", re.I)
_NOT_JPEG = re.compile(r"\.(png|gif|webp|heic|heif|bmp|tiff?|mp4|mov)$", re.I)
IG_WEBHOOK_FIELDS = ("comments",)  # added on top of the Page's messaging fields when linking Instagram


def set_sleep(fn: Callable[[float], None] | None) -> None:
    global _sleep
    _sleep = fn or time.sleep


# --------------------------------------------------------------------------- clients
class InstagramClient(ABC):
    @abstractmethod
    def send_message(self, token: str, page_id: str, recipient_id: str, text: str, tag: str | None) -> dict[str, Any]: ...

    @abstractmethod
    def private_reply(self, token: str, ig_user_id: str, comment_id: str, text: str) -> dict[str, Any]: ...

    @abstractmethod
    def reply_comment(self, token: str, comment_id: str, text: str) -> dict[str, Any]: ...

    @abstractmethod
    def discover_account(self, token: str, page_id: str) -> dict[str, Any]: ...

    @abstractmethod
    def subscribe_page(self, token: str, page_id: str, fields: list[str]) -> dict[str, Any]: ...

    @abstractmethod
    def create_container(self, token: str, ig_user_id: str, params: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    def container_status(self, token: str, container_id: str) -> dict[str, Any]: ...

    @abstractmethod
    def media_publish(self, token: str, ig_user_id: str, creation_id: str) -> dict[str, Any]: ...

    @abstractmethod
    def media_permalink(self, token: str, media_id: str) -> str: ...

    def list_conversations(self, token: str, page_id: str) -> list[dict[str, Any]]:
        return []


class MockInstagramClient(InstagramClient):
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail_next: str | None = None
        self.statuses: list[str] = []  # queue of container status codes; empty => FINISHED
        self.account: dict[str, Any] | None = None  # None => derive from page id
        self.conversations: list[dict[str, Any]] = []
        self._seq = 0

    def _rec(self, op: str, **kw: Any) -> None:
        if self.fail_next == op:
            self.fail_next = None
            raise ChannelError(f"mock failure for {op}")
        self.calls.append({"op": op, **kw})

    def _id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}_{self._seq}"

    def of(self, op: str) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["op"] == op]

    def send_message(self, token, page_id, recipient_id, text, tag):
        self._rec("send_message", page_id=page_id, recipient_id=recipient_id, text=text, tag=tag)
        return {"recipient_id": recipient_id, "message_id": self._id("igm")}

    def private_reply(self, token, ig_user_id, comment_id, text):
        self._rec("private_reply", ig_user_id=ig_user_id, comment_id=comment_id, text=text)
        return {"recipient_id": f"igsid_of_{comment_id}", "message_id": self._id("igm")}

    def reply_comment(self, token, comment_id, text):
        self._rec("reply_comment", comment_id=comment_id, text=text)
        return {"id": self._id("igc")}

    def discover_account(self, token, page_id):
        self._rec("discover_account", page_id=page_id)
        return self.account or {"id": f"ig_{page_id}", "username": f"shop_{page_id}"}

    def subscribe_page(self, token, page_id, fields):
        self._rec("subscribe_page", page_id=page_id, fields=fields)
        return {"success": True}

    def create_container(self, token, ig_user_id, params):
        self._rec("create_container", ig_user_id=ig_user_id, params=params)
        return {"id": self._id("igcont")}

    def container_status(self, token, container_id):
        self._rec("container_status", container_id=container_id)
        return {"status_code": self.statuses.pop(0) if self.statuses else "FINISHED"}

    def media_publish(self, token, ig_user_id, creation_id):
        self._rec("media_publish", ig_user_id=ig_user_id, creation_id=creation_id)
        return {"id": self._id("igmedia")}

    def media_permalink(self, token, media_id):
        self._rec("media_permalink", media_id=media_id)
        return f"https://www.instagram.com/p/{media_id}/"

    def list_conversations(self, token, page_id):
        self._rec("list_conversations", page_id=page_id)
        return list(self.conversations)


class LiveInstagramClient(InstagramClient):
    """Real Graph calls; the token travels in the Authorization header, never in a URL."""

    def __init__(self, transport: Transport | None = None) -> None:
        self._t = transport or urllib_transport

    @property
    def _base(self) -> str:
        return f"https://graph.facebook.com/{config.ig_graph_version()}"

    def _call(self, method: str, path: str, token: str, payload: dict | None = None,
              query: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self._base}/{path.lstrip('/')}"
        if query:
            url += "?" + urlencode(query)
        try:
            return self._t(method, url, payload, {"Authorization": f"Bearer {token}"})
        except Exception as e:  # noqa: BLE001
            raise ChannelError(str(e)) from e

    def send_message(self, token, page_id, recipient_id, text, tag):
        body: dict[str, Any] = {"recipient": {"id": recipient_id}, "message": {"text": text}}
        if tag:
            body.update({"messaging_type": "MESSAGE_TAG", "tag": tag})
        else:
            body["messaging_type"] = "RESPONSE"
        return self._call("POST", f"{page_id}/messages", token, body)

    def private_reply(self, token, ig_user_id, comment_id, text):
        return self._call("POST", f"{ig_user_id}/messages", token,
                          {"recipient": {"comment_id": comment_id}, "message": {"text": text}})

    def reply_comment(self, token, comment_id, text):
        return self._call("POST", f"{comment_id}/replies", token, {"message": text})

    def discover_account(self, token, page_id):
        out = self._call("GET", page_id, token, query={"fields": "instagram_business_account{id,username}"})
        acct = out.get("instagram_business_account") or {}
        if not acct.get("id"):
            raise ChannelError("Page chưa liên kết tài khoản Instagram nghề nghiệp", code="no_instagram")
        return acct

    def subscribe_page(self, token, page_id, fields):
        return self._call("POST", f"{page_id}/subscribed_apps", token, {"subscribed_fields": ",".join(fields)})

    def create_container(self, token, ig_user_id, params):
        return self._call("POST", f"{ig_user_id}/media", token, params)

    def container_status(self, token, container_id):
        return self._call("GET", container_id, token, query={"fields": "status_code"})

    def media_publish(self, token, ig_user_id, creation_id):
        return self._call("POST", f"{ig_user_id}/media_publish", token, {"creation_id": creation_id})

    def media_permalink(self, token, media_id):
        return str(self._call("GET", media_id, token, query={"fields": "permalink"}).get("permalink") or "")

    def list_conversations(self, token, page_id):
        out = self._call("GET", f"{page_id}/conversations", token, query={
            "platform": "instagram",
            "limit": 25,
            "fields": "participants,messages.limit(10){id,message,from,created_time}",
        })
        return list(out.get("data") or [])


_client: InstagramClient | None = None


def get_ig_client() -> InstagramClient:
    global _client
    if _client is None:
        _client = LiveInstagramClient() if config.is_live() else MockInstagramClient()
    return _client


def set_ig_client(c: InstagramClient | None) -> None:
    global _client
    _client = c


# --------------------------------------------------------------------------- publishing rules
def validate_publish(req: PublishRequest) -> None:
    if req.kind not in ("post", "reel"):
        raise ChannelError("Instagram chỉ hỗ trợ bài ảnh (post) hoặc Reels (reel)", code="bad_request")
    if len(req.text) > CAPTION_MAX_CHARS:
        raise ChannelError(f"Chú thích tối đa {CAPTION_MAX_CHARS} ký tự", code="bad_request")
    if len(re.findall(r"#\w+", req.text)) > 30:
        raise ChannelError("Chú thích tối đa 30 hashtag", code="bad_request")
    if len(re.findall(r"@\w+", req.text)) > 20:
        raise ChannelError("Chú thích tối đa 20 lượt @tag", code="bad_request")
    if req.kind == "post":
        if not req.image_url:
            raise ChannelError("Bài Instagram cần một ảnh JPEG (image_url) hợp lệ", code="bad_request")
        _public_https(req.image_url)
        path = urlparse(req.image_url).path
        if _NOT_JPEG.search(path):
            raise ChannelError("Instagram chỉ nhận ảnh JPEG khi đăng qua API", code="bad_request")
    else:
        if not req.video_url:
            raise ChannelError("Reels cần video_url (MP4/MOV công khai)", code="bad_request")
        _public_https(req.video_url)


def _public_https(url: str) -> None:
    if urlparse(url).scheme != "https":
        raise ChannelError("Media phải là URL https công khai để Instagram tải về", code="bad_request")


class InstagramAdapter(ChannelAdapter):
    key = "instagram"
    title = "Instagram"
    description = "Trả lời tin nhắn Instagram Direct, bình luận → tin nhắn riêng, đăng ảnh và Reels."
    conversation_channel = "instagram"
    id_prefix = "ig:"
    connect_mode = "link_instagram"
    capabilities = ChannelCapabilities(
        inbound_messages=True, reply_messages=True, inbound_comments=True, reply_comments=True, private_reply=True,
        publish_post=True, publish_kinds=("post", "reel"), schedule_post=False, poll_replies=False, insights=False,
        message_window_hours=INSTAGRAM_WINDOW_H, human_agent_window_hours=INSTAGRAM_HUMAN_AGENT_H,
        max_text_chars=DM_LIMIT_BYTES,
    )
    unsupported = (
        Unsupported("one_time_notification", "Meta không hỗ trợ One-Time Notification / Sponsored Messages cho Instagram Messaging API."),
        Unsupported("group_messaging", "Instagram chỉ hỗ trợ hội thoại 1-1 với khách."),
        Unsupported("schedule_post", "Instagram Content Publishing API không có hẹn giờ đăng; Nana đăng ngay khi bạn bấm."),
        Unsupported("send_before_customer_message", "Chỉ nhắn được sau khi khách nhắn trước hoặc bình luận (private reply: 1 tin, trong 7 ngày)."),
    )
    permissions = ("instagram_basic", "instagram_manage_messages", "instagram_manage_comments", "instagram_content_publish",
                   "pages_show_list", "pages_read_engagement", "pages_manage_metadata", "Human Agent (feature)")
    webhook_fields = ("messages", "messaging_postbacks", "comments")
    webhook_path = "/v1/shop/channels/instagram/webhook"
    env_vars = (
        EnvVar("NANA_FB_APP_SECRET", "App secret của Meta app (ký webhook Instagram)", secret=True),
        EnvVar("NANA_IG_APP_SECRET", "Nếu khác app secret Facebook (tùy chọn)", required_live=False, secret=True),
        EnvVar("NANA_FB_VERIFY_TOKEN", "Chuỗi verify webhook (dùng chung với Facebook)"),
        EnvVar("NANA_IG_VERIFY_TOKEN", "Verify token riêng cho Instagram (tùy chọn)", required_live=False),
        EnvVar("NANA_IG_GRAPH_VERSION", "Phiên bản Graph API cho Instagram (mặc định v27.0)", required_live=False),
        EnvVar("NANA_HUMAN_AGENT_ENABLED", "Đặt 1 khi Meta đã duyệt Human Agent (cho phép trả lời 24h-7 ngày)", required_live=False),
    )
    review_requirements = (
        "App Review + Advanced Access: instagram_manage_messages, instagram_manage_comments, instagram_content_publish, instagram_basic",
        "Business Verification (bắt buộc cho Advanced Access khi phục vụ tài khoản của khách)",
        "Human Agent feature (tùy chọn, cần Business Verification) để trả lời bằng người thật trong 7 ngày",
        "Webhook comments/live_comments cần Advanced Access; tài khoản Instagram phải ở chế độ công khai",
    )
    connect_steps = (
        "Chuyển Instagram sang tài khoản chuyên nghiệp (Business/Creator) và liên kết với Facebook Page của shop.",
        "Kết nối Page ở mục «Page & Nội dung» trước (Page access token dùng chung cho Instagram).",
        "Trong Meta app: thêm Instagram → API setup with Facebook login; đăng ký Webhooks cho đối tượng Instagram "
        "(messages, messaging_postbacks, comments) với callback URL bên dưới.",
        "Bật «Cho phép truy cập tin nhắn» trong Instagram → Cài đặt → Tin nhắn & phản hồi story → Công cụ kết nối.",
        "Bấm «Kết nối Instagram»: Nana tự tìm tài khoản Instagram gắn với Page.",
    )

    def verify_subscription(self, query: Mapping[str, str]) -> str | None:
        return meta_challenge(query, config.ig_verify_token())

    def check_webhook(self, headers: Mapping[str, str], body: bytes) -> None:
        check_meta_signature(config.ig_app_secret(), headers, body, "NANA_FB_APP_SECRET")

    # ---- inbound -----------------------------------------------------------------
    def parse_inbound(self, payload: Any) -> list[InboundEvent]:
        out: list[InboundEvent] = []
        docs = payload if isinstance(payload, list) else [payload]
        for doc in docs:
            if not isinstance(doc, dict) or doc.get("object") != "instagram":
                continue
            for entry in doc.get("entry") or []:
                ig_id = str(entry.get("id") or "")
                for ev in entry.get("messaging") or []:
                    out.append(self._parse_messaging(ig_id, ev))
                for ch in entry.get("changes") or []:
                    out.append(self._parse_change(ig_id, ch))
                if "field" in entry and "value" in entry:  # Instagram-Login style flat entry
                    out.append(self._parse_change(ig_id, entry))
        return out

    def _parse_messaging(self, ig_id: str, ev: dict[str, Any]) -> InboundEvent:
        sender = str((ev.get("sender") or {}).get("id") or "")
        if sender == ig_id:
            return InboundEvent("ignored", ig_id, sender, reason="echo", raw=ev)
        if "postback" in ev:
            pb = ev["postback"] or {}
            title = str(pb.get("title") or pb.get("payload") or "")
            return InboundEvent("message", ig_id, sender, text=title, message_id=pb.get("mid"),
                                timestamp=ev.get("timestamp"), raw=ev)
        msg = ev.get("message")
        if not isinstance(msg, dict):
            return InboundEvent("ignored", ig_id, sender, reason="not_a_message", raw=ev)
        if msg.get("is_echo"):
            return InboundEvent("ignored", ig_id, sender, reason="echo", raw=ev)
        if msg.get("is_deleted"):
            return InboundEvent("ignored", ig_id, sender, reason="deleted", raw=ev)
        text = str(msg.get("text") or msg.get("quick_reply", {}).get("payload") or "")
        return InboundEvent(
            "message", ig_id, sender, text=text, message_id=msg.get("mid"), timestamp=ev.get("timestamp"),
            has_attachment=bool(msg.get("attachments")) or bool(msg.get("is_unsupported")), raw=ev)

    def _parse_change(self, ig_id: str, ch: dict[str, Any]) -> InboundEvent:
        field = str(ch.get("field") or "")
        v = ch.get("value") or {}
        if field == "live_comments":
            return InboundEvent("ignored", ig_id, reason="live_comment_not_automated", raw=ch)
        if field != "comments":
            return InboundEvent("ignored", ig_id, reason=f"field:{field}", raw=ch)
        frm = v.get("from") or {}
        media = v.get("media") or {}
        return InboundEvent(
            "comment", ig_id, str(frm.get("id") or ""), str(frm.get("username") or ""),
            text=str(v.get("text") or ""), comment_id=str(v.get("comment_id") or v.get("id") or ""),
            media_id=str(media.get("id") or ""), parent_id=str(v.get("parent_id") or ""), raw=v)

    def resolve_account(self, db: Session, event: InboundEvent) -> ChannelAccountRef | None:
        row = find_account(db, "instagram", event.account_id)
        if row is None:
            return None
        page = db.get(ShopPage, load_meta(row).get("page_pk") or 0)
        if page is None or page.status != "connected":
            return None
        return self._ref(row, page)

    def accounts(self, db: Session, shop_id: int) -> list[ChannelAccountRef]:
        out = []
        for row in db.query(ShopChannelAccount).filter(
                ShopChannelAccount.shop_id == shop_id, ShopChannelAccount.channel == "instagram",
                ShopChannelAccount.status == "connected").order_by(ShopChannelAccount.id).all():
            page = db.get(ShopPage, load_meta(row).get("page_pk") or 0)
            if page is not None and page.status == "connected":
                out.append(self._ref(row, page))
        return out

    @staticmethod
    def _ref(row: ShopChannelAccount, page: ShopPage) -> ChannelAccountRef:
        ref = ref_from_row(row, page)
        ref.token = security.decrypt(page.token_enc)  # Instagram rides on the Page token
        return ref

    # ---- outbound ----------------------------------------------------------------
    def send_text(self, ref: ChannelAccountRef, recipient_id: str, text: str, tag: str | None = None) -> dict[str, Any]:
        if tag and tag != "HUMAN_AGENT":
            raise ChannelError("Instagram chỉ hỗ trợ thẻ HUMAN_AGENT", code="bad_request")
        assert ref.page is not None
        out: dict[str, Any] = {}
        for chunk in split_utf8(text, DM_LIMIT_BYTES):
            out = get_ig_client().send_message(ref.token, ref.page.page_id, recipient_id, chunk, tag)
        return out

    def private_reply(self, ref: ChannelAccountRef, comment_id: str, text: str) -> dict[str, Any]:
        # Only ONE message may be sent to a commenter, so never split: keep the first chunk.
        return get_ig_client().private_reply(ref.token, ref.external_id, comment_id, first_chunk(text, DM_LIMIT_BYTES))

    def reply_comment(self, ref: ChannelAccountRef, comment_id: str, text: str) -> dict[str, Any]:
        return get_ig_client().reply_comment(ref.token, comment_id, text[:COMMENT_REPLY_MAX_CHARS])

    def can_free_text(self, db: Session, conv: Any) -> str | None:
        """A conversation that only exists because of a private reply allows exactly that one message."""
        rows = db.query(ShopMessage).filter(ShopMessage.conversation_id == conv.id, ShopMessage.role == "customer").all()
        import json

        for m in rows:
            try:
                src = json.loads(m.meta_json or "{}").get("source")
            except json.JSONDecodeError:
                src = None
            if src != "comment":
                return None
        return "Khách mới chỉ bình luận: Instagram chỉ cho gửi 1 tin nhắn riêng đến khi khách trả lời"

    # ---- publishing --------------------------------------------------------------
    def publish(self, ref: ChannelAccountRef, req: PublishRequest) -> PublishResult:
        validate_publish(req)
        client = get_ig_client()
        params: dict[str, Any] = {"caption": req.text}
        if req.kind == "post":
            params["image_url"] = req.image_url
        else:
            params.update({"media_type": "REELS", "video_url": req.video_url,
                           "share_to_feed": "true" if req.share_to_feed else "false"})
        container = str(client.create_container(ref.token, ref.external_id, params).get("id") or "")
        if req.kind == "post":
            return self._publish_container(ref, container)
        return self._wait_and_publish(ref, container)

    def refresh_publish(self, ref: ChannelAccountRef, container_id: str) -> PublishResult:
        return self._wait_and_publish(ref, container_id, attempts=1)

    def _wait_and_publish(self, ref: ChannelAccountRef, container: str, attempts: int = POLL_ATTEMPTS) -> PublishResult:
        client = get_ig_client()
        for i in range(attempts):
            code = str(client.container_status(ref.token, container).get("status_code") or "")
            if code == "FINISHED":
                return self._publish_container(ref, container)
            if code in ("ERROR", "EXPIRED"):
                raise ChannelError(f"Instagram xử lý video thất bại ({code})", code=code.lower())
            if code == "PUBLISHED":
                return PublishResult(status="published", container_id=container)
            if i < attempts - 1:
                _sleep(POLL_SECONDS)
        return PublishResult(status="processing", container_id=container)

    def _publish_container(self, ref: ChannelAccountRef, container: str) -> PublishResult:
        client = get_ig_client()
        media_id = str(client.media_publish(ref.token, ref.external_id, container).get("id") or "")
        permalink = ""
        try:
            permalink = client.media_permalink(ref.token, media_id)
        except ChannelError:
            pass
        return PublishResult(status="published", external_id=media_id, container_id=container, permalink=permalink)


register(InstagramAdapter())


# --------------------------------------------------------------------------- connect
def connect_instagram(db: Session, shop: Any, page_pk: int | None = None, ig_user_id: str = "") -> ShopChannelAccount:
    """Link the shop's Page to its Instagram professional account and subscribe webhook fields."""
    from .store import upsert_account

    q = db.query(ShopPage).filter(ShopPage.shop_id == shop.id, ShopPage.status == "connected")
    if page_pk is not None:
        q = q.filter(ShopPage.id == page_pk)
    page = q.order_by(ShopPage.id).first()
    if page is None:
        raise ChannelStoreError("no_page", "Hãy kết nối Facebook Page trước (Instagram dùng chung token của Page)")
    token = security.decrypt(page.token_enc)
    client = get_ig_client()
    username = ""
    try:
        acct = client.discover_account(token, page.page_id)
        ig_user_id, username = str(acct["id"]), str(acct.get("username") or "")
    except ChannelError as e:
        if not ig_user_id.strip():
            raise ChannelStoreError(
                "no_instagram",
                "Không tìm thấy tài khoản Instagram nghề nghiệp liên kết với Page này. Hãy liên kết trong Meta Business "
                f"Suite hoặc nhập thủ công Instagram ID. ({e})") from e
    ig_user_id = ig_user_id.strip()
    if not ig_user_id.isdigit() and config.is_live():
        raise ChannelStoreError("invalid_account", "Instagram ID phải là dãy số")
    existing = db.query(ShopChannelAccount).filter(
        ShopChannelAccount.channel == "instagram", ShopChannelAccount.external_id == ig_user_id).first()
    if existing is not None and existing.shop_id != shop.id:
        raise ChannelStoreError("account_taken", "Tài khoản Instagram này đã được kết nối với shop khác")
    fields = sorted(set(_page_fields(page)) | set(IG_WEBHOOK_FIELDS))
    subscribed, note = True, ""
    try:
        client.subscribe_page(token, page.page_id, fields)
    except ChannelError as e:
        subscribed, note = False, str(e)[:200]
    row = upsert_account(db, shop, "instagram", ig_user_id, name=username or page.name, meta={
        "page_pk": page.id, "username": username, "webhook_subscribed": subscribed, "subscribe_note": note})
    return row


def _page_fields(page: ShopPage) -> list[str]:
    import json

    try:
        return list(json.loads(page.metadata_json or "{}").get("subscribed_fields", []))
    except json.JSONDecodeError:
        return []
