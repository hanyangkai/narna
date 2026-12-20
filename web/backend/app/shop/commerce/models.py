"""Commerce intelligence tables. Prefixed `shop_ci_` so they never clash with existing shop tables."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...database import Base
from .. import models as _core_models  # noqa: F401


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _dt() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=_utcnow)


class CommerceBrand(Base):
    """Brand voice and guidelines for one shop (a shop may later hold several brands)."""

    __tablename__ = "shop_ci_brands"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    tone: Mapped[str] = mapped_column(String(128), default="")
    audience: Mapped[str] = mapped_column(Text, default="")
    positioning: Mapped[str] = mapped_column(Text, default="")
    language: Mapped[str] = mapped_column(String(16), default="vi")
    guidelines: Mapped[str] = mapped_column(Text, default="")
    restrictions: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _dt()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class CommerceListing(Base):
    """One platform listing mapped onto a catalog SKU. Never overwrites the catalog blindly."""

    __tablename__ = "shop_ci_listings"
    __table_args__ = (UniqueConstraint("shop_id", "platform", "external_id", name="uq_shop_ci_listing"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    sku: Mapped[str] = mapped_column(String(64), index=True)
    platform: Mapped[str] = mapped_column(String(32), index=True)
    external_id: Mapped[str] = mapped_column(String(128), default="")
    name: Mapped[str] = mapped_column(String(255), default="")
    price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stock: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="active")
    meta_json: Mapped[str] = mapped_column(Text, default="{}")
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _dt()


class CommerceInventoryEvent(Base):
    """Append-only stock movement. Source of truth stays the catalog; this is the history."""

    __tablename__ = "shop_ci_inventory_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    sku: Mapped[str] = mapped_column(String(64), index=True)
    delta: Mapped[int] = mapped_column(Integer, default=0)
    stock_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String(32), default="catalog")
    reason: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = _dt()


class CommerceContent(Base):
    """A campaign brief plus platform-specific variants. Publishing always requires approval."""

    __tablename__ = "shop_ci_content"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    brand_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title: Mapped[str] = mapped_column(String(255), default="")
    brief: Mapped[str] = mapped_column(Text, default="")
    product_name: Mapped[str] = mapped_column(String(255), default="")
    platforms_json: Mapped[str] = mapped_column(Text, default="[]")
    variants_json: Mapped[str] = mapped_column(Text, default="{}")
    constraints_json: Mapped[str] = mapped_column(Text, default="{}")
    # draft | approval_required | scheduled | published | failed
    status: Mapped[str] = mapped_column(String(24), default="draft", index=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _dt()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class CommerceAsset(Base):
    """Original or generated creative. Versioned; approval is independent of generation."""

    __tablename__ = "shop_ci_assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    content_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(24), default="image")  # image | video | brief | storyboard
    title: Mapped[str] = mapped_column(String(255), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(Text, default="")
    version: Mapped[int] = mapped_column(Integer, default=1)
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # draft | approval_required | approved | rejected
    approval: Mapped[str] = mapped_column(String(24), default="draft")
    created_at: Mapped[datetime] = _dt()


class CommerceApproval(Base):
    __tablename__ = "shop_ci_approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)  # publish | message | price | inventory | ads | refund
    target_type: Mapped[str] = mapped_column(String(32), default="")
    target_id: Mapped[int] = mapped_column(Integer, default=0)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    # pending | approved | rejected | cancelled
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    requested_by: Mapped[str] = mapped_column(String(64), default="owner")
    decided_by: Mapped[str] = mapped_column(String(64), default="")
    decision_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _dt()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CommerceAudit(Base):
    __tablename__ = "shop_ci_audit"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    actor: Mapped[str] = mapped_column(String(64), default="owner")
    action: Mapped[str] = mapped_column(String(64), default="")
    classification: Mapped[str] = mapped_column(String(24), default="read")
    target: Mapped[str] = mapped_column(String(128), default="")
    detail_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = _dt()


class CommerceSyncState(Base):
    """Per-connector checkpoint, freshness and last error. Failures never silently overwrite data."""

    __tablename__ = "shop_ci_sync"
    __table_args__ = (UniqueConstraint("shop_id", "connector", "account_key", name="uq_shop_ci_sync"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    connector: Mapped[str] = mapped_column(String(32), index=True)
    account_key: Mapped[str] = mapped_column(String(128), default="")
    cursor: Mapped[str] = mapped_column(String(255), default="")
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(Text, default="")
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    quota_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = _dt()


class CommerceDeadLetter(Base):
    __tablename__ = "shop_ci_dead_letters"
    __table_args__ = (UniqueConstraint("shop_id", "connector", "event_key", name="uq_shop_ci_dlq"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    connector: Mapped[str] = mapped_column(String(32), index=True)
    event_key: Mapped[str] = mapped_column(String(128))
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    error: Mapped[str] = mapped_column(Text, default="")
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _dt()


class CommerceCampaign(Base):
    __tablename__ = "shop_ci_campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    objective: Mapped[str] = mapped_column(String(64), default="")
    product_name: Mapped[str] = mapped_column(String(255), default="")
    audience: Mapped[str] = mapped_column(Text, default="")
    budget: Mapped[int] = mapped_column(Integer, default=0)
    duration_days: Mapped[int] = mapped_column(Integer, default=14)
    platforms_json: Mapped[str] = mapped_column(Text, default="[]")
    kpis_json: Mapped[str] = mapped_column(Text, default="{}")
    plan_json: Mapped[str] = mapped_column(Text, default="{}")
    # draft | approval_required | approved | paused
    status: Mapped[str] = mapped_column(String(24), default="draft", index=True)
    created_at: Mapped[datetime] = _dt()


class CommerceAgentRun(Base):
    __tablename__ = "shop_ci_agent_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    agent_key: Mapped[str] = mapped_column(String(48), index=True)
    command: Mapped[str] = mapped_column(Text, default="")
    # running | completed | blocked | failed
    status: Mapped[str] = mapped_column(String(16), default="running", index=True)
    tasks_json: Mapped[str] = mapped_column(Text, default="[]")
    result_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = _dt()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CanonicalPayload(Base):
    """Retained source body for replay. Access stays behind the shop API key."""

    __tablename__ = "shop_ci_payloads"
    __table_args__ = (UniqueConstraint("shop_id", "connector", "entity_type", "external_id", "payload_hash",
                                       name="uq_shop_ci_payload"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    connector: Mapped[str] = mapped_column(String(32), index=True)
    entity_type: Mapped[str] = mapped_column(String(32), index=True)
    external_id: Mapped[str] = mapped_column(String(128), default="")
    payload_hash: Mapped[str] = mapped_column(String(64))
    # platform_raw | normalized
    payload_kind: Mapped[str] = mapped_column(String(24), default="normalized")
    body_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = _dt()


class CanonicalRecord(Base):
    """One business record in the shared NARNA shape."""

    __tablename__ = "shop_ci_canonical"
    __table_args__ = (UniqueConstraint("shop_id", "entity_type", "platform", "external_id",
                                       name="uq_shop_ci_canonical"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    entity_type: Mapped[str] = mapped_column(String(32), index=True)
    platform: Mapped[str] = mapped_column(String(32), index=True)
    external_id: Mapped[str] = mapped_column(String(128), default="")
    channel_id: Mapped[str] = mapped_column(String(128), default="")
    fields_json: Mapped[str] = mapped_column(Text, default="{}")
    payload_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provenance: Mapped[str] = mapped_column(String(128), default="")
    permission_scope: Mapped[str] = mapped_column(String(64), default="")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    sync_status: Mapped[str] = mapped_column(String(24), default="synced")
    created_at: Mapped[datetime] = _dt()


class CommerceJob(Base):
    """Durable server-side work. Closing the browser does not cancel a queued job."""

    __tablename__ = "shop_ci_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    result_json: Mapped[str] = mapped_column(Text, default="{}")
    last_error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _dt()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CommerceWorkforceTask(Base):
    """Resumable workforce task. Checkpoints record completed steps."""

    __tablename__ = "shop_ci_workforce_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    agent_key: Mapped[str] = mapped_column(String(48), index=True)
    request: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    checkpoint_json: Mapped[str] = mapped_column(Text, default="{}")
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    result_json: Mapped[str] = mapped_column(Text, default="{}")
    last_error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _dt()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CommerceCommand(Base):
    """Natural-language command execution log. State is preserved so the owner can inspect it."""

    __tablename__ = "shop_ci_commands"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    text: Mapped[str] = mapped_column(Text, default="")
    intent: Mapped[str] = mapped_column(String(48), default="")
    plan_json: Mapped[str] = mapped_column(Text, default="{}")
    result_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(16), default="completed")
    created_at: Mapped[datetime] = _dt()
