"""AI messages a shop can still send: this month's free ones first, then the prepaid balance.

Both belong to the account, not to one shop: every shop of an account draws on the same free messages and the
same balance, so opening more shops never adds free messages. The balance sits on the account's first shop.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, update
from sqlalchemy.orm import Session

from .models import Shop, ShopUsageMonthly
from .plans import FREE_REPLIES, plan_spec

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


def account_shops(db: Session, shop: Shop) -> list[Shop]:
    return db.query(Shop).filter(Shop.org_id == shop.org_id).order_by(Shop.id).all()


def wallet_id(db: Session, shop: Shop) -> int:
    """The shop that carries the account's prepaid balance: its first one."""
    return db.query(func.min(Shop.id)).filter(Shop.org_id == shop.org_id).scalar() or shop.id


def quota_status(db: Session, shop: Shop, now: datetime | None = None) -> dict[str, Any]:
    """Only reads: a dashboard may ask while another session is writing."""
    now = now or datetime.now(timezone.utc)
    period = period_of(now)
    monthly = plan_spec(shop, now)["monthly_replies"]
    if monthly > FREE_REPLIES:  # an old monthly plan belongs to its one shop
        counted = [shop.id]
    else:
        counted = [s.id for s in account_shops(db, shop) if plan_spec(s, now)["monthly_replies"] == FREE_REPLIES]
    used = db.query(func.sum(ShopUsageMonthly.ai_replies)).filter(
        ShopUsageMonthly.shop_id.in_(counted), ShopUsageMonthly.period == period
    ).scalar() or 0
    credits = max(db.query(Shop.reply_credits).filter(Shop.id == wallet_id(db, shop)).scalar() or 0, 0)
    free_left = max(monthly - used, 0)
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
    if quota_status(db, shop, now)["free_remaining"] <= 0:
        # In SQL, so two replies at the same moment never spend the same message or go below zero.
        db.execute(update(Shop).where(Shop.id == wallet_id(db, shop), Shop.reply_credits > 0)
                   .values(reply_credits=Shop.reply_credits - 1).execution_options(synchronize_session=False))
    row.ai_replies += 1
    db.flush()
    if row.warned_80:
        return row, False
    left = quota_status(db, shop, now)
    if (shop.replies_bought or 0) > 0:
        low = left["remaining"] <= LOW_BALANCE
    else:
        low = left["used"] * 5 >= left["free_limit"] * 4
    row.warned_80 = low
    return row, low
