"""Cloud plan quotas — Desktop free forever; Pro unlocks cloud brain + sync.

Legacy aliases: pro → cloud, business kept for Stripe/Paddle price IDs.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import os

# Soft caps warn; hard caps → HTTP 402. None = unlimited.
# Desktop local agent is never metered — only cloud API routes use these.
PLANS: dict[str, dict[str, Any]] = {
    "free": {
        "event_limit": 10_000,
        "gu_limit": 10_000,
        "adqa_soft_cap": 50,
        "adqa_hard_cap": 100,
        "agent_turns_soft_cap": None,
        "agent_turns_hard_cap": None,
        "sync_push_cap": 0,
        "seats": 1,
        "enforcement": "hard",
        "usd": 0.0,
        "byo_llm": True,
    },
    "cloud": {
        "event_limit": None,
        "gu_limit": 5_000_000,
        "adqa_soft_cap": 5_000,
        "adqa_hard_cap": 10_000,
        "agent_turns_soft_cap": 10_000,
        "agent_turns_hard_cap": 20_000,
        "sync_push_cap": 30,
        "seats": 1,
        "enforcement": "soft",
        "usd": 20.0,
        "byo_llm": True,
        "display_name": "Pro",
    },
    "pro": {
        "event_limit": None,
        "gu_limit": 5_000_000,
        "adqa_soft_cap": 5_000,
        "adqa_hard_cap": 10_000,
        "agent_turns_soft_cap": 10_000,
        "agent_turns_hard_cap": 20_000,
        "sync_push_cap": 30,
        "seats": 1,
        "enforcement": "soft",
        "usd": 20.0,
        "alias_of": "cloud",
        "byo_llm": True,
        "display_name": "Pro",
    },
    "team": {
        "event_limit": None,
        "gu_limit": 20_000_000,
        "adqa_soft_cap": 50_000,
        "adqa_hard_cap": 50_000,
        "agent_turns_soft_cap": 40_000,
        "agent_turns_hard_cap": 50_000,
        "sync_push_cap": 100,
        "seats": 3,
        "seat_max": 50,
        "enforcement": "soft",
        "usd": 99.0,
        "usd_per_seat": 99.0,
        "byo_llm": True,
        "display_name": "Team",
    },
    "business": {
        "event_limit": 10_000_000,
        "gu_limit": 2_000_000,
        "adqa_soft_cap": 500_000,
        "adqa_hard_cap": None,
        "agent_turns_soft_cap": 100_000,
        "agent_turns_hard_cap": None,
        "sync_push_cap": 200,
        "seats": 10,
        "enforcement": "soft",
        "usd": 199.0,
        "byo_llm": True,
        "display_name": "Business",
    },
}

PLAN_USD_PRICE = {k: float(v.get("usd") or 0.0) for k, v in PLANS.items()}


def normalize_plan(plan: str) -> str:
    p = (plan or "free").strip().lower()
    if p == "pro":
        return "cloud"
    return p if p in PLANS else "free"


def plan_def(plan: str) -> dict[str, Any]:
    return PLANS.get(normalize_plan(plan), PLANS["free"])


def plan_event_limit(plan: str) -> int | None:
    return plan_def(plan).get("event_limit")


def plan_gu_limit(plan: str) -> int | None:
    return plan_def(plan).get("gu_limit")


def plan_adqa_soft_cap(plan: str) -> int | None:
    return plan_def(plan).get("adqa_soft_cap")


def plan_adqa_hard_cap(plan: str) -> int | None:
    return plan_def(plan).get("adqa_hard_cap")


def plan_agent_turns_hard_cap(plan: str) -> int | None:
    return plan_def(plan).get("agent_turns_hard_cap")


def plan_agent_turns_soft_cap(plan: str) -> int | None:
    return plan_def(plan).get("agent_turns_soft_cap")


def plan_sync_push_cap(plan: str) -> int | None:
    return plan_def(plan).get("sync_push_cap")


def plan_allows_byo_llm(plan: str) -> bool:
    return bool(plan_def(plan).get("byo_llm"))


def plan_seats(plan: str) -> int:
    return int(plan_def(plan).get("seats") or 1)


def count_governance_units(events: list[dict]) -> int:
    """Count GU from ingested events (ExecutionUnitStarted payloads)."""
    total = 0
    for evt in events:
        if evt.get("eventType") != "ExecutionUnitStarted":
            continue
        payload = evt.get("payload") or {}
        eu = payload.get("executionUnit") or {}
        total += int(eu.get("guCost") or 1)
    return total


def reset_if_new_period(*, period_start_at: datetime, now: datetime) -> bool:
    return period_start_at.year != now.year or period_start_at.month != now.month


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def plan_usd_price(plan: str) -> float:
    key = f"UAP_PLAN_{normalize_plan(plan).upper()}_USD"
    override = (os.environ.get(key) or "").strip()
    if override:
        return float(override)
    return float(plan_def(plan).get("usd") or 0.0)


def plan_usd_per_seat(plan: str) -> float | None:
    p = plan_def(plan)
    if "usd_per_seat" in p:
        return float(p["usd_per_seat"])
    return None


def plan_seat_max(plan: str) -> int:
    return int(plan_def(plan).get("seat_max") or plan_seats(plan))


def checkout_usd_amount(plan: str, *, seats: int | None = None) -> tuple[float, int]:
    """Return (usd_total, seat_count) for a payable checkout."""
    p = normalize_plan(plan)
    if p == "team":
        per = float(plan_def(p).get("usd_per_seat") or 99.0)
        n = int(seats if seats is not None else plan_seats(p))
        lo = plan_seats(p)
        hi = plan_seat_max(p)
        n = max(lo, min(hi, n))
        return round(per * n, 2), n
    return float(plan_def(p).get("usd") or 0.0), plan_seats(p)


def plan_price_cents(plan: str) -> int:
    p = normalize_plan(plan)
    if p == "cloud":
        return 2000
    if p == "team":
        return 9900  # 1 seat default display; seats billed separately
    if p == "business":
        return 19900
    return 0


def plan_duration_days() -> int:
    return int(os.environ.get("UAP_PLAN_DURATION_DAYS", "30"))


def add_plan_period(start: datetime | None = None) -> datetime:
    base = start or now_utc()
    return base + timedelta(days=plan_duration_days())


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def plan_is_canceling(org: Any) -> bool:
    return bool(int(getattr(org, "plan_cancel_at_period_end", 0) or 0))


def activate_paid_plan(org: Any, plan: str, *, seats: int | None = None, now: datetime | None = None) -> None:
    """Start or extend a paid plan after payment.

    Paying again for the same plan before it ends adds another period and keeps
    this month's usage. A different plan starts a new period.
    """
    now = now or now_utc()
    plan = normalize_plan(plan)
    current = normalize_plan(getattr(org, "plan", "free"))
    expires = _aware(getattr(org, "plan_expires_at", None))
    renewing = current == plan and plan != "free" and expires is not None and expires > now
    org.plan = plan
    org.plan_cancel_at_period_end = 0
    if renewing:
        org.plan_expires_at = expires + timedelta(days=plan_duration_days())
    else:
        org.period_start_at = now
        org.plan_expires_at = add_plan_period(now)
        org.events_in_period = 0
        org.gu_in_period = 0
        if hasattr(org, "adqa_checks_in_period"):
            org.adqa_checks_in_period = 0
        if hasattr(org, "agent_turns_in_period"):
            org.agent_turns_in_period = 0
    if seats and seats > 0:
        org.seat_count = seats
    elif plan == "team" and int(getattr(org, "seat_count", 1) or 1) < 3:
        org.seat_count = 3


def schedule_plan_cancel(org: Any, now: datetime | None = None) -> None:
    """Keep the paid plan until plan_expires_at, then let expiry drop it to free."""
    now = now or now_utc()
    plan = normalize_plan(getattr(org, "plan", "free"))
    expires = _aware(getattr(org, "plan_expires_at", None))
    if plan == "free" or expires is None or expires <= now:
        raise ValueError("only an active paid plan can be canceled")
    org.plan_cancel_at_period_end = 1


def resume_paid_plan(org: Any, now: datetime | None = None) -> None:
    now = now or now_utc()
    plan = normalize_plan(getattr(org, "plan", "free"))
    expires = _aware(getattr(org, "plan_expires_at", None))
    if plan == "free" or expires is None or expires <= now:
        raise ValueError("only an active paid plan can be kept")
    org.plan_cancel_at_period_end = 0
