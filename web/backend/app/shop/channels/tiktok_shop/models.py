"""Tables owned by the TikTok Shop channel (all prefixed `tiktok_`).

Nothing here alters existing shop tables: synced orders land in `shop_orders` with
`source='tiktok_shop'`, buyer chats in `shop_conversations`/`shop_messages` with `channel='tiktok_shop'`.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ....database import Base

CHANNEL = "tiktok_shop"

# connected | reauth_required | deauthorized | disconnected
CONNECTED = "connected"
REAUTH_REQUIRED = "reauth_required"
DEAUTHORIZED = "deauthorized"
DISCONNECTED = "disconnected"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TikTokConnection(Base):
    __tablename__ = "tiktok_connections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    tiktok_shop_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    shop_cipher: Mapped[str] = mapped_column(Text, default="")
    shop_name: Mapped[str] = mapped_column(String(255), default="")
    region: Mapped[str] = mapped_column(String(8), default="")
    seller_name: Mapped[str] = mapped_column(String(255), default="")
    open_id: Mapped[str] = mapped_column(String(64), default="")
    access_token_enc: Mapped[str] = mapped_column(Text, default="")
    refresh_token_enc: Mapped[str] = mapped_column(Text, default="")
    access_expires_at: Mapped[int] = mapped_column(BigInteger, default=0)
    refresh_expires_at: Mapped[int] = mapped_column(BigInteger, default=0)
    granted_scopes: Mapped[str] = mapped_column(Text, default="")  # JSON list, "" = unknown
    status: Mapped[str] = mapped_column(String(20), default=CONNECTED, index=True)
    authorization_expires_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_order_sync_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_product_sync_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_error: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class TikTokAuthState(Base):
    """Single-use `state` for the seller authorization redirect (CSRF + shop mapping)."""

    __tablename__ = "tiktok_auth_states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    state: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TikTokOrderLink(Base):
    """Maps a TikTok order id to the Nana `shop_orders` row it was imported as."""

    __tablename__ = "tiktok_order_links"
    __table_args__ = (UniqueConstraint("connection_id", "external_order_id", name="uq_tiktok_order"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    connection_id: Mapped[int] = mapped_column(ForeignKey("tiktok_connections.id"), index=True)
    external_order_id: Mapped[str] = mapped_column(String(64), index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("shop_orders.id"), index=True)
    ext_status: Mapped[str] = mapped_column(String(32), default="")
    ext_update_time: Mapped[int] = mapped_column(BigInteger, default=0)


class TikTokProductLink(Base):
    """Remembers which knowledge-base products came from TikTok so re-syncs never touch manual ones."""

    __tablename__ = "tiktok_product_links"
    __table_args__ = (UniqueConstraint("connection_id", "external_product_id", name="uq_tiktok_product"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    connection_id: Mapped[int] = mapped_column(ForeignKey("tiktok_connections.id"), index=True)
    external_product_id: Mapped[str] = mapped_column(String(64))
    knowledge_name: Mapped[str] = mapped_column(String(255))


class TikTokWebhookEvent(Base):
    """Idempotency ledger: TikTok retries, so each `tts_notification_id` is processed once."""

    __tablename__ = "tiktok_webhook_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    notification_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    event_type: Mapped[str] = mapped_column(String(48), default="")
    external_shop_id: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(16), default="received")  # received|processed|ignored|error
    detail: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
