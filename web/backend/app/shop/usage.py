"""AI messages a shop can still send: this month's free ones first, then the prepaid balance."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from .models import Shop, ShopUsageMonthly
from .plans import plan_spec

LOW_BALANCE = 100  # a shop that pays is warned when this many messages are left


def period_of(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime("%Y-%m")


def get_usage(db: Session, shop: Shop, now: datetime) -> ShopUsageMonthly:
    period = period_of(now)
    row = db.query(ShopUsageMonthly).filter(
        ShopUsageMonthly.shop_id == shop.id, ShopUsageMonthly.period == period
    ).first()
    if row is None:
        row = ShopUsageMonthly(shop_id=shop.id, period=period, ai_replies=0)
        db.add(row)
        db.flush()
    return row


def quota_status(db: Session, shop: Shop, now: datetime | None = None) -> dict[str, Any]:
    """Only reads: a dashboard may ask while another session is writing."""
    now = now or datetime.now(timezone.utc)
    period = period_of(now)
    monthly = plan_spec(shop, now)["monthly_replies"]
    used = db.query(ShopUsageMonthly.ai_replies).filter(
        ShopUsageMonthly.shop_id == shop.id, ShopUsageMonthly.period == period
    ).scalar() or 0
    free_left = max(monthly - used, 0)
    credits = max(shop.reply_credits or 0, 0)
    remaining = free_left + credits
    limit = max(monthly, used + remaining) if credits else monthly
    return {
        "period": period,
        "used": used,
        "limit": limit,
        "remaining": remaining,
        "percent": round(100 * used / limit, 1) if limit else 100.0,
        "exhausted": remaining <= 0,
        "free_limit": monthly,
        "free_remaining": free_left,
        "credits": credits,
    }


def consume(db: Session, shop: Shop, now: datetime) -> tuple[ShopUsageMonthly, bool]:
    """Count one AI reply. Returns (row, running_low_just_now)."""
    row = get_usage(db, shop, now)
    monthly = plan_spec(shop, now)["monthly_replies"]
    if row.ai_replies >= monthly:
        # In SQL, so two replies at the same moment never spend the same message or go below zero.
        db.execute(update(Shop).where(Shop.id == shop.id, Shop.reply_credits > 0)
                   .values(reply_credits=Shop.reply_credits - 1).execution_options(synchronize_session=False))
        db.refresh(shop, ["reply_credits"])
    row.ai_replies += 1
    if row.warned_80:
        return row, False
    if (shop.replies_bought or 0) > 0:
        low = max(monthly - row.ai_replies, 0) + (shop.reply_credits or 0) <= LOW_BALANCE
    else:
        low = row.ai_replies * 5 >= monthly * 4
    row.warned_80 = low
    return row, low
