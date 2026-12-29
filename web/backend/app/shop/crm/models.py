"""CRM tables (all prefixed `shop_crm_`). Additive: no change to existing shop tables."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CrmCustomer(Base):
    """One unified customer profile; may own several identities (phone, per-channel handles)."""

    __tablename__ = "shop_crm_customers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    display_name: Mapped[str] = mapped_column(String(255), default="")
    tags_json: Mapped[str] = mapped_column(Text, default="[]")
    merged_from_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class CrmIdentity(Base):
    """A way to recognise a customer: `phone` or `email` (channel "") or `handle` (channel + platform id)."""

    __tablename__ = "shop_crm_identities"
    __table_args__ = (UniqueConstraint("shop_id", "kind", "channel", "value", name="uq_shop_crm_identity"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("shop_crm_customers.id"), index=True)
    kind: Mapped[str] = mapped_column(String(8))
    channel: Mapped[str] = mapped_column(String(24), default="")
    value: Mapped[str] = mapped_column(String(128), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class CrmNote(Base):
    __tablename__ = "shop_crm_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("shop_crm_customers.id"), index=True)
    text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class CrmReminder(Base):
    __tablename__ = "shop_crm_reminders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("shop_crm_customers.id"), index=True)
    text: Mapped[str] = mapped_column(Text, default="")
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class CrmFollowupDone(Base):
    """A follow-up suggestion the owner already handled (sent, or contacted another way)."""

    __tablename__ = "shop_crm_followups_done"
    __table_args__ = (UniqueConstraint("customer_id", "key", name="uq_shop_crm_followup_done"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("shop_crm_customers.id"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class CrmFollowupSettings(Base):
    """Automatic follow-ups. No row, or `auto_on` false, means the shop sends only by hand."""

    __tablename__ = "shop_crm_followup_settings"

    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    auto_on: Mapped[bool] = mapped_column(Boolean, default=False)
    changed_by: Mapped[str] = mapped_column(String(120), default="")
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)  # older chats are left alone


class CrmFollowupSend(Base):
    """One attempt to message a customer from the follow-up queue: who approved it and what happened."""

    __tablename__ = "shop_crm_followup_sends"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("shop_crm_customers.id"), index=True)
    conversation_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    key: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(String(16))
    mode: Mapped[str] = mapped_column(String(8))  # manual | auto
    approved_by: Mapped[str] = mapped_column(String(120), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="sending")  # sending | sent | failed | skipped
    detail: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True)


class CrmLead(Base):
    """A phone or email a customer left. One row per value per shop: it is reported and counted once."""

    __tablename__ = "shop_crm_leads"
    __table_args__ = (UniqueConstraint("shop_id", "kind", "value", name="uq_shop_crm_lead"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("shop_crm_customers.id"), index=True)
    conversation_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # no foreign key: erasing a chat never blocks
    kind: Mapped[str] = mapped_column(String(8))  # phone | email
    value: Mapped[str] = mapped_column(String(128))
    channel: Mapped[str] = mapped_column(String(24), default="")
    source: Mapped[str] = mapped_column(String(16), default="message")  # message | comment
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True)


class CrmOrderExt(Base):
    """Payment / shipping facts for an order. Native `ShopOrder` attributes of the same name win."""

    __tablename__ = "shop_crm_order_ext"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("shop_orders.id"), unique=True, index=True)
    channel: Mapped[str] = mapped_column(String(24), default="")
    payment_status: Mapped[str] = mapped_column(String(16), default="")
    payment_method: Mapped[str] = mapped_column(String(16), default="")
    paid_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    shipping_status: Mapped[str] = mapped_column(String(16), default="")
    carrier: Mapped[str] = mapped_column(String(16), default="")
    tracking_code: Mapped[str] = mapped_column(String(64), default="")
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)
