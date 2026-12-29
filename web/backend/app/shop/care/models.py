"""Care tables (prefix `shop_care_`). Conversation ids carry no foreign key so erasing a chat never blocks."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...database import Base


PROMO_KINDS = ("sequence", "campaign", "voucher")  # jobs that invite a customer to buy


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=_utcnow)


def _shop() -> Mapped[int]:
    return mapped_column(ForeignKey("shops.id"), index=True)


class CareRule(Base):
    """Owner's answer to a comment or a message, by keyword."""

    __tablename__ = "shop_care_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = _shop()
    name: Mapped[str] = mapped_column(String(120), default="")
    scope: Mapped[str] = mapped_column(String(8), default="comment")  # comment | message
    page_pk: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None = every Page and channel
    post_id: Mapped[str] = mapped_column(String(128), default="")  # "" = every post
    match: Mapped[str] = mapped_column(String(8), default="keywords")  # any | phone | keywords
    mode: Mapped[str] = mapped_column(String(8), default="phrase")  # exact | phrase | words
    keywords_json: Mapped[str] = mapped_column(Text, default="[]")
    public_text: Mapped[str] = mapped_column(Text, default="")
    dm_text: Mapped[str] = mapped_column(Text, default="")
    hide: Mapped[bool] = mapped_column(Boolean, default=False)
    once: Mapped[bool] = mapped_column(Boolean, default=True)  # one answer per person per post
    tag: Mapped[str] = mapped_column(String(32), default="")
    handoff: Mapped[bool] = mapped_column(Boolean, default=False)
    button_style: Mapped[str] = mapped_column(String(8), default="quick")  # quick | template (see care.buttons)
    buttons_json: Mapped[str] = mapped_column(Text, default="[]")  # [{"title", "type": rule|url|human, "rule_id"|"url"}]
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    hits: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _created()


class MessengerProfile(Base):
    """Greeting, Get Started and menu of one Page: what the owner saved and what was last put on Facebook."""

    __tablename__ = "shop_messenger_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = _shop()
    page_pk: Mapped[int] = mapped_column(ForeignKey("shop_pages.id"), unique=True)
    draft_json: Mapped[str] = mapped_column(Text, default="{}")
    applied_json: Mapped[str] = mapped_column(Text, default="{}")
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_json: Mapped[str] = mapped_column(Text, default="{}")  # last answer from Graph when it refused


class CareQuickReply(Base):
    __tablename__ = "shop_care_quick_replies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = _shop()
    shortcut: Mapped[str] = mapped_column(String(32))
    text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _created()


class CareSettings(Base):
    __tablename__ = "shop_care_settings"

    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    data_json: Mapped[str] = mapped_column(Text, default="{}")


class CareAppointment(Base):
    __tablename__ = "shop_care_appointments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = _shop()
    conversation_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    customer_name: Mapped[str] = mapped_column(String(255), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    service: Mapped[str] = mapped_column(String(255), default="")
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    minutes: Mapped[int] = mapped_column(Integer, default=60)
    note: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="booked")  # booked | done | canceled | no_show
    created_at: Mapped[datetime] = _created()


class CareSequence(Base):
    """Up to a few follow-up messages after a customer goes quiet, or after a tag is added."""

    __tablename__ = "shop_care_sequences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = _shop()
    name: Mapped[str] = mapped_column(String(120), default="")
    trigger: Mapped[str] = mapped_column(String(8), default="quiet")  # quiet | tag
    tag: Mapped[str] = mapped_column(String(32), default="")
    steps_json: Mapped[str] = mapped_column(Text, default="[]")  # [{"after_minutes": 120, "text": "..."}]
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _created()


class CareCampaign(Base):
    __tablename__ = "shop_care_campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = _shop()
    name: Mapped[str] = mapped_column(String(120), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    filter_json: Mapped[str] = mapped_column(Text, default="{}")
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(12), default="scheduled")  # scheduled | sending | done | canceled
    created_at: Mapped[datetime] = _created()


class CareJob(Base):
    """One message waiting to go to one customer. `key` makes each reason send at most once."""

    __tablename__ = "shop_care_jobs"
    __table_args__ = (UniqueConstraint("shop_id", "key", name="uq_shop_care_job"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = _shop()
    key: Mapped[str] = mapped_column(String(96))
    kind: Mapped[str] = mapped_column(String(12))  # order | appointment | sequence | campaign | voucher | followup
    ref_id: Mapped[int] = mapped_column(Integer, index=True)
    conversation_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    text: Mapped[str] = mapped_column(Text, default="")  # template; variables are filled in when it is sent
    data_json: Mapped[str] = mapped_column(Text, default="{}")
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(10), default="scheduled", index=True)  # scheduled|sending|sent|skipped|failed
    detail: Mapped[str] = mapped_column(String(255), default="")
    sent_text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)
