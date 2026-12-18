"""Channel adapter interface: one implementation per social platform Nana talks to.

The shop core (engine, quota, handoff, orders, knowledge) never imports a concrete platform. It
only sees `ChannelAdapter` (verify webhook, parse inbound, send reply, reply to comments, publish)
plus the normalized `InboundEvent`. Adding a channel = one adapter module + one `register()` call.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping

from sqlalchemy.orm import Session

from ..models import ShopChannelAccount, ShopPage


class ChannelError(RuntimeError):
    """A platform call failed (network, API error, expired token...)."""

    def __init__(self, message: str, code: str = "channel_error", retriable: bool = False):
        super().__init__(message)
        self.code = code
        self.retriable = retriable


class UnsupportedCapability(ChannelError):
    def __init__(self, channel: str, capability: str):
        super().__init__(f"{channel} không hỗ trợ {capability}", code="unsupported")


class WebhookAuthError(Exception):
    """Webhook signature / verify-token rejected. `status` is the HTTP status to answer with.

    status 200 means: acknowledge the request (e.g. a platform's URL check) but process nothing."""

    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


@dataclass(frozen=True)
class ChannelCapabilities:
    """What the adapter *implements* today (verified against the platform's official docs)."""

    inbound_messages: bool = False
    reply_messages: bool = False
    inbound_comments: bool = False
    reply_comments: bool = False
    private_reply: bool = False
    publish_post: bool = False
    publish_kinds: tuple[str, ...] = ()
    schedule_post: bool = False
    poll_replies: bool = False
    insights: bool = False
    # hours a bot/owner may reply after the customer's last message (None = no DM channel)
    message_window_hours: int | None = None
    # hours reachable only with a human-agent style exception (None = not available)
    human_agent_window_hours: int | None = None
    max_text_chars: int | None = None
    paid_addons: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "inbound_messages": self.inbound_messages,
            "reply_messages": self.reply_messages,
            "inbound_comments": self.inbound_comments,
            "reply_comments": self.reply_comments,
            "private_reply": self.private_reply,
            "publish_post": self.publish_post,
            "publish_kinds": list(self.publish_kinds),
            "schedule_post": self.schedule_post,
            "poll_replies": self.poll_replies,
            "insights": self.insights,
            "message_window_hours": self.message_window_hours,
            "human_agent_window_hours": self.human_agent_window_hours,
            "max_text_chars": self.max_text_chars,
            "paid_addons": list(self.paid_addons),
        }


@dataclass(frozen=True)
class Unsupported:
    """Something the platform does not allow (not just 'not built yet')."""

    capability: str
    reason: str

    def as_dict(self) -> dict[str, str]:
        return {"capability": self.capability, "reason": self.reason}


@dataclass(frozen=True)
class EnvVar:
    name: str
    purpose: str
    required_live: bool = True
    secret: bool = False


@dataclass
class InboundEvent:
    """Platform-neutral webhook event."""

    kind: str  # message | comment | follow | unfollow | ignored
    account_id: str  # our account on the platform: Page id / IG user id / Zalo OA id / Threads user id
    sender_id: str = ""
    sender_name: str = ""
    text: str = ""
    message_id: str | None = None
    comment_id: str = ""
    media_id: str = ""  # post / media the comment was left on
    parent_id: str = ""  # parent comment (replies to replies are ignored by the automation)
    timestamp: int | None = None
    has_attachment: bool = False
    reason: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ChannelAccountRef:
    """Resolved account a webhook event or API call acts on (decrypted token, never serialized)."""

    channel: str
    shop_id: int
    external_id: str
    name: str = ""
    token: str = ""
    page: ShopPage | None = None
    account: ShopChannelAccount | None = None
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class PublishRequest:
    kind: str = "post"  # post | reel
    text: str = ""
    image_url: str = ""
    video_url: str = ""
    reply_to_id: str = ""  # Threads: publish as a reply
    share_to_feed: bool = True  # Instagram reels


@dataclass
class PublishResult:
    status: str  # published | processing
    external_id: str = ""
    container_id: str = ""
    permalink: str = ""


