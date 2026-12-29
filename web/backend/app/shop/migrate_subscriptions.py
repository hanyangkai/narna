"""One-shot cutover: pay-per-message → USD subscriptions + Claude-style usage.

* Convert prepaid reply_credits → extra_usage_micros at the old rate (nobody loses money).
* Migrate every org to Free (plus converted credit), except the reviewer/demo org that owns
  shop id 2 — that org stays on Business.
* Flag historical unmatched Casso (and other) payment events for the admin review list.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from .billing import backfill_unmatched_review_flags
from .models import Shop
from .plans import (
    LEGACY_REPLY_PRICE_VND,
    REVIEWER_SHOP_ID,
    TYPICAL_REPLY_MICROS,
)
from .usage import add_extra_usage, get_billing

MIGRATION = "2026-12-29-subscription-billing"


def run(db: Session) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    converted_orgs = 0
    converted_replies = 0
    business_orgs: set[int] = set()

    reviewer = db.get(Shop, REVIEWER_SHOP_ID)
    if reviewer is not None:
        business_orgs.add(reviewer.org_id)

    # Wallet shop = lowest id per org (same rule as usage.wallet_id).
    orgs: dict[int, Shop] = {}
    for shop in db.query(Shop).order_by(Shop.id).all():
        orgs.setdefault(shop.org_id, shop)

    for org_id, wallet in orgs.items():
        credits = max(int(wallet.reply_credits or 0), 0)
        if credits > 0:
            # Old rate: each prepaid reply was bought at LEGACY_REPLY_PRICE_VND; convert 1:1
            # into typical-reply micros so remaining prepaid value is preserved as extra usage.
            micros = credits * TYPICAL_REPLY_MICROS
            add_extra_usage(db, wallet, micros)
            converted_replies += credits
            converted_orgs += 1
        # Clear prepaid counters on every shop of the org.
        for s in db.query(Shop).filter(Shop.org_id == org_id).all():
            s.reply_credits = 0
            if org_id in business_orgs:
                s.plan = "business"
                s.plan_expires_at = now + timedelta(days=365)
                s.is_trial = False
            else:
                s.plan = "free"
                s.plan_expires_at = None
                s.is_trial = False
        get_billing(db, wallet, now)  # ensure org billing row exists

    review_flagged = backfill_unmatched_review_flags(db)
    return {
        "migration": MIGRATION,
        "converted_orgs": converted_orgs,
        "converted_replies": converted_replies,
        "legacy_reply_price_vnd": LEGACY_REPLY_PRICE_VND,
        "business_org_ids": sorted(business_orgs),
        "unmatched_flagged": review_flagged,
    }
