"""Employee loans between two accounts. The employee still runs for the owner."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class EmployeeLoan(Base):
    __tablename__ = "employee_loans"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_org_id: Mapped[int] = mapped_column(Integer, index=True)
    borrower_org_id: Mapped[int] = mapped_column(Integer, index=True)
    employee_id: Mapped[str] = mapped_column(String(80))
    employee_version: Mapped[int] = mapped_column(Integer, default=1)
    scope_json: Mapped[str] = mapped_column(Text, default="{}")
    max_tasks: Mapped[int] = mapped_column(Integer, default=5)
    budget_usd: Mapped[float] = mapped_column(Float, default=1.0)
    spent_usd: Mapped[float] = mapped_column(Float, default=0.0)
    expires_at: Mapped[str] = mapped_column(String(40), default="")
    status: Mapped[str] = mapped_column(String(16), default="offered", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class LoanRoom(Base):
    __tablename__ = "loan_rooms"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    loan_id: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class LoanMessage(Base):
    __tablename__ = "loan_messages"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    room_id: Mapped[str] = mapped_column(String(64), index=True)
    sender_org_id: Mapped[int] = mapped_column(Integer)
    sender_kind: Mapped[str] = mapped_column(String(16), default="member")
    body: Mapped[str] = mapped_column(Text, default="")
    artifact_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class LoanTask(Base):
    __tablename__ = "loan_tasks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    loan_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    brief: Mapped[str] = mapped_column(Text, default="")
    attachments_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(16), default="queued")
    result_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
