"""Slides, dashboards, whiteboards and designs that a person edits in the browser."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class LiveBoard(Base):
    __tablename__ = "live_boards"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    # slides, dashboard, whiteboard, design
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(120))
    doc: Mapped[str] = mapped_column(Text)
    # Goes up with each save. A save made from an older version is refused, so two open tabs never overwrite each other.
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class LiveBoardVersion(Base):
    """An earlier state that the person can go back to."""

    __tablename__ = "live_board_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    board_id: Mapped[str] = mapped_column(String(40), index=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    title: Mapped[str] = mapped_column(String(120))
    doc: Mapped[str] = mapped_column(Text)
    # edit (kept while the person works), ask (before NARNA changed it), restore (before going back)
    reason: Mapped[str] = mapped_column(String(16), default="edit")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class LiveBoardImage(Base):
    """A picture placed on a board. It belongs to the account, so that a copied board can show it too."""

    __tablename__ = "live_board_images"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    mime: Mapped[str] = mapped_column(String(32))
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
