"""Explicit subscription cutover (pay-per-message → USD plans + Claude-style usage).

NOT run automatically on deploy. Operators apply it once:

  cd web/backend && PYTHONPATH=../../src:. \\
    python -m app.shop.migrate_subscriptions --dry-run
  python -m app.shop.migrate_subscriptions --apply

What it does (idempotent via SchemaRevision):
* Snapshot every shop's plan / expiry / prepaid counters into
  shop_subscription_migration_snapshots (for rollback).
* Convert reply_credits → prepaid_credit_micros (non-expiring).
* Preserve active paid plans until expiry (map pro_plus → business, etc.).
* Reviewer/demo shop id 2 stays Business for a year if it had no active paid plan.
* Flag historical unmatched Casso payment events for the admin review list.

Rollback
--------
1. Stop taking new subscription invoices if needed.
2. For each row in shop_subscription_migration_snapshots for this migration id,
   restore shops.plan / plan_expires_at / is_trial / reply_credits / replies_bought
   from the snapshot columns (or payload_json).
3. Clear shop_org_billing.prepaid_credit_micros that was granted by this run
   (payload_json includes converted_micros per wallet).
4. DELETE FROM schema_revisions WHERE revision = '<MIGRATION>'.
5. Redeploy the previous app build if schema/API must match the restored data.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from .billing import backfill_unmatched_review_flags
from .models import Shop, ShopSubscriptionMigrationSnapshot
from .plans import (
    LEGACY_REPLY_PRICE_VND,
    REVIEWER_SHOP_ID,
    TYPICAL_REPLY_MICROS,
    aware,
    map_legacy_paid_plan,
)
from .usage import add_prepaid_credit, get_billing

MIGRATION = "2026-12-29-subscription-billing-v2"


def _wallet_shops(db: Session) -> dict[int, Shop]:
    orgs: dict[int, Shop] = {}
    for shop in db.query(Shop).order_by(Shop.id).all():
        orgs.setdefault(shop.org_id, shop)
    return orgs


def plan_report(db: Session, now: datetime | None = None) -> dict[str, Any]:
    """Dry-run friendly summary of what --apply would change."""
    now = now or datetime.now(timezone.utc)
    rows = []
    converted_replies = 0
    preserved_paid = 0
    business_orgs: set[int] = set()
    reviewer = db.get(Shop, REVIEWER_SHOP_ID)
    if reviewer is not None:
        business_orgs.add(reviewer.org_id)
    for org_id, wallet in _wallet_shops(db).items():
        credits = max(int(wallet.reply_credits or 0), 0)
        converted_replies += credits
        shops = db.query(Shop).filter(Shop.org_id == org_id).order_by(Shop.id).all()
        for s in shops:
            exp = aware(s.plan_expires_at)
            mapped = map_legacy_paid_plan(s.plan)
            active_paid = mapped is not None and exp is not None and exp > now
            if active_paid:
                preserved_paid += 1
                new_plan, new_exp, trial = mapped, exp, False
            elif org_id in business_orgs:
                new_plan, new_exp, trial = "business", now + timedelta(days=365), False
            else:
                new_plan, new_exp, trial = "free", None, False
            rows.append({
                "shop_id": s.id,
                "org_id": org_id,
                "from_plan": s.plan,
                "to_plan": new_plan,
                "preserve_expiry": new_exp.isoformat() if new_exp else None,
                "reply_credits": int(s.reply_credits or 0),
                "prepaid_micros_if_wallet": (credits * TYPICAL_REPLY_MICROS) if s.id == wallet.id and credits else 0,
                "is_trial_after": trial,
            })
    return {
        "migration": MIGRATION,
        "shops": rows,
        "converted_replies": converted_replies,
        "preserved_paid_shops": preserved_paid,
        "legacy_reply_price_vnd": LEGACY_REPLY_PRICE_VND,
    }


def _snapshot_shop(db: Session, shop: Shop, *, converted_micros: int = 0) -> None:
    payload = {
        "plan": shop.plan,
        "plan_expires_at": aware(shop.plan_expires_at).isoformat() if aware(shop.plan_expires_at) else None,
        "is_trial": bool(shop.is_trial),
        "reply_credits": int(shop.reply_credits or 0),
        "replies_bought": int(shop.replies_bought or 0),
        "converted_micros": converted_micros,
    }
    db.add(ShopSubscriptionMigrationSnapshot(
        migration=MIGRATION,
        shop_id=shop.id,
        org_id=shop.org_id,
        plan=shop.plan or "free",
        plan_expires_at=shop.plan_expires_at,
        is_trial=bool(shop.is_trial),
        reply_credits=int(shop.reply_credits or 0),
        replies_bought=int(shop.replies_bought or 0),
        payload_json=json.dumps(payload, ensure_ascii=False),
    ))


def run(db: Session, *, now: datetime | None = None) -> dict[str, Any]:
    """Apply cutover. Caller commits. Idempotent only when SchemaRevision is checked outside."""
    now = now or datetime.now(timezone.utc)
    converted_orgs = 0
    converted_replies = 0
    preserved_paid = 0
    business_orgs: set[int] = set()

    reviewer = db.get(Shop, REVIEWER_SHOP_ID)
    if reviewer is not None:
        business_orgs.add(reviewer.org_id)

    for org_id, wallet in _wallet_shops(db).items():
        credits = max(int(wallet.reply_credits or 0), 0)
        micros = credits * TYPICAL_REPLY_MICROS if credits else 0
        if micros:
            add_prepaid_credit(db, wallet, micros)
            converted_replies += credits
            converted_orgs += 1

        for s in db.query(Shop).filter(Shop.org_id == org_id).order_by(Shop.id).all():
            _snapshot_shop(db, s, converted_micros=micros if s.id == wallet.id else 0)
            exp = aware(s.plan_expires_at)
            mapped = map_legacy_paid_plan(s.plan)
            if mapped is not None and exp is not None and exp > now:
                s.plan = mapped
                s.plan_expires_at = exp
                s.is_trial = False
                preserved_paid += 1
            elif org_id in business_orgs:
                s.plan = "business"
                s.plan_expires_at = now + timedelta(days=365)
                s.is_trial = False
            else:
                s.plan = "free"
                s.plan_expires_at = None
                s.is_trial = False
            s.reply_credits = 0
        get_billing(db, wallet, now)

    review_flagged = backfill_unmatched_review_flags(db)
    return {
        "migration": MIGRATION,
        "converted_orgs": converted_orgs,
        "converted_replies": converted_replies,
        "preserved_paid_shops": preserved_paid,
        "legacy_reply_price_vnd": LEGACY_REPLY_PRICE_VND,
        "business_org_ids": sorted(business_orgs),
        "unmatched_flagged": review_flagged,
        "snapshots": db.query(ShopSubscriptionMigrationSnapshot).filter(
            ShopSubscriptionMigrationSnapshot.migration == MIGRATION
        ).count(),
    }


def main() -> None:
    from ..database import SessionLocal, init_db
    from ..models import SchemaRevision

    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true", help="Print the report; change nothing")
    g.add_argument("--apply", action="store_true", help="Snapshot + apply; records SchemaRevision")
    ap.add_argument("--force", action="store_true", help="Apply even if SchemaRevision already exists")
    args = ap.parse_args()

    init_db()
    db = SessionLocal()
    try:
        if args.dry_run:
            print(json.dumps(plan_report(db), ensure_ascii=False, indent=2))
            return
        existing = db.query(SchemaRevision).filter(SchemaRevision.revision == MIGRATION).first()
        if existing is not None and not args.force:
            raise SystemExit(f"migration {MIGRATION} already applied (use --force to re-run)")
        if existing is None:
            db.add(SchemaRevision(revision=MIGRATION))
        summary = run(db)
        db.commit()
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
