"""Services that a provider lists on NARNA. Everything here is meant to be public."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class ServiceListing(Base):
    __tablename__ = "service_listings"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(80))
    service: Mapped[str] = mapped_column(String(120))
    about: Mapped[str] = mapped_column(Text, default="")
    area: Mapped[str] = mapped_column(String(120))
    # VND. No price means that the provider quotes per job.
    price_from: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price_to: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unit: Mapped[str] = mapped_column(String(16), default="job")
    phone: Mapped[str] = mapped_column(String(20), default="")
    link: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class QuoteRequest(Base):
    """One need, and the providers that a person asks for a price. Private to the account."""

    __tablename__ = "quote_requests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    session_id: Mapped[str] = mapped_column(String(120), default="", index=True)
    service: Mapped[str] = mapped_column(String(120))
    area: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class QuoteItem(Base):
    """One provider in a quote request: the message to it, how it was sent, and what it answered."""

    __tablename__ = "quote_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    quote_id: Mapped[str] = mapped_column(String(64), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    name: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(String(600), default="")
    price: Mapped[str] = mapped_column(String(240), default="")
    phone: Mapped[str] = mapped_column(String(20), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    message: Mapped[str] = mapped_column(Text)
    # draft -> sending -> sent. "sending" is taken before the mail leaves, so that two taps send one mail.
    status: Mapped[str] = mapped_column(String(16), default="draft")
    sent_by: Mapped[str] = mapped_column(String(16), default="")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    thread_id: Mapped[str] = mapped_column(String(80), default="")
    reply: Mapped[str] = mapped_column(Text, default="")


class FormRequest(Base):
    """A form on another site that NARNA fills in, and what happened when the person sent it. Private to the account."""

    __tablename__ = "form_requests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    session_id: Mapped[str] = mapped_column(String(120), default="", index=True)
    # The link the person gave, and the page it led to.
    url: Mapped[str] = mapped_column(String(600))
    page_url: Mapped[str] = mapped_column(String(600), default="")
    title: Mapped[str] = mapped_column(String(200), default="")
    fields: Mapped[str] = mapped_column(Text, default="[]")
    values: Mapped[str] = mapped_column(Text, default="{}")
    button: Mapped[str] = mapped_column(String(160), default="")
    blocked: Mapped[str] = mapped_column(String(16), default="")
    signature: Mapped[str] = mapped_column(String(64), default="")
    # draft -> sending -> sent, or unsure when the site did not clearly take it.
    status: Mapped[str] = mapped_column(String(16), default="draft")
    reply: Mapped[str] = mapped_column(Text, default="")
    shot: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
