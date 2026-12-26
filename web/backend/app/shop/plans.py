"""Shop subscription plans (separate from the legacy NARNA cloud plans)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

# Plans differ by AI messages, which is what costs money. The Page cap only stops abuse.
MAX_PAGES = 50

PLANS: dict[str, dict[str, Any]] = {
    "free": {
        "name": "Free",
        "price_vnd": 0,
        "max_pages": MAX_PAGES,
        "monthly_replies": 300,
        "features": {"ads": False, "addons": False},
        "perks": ["Nhiều Page", "300 tin nhắn AI/tháng", "Chốt đơn & chuyển nhân viên"],
    },
    "pro": {
        "name": "Pro",
        "price_vnd": 299_000,
        "max_pages": MAX_PAGES,
        "monthly_replies": 3_000,
        "features": {"ads": True, "addons": True},
        "perks": ["Nhiều Page", "3.000 tin nhắn AI/tháng", "Trợ lý Quảng cáo FB", "Tiện ích mở rộng (Telegram...)"],
    },
    "pro_plus": {
        "name": "Pro+",
        "price_vnd": 599_000,
        "max_pages": MAX_PAGES,
        "monthly_replies": 8_000,
        "features": {"ads": True, "addons": True},
        "perks": ["Nhiều Page", "8.000 tin nhắn AI/tháng", "Trợ lý Quảng cáo FB", "Tiện ích mở rộng"],
    },
}

PLAN_PERIOD_DAYS = 30


def normalize_plan(plan: str | None) -> str:
    p = (plan or "free").strip().lower().replace("+", "_plus").replace("-", "_")
    return p if p in PLANS else "free"


def aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def effective_plan(shop: Any, now: datetime | None = None) -> str:
    """Paid plan that has lapsed falls back to free."""
    now = now or datetime.now(timezone.utc)
    plan = normalize_plan(shop.plan)
    exp = aware(shop.plan_expires_at)
    if plan != "free" and exp is not None and exp < now:
        return "free"
    return plan


def plan_spec(shop: Any, now: datetime | None = None) -> dict[str, Any]:
    return PLANS[effective_plan(shop, now)]


def plan_allows(shop: Any, feature: str, now: datetime | None = None) -> bool:
    return bool(plan_spec(shop, now)["features"].get(feature))
