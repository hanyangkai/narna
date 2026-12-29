"""Affiliate tables, prefixed `shop_af_`."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...database import Base
from .. import models as _core_models  # noqa: F401


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _dt() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=_utcnow)


class AffiliateAccount(Base):
    """Where commission comes from. Accesstrade keeps an encrypted API key; Shopee only marks report uploads."""

    __tablename__ = "shop_af_accounts"
    __table_args__ = (UniqueConstraint("shop_id", "provider", name="uq_shop_af_account"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    provider: Mapped[str] = mapped_column(String(24))  # accesstrade | shopee_report
    token_enc: Mapped[str] = mapped_column(Text, default="")
    token_last4: Mapped[str] = mapped_column(String(8), default="")
    status: Mapped[str] = mapped_column(String(16), default="connected")  # connected | disabled
    campaigns_json: Mapped[str] = mapped_column(Text, default="[]")
    campaigns_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = _dt()


class AffiliateItem(Base):
    """One product the user promotes. Price and rate are what the user typed, never guessed."""

    __tablename__ = "shop_af_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    url: Mapped[str] = mapped_column(Text)
    marketplace: Mapped[str] = mapped_column(String(24), default="other", index=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    commission_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _dt()


class AffiliatePost(Base):
    """A post for one channel with its own tracking code, so a sale points back to it."""

    __tablename__ = "shop_af_posts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("shop_af_items.id"), index=True)
    channel: Mapped[str] = mapped_column(String(16))  # facebook | threads | tiktok
    code: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    body: Mapped[str] = mapped_column(Text, default="")
    generation: Mapped[str] = mapped_column(String(12), default="template")  # template | model
    tracking_url: Mapped[str] = mapped_column(Text, default="")
    link_error: Mapped[str] = mapped_column(String(300), default="")
    # draft | approving | scheduled (Facebook posts it) | waiting (the user posts it) | published | failed
    status: Mapped[str] = mapped_column(String(12), default="draft", index=True)
    error: Mapped[str] = mapped_column(String(300), default="")
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    shop_post_id: Mapped[int | None] = mapped_column(ForeignKey("shop_posts.id"), nullable=True)
    created_at: Mapped[datetime] = _dt()


class AffiliateConversion(Base):
    """One commission line reported by a network. Re-importing the same line updates it."""

    __tablename__ = "shop_af_conversions"
    __table_args__ = (UniqueConstraint("shop_id", "provider", "external_id", name="uq_shop_af_conversion"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    provider: Mapped[str] = mapped_column(String(24))
    external_id: Mapped[str] = mapped_column(String(160))
    order_id: Mapped[str] = mapped_column(String(80), default="")
    post_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    marketplace: Mapped[str] = mapped_column(String(24), default="other")
    status: Mapped[str] = mapped_column(String(12), default="hold")  # hold | approved | rejected
    commission: Mapped[int] = mapped_column(Integer, default=0)
    ordered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)
