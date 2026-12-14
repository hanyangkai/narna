"""Channel adapter for TikTok Shop.

`ChannelAdapter` is a *structural* interface (a `Protocol`): any channel that offers these five
operations can be driven by the shop core without inheriting from anything. It is defined here, inside
the TikTok module, so this channel merges cleanly whatever shape the shared channel-adapter
abstraction ends up with; `docs/channels/TIKTOK-SHOP.md` maps these methods onto it.

    verify_webhook         headers + raw body        -> bool
    parse_inbound_message  webhook body              -> InboundMessage | None
    send_reply             conversation ref + text   -> SendResult
    sync_orders            optional `since`          -> SyncResult
    sync_products          -                         -> SyncResult
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping, Protocol, runtime_checkable

from sqlalchemy.orm import Session

from ...models import Shop
from . import config
from .client import TikTokClient, get_client
from .messaging import Inbound, TikTokSender, classify, find_conversation, owner_send
from .models import CHANNEL, TikTokConnection
from .order_sync import sync_orders as _sync_orders
from .product_sync import sync_products as _sync_products
from .signing import verify_webhook_signature
from .webhooks import NEW_MESSAGE, parse_event


@dataclass
class InboundMessage:
    channel: str
    shop_ref: str  # the channel's own shop id (TikTok `shop_id`)
    conversation_ref: str  # what `send_reply` needs
    message_id: str
    sender: str  # buyer | staff | bot
    text: str
    kind: str  # text | attachment | staff | ignore
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class SendResult:
    ok: bool
    message_id: str = ""
    error: str = ""


@dataclass
class SyncResult:
    created: int = 0
    updated: int = 0
    removed: int = 0
    skipped: int = 0
    total: int = 0
    detail: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class ChannelAdapter(Protocol):
    channel: str

    def verify_webhook(self, headers: Mapping[str, str], raw_body: bytes) -> bool: ...

    def parse_inbound_message(self, raw_body: bytes) -> InboundMessage | None: ...

    def send_reply(self, conversation_ref: str, text: str, *, as_human: bool = False) -> SendResult: ...

    def sync_orders(self, since: int | None = None) -> SyncResult: ...

    def sync_products(self) -> SyncResult: ...


_ROLE = {"BUYER": "buyer", "CUSTOMER_SERVICE": "staff", "SHOP": "staff", "ROBOT": "bot", "SYSTEM": "bot"}
_KIND = {"buyer_text": "text", "buyer_attachment": "attachment", "staff_message": "staff", "ignore": "ignore"}


class TikTokShopAdapter:
    channel = CHANNEL

    def __init__(self, db: Session, shop: Shop, connection: TikTokConnection, client: TikTokClient | None = None,
                 now: datetime | None = None) -> None:
        self.db, self.shop, self.connection = db, shop, connection
        self.client = client or get_client()
        self.now = now

    # -- inbound ------------------------------------------------------------
    @staticmethod
    def verify_webhook(headers: Mapping[str, str], raw_body: bytes) -> bool:
        lowered = {k.lower(): v for k, v in headers.items()}
        return verify_webhook_signature(config.app_key(), config.app_secret(), raw_body,
                                        lowered.get("authorization"))

    @staticmethod
    def parse_inbound_message(raw_body: bytes) -> InboundMessage | None:
        """A verified webhook body -> `InboundMessage` for `NEW_MESSAGE` events, else None."""
        ev = parse_event(raw_body)
        if ev.event_type != NEW_MESSAGE:
            return None
        ib: Inbound = classify(ev.data)
        return InboundMessage(
            channel=CHANNEL, shop_ref=ev.shop_id, conversation_ref=ib.conversation_id, message_id=ib.message_id,
            sender=_ROLE.get(ib.sender_role, "ignore"), text=ib.text, kind=_KIND[ib.kind], raw=ev.data,
        )

    # -- outbound -----------------------------------------------------------
    def send_reply(self, conversation_ref: str, text: str, *, as_human: bool = False) -> SendResult:
        """Send one message. `as_human=True` pauses the bot for that chat (owner took over)."""
        sender = TikTokSender(self.db, self.connection, self.client, conversation_ref,
                              "CUSTOMER_SERVICE" if as_human else "ROBOT", self.now)
        try:
            if as_human:
                conv = find_conversation(self.db, self.shop, conversation_ref)
                if conv is None:
                    return SendResult(False, error="unknown_conversation")
                owner_send(self.db, self.shop, self.connection, self.client, conv, text, self.now)
                return SendResult(True)
            res = sender(text)
            return SendResult(True, message_id=str(res.get("message_id") or ""))
        except Exception as e:  # noqa: BLE001 - adapters report failures as values
            return SendResult(False, error=f"{type(e).__name__}: {e}"[:200])

    # -- sync ---------------------------------------------------------------
    def sync_orders(self, since: int | None = None) -> SyncResult:
        r = _sync_orders(self.db, self.shop, self.connection, self.client, self.now, since)
        return SyncResult(created=r["created"], updated=r["updated"], total=r["found"], detail=r)

    def sync_products(self) -> SyncResult:
        r = _sync_products(self.db, self.shop, self.connection, self.client, self.now)
        return SyncResult(created=r["added"], updated=r["updated"], removed=r["removed"],
                          skipped=r["skipped_manual"], total=r["total"], detail=r)

