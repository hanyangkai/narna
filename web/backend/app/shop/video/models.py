"""Tables for uploaded clips and edits. Files live on disk, see `storage.py`."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ...database import Base
from ..models import _dt


class ShopVideoAsset(Base):
    __tablename__ = "shop_video_assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    kind: Mapped[str] = mapped_column(String(12), default="upload")  # upload | output
    name: Mapped[str] = mapped_column(String(255), default="")
    # uploading | ready | deleted
    status: Mapped[str] = mapped_column(String(12), default="uploading", index=True)
    size: Mapped[int] = mapped_column(BigInteger, default=0)  # declared size while uploading
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    has_audio: Mapped[bool] = mapped_column(Boolean, default=False)
    hdr: Mapped[bool] = mapped_column(Boolean, default=False)
    transcript_json: Mapped[str] = mapped_column(Text, default="")  # "" = not transcribed yet
    created_at: Mapped[datetime] = _dt()


class ShopVideoEdit(Base):
    __tablename__ = "shop_video_edits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    request: Mapped[str] = mapped_column(Text, default="")
    skill: Mapped[str] = mapped_column(String(32), default="")
    asset_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    plan_json: Mapped[str] = mapped_column(Text, default="")
    warnings_json: Mapped[str] = mapped_column(Text, default="[]")
    # queued | running | done | failed
    status: Mapped[str] = mapped_column(String(12), default="queued", index=True)
    step: Mapped[str] = mapped_column(String(24), default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    output_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = _dt()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
