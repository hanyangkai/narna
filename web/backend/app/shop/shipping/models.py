"""Shipping tables (prefixed `shop_shipping_` / `shop_shipment`). New tables only: `shop_orders` is untouched,
so this module needs no schema migration and cannot conflict with other agents' changes to the order model."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ShopShippingConnection(Base):
    """A shop's own carrier account. Credentials are encrypted with the shop secret key (`security.encrypt`)."""

    __tablename__ = "shop_shipping_connections"
    __table_args__ = (UniqueConstraint("shop_id", "provider", name="uq_shop_shipping_conn"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    provider: Mapped[str] = mapped_column(String(16))
    credentials_enc: Mapped[str] = mapped_column(Text, default="")  # encrypted JSON {token, shop_ref}
    token_last4: Mapped[str] = mapped_column(String(8), default="")
    shop_ref: Mapped[str] = mapped_column(String(64), default="")  # non-secret ref (GHN ShopId / GHTK partner code)
    sandbox: Mapped[bool] = mapped_column(Boolean, default=False)
    settings_json: Mapped[str] = mapped_column(Text, default="{}")
    webhook_secret_enc: Mapped[str] = mapped_column(Text, default="")
    # connected | error
    status: Mapped[str] = mapped_column(String(16), default="connected")
    last_error: Mapped[str] = mapped_column(Text, default="")
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class ShopShipment(Base):
    __tablename__ = "shop_shipments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("shop_orders.id"), index=True)
    connection_id: Mapped[int | None] = mapped_column(ForeignKey("shop_shipping_connections.id"), nullable=True)
    provider: Mapped[str] = mapped_column(String(16))
    client_code: Mapped[str] = mapped_column(String(64), index=True)
    tracking_code: Mapped[str] = mapped_column(String(64), default="", index=True)
    status: Mapped[str] = mapped_column(String(20), default="created", index=True)
    raw_status: Mapped[str] = mapped_column(String(48), default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    fee: Mapped[int] = mapped_column(Integer, default=0)
    cod_amount: Mapped[int] = mapped_column(Integer, default=0)
    payer: Mapped[str] = mapped_column(String(8), default="buyer")
    expected_delivery: Mapped[str] = mapped_column(String(64), default="")
    request_json: Mapped[str] = mapped_column(Text, default="{}")
    error: Mapped[str] = mapped_column(Text, default="")
    notify_draft: Mapped[str] = mapped_column(Text, default="")
    # "" | draft | sent
    notify_state: Mapped[str] = mapped_column(String(8), default="")
    notify_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class ShopShipmentEvent(Base):
    """Idempotency + audit ledger: one row per distinct carrier event (webhook retries are deduplicated)."""

    __tablename__ = "shop_shipment_events"
    __table_args__ = (UniqueConstraint("shipment_id", "dedupe_key", name="uq_shop_shipment_event"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey("shop_shipments.id"), index=True)
    dedupe_key: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(12))  # api | webhook | poll
    event_type: Mapped[str] = mapped_column(String(12), default="status")
    status: Mapped[str] = mapped_column(String(20), default="")
    raw_status: Mapped[str] = mapped_column(String(48), default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
