"""SQLAlchemy models for the multi-tenant shop assistant (all tables prefixed `shop_`)."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _dt() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=_utcnow)


class Shop(Base):
    __tablename__ = "shops"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    preset: Mapped[str] = mapped_column(String(32), default="custom")
    plan: Mapped[str] = mapped_column(String(16), default="free")
    plan_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Legacy prepaid AI replies (migrated into ShopOrgBilling.prepaid_credit_micros). Kept for back-compat reads.
    reply_credits: Mapped[int] = mapped_column(Integer, default=0)
    replies_bought: Mapped[int] = mapped_column(Integer, default=0)
    is_trial: Mapped[bool] = mapped_column(Boolean, default=False)
    language: Mapped[str] = mapped_column(String(8), default="vi")
    currency: Mapped[str] = mapped_column(String(8), default="VND")
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Ho_Chi_Minh")
    # Sample data for reviewers and trials. Its profile never answers a Page's customers.
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _dt()


class ShopPage(Base):
    __tablename__ = "shop_pages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    page_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    category: Mapped[str] = mapped_column(String(128), default="")
    token_enc: Mapped[str] = mapped_column(Text, default="")
    token_last4: Mapped[str] = mapped_column(String(8), default="")
    # awaiting_token | connected | needs_reauth | disabled
    status: Mapped[str] = mapped_column(String(24), default="awaiting_token")
    last_error: Mapped[str] = mapped_column(String(255), default="")
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _dt()


class ShopFacebookWebhookEvent(Base):
    """Durable Facebook Page webhook ledger: ack Meta fast, process once, retry on failure."""

    __tablename__ = "shop_facebook_webhook_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    delivery_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    page_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    # queued | processing | processed | ignored | error
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    detail: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = _dt()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ShopKnowledge(Base):
    __tablename__ = "shop_knowledge"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), unique=True, index=True)
    data_json: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class ShopPageProfile(Base):
    """Business profile of one Page (see page_profiles). The same JSON as ShopKnowledge."""

    __tablename__ = "shop_page_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    page_pk: Mapped[int] = mapped_column(ForeignKey("shop_pages.id"), unique=True, index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    # What Nana answers from. Counts only once confirmed_at is set.
    data_json: Mapped[str] = mapped_column(Text, default="")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Written from the Page and its website, for the owner to check. Never used in a reply.
    draft_json: Mapped[str] = mapped_column(Text, default="")
    draft_status: Mapped[str] = mapped_column(String(12), default="")  # "" | building | ready | failed
    draft_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _dt()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class ShopConversation(Base):
    __tablename__ = "shop_conversations"
    __table_args__ = (UniqueConstraint("shop_id", "page_pk", "psid", name="uq_shop_conv"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    page_pk: Mapped[int | None] = mapped_column(ForeignKey("shop_pages.id"), nullable=True)
    psid: Mapped[str] = mapped_column(String(128), index=True)
    # Zalo OA / Threads / TikTok Shop account the customer wrote to. Blank on Page chats and on rows from
    # when a shop had one account per channel.
    account_id: Mapped[str] = mapped_column(String(64), default="")
    channel: Mapped[str] = mapped_column(String(16), default="messenger")  # messenger|playground
    customer_name: Mapped[str] = mapped_column(String(255), default="")
    # open | needs_human | closed
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)
    bot_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    paused_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    handoff_reason: Mapped[str] = mapped_column(String(128), default="")
    order_draft_json: Mapped[str] = mapped_column(Text, default="{}")
    active_order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    held_voucher_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # typed before the order exists
    last_customer_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_message_at: Mapped[datetime] = _dt()
    created_at: Mapped[datetime] = _dt()


class ShopMessage(Base):
    __tablename__ = "shop_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("shop_conversations.id"), index=True)
    role: Mapped[str] = mapped_column(String(12))  # customer | bot | owner
    text: Mapped[str] = mapped_column(Text, default="")
    mid: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    meta_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = _dt()


class ShopOrder(Base):
    __tablename__ = "shop_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("shop_conversations.id"), nullable=True)
    customer_name: Mapped[str] = mapped_column(String(255), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    address: Mapped[str] = mapped_column(Text, default="")
    items_json: Mapped[str] = mapped_column(Text, default="[]")
    total_amount: Mapped[int] = mapped_column(Integer, default=0)  # what the customer pays: the discount is already off
    discount_amount: Mapped[int] = mapped_column(Integer, default=0)
    voucher_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    voucher_code: Mapped[str] = mapped_column(String(20), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    # new | confirmed | shipping | completed | canceled
    status: Mapped[str] = mapped_column(String(16), default="new", index=True)
    source: Mapped[str] = mapped_column(String(16), default="messenger")
    created_at: Mapped[datetime] = _dt()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class ShopUsageMonthly(Base):
    """Legacy monthly reply counter. New metering uses ShopOrgBilling (+ optional ledger rows)."""

    __tablename__ = "shop_usage_monthly"
    __table_args__ = (UniqueConstraint("shop_id", "period", name="uq_shop_usage"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    period: Mapped[str] = mapped_column(String(7))  # YYYY-MM (UTC)
    ai_replies: Mapped[int] = mapped_column(Integer, default=0)
    warned_80: Mapped[bool] = mapped_column(Boolean, default=False)
    exhausted_notified: Mapped[bool] = mapped_column(Boolean, default=False)


class ShopOrgBilling(Base):
    """Account-level Claude-style usage windows + optional extra usage (org wallet)."""

    __tablename__ = "shop_org_billing"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), unique=True, index=True)
    session_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    session_used_micros: Mapped[int] = mapped_column(Integer, default=0)
    week_key: Mapped[str] = mapped_column(String(16), default="")  # e.g. 2026-W01 (shop TZ Monday)
    week_used_micros: Mapped[int] = mapped_column(Integer, default=0)
    # Optional purchased extra: expands weekly cap until the next weekly reset (then cleared).
    extra_usage_micros: Mapped[int] = mapped_column(Integer, default=0)
    # Converted prepaid / legacy top-up value: non-expiring; consumed after plan weekly allowance.
    prepaid_credit_micros: Mapped[int] = mapped_column(Integer, default=0)
    # Lifetime AI cost (pre-extra) for admin revenue vs cost reports.
    lifetime_cost_micros: Mapped[int] = mapped_column(Integer, default=0)
    warned_80: Mapped[bool] = mapped_column(Boolean, default=False)
    exhausted_notified: Mapped[bool] = mapped_column(Boolean, default=False)
    reminder_3d_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reminder_1d_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class ShopUsageLedger(Base):
    """Exact per-consume audit trail (atomic metering evidence)."""

    __tablename__ = "shop_usage_ledger"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    micros: Mapped[int] = mapped_column(Integer, default=0)
    model: Mapped[str] = mapped_column(String(64), default="")
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(32), default="ai")  # ai | rule | cache | comment | ...
    created_at: Mapped[datetime] = _dt()


class ShopFxRate(Base):
    """Admin-editable USD→VND rate used when locking invoice VND amounts."""

    __tablename__ = "shop_fx_rates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usd_vnd: Mapped[int] = mapped_column(Integer)  # must be set explicitly; no silent default
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)
    updated_by: Mapped[str] = mapped_column(String(64), default="")


class ShopSubscriptionMigrationSnapshot(Base):
    """Pre-apply snapshot of shop billing fields for subscription cutover rollback."""

    __tablename__ = "shop_subscription_migration_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    migration: Mapped[str] = mapped_column(String(64), index=True)
    shop_id: Mapped[int] = mapped_column(Integer, index=True)
    org_id: Mapped[int] = mapped_column(Integer, index=True)
    plan: Mapped[str] = mapped_column(String(32), default="free")
    plan_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_trial: Mapped[bool] = mapped_column(Boolean, default=False)
    reply_credits: Mapped[int] = mapped_column(Integer, default=0)
    replies_bought: Mapped[int] = mapped_column(Integer, default=0)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = _dt()


class ShopAddon(Base):
    __tablename__ = "shop_addons"
    __table_args__ = (UniqueConstraint("shop_id", "addon_key", name="uq_shop_addon"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    addon_key: Mapped[str] = mapped_column(String(32))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    config_enc: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class ShopPost(Base):
    __tablename__ = "shop_posts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    page_pk: Mapped[int | None] = mapped_column(ForeignKey("shop_pages.id"), nullable=True)
    message: Mapped[str] = mapped_column(Text, default="")
    # draft | scheduled | published | failed
    status: Mapped[str] = mapped_column(String(12), default="draft", index=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fb_post_id: Mapped[str] = mapped_column(String(128), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _dt()


class ShopComment(Base):
    __tablename__ = "shop_comments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    page_pk: Mapped[int | None] = mapped_column(ForeignKey("shop_pages.id"), nullable=True)
    comment_id: Mapped[str] = mapped_column(String(128), unique=True)
    post_id: Mapped[str] = mapped_column(String(128), default="")
    from_id: Mapped[str] = mapped_column(String(128), default="")
    from_name: Mapped[str] = mapped_column(String(255), default="")
    message: Mapped[str] = mapped_column(Text, default="")
    # replied | ignored | skipped_spam | skipped_quota | skipped_gone (comment deleted) | needs_human | error
    status: Mapped[str] = mapped_column(String(16), default="ignored", index=True)
    reply_text: Mapped[str] = mapped_column(Text, default="")
    dm_text: Mapped[str] = mapped_column(Text, default="")
    dm_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str] = mapped_column(String(255), default="")
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)  # hidden on Facebook by NARNA
    is_live: Mapped[bool] = mapped_column(Boolean, default=False)  # the webhook said it was on a live video
    link: Mapped[str] = mapped_column(String(512), default="")
    created_at: Mapped[datetime] = _dt()


class ShopAdAccount(Base):
    __tablename__ = "shop_ad_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), unique=True, index=True)
    ad_account_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(255), default="")
    currency: Mapped[str] = mapped_column(String(8), default="VND")
    token_enc: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="connected")
    created_at: Mapped[datetime] = _dt()


class ShopAdDraft(Base):
    __tablename__ = "shop_ad_drafts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    objective: Mapped[str] = mapped_column(String(48), default="OUTCOME_ENGAGEMENT")
    daily_budget: Mapped[int] = mapped_column(Integer, default=0)
    targeting_json: Mapped[str] = mapped_column(Text, default="{}")
    copy_json: Mapped[str] = mapped_column(Text, default="{}")
    # Always PAUSED. There is no code path in this module that activates ads.
    status: Mapped[str] = mapped_column(String(12), default="PAUSED")
    fb_campaign_id: Mapped[str] = mapped_column(String(64), default="")
    fb_adset_id: Mapped[str] = mapped_column(String(64), default="")
    fb_ad_id: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = _dt()


class ShopInvoice(Base):
    """Unified shop SaaS invoice (subscriptions + optional extra usage). VND amount is locked at create."""

    __tablename__ = "shop_invoices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    ref_code: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    plan: Mapped[str] = mapped_column(String(16))  # free|pro|business|extra
    period: Mapped[str] = mapped_column(String(12), default="month")  # month|year|extra
    amount_usd_cents: Mapped[int] = mapped_column(Integer, default=0)
    usd_vnd_rate: Mapped[int] = mapped_column(Integer, default=0)  # rate locked when invoice created
    amount: Mapped[int] = mapped_column(Integer)  # VND locked (exact match required on webhook)
    extra_micros: Mapped[int] = mapped_column(Integer, default=0)  # for plan=extra
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)  # pending|paid|expired
    provider: Mapped[str] = mapped_column(String(16), default="")
    txn_id: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = _dt()
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ShopPaymentEvent(Base):
    """One row per distinct bank transaction (Casso primary; SePay optional). Idempotency ledger + admin review."""

    __tablename__ = "shop_payment_events"
    __table_args__ = (UniqueConstraint("provider", "txn_id", name="uq_shop_payment_txn"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[str] = mapped_column(String(16))
    txn_id: Mapped[str] = mapped_column(String(128))
    amount: Mapped[int] = mapped_column(Integer, default=0)
    ref_code: Mapped[str] = mapped_column(String(24), default="")
    result: Mapped[str] = mapped_column(String(24), default="", index=True)
    # needs_review when unmatched / wrong amount / missing ref — admin review queue
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    review_note: Mapped[str] = mapped_column(String(255), default="")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invoice_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = _dt()


class ShopOwnerChat(Base):
    __tablename__ = "shop_owner_chat"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    role: Mapped[str] = mapped_column(String(12))  # owner | nana
    text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _dt()


class ShopDeletionRequest(Base):
    __tablename__ = "shop_deletion_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    confirmation_code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    fb_user_id: Mapped[str] = mapped_column(String(128), default="")
    status: Mapped[str] = mapped_column(String(16), default="completed")
    deleted_conversations: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _dt()


class ShopChannelAccount(Base):
    """One connected social account per channel (Instagram / Zalo OA / Threads).

    Facebook Pages keep living in `shop_pages`; Instagram borrows the linked Page's token.
    """

    __tablename__ = "shop_channel_accounts"
    __table_args__ = (UniqueConstraint("channel", "external_id", name="uq_shop_channel_account"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    channel: Mapped[str] = mapped_column(String(16), index=True)  # instagram | zalo | threads
    external_id: Mapped[str] = mapped_column(String(64))  # IG user id | Zalo OA id | Threads user id
    name: Mapped[str] = mapped_column(String(255), default="")
    token_enc: Mapped[str] = mapped_column(Text, default="")
    refresh_token_enc: Mapped[str] = mapped_column(Text, default="")
    token_last4: Mapped[str] = mapped_column(String(8), default="")
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    refresh_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # connected | needs_reauth | disabled
    status: Mapped[str] = mapped_column(String(16), default="connected")
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    last_error: Mapped[str] = mapped_column(String(255), default="")
    connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _dt()


class ShopFacebookOAuthPending(Base):
    """Pages returned by Facebook Login, held until the owner picks one."""

    __tablename__ = "shop_facebook_oauth_pending"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pick_token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    pages_enc: Mapped[str] = mapped_column(Text, default="")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _dt()


class ShopChannelOAuthState(Base):
    """Pending OAuth handshake (state -> PKCE verifier). Single use, short lived."""

    __tablename__ = "shop_channel_oauth_states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    state: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    channel: Mapped[str] = mapped_column(String(16))
    verifier_enc: Mapped[str] = mapped_column(Text, default="")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _dt()


class ShopChannelPost(Base):
    """Posts published through a channel adapter (Instagram / Threads / ...)."""

    __tablename__ = "shop_channel_posts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shop_id: Mapped[int] = mapped_column(ForeignKey("shops.id"), index=True)
    channel: Mapped[str] = mapped_column(String(16), index=True)
    account_id: Mapped[str] = mapped_column(String(64), default="")
    kind: Mapped[str] = mapped_column(String(12), default="post")  # post | reel
    text: Mapped[str] = mapped_column(Text, default="")
    media_url: Mapped[str] = mapped_column(Text, default="")
    # processing | published | failed
    status: Mapped[str] = mapped_column(String(12), default="processing", index=True)
    container_id: Mapped[str] = mapped_column(String(128), default="")
    external_id: Mapped[str] = mapped_column(String(128), default="")
    permalink: Mapped[str] = mapped_column(String(512), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _dt()
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
