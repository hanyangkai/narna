"""Tables for marketplace channels. All prefixed `shop_mp_` so they never clash with core shop tables."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ....database import Base
from ... import models as _core_models  # noqa: F401  (ensure shops / shop_orders tables are registered first)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _dt() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=_utcnow)


class ShopMpAccount(Base):
    """One authorized marketplace shop (Shopee shop_id / Lazada seller_id) bound to one Nana shop."""

    __tablename__ = "shop_mp_accounts"
    __table_args__ = (UniqueConstraint("channel", "external_shop_id", name="uq_shop_mp_account"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    channel: Mapped[str] = mapped_column(String(16), index=True)
    external_shop_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(255), default="")
    region: Mapped[str] = mapped_column(String(8), default="")
    # connected | reauth_required | revoked
    status: Mapped[str] = mapped_column(String(20), default="connected", index=True)
    access_token_enc: Mapped[str] = mapped_column(Text, default="")
    refresh_token_enc: Mapped[str] = mapped_column(Text, default="")
    access_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    refresh_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    authorized_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    meta_json: Mapped[str] = mapped_column(Text, default="{}")
    last_order_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_product_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_review_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_chat_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _dt()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class ShopMpOrderLink(Base):
    """Maps a marketplace order id to the Nana `shop_orders` row (idempotent upsert key)."""

    __tablename__ = "shop_mp_order_links"
    __table_args__ = (UniqueConstraint("account_id", "external_order_id", name="uq_shop_mp_order"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("shop_mp_accounts.id"), index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    external_order_id: Mapped[str] = mapped_column(String(64))
    order_id: Mapped[int] = mapped_column(ForeignKey("shop_orders.id"), index=True)
    raw_status: Mapped[str] = mapped_column(String(48), default="")
    fingerprint: Mapped[str] = mapped_column(String(64), default="")
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class ShopMpEvent(Base):
    """Webhook idempotency ledger: the same push body is processed once."""

    __tablename__ = "shop_mp_events"
    __table_args__ = (UniqueConstraint("channel", "event_key", name="uq_shop_mp_event"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel: Mapped[str] = mapped_column(String(16))
    event_key: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(32), default="")
    result: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = _dt()


class ShopMpReview(Base):
    """A buyer review plus the AI draft the owner must approve before anything is posted."""

    __tablename__ = "shop_mp_reviews"
    __table_args__ = (UniqueConstraint("account_id", "external_id", name="uq_shop_mp_review"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("shop_mp_accounts.id"), index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    channel: Mapped[str] = mapped_column(String(16))
    external_id: Mapped[str] = mapped_column(String(64))
    item_id: Mapped[str] = mapped_column(String(64), default="")
    order_id: Mapped[str] = mapped_column(String(64), default="")
    rating: Mapped[int] = mapped_column(Integer, default=5)
    buyer: Mapped[str] = mapped_column(String(128), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    review_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # new | drafted | approved | sent | skipped | replied_elsewhere | error
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)
    draft_text: Mapped[str] = mapped_column(Text, default="")
    final_text: Mapped[str] = mapped_column(Text, default="")
    draft_note: Mapped[str] = mapped_column(String(255), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _dt()
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ShopMpChatSession(Base):
    __tablename__ = "shop_mp_chat_sessions"
    __table_args__ = (UniqueConstraint("account_id", "session_id", name="uq_shop_mp_chat_session"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("shop_mp_accounts.id"), index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    channel: Mapped[str] = mapped_column(String(16))
    session_id: Mapped[str] = mapped_column(String(128))
    buyer_id: Mapped[str] = mapped_column(String(64), default="")
    title: Mapped[str] = mapped_column(String(255), default="")
    unread: Mapped[int] = mapped_column(Integer, default=0)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    draft_text: Mapped[str] = mapped_column(Text, default="")
    draft_for_message_id: Mapped[str] = mapped_column(String(128), default="")
    needs_human: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _dt()


class ShopMpChatMessage(Base):
    __tablename__ = "shop_mp_chat_messages"
    __table_args__ = (UniqueConstraint("session_pk", "message_id", name="uq_shop_mp_chat_message"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_pk: Mapped[int] = mapped_column(ForeignKey("shop_mp_chat_sessions.id"), index=True)
    message_id: Mapped[str] = mapped_column(String(128))
    direction: Mapped[str] = mapped_column(String(8))  # in | out
    text: Mapped[str] = mapped_column(Text, default="")
    template_id: Mapped[int] = mapped_column(Integer, default=1)
    auto_reply: Mapped[bool] = mapped_column(Boolean, default=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _dt()
