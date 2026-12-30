"""Apps that a person shares by link, and what visitors reported about them."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Index, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SharedApp(Base):
    __tablename__ = "shared_apps"

    # Long and random: the link is the only thing that opens the app.
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    title: Mapped[str] = mapped_column(String(80))
    # A copy, so that later work in the chat does not change what people already have.
    html: Mapped[str] = mapped_column(Text)
    artifact_id: Mapped[str] = mapped_column(String(80), default="")
    # on, off (by the owner), blocked (by reports or the operator)
    status: Mapped[str] = mapped_column(String(16), default="on")
    opens: Mapped[int] = mapped_column(Integer, default=0)
    # The operator looked at the app and kept it: later reports no longer pause it by themselves.
    reviewed: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class SharedAppReport(Base):
    __tablename__ = "shared_app_reports"
    __table_args__ = (UniqueConstraint("app_id", "visitor", name="uq_shared_app_report"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    app_id: Mapped[str] = mapped_column(String(32), index=True)
    # The account that owns the app, so that the rows go away with the account.
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    # A hash of the address: enough to count one visitor once.
    visitor: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class SharedAppRow(Base):
    """One thing that a visitor sent through an app: an order, a booking, a vote."""

    __tablename__ = "shared_app_rows"
    __table_args__ = (Index("ix_shared_app_rows_list", "app_id", "collection", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    app_id: Mapped[str] = mapped_column(String(32))
    # The account that owns the app, so that the rows go away with the account.
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    collection: Mapped[str] = mapped_column(String(40))
    # A hash of the key that this visitor's browser keeps. It lets them see and remove what they sent.
    visitor: Mapped[str] = mapped_column(String(64))
    data: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    # The visitor took it back. The owner still sees it, because a cancelled booking is news too.
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SharedAppPhoto(Base):
    """A picture that a visitor added to a private list. Only they and the owner can open it."""

    __tablename__ = "shared_app_photos"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    app_id: Mapped[str] = mapped_column(String(32), index=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    # Empty until a row names the picture. One that no row names is thrown away.
    row_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    visitor: Mapped[str] = mapped_column(String(64))
    image: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class SharedAppVersion(Base):
    """What a link showed before its owner sent a new version."""

    __tablename__ = "shared_app_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    app_id: Mapped[str] = mapped_column(String(32), index=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    title: Mapped[str] = mapped_column(String(80))
    html: Mapped[str] = mapped_column(Text)
    artifact_id: Mapped[str] = mapped_column(String(80), default="")
    # When this version went live.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
