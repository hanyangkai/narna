"""What a shop pays for: AI messages, topped up in advance (separate from the legacy NARNA cloud plans).

Every shop gets FREE_REPLIES a month. After that each AI message costs REPLY_PRICE_VND from a prepaid balance
that never expires. The first top-up opens every feature for good. The old monthly plans are no longer sold;
shops that hold one keep it until it runs out.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

FREE_REPLIES = 300
REPLY_PRICE_VND = 100
MIN_TOPUP_VND = 50_000
MAX_TOPUP_VND = 50_000_000
TOPUP_PACKS_VND = (50_000, 100_000, 300_000, 500_000)
ON_SALE = ("free", "topup")

# The Page cap only stops abuse.
MAX_PAGES = 50
MAX_SHOPS = 20  # per account

PLANS: dict[str, dict[str, Any]] = {
    "free": {
        "name": "Free",
        "price_vnd": 0,
        "max_pages": MAX_PAGES,
        "monthly_replies": FREE_REPLIES,
        "features": {"ads": False, "addons": False},
        "perks": ["Nhiều Page", "300 tin nhắn AI/tháng", "Chốt đơn & chuyển nhân viên"],
    },
    "topup": {
        "name": "Nạp trước",
        "price_vnd": MIN_TOPUP_VND,
        "max_pages": MAX_PAGES,
        "monthly_replies": FREE_REPLIES,
        "features": {"ads": True, "addons": True},
        "perks": ["Tin đã nạp không hết hạn", "Vẫn được tặng 300 tin mỗi tháng",
                  "Trợ lý Quảng cáo FB", "Tiện ích mở rộng (Telegram...)"],
    },
    # No longer sold. Kept for shops that already hold one.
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
    """A monthly plan that is still running, else "topup" once the shop has ever topped up, else free."""
    now = now or datetime.now(timezone.utc)
    plan = normalize_plan(shop.plan)
    exp = aware(shop.plan_expires_at)
    if plan in ("free", "topup") or (exp is not None and exp < now):
        return "topup" if (shop.replies_bought or 0) > 0 else "free"
    return plan


def plan_spec(shop: Any, now: datetime | None = None) -> dict[str, Any]:
    return PLANS[effective_plan(shop, now)]


def plan_allows(shop: Any, feature: str, now: datetime | None = None) -> bool:
    return bool(plan_spec(shop, now)["features"].get(feature))