class ChannelAdapter(ABC):
    key: str = ""
    title: str = ""
    description: str = ""
    # value stored in ShopConversation.channel / ShopOrder.source for this adapter's chats
    conversation_channel: str = ""
    # prefix applied to comment ids / message ids stored in unique columns ("" for legacy Facebook)
    id_prefix: str = ""
    capabilities: ChannelCapabilities = ChannelCapabilities()
    unsupported: tuple[Unsupported, ...] = ()
    permissions: tuple[str, ...] = ()
    webhook_fields: tuple[str, ...] = ()
    webhook_path: str = ""
    env_vars: tuple[EnvVar, ...] = ()
    review_requirements: tuple[str, ...] = ()
    connect_steps: tuple[str, ...] = ()
    # how the owner connects: "page" (existing Page flow) | "link_instagram" | "oauth"
    connect_mode: str = "oauth"

    # ---- webhook ------------------------------------------------------------------
    def verify_subscription(self, query: Mapping[str, str]) -> str | None:
        """Handshake for GET webhook verification. Returns the challenge to echo, or None to reject."""
        return None

    @abstractmethod
    def check_webhook(self, headers: Mapping[str, str], body: bytes) -> None:
        """Raise `WebhookAuthError` unless the request is authentic."""

    @abstractmethod
    def parse_inbound(self, payload: Any) -> list[InboundEvent]:
        """Normalize a verified webhook payload into events (never touches the network or DB)."""

    def resolve_account(self, db: Session, event: InboundEvent) -> ChannelAccountRef | None:
        raise NotImplementedError

    def process_webhook(self, db: Session, payload: Any, now: datetime | None = None) -> list[dict[str, Any]]:
        """Verified payload -> engine. Adapters rarely override this (Facebook keeps its service registry)."""
        from . import pipeline

        return pipeline.process_events(db, self, self.parse_inbound(payload), now)

    def sender_name(self, ref: ChannelAccountRef, sender_id: str) -> str:
        """Best-effort display name for a new customer (called once per new conversation)."""
        return ""

    # ---- outbound -------------------------------------------------------------------
    def send_text(self, ref: ChannelAccountRef, recipient_id: str, text: str, tag: str | None = None) -> dict[str, Any]:
        raise UnsupportedCapability(self.key, "tin nhắn trực tiếp")

    def private_reply(self, ref: ChannelAccountRef, comment_id: str, text: str) -> dict[str, Any]:
        raise UnsupportedCapability(self.key, "trả lời riêng bình luận")

    def reply_comment(self, ref: ChannelAccountRef, comment_id: str, text: str) -> dict[str, Any]:
        raise UnsupportedCapability(self.key, "trả lời bình luận")

    def publish(self, ref: ChannelAccountRef, req: PublishRequest) -> PublishResult:
        raise UnsupportedCapability(self.key, "đăng bài")

    def refresh_publish(self, ref: ChannelAccountRef, container_id: str) -> PublishResult:
        raise UnsupportedCapability(self.key, "đăng bài")

    # ---- account status -------------------------------------------------------------
    @abstractmethod
    def accounts(self, db: Session, shop_id: int) -> list[ChannelAccountRef]:
        """Connected accounts of one shop (token decrypted)."""

    def can_free_text(self, db: Session, conv: Any) -> str | None:
        """Extra send restriction for owner replies. Returns a Vietnamese reason or None."""
        return None

    def describe(self) -> dict[str, Any]:
        from .. import config

        return {
            "key": self.key,
            "title": self.title,
            "description": self.description,
            "conversation_channel": self.conversation_channel,
            "capabilities": self.capabilities.as_dict(),
            "unsupported": [u.as_dict() for u in self.unsupported],
            "permissions": list(self.permissions),
            "webhook_fields": list(self.webhook_fields),
            "webhook_url": f"{config.api_base_url()}{self.webhook_path}" if self.webhook_path else "",
            "connect_mode": self.connect_mode,
            "connect_steps": list(self.connect_steps),
            "review_requirements": list(self.review_requirements),
            "env_vars": [
                {"name": e.name, "purpose": e.purpose, "required_live": e.required_live, "secret": e.secret}
                for e in self.env_vars
            ],
        }


def split_utf8(text: str, limit_bytes: int) -> list[str]:
    """Split on line/sentence/word boundaries so every chunk is <= limit_bytes of UTF-8."""
    text = text.strip()
    if len(text.encode()) <= limit_bytes:
        return [text] if text else []
    chunks: list[str] = []
    cur = ""

    def fits(s: str) -> bool:
        return len(s.encode()) <= limit_bytes

    def flush() -> None:
        nonlocal cur
        if cur.strip():
            chunks.append(cur.strip())
        cur = ""

    units: list[str] = []
    for line in text.split("\n"):
        if fits(line):
            units.append(line + "\n")
            continue
        for word in line.split(" "):
            if fits(word):
                units.append(word + " ")
            else:  # a single "word" longer than the limit: hard-cut on character boundaries
                piece = ""
                for ch in word:
                    if not fits(piece + ch):
                        units.append(piece)
                        piece = ""
                    piece += ch
                if piece:
                    units.append(piece + " ")
        units.append("\n")
    for u in units:
        if not fits(cur + u):
            flush()
        cur += u
    flush()
    return chunks


def first_chunk(text: str, limit_bytes: int) -> str:
    parts = split_utf8(text, limit_bytes)
    return parts[0] if parts else ""


def now_ms(now: datetime) -> int:
    return int(now.timestamp() * 1000)
