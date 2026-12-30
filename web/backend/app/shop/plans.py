"""Subscription plans for the shop assistant (USD). Single source of truth for limits and prices.

Usage is metered in internal units (AI cost in USD micros after margin weights) — see usage.py /
metering.py. Users never see message or token counts; the dashboard only shows progress bars.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

# --------------------------------------------------------------------------- knobs (tune margin / allowance here)
# One typical AI reply ≈ this many USD of metered cost (after MODEL_* weights × MARGIN).
TYPICAL_REPLY_USD = 0.002
USD_MICROS = 1_000_000
TYPICAL_REPLY_MICROS = int(round(TYPICAL_REPLY_USD * USD_MICROS))

# Free ≈ 300 typical replies / calendar month, expressed as a weekly allowance (Claude-style).
REPLIES_PER_MONTH_FREE = 300
WEEKS_PER_MONTH = 4
FREE_WEEKLY_MICROS = REPLIES_PER_MONTH_FREE * TYPICAL_REPLY_MICROS // WEEKS_PER_MONTH
# Rolling 5-hour session can burn this fraction of the weekly allowance.
SESSION_HOURS = 5
SESSION_FRACTION = 0.35
FREE_SESSION_MICROS = max(1, int(FREE_WEEKLY_MICROS * SESSION_FRACTION))

PRO_USAGE_MULT = 10
BUSINESS_USAGE_MULT = 35

TRIAL_DAYS = 7
YEARLY_MONTHS_CHARGED = 10  # yearly = 10 × monthly
# No silent FX default — checkout requires an admin-set rate (DB or NANA_USD_VND_RATE).
VND_ROUND_TO = 1_000

# Prepaid → non-expiring credit conversion uses the old reply price so nobody loses money.
LEGACY_REPLY_PRICE_VND = 100
REVIEWER_SHOP_ID = 2  # demo/reviewer shop stays on Business after migration

# Optional extra-usage packs (server-priced). Client may only pick a pack id.
EXTRA_USAGE_PACKS: dict[str, dict[str, Any]] = {
    "standard": {
        "name": "Extra usage",
        "price_usd_cents": 500,  # $5.00
        "micros": 50 * TYPICAL_REPLY_MICROS,  # ~50 typical replies of weekly allowance
    },
}

ON_SALE = ("free", "pro", "business")
PAID_PLANS = ("pro", "business")
MAX_SHOPS = 20  # per account

PLANS: dict[str, dict[str, Any]] = {
    "free": {
        "name": "Free",
        "price_usd_month": 0,
        "price_usd_year": 0,
        "max_pages": 1,
        "max_staff": 1,
        "weekly_micros": FREE_WEEKLY_MICROS,
        "session_micros": FREE_SESSION_MICROS,
        "features": {
            "ads": False,
            "addons": False,
            "vouchers": False,
            "points": False,
            "posts": False,
            "followups": False,
            "branded_footer": True,
        },
        "perks": [
            "1 Facebook Page",
            "1 chỗ ngồi (chủ shop)",
            "Hạn mức dùng AI Free (phiên 5 giờ + tuần)",
            "Chốt đơn & chuyển nhân viên",
        ],
    },
    "pro": {
        "name": "Pro",
        "price_usd_month": 20,
        "price_usd_year": 20 * YEARLY_MONTHS_CHARGED,
        "max_pages": 5,
        "max_staff": 3,
        "weekly_micros": FREE_WEEKLY_MICROS * PRO_USAGE_MULT,
        "session_micros": FREE_SESSION_MICROS * PRO_USAGE_MULT,
        "features": {
            "ads": True,
            "addons": True,
            "vouchers": True,
            "points": True,
            "posts": True,
            "followups": True,
            "branded_footer": False,
        },
        "perks": [
            "5 Facebook Page",
            "3 chỗ ngồi",
            "Khoảng 10× hạn mức Free",
            "Voucher, điểm, đăng bài, hàng chờ follow-up",
        ],
    },
    "business": {
        "name": "Business",
        "price_usd_month": 40,
        "price_usd_year": 40 * YEARLY_MONTHS_CHARGED,
        "max_pages": 20,
        "max_staff": 10,
        "weekly_micros": FREE_WEEKLY_MICROS * BUSINESS_USAGE_MULT,
        "session_micros": FREE_SESSION_MICROS * BUSINESS_USAGE_MULT,
        "features": {
            "ads": True,
            "addons": True,
            "vouchers": True,
            "points": True,
            "posts": True,
            "followups": True,
            "branded_footer": False,
        },
        "perks": [
            "20 Facebook Page",
            "10 chỗ ngồi",
            "Khoảng 35× hạn mức Free",
            "Mọi tính năng Pro",
        ],
    },
}

# Kept only so old invoice rows / tests that still name them do not explode on lookup.
LEGACY_PLAN_ALIASES = {"topup": "free", "pro_plus": "business"}
# Cutover mapping for shops that still hold a paid legacy plan + expiry.
LEGACY_PAID_PLAN_MAP = {"pro": "pro", "pro_plus": "business", "business": "business"}

PLAN_PERIOD_DAYS = {"month": 30, "year": 365}


def normalize_plan(plan: str | None) -> str:
    p = (plan or "free").strip().lower().replace("+", "_plus").replace("-", "_")
    p = LEGACY_PLAN_ALIASES.get(p, p)
    return p if p in PLANS else "free"


def map_legacy_paid_plan(plan: str | None) -> str | None:
    """Return the nearest new paid plan for an active legacy subscription, or None."""
    raw = (plan or "").strip().lower().replace("+", "_plus").replace("-", "_")
    mapped = LEGACY_PAID_PLAN_MAP.get(raw)
    if mapped is None:
        return None
    return mapped if mapped in PAID_PLANS else None


def extra_usage_pack(pack_id: str | None = None) -> dict[str, Any]:
    """Server-side pack pricing for optional extra usage. Raises KeyError if unknown."""
    key = (pack_id or "standard").strip().lower() or "standard"
    if key not in EXTRA_USAGE_PACKS:
        raise KeyError(key)
    pack = dict(EXTRA_USAGE_PACKS[key])
    pack["key"] = key
    return pack


def aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def price_usd_cents(plan: str, period: str = "month") -> int:
    spec = PLANS[normalize_plan(plan)]
    dollars = spec["price_usd_year"] if period == "year" else spec["price_usd_month"]
    return int(round(float(dollars) * 100))


def usd_to_vnd(usd_cents: int, rate: int, round_to: int = VND_ROUND_TO) -> int:
    """Lock a clean VND amount from USD cents at the given FX rate (nearest `round_to` VND)."""
    raw = (int(usd_cents) * int(rate)) / 100.0
    if round_to <= 1:
        return int(round(raw))
    return int(round(raw / round_to) * round_to)


def effective_plan(shop: Any, now: datetime | None = None) -> str:
    """Paid/trial plan while it is still running; otherwise Free. Never deletes data."""
    now = now or datetime.now(timezone.utc)
    plan = normalize_plan(getattr(shop, "plan", None))
    if plan == "free":
        return "free"
    exp = aware(getattr(shop, "plan_expires_at", None))
    if exp is not None and exp < now:
        return "free"
    return plan


def plan_spec(shop: Any, now: datetime | None = None) -> dict[str, Any]:
    return PLANS[effective_plan(shop, now)]


def plan_allows(shop: Any, feature: str, now: datetime | None = None) -> bool:
    return bool(plan_spec(shop, now)["features"].get(feature))


def apply_trial(shop: Any, now: datetime | None = None) -> None:
    """Give a new shop a 7-day Pro trial (no card)."""
    now = now or datetime.now(timezone.utc)
    shop.plan = "pro"
    shop.plan_expires_at = now + timedelta(days=TRIAL_DAYS)
    shop.is_trial = True


def downgrade_if_expired(shop: Any, now: datetime | None = None) -> bool:
    """Persist Free once a paid/trial window ends unpaid. Returns True if changed."""
    now = now or datetime.now(timezone.utc)
    plan = normalize_plan(shop.plan)
    if plan == "free":
        return False
    exp = aware(shop.plan_expires_at)
    if exp is None or exp >= now:
        return False
    shop.plan = "free"
    shop.plan_expires_at = None
    shop.is_trial = False
    return True


def usage_multiplier(key: str) -> int:
    """Weekly/session allowance relative to Free (1 / PRO_USAGE_MULT / BUSINESS_USAGE_MULT)."""
    k = normalize_plan(key)
    if k == "pro":
        return PRO_USAGE_MULT
    if k == "business":
        return BUSINESS_USAGE_MULT
    return 1


def public_plan_dict(key: str) -> dict[str, Any]:
    """API shape: prices in USD only (no VND list prices)."""
    k = normalize_plan(key)
    p = PLANS[k]
    return {
        "key": k,
        "name": p["name"],
        "price_usd_month": p["price_usd_month"],
        "price_usd_year": p["price_usd_year"],
        "max_pages": p["max_pages"],
        "max_staff": p["max_staff"],
        "usage_mult": usage_multiplier(k),
        "session_hours": SESSION_HOURS,
        "features": dict(p["features"]),
        "perks": list(p["perks"]),
    }
