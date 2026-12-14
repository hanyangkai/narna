"""Per-shop monthly AI reply quota."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from .models import Shop, ShopUsageMonthly
from .plans import plan_spec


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
    now = now or datetime.now(timezone.utc)
    row = get_usage(db, shop, now)
    limit = plan_spec(shop, now)["monthly_replies"]
    used = row.ai_replies
    return {
        "period": row.period,
        "used": used,
        "limit": limit,
        "remaining": max(limit - used, 0),
        "percent": round(100 * used / limit, 1) if limit else 100.0,
        "exhausted": used >= limit,
    }


def consume(db: Session, shop: Shop, now: datetime) -> tuple[ShopUsageMonthly, bool]:
    """Count one AI reply. Returns (row, crossed_80_percent_just_now)."""
    row = get_usage(db, shop, now)
    limit = plan_spec(shop, now)["monthly_replies"]
    row.ai_replies += 1
    crossed = False
    if not row.warned_80 and row.ai_replies * 5 >= limit * 4:
        row.warned_80 = True
        crossed = True
    return row, crossed
