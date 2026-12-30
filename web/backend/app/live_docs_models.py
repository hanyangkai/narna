"""Documents and sheets that a person edits in the browser, and the states kept from before each change."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class LiveDoc(Base):
    __tablename__ = "live_docs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(8))  # doc or sheet
    title: Mapped[str] = mapped_column(String(160))
    # Markdown for a document, JSON (see live_docs_sheet) for a sheet.
    content: Mapped[str] = mapped_column(Text, default="")
    # Goes up with each saved change of the content. A save must name the number it started from.
    rev: Mapped[int] = mapped_column(Integer, default=1)
    # The chat file it was opened from, so that the same file opens the same document again.
    artifact_id: Mapped[str] = mapped_column(String(80), default="")
    trashed: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class LiveDocVersion(Base):
    __tablename__ = "live_doc_versions"
    __table_args__ = (Index("ix_live_doc_versions_list", "doc_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    doc_id: Mapped[str] = mapped_column(String(32))
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    # auto (before a while of editing), ask (before a change by NARNA), restore (before going back), conflict, named
    reason: Mapped[str] = mapped_column(String(12), default="auto")
    name: Mapped[str] = mapped_column(String(80), default="")
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
