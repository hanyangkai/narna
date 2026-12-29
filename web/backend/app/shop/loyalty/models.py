"""Loyalty tables (prefix `shop_loyalty_`). Order, chat and customer ids carry no foreign key so erasing them never blocks."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=_utcnow)


def _shop() -> Mapped[int]:
    return mapped_column(ForeignKey("shops.id"), index=True)


class LoyaltyVoucher(Base):
    __tablename__ = "shop_loyalty_vouchers"
    __table_args__ = (UniqueConstraint("shop_id", "code", name="uq_shop_loyalty_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = _shop()
    code: Mapped[str] = mapped_column(String(20))
    token: Mapped[str] = mapped_column(String(32), unique=True, index=True)  # public page
    kind: Mapped[str] = mapped_column(String(8), default="percent")  # percent | amount | freeship | gift
    value: Mapped[int] = mapped_column(Integer, default=0)
    gift: Mapped[str] = mapped_column(String(120), default="")
    max_discount: Mapped[int] = mapped_column(Integer, default=0)  # 0 = no cap
    min_order: Mapped[int] = mapped_column(Integer, default=0)
    max_uses: Mapped[int] = mapped_column(Integer, default=0)  # 0 = unlimited
    per_customer: Mapped[int] = mapped_column(Integer, default=1)  # 0 = unlimited
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(8), default="active")  # pending (draft, waits for the owner's yes) | active | off
    listed: Mapped[bool] = mapped_column(Boolean, default=True)  # Nana may offer it to anyone who asks
    source: Mapped[str] = mapped_column(String(10), default="owner")  # owner | points | winback | gift
    # Personal vouchers: one use, for the customer they were made for.
    customer_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    conversation_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    batch_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    told_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _created()


class LoyaltyBatch(Base):
    """One invitation to customers who have not bought for a while. Nothing leaves while it is a draft."""

    __tablename__ = "shop_loyalty_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = _shop()
    days: Mapped[int] = mapped_column(Integer, default=60)
    offer_json: Mapped[str] = mapped_column(Text, default="{}")
    text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | sent | canceled
    created_at: Mapped[datetime] = _created()


class LoyaltyProgram(Base):
    __tablename__ = "shop_loyalty_programs"

    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    vnd_per_point: Mapped[int] = mapped_column(Integer, default=10_000)
    point_value: Mapped[int] = mapped_column(Integer, default=300)
    min_redeem: Mapped[int] = mapped_column(Integer, default=50)
    include_past: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LoyaltyPoint(Base):
    """Points ledger; the balance is the sum. `key` makes each reason count once."""

    __tablename__ = "shop_loyalty_points"
    __table_args__ = (UniqueConstraint("shop_id", "key", name="uq_shop_loyalty_point"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = _shop()
    customer_id: Mapped[int] = mapped_column(Integer, index=True)
    conversation_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    order_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    points: Mapped[int] = mapped_column(Integer, default=0)
    key: Mapped[str] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = _created()
