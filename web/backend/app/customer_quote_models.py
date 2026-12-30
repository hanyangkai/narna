"""Quotes that an account sends to its own customers, and what they still owe."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ReceivingAccount(Base):
    """The bank account of the business itself. Customers pay straight into it; NARNA never holds the money."""

    __tablename__ = "receiving_accounts"

    org_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    seller: Mapped[str] = mapped_column(String(160), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    address: Mapped[str] = mapped_column(String(240), default="")
    tax_code: Mapped[str] = mapped_column(String(20), default="")
    bank: Mapped[str] = mapped_column(String(6), default="")
    account_no: Mapped[str] = mapped_column(String(24), default="")
    account_name: Mapped[str] = mapped_column(String(120), default="")
    updated_by: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class CustomerQuote(Base):
    __tablename__ = "customer_quotes"
    __table_args__ = (UniqueConstraint("org_id", "number", name="uq_customer_quote_number"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # also the secret part of the customer's link
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(160), default="")
    customer: Mapped[str] = mapped_column(String(160))
    phone: Mapped[str] = mapped_column(String(32), default="")
    email: Mapped[str] = mapped_column(String(160), default="")
    items_json: Mapped[str] = mapped_column(Text, default="[]")
    discount: Mapped[int] = mapped_column(BigInteger, default=0)
    # Empty means that the quote says nothing about VAT. There is no default rate, because the law changes it.
    vat_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    total: Mapped[int] = mapped_column(BigInteger, default=0)
    note: Mapped[str] = mapped_column(Text, default="")
    due_on: Mapped[str] = mapped_column(String(10), default="")  # YYYY-MM-DD in Vietnam
    status: Mapped[str] = mapped_column(String(12), default="draft", index=True)  # draft | approved | sent | paid | cancelled
    paid: Mapped[int] = mapped_column(BigInteger, default=0)
    created_by: Mapped[str] = mapped_column(String(64), default="")
    approved_by: Mapped[str] = mapped_column(String(64), default="")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class DebtReminder(Base):
    """One reminder to one customer. Nothing goes out before a person who may approve says yes."""

    __tablename__ = "debt_reminders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    quote_id: Mapped[str] = mapped_column(ForeignKey("customer_quotes.id"), index=True)
    text: Mapped[str] = mapped_column(Text, default="")
    days: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(12), default="draft", index=True)  # draft | approved | sent | dismissed
    approved_by: Mapped[str] = mapped_column(String(64), default="")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
