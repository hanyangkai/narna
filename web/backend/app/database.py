from __future__ import annotations

import os
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DATABASE_URL = os.environ.get("UAP_DATABASE_URL", "sqlite:///./uap_cloud.db")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
# FastAPI runs 40 requests at once. With fewer connections than that (the default is 15), they wait for each other.
# The API and the gateway together stay under PostgreSQL's default of 100.
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_size=5, max_overflow=40)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _migrate_schema() -> None:
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    tables = insp.get_table_names()

    if "payment_invoices" in tables:
        cols = {c["name"] for c in insp.get_columns("payment_invoices")}
        if "expires_at" not in cols:
            col_type = "DATETIME" if DATABASE_URL.startswith("sqlite") else "TIMESTAMP WITH TIME ZONE"
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE payment_invoices ADD COLUMN expires_at {col_type}"))
        if "seat_count" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE payment_invoices ADD COLUMN seat_count INTEGER DEFAULT 1"))

    if "organizations" in tables:
        cols = {c["name"] for c in insp.get_columns("organizations")}
        alterations = []
        if "gu_in_period" not in cols:
            alterations.append("ADD COLUMN gu_in_period INTEGER DEFAULT 0")
        if "adqa_checks_in_period" not in cols:
            alterations.append("ADD COLUMN adqa_checks_in_period INTEGER DEFAULT 0")
        if "agent_turns_in_period" not in cols:
            alterations.append("ADD COLUMN agent_turns_in_period INTEGER DEFAULT 0")
        if "seat_count" not in cols:
            alterations.append("ADD COLUMN seat_count INTEGER DEFAULT 1")
        if "plan_expires_at" not in cols:
            col_type = (
                "DATETIME"
                if DATABASE_URL.startswith("sqlite")
                else "TIMESTAMP WITH TIME ZONE"
            )
            alterations.append(f"ADD COLUMN plan_expires_at {col_type}")
        if "llm_config_json" not in cols:
            alterations.append("ADD COLUMN llm_config_json TEXT")
        if "telemetry_opt_in" not in cols:
            alterations.append("ADD COLUMN telemetry_opt_in INTEGER DEFAULT 0")
        if "train_opt_in" not in cols:
            alterations.append("ADD COLUMN train_opt_in INTEGER DEFAULT 0")
        if "email" not in cols:
            alterations.append("ADD COLUMN email VARCHAR(255)")
        if "password_hash" not in cols:
            alterations.append("ADD COLUMN password_hash VARCHAR(255)")
        if "plan_cancel_at_period_end" not in cols:
            alterations.append("ADD COLUMN plan_cancel_at_period_end INTEGER DEFAULT 0")
        if "billing_name" not in cols:
            alterations.append("ADD COLUMN billing_name VARCHAR(255)")
        if "billing_address" not in cols:
            alterations.append("ADD COLUMN billing_address TEXT")
        if "billing_tax_id" not in cols:
            alterations.append("ADD COLUMN billing_tax_id VARCHAR(64)")
        if "pay_asset" not in cols:
            alterations.append("ADD COLUMN pay_asset VARCHAR(16)")
        if "pay_network" not in cols:
            alterations.append("ADD COLUMN pay_network VARCHAR(32)")
        if alterations:
            with engine.begin() as conn:
                for clause in alterations:
                    conn.execute(text(f"ALTER TABLE organizations {clause}"))

    if "runs" in tables:
        cols = {c["name"] for c in insp.get_columns("runs")}
        alterations: list[str] = []
        if "session_id" not in cols:
            alterations.append("ADD COLUMN session_id VARCHAR(80)")
        if "total_gu" not in cols:
            alterations.append("ADD COLUMN total_gu INTEGER DEFAULT 0")
        if alterations:
            with engine.begin() as conn:
                for clause in alterations:
                    conn.execute(text(f"ALTER TABLE runs {clause}"))

    if "registry_agents" in tables:
        cols = {c["name"] for c in insp.get_columns("registry_agents")}
        alterations = []
        if "certification_json" not in cols:
            alterations.append("ADD COLUMN certification_json TEXT")
        if "verified" not in cols:
            alterations.append("ADD COLUMN verified INTEGER DEFAULT 0")
        if alterations:
            with engine.begin() as conn:
                for clause in alterations:
                    conn.execute(text(f"ALTER TABLE registry_agents {clause}"))

    if "registry_governance_packages" in tables:
        cols = {c["name"] for c in insp.get_columns("registry_governance_packages")}
        alterations = []
        for name, decl in (
            ("price_usd", "INTEGER DEFAULT 0"),
            ("take_rate_bps", "INTEGER DEFAULT 2000"),
            ("author_revenue_usd", "INTEGER DEFAULT 0"),
            ("platform_revenue_usd", "INTEGER DEFAULT 0"),
        ):
            if name not in cols:
                alterations.append(f"ADD COLUMN {name} {decl}")
        if alterations:
            with engine.begin() as conn:
                for clause in alterations:
                    conn.execute(text(f"ALTER TABLE registry_governance_packages {clause}"))

    if "shared_apps" in tables:
        cols = {c["name"] for c in insp.get_columns("shared_apps")}
        with engine.begin() as conn:
            for name, decl in (
                ("invited_only", "INTEGER NOT NULL DEFAULT 0"), ("is_space", "INTEGER NOT NULL DEFAULT 0"), ("icon", "VARCHAR(16) NOT NULL DEFAULT ''"),
                ("pinned", "INTEGER NOT NULL DEFAULT 0"), ("made_by", "VARCHAR(80) NOT NULL DEFAULT ''"), ("team", "INTEGER NOT NULL DEFAULT 0"),
                ("session_id", "VARCHAR(80) NOT NULL DEFAULT ''"),
            ):
                if name not in cols:
                    conn.execute(text(f"ALTER TABLE shared_apps ADD COLUMN {name} {decl}"))
    if "shared_app_rows" in tables:
        cols = {c["name"] for c in insp.get_columns("shared_app_rows")}
        with engine.begin() as conn:
            if "cancelled_at" not in cols:
                conn.execute(text(f"ALTER TABLE shared_app_rows ADD COLUMN cancelled_at {'TIMESTAMP WITH TIME ZONE' if engine.dialect.name == 'postgresql' else 'DATETIME'}"))
            if "order_id" not in cols:
                conn.execute(text("ALTER TABLE shared_app_rows ADD COLUMN order_id INTEGER"))

    if "shop_members" in tables:
        cols = {c["name"] for c in insp.get_columns("shop_members")}
        alterations = []
        if "password_hash" not in cols:
            alterations.append("ADD COLUMN password_hash VARCHAR(255)")
        if "access_key_hash" not in cols:
            alterations.append("ADD COLUMN access_key_hash VARCHAR(64)")
        if "access_key_prefix" not in cols:
            alterations.append("ADD COLUMN access_key_prefix VARCHAR(16) DEFAULT ''")
        if alterations:
            with engine.begin() as conn:
                for clause in alterations:
                    conn.execute(text(f"ALTER TABLE shop_members {clause}"))

    if "shop_tasks" in tables:
        cols = {c["name"] for c in insp.get_columns("shop_tasks")}
        alterations = []
        if "project_id" not in cols:
            alterations.append("ADD COLUMN project_id INTEGER")
        if "assignee_agent_id" not in cols:
            alterations.append("ADD COLUMN assignee_agent_id INTEGER")
        if alterations:
            with engine.begin() as conn:
                for clause in alterations:
                    conn.execute(text(f"ALTER TABLE shop_tasks {clause}"))

    if "marketplace_purchases" in tables:
        cols = {c["name"] for c in insp.get_columns("marketplace_purchases")}
        alterations = []
        if "status" not in cols:
            alterations.append("ADD COLUMN status VARCHAR(32) DEFAULT 'paid'")
        if "stripe_session_id" not in cols:
            alterations.append("ADD COLUMN stripe_session_id VARCHAR(255)")
        if alterations:
            with engine.begin() as conn:
                for clause in alterations:
                    conn.execute(text(f"ALTER TABLE marketplace_purchases {clause}"))

    if "shops" in tables:
        cols = {c["name"] for c in insp.get_columns("shops")}
        alterations = []
        if "language" not in cols:
            alterations.append("ADD COLUMN language VARCHAR(8) DEFAULT 'vi'")
        if "currency" not in cols:
            alterations.append("ADD COLUMN currency VARCHAR(8) DEFAULT 'VND'")
        if "timezone" not in cols:
            alterations.append("ADD COLUMN timezone VARCHAR(64) DEFAULT 'Asia/Ho_Chi_Minh'")
        if "reply_credits" not in cols:
            alterations.append("ADD COLUMN reply_credits INTEGER NOT NULL DEFAULT 0")
        if "replies_bought" not in cols:
            alterations.append("ADD COLUMN replies_bought INTEGER NOT NULL DEFAULT 0")
        if "is_demo" not in cols:
            alterations.append("ADD COLUMN is_demo BOOLEAN NOT NULL DEFAULT FALSE")
        if "is_trial" not in cols:
            alterations.append("ADD COLUMN is_trial BOOLEAN NOT NULL DEFAULT FALSE")
        if alterations:
            with engine.begin() as conn:
                for clause in alterations:
                    conn.execute(text(f"ALTER TABLE shops {clause}"))

    if "shop_invoices" in tables:
        cols = {c["name"] for c in insp.get_columns("shop_invoices")}
        with engine.begin() as conn:
            for name, decl in (
                ("period", "VARCHAR(12) DEFAULT 'month'"),
                ("amount_usd_cents", "INTEGER DEFAULT 0"),
                ("usd_vnd_rate", "INTEGER DEFAULT 0"),
                ("extra_micros", "INTEGER DEFAULT 0"),
            ):
                if name not in cols:
                    conn.execute(text(f"ALTER TABLE shop_invoices ADD COLUMN {name} {decl}"))

    if "shop_org_billing" in tables:
        cols = {c["name"] for c in insp.get_columns("shop_org_billing")}
        with engine.begin() as conn:
            if "prepaid_credit_micros" not in cols:
                conn.execute(text(
                    "ALTER TABLE shop_org_billing ADD COLUMN prepaid_credit_micros INTEGER DEFAULT 0"
                ))

    if "shop_payment_events" in tables:
        cols = {c["name"] for c in insp.get_columns("shop_payment_events")}
        with engine.begin() as conn:
            for name, decl in (
                ("needs_review", "BOOLEAN NOT NULL DEFAULT FALSE"),
                ("review_note", "VARCHAR(255) DEFAULT ''"),
                ("reviewed_at", "DATETIME" if DATABASE_URL.startswith("sqlite") else "TIMESTAMP WITH TIME ZONE"),
            ):
                if name not in cols:
                    conn.execute(text(f"ALTER TABLE shop_payment_events ADD COLUMN {name} {decl}"))

    if "shop_conversations" in tables:
        cols = {c["name"] for c in insp.get_columns("shop_conversations")}
        if "account_id" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE shop_conversations ADD COLUMN account_id VARCHAR(64) DEFAULT ''"))

        if "held_voucher_id" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE shop_conversations ADD COLUMN held_voucher_id INTEGER"))

    if "shop_orders" in tables:
        cols = {c["name"] for c in insp.get_columns("shop_orders")}
        with engine.begin() as conn:
            for name, decl in (("discount_amount", "INTEGER DEFAULT 0"), ("voucher_id", "INTEGER"),
                               ("voucher_code", "VARCHAR(20) DEFAULT ''")):
                if name not in cols:
                    conn.execute(text(f"ALTER TABLE shop_orders ADD COLUMN {name} {decl}"))

    if "shop_comments" in tables:
        cols = {c["name"] for c in insp.get_columns("shop_comments")}
        with engine.begin() as conn:
            for name, decl in (("hidden", "BOOLEAN DEFAULT FALSE"), ("is_live", "BOOLEAN DEFAULT FALSE"),
                               ("link", "VARCHAR(512) DEFAULT ''")):
                if name not in cols:
                    conn.execute(text(f"ALTER TABLE shop_comments ADD COLUMN {name} {decl}"))

    if "shop_care_rules" in tables:
        cols = {c["name"] for c in insp.get_columns("shop_care_rules")}
        with engine.begin() as conn:
            for name, decl in (("button_style", "VARCHAR(8) DEFAULT 'quick'"), ("buttons_json", "TEXT DEFAULT '[]'")):
                if name not in cols:
                    conn.execute(text(f"ALTER TABLE shop_care_rules ADD COLUMN {name} {decl}"))

    if "shop_pages" in tables:
        cols = {c["name"] for c in insp.get_columns("shop_pages")}
        if "last_error" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE shop_pages ADD COLUMN last_error VARCHAR(255) DEFAULT ''"))

    if "api_keys" in tables:
        cols = {c["name"] for c in insp.get_columns("api_keys")}
        alterations = []
        if "member_id" not in cols:
            alterations.append("ADD COLUMN member_id INTEGER")
        if "role" not in cols:
            alterations.append("ADD COLUMN role VARCHAR(16) DEFAULT 'owner'")
        if alterations:
            with engine.begin() as conn:
                for clause in alterations:
                    conn.execute(text(f"ALTER TABLE api_keys {clause}"))


def init_db() -> None:
    from . import models  # noqa: F401
    from .shop import models as shop_models  # noqa: F401
    from .shop.care import jobs as care_jobs  # noqa: F401  (tables and the order-status listener)
    from .shop.loyalty import models as loyalty_models  # noqa: F401
    from .shop import comment_orders  # noqa: F401
    from .shop.commerce import models as commerce_models  # noqa: F401
    from .shop.workspace import models as workspace_models  # noqa: F401
    from .shop.video import models as video_models  # noqa: F401
    from . import workspace_records  # noqa: F401
    from . import loan_models  # noqa: F401
    from . import service_models  # noqa: F401
    from . import shared_app_models  # noqa: F401
    from . import live_board_models  # noqa: F401
    from . import customer_quote_models  # noqa: F401
    from . import cash_book  # noqa: F401
    from . import live_docs_models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _migrate_schema()
    _record_schema_revision("2026-12-20-canonical-content-inbox")
    _backfill_page_profiles()
    # Subscription cutover is NOT auto-run on deploy. Operators apply explicitly:
    #   python -m app.shop.migrate_subscriptions --dry-run
    #   python -m app.shop.migrate_subscriptions --apply


def _backfill_page_profiles() -> None:
    """Runs once: the profiles and the revision row are written in the same transaction."""
    import logging

    from sqlalchemy.exc import IntegrityError

    from .models import SchemaRevision
    from .shop import page_profiles

    db = SessionLocal()
    try:
        if db.query(SchemaRevision).filter(SchemaRevision.revision == page_profiles.MIGRATION).first() is not None:
            return
        db.add(SchemaRevision(revision=page_profiles.MIGRATION))
        for row in page_profiles.backfill(db):
            logging.getLogger("nana-shop").warning("page profile migration: %s", row)
        db.commit()
    except IntegrityError:  # another worker is doing the same
        db.rollback()
    finally:
        db.close()


def _record_schema_revision(revision: str) -> None:
    from .models import SchemaRevision

    db = SessionLocal()
    try:
        exists = db.query(SchemaRevision).filter(SchemaRevision.revision == revision).first()
        if exists is None:
            db.add(SchemaRevision(revision=revision))
            db.commit()
    finally:
        db.close()


