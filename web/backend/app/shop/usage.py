"""Claude-style usage: rolling 5-hour session + weekly limit, metered in AI-cost micros.

Account-wide (every shop of an org shares one wallet). Users never see message/token counts —
quota_status() returns progress bars and reset times only.

Credit buckets:
* plan weekly/session allowance (resets with the window)
* prepaid_credit_micros — non-expiring (converted prepaid / legacy top-ups); burned after plan weekly
* extra_usage_micros — optional purchased pack; clears on weekly reset
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import update
from sqlalchemy.orm import Session

from .metering import micros_from_trace
from .models import Shop, ShopOrgBilling, ShopUsageLedger, ShopUsageMonthly
from .plans import SESSION_HOURS, aware, downgrade_if_expired, effective_plan, plan_spec

WARN_RATIO = 0.80


def period_of(now: datetime) -> str:
    """Legacy YYYY-MM helper kept for older dashboards/tests."""
    return now.astimezone(timezone.utc).strftime("%Y-%m")


def account_shops(db: Session, shop: Shop) -> list[Shop]:
    return db.query(Shop).filter(Shop.org_id == shop.org_id).order_by(Shop.id).all()


def wallet_id(db: Session, shop: Shop) -> int:
    """First shop of the account (legacy prepaid wallet; still used as a stable shop id)."""
    from sqlalchemy import func

    return db.query(func.min(Shop.id)).filter(Shop.org_id == shop.org_id).scalar() or shop.id


def _tz(shop: Shop):
    try:
        return ZoneInfo(getattr(shop, "timezone", None) or "Asia/Ho_Chi_Minh")
    except Exception:  # noqa: BLE001
        return ZoneInfo("Asia/Ho_Chi_Minh")


def week_key_of(now: datetime, shop: Shop) -> str:
    """ISO week starting Monday in the shop timezone (display resets 'Thứ 2 …')."""
    local = now.astimezone(_tz(shop))
    iso = local.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def week_reset_at(now: datetime, shop: Shop) -> datetime:
    local = now.astimezone(_tz(shop))
    days = (7 - local.weekday()) % 7
    if days == 0 and (local.hour or local.minute or local.second or local.microsecond):
        days = 7
    elif days == 0:
        days = 7
    nxt = (local + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
    return nxt.astimezone(timezone.utc)


def get_billing(db: Session, shop: Shop, now: datetime | None = None) -> ShopOrgBilling:
    now = now or datetime.now(timezone.utc)
    row = db.query(ShopOrgBilling).filter(ShopOrgBilling.org_id == shop.org_id).first()
    if row is None:
        row = ShopOrgBilling(org_id=shop.org_id, week_key=week_key_of(now, shop))
        db.add(row)
        db.flush()
    _roll_windows(db, shop, row, now)
    return row


def _roll_windows(db: Session, shop: Shop, row: ShopOrgBilling, now: datetime) -> None:
    """Reset session (5h) and weekly buckets. Clears optional extra only — prepaid survives."""
    started = aware(row.session_started_at)
    if started is not None and now - started >= timedelta(hours=SESSION_HOURS):
        row.session_started_at = None
        row.session_used_micros = 0
        row.warned_80 = False
        row.exhausted_notified = False
    wk = week_key_of(now, shop)
    if row.week_key != wk:
        row.week_key = wk
        row.week_used_micros = 0
        row.extra_usage_micros = 0  # purchased extra expires with the week
        # prepaid_credit_micros intentionally kept
        row.warned_80 = False
        row.exhausted_notified = False
        row.session_started_at = None
        row.session_used_micros = 0
    db.flush()


def _limits(shop: Shop, now: datetime) -> tuple[int, int]:
    spec = plan_spec(shop, now)
    return int(spec["session_micros"]), int(spec["weekly_micros"])


def _credit_pool(row: ShopOrgBilling) -> int:
    return max(int(row.prepaid_credit_micros or 0), 0) + max(int(row.extra_usage_micros or 0), 0)


def _pct(used: int, limit: int) -> float:
    if limit <= 0:
        return 100.0
    return round(100.0 * min(used, limit) / limit, 1)


def _burn_credits(row: ShopOrgBilling, burn: int) -> None:
    """Consume prepaid first, then weekly extra, after plan weekly allowance is exhausted."""
    left = max(0, int(burn))
    if left <= 0:
        return
    prepaid = max(int(row.prepaid_credit_micros or 0), 0)
    take = min(left, prepaid)
    row.prepaid_credit_micros = prepaid - take
    left -= take
    if left <= 0:
        return
    extra = max(int(row.extra_usage_micros or 0), 0)
    row.extra_usage_micros = extra - min(left, extra)


def quota_status(db: Session, shop: Shop, now: datetime | None = None) -> dict[str, Any]:
    """Dashboard-facing status: progress bars + reset times. No message/token counts."""
    now = now or datetime.now(timezone.utc)
    downgrade_if_expired(shop, now)
    row = get_billing(db, shop, now)
    session_limit, weekly_limit = _limits(shop, now)
    weekly_cap = weekly_limit + _credit_pool(row)
    session_cap = session_limit  # session is plan-only; credits expand the weekly bar
    session_pct = _pct(row.session_used_micros, session_cap)
    weekly_pct = _pct(row.week_used_micros, weekly_cap)
    session_reset = (aware(row.session_started_at) or now) + timedelta(hours=SESSION_HOURS)
    if row.session_started_at is None:
        session_reset = now
    exhausted = row.session_used_micros >= session_cap or row.week_used_micros >= weekly_cap
    percent = max(session_pct, weekly_pct)
    prepaid = max(int(row.prepaid_credit_micros or 0), 0)
    extra = max(int(row.extra_usage_micros or 0), 0)
    return {
        "plan": effective_plan(shop, now),
        "session": {
            "percent": session_pct,
            "reset_at": session_reset.isoformat(),
            "exhausted": row.session_used_micros >= session_cap,
        },
        "week": {
            "percent": weekly_pct,
            "reset_at": week_reset_at(now, shop).isoformat(),
            "exhausted": row.week_used_micros >= weekly_cap,
            "key": row.week_key,
        },
        "percent": percent,
        "exhausted": exhausted,
        "warned": bool(row.warned_80),
        "has_extra": extra > 0,
        "has_prepaid": prepaid > 0,
        "prepaid_micros": prepaid,
        "extra_micros": extra,
        "renewal_at": aware(shop.plan_expires_at).isoformat() if aware(shop.plan_expires_at) else None,
        "period": row.week_key,
        "used": 0,
        "limit": 100,
        "remaining": 0 if exhausted else 1,
        "free_limit": weekly_limit,
        "free_remaining": max(weekly_cap - row.week_used_micros, 0),
        "credits": prepaid + extra,
    }


def can_consume(db: Session, shop: Shop, micros: int, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    q = quota_status(db, shop, now)
    if q["exhausted"]:
        return False
    row = get_billing(db, shop, now)
    session_limit, weekly_limit = _limits(shop, now)
    weekly_cap = weekly_limit + _credit_pool(row)
    return (
        row.session_used_micros + micros <= session_limit
        and row.week_used_micros + micros <= weekly_cap
    )


def consume(
    db: Session,
    shop: Shop,
    now: datetime,
    *,
    micros: int | None = None,
    trace: dict[str, Any] | None = None,
    source: str = "ai",
) -> tuple[ShopOrgBilling, bool]:
    """Atomically meter `micros` (or cost from trace / typical reply). Returns (row, crossed_80_just_now)."""
    units = micros if micros is not None else micros_from_trace(trace)
    units = max(1, int(units))
    row = get_billing(db, shop, now)
    session_limit, weekly_limit = _limits(shop, now)
    week_before = int(row.week_used_micros or 0)

    if row.session_started_at is None:
        row.session_started_at = now
        db.flush()

    weekly_cap_expr = (
        weekly_limit
        + ShopOrgBilling.prepaid_credit_micros
        + ShopOrgBilling.extra_usage_micros
    )
    flipped = db.execute(
        update(ShopOrgBilling)
        .where(
            ShopOrgBilling.id == row.id,
            ShopOrgBilling.session_used_micros + units <= session_limit,
            ShopOrgBilling.week_used_micros + units <= weekly_cap_expr,
        )
        .values(
            session_used_micros=ShopOrgBilling.session_used_micros + units,
            week_used_micros=ShopOrgBilling.week_used_micros + units,
            lifetime_cost_micros=ShopOrgBilling.lifetime_cost_micros + units,
        )
        .execution_options(synchronize_session=False)
    ).rowcount
    db.refresh(row)
    if not flipped:
        db.add(ShopUsageLedger(
            org_id=shop.org_id, shop_id=shop.id, micros=0, source=f"{source}_blocked",
            model=str((trace or {}).get("model") or ""),
            tokens_in=int((trace or {}).get("tokensIn") or 0),
            tokens_out=int((trace or {}).get("tokensOut") or 0),
        ))
        db.flush()
        return row, False

    # Burn prepaid/extra only for the portion past the plan weekly allowance.
    overflow_before = max(0, week_before - weekly_limit)
    overflow_after = max(0, int(row.week_used_micros or 0) - weekly_limit)
    _burn_credits(row, overflow_after - overflow_before)

    db.add(ShopUsageLedger(
        org_id=shop.org_id, shop_id=shop.id, micros=units, source=source,
        model=str((trace or {}).get("model") or ""),
        tokens_in=int((trace or {}).get("tokensIn") or 0),
        tokens_out=int((trace or {}).get("tokensOut") or 0),
    ))
    period = now.astimezone(timezone.utc).strftime("%Y-%m")
    monthly = db.query(ShopUsageMonthly).filter(
        ShopUsageMonthly.shop_id == shop.id, ShopUsageMonthly.period == period
    ).first()
    if monthly is None:
        monthly = ShopUsageMonthly(shop_id=shop.id, period=period, ai_replies=0)
        db.add(monthly)
        db.flush()
    monthly.ai_replies += 1

    crossed = False
    if not row.warned_80:
        q = quota_status(db, shop, now)
        if q["percent"] >= WARN_RATIO * 100:
            row.warned_80 = True
            crossed = True
    db.flush()
    return row, crossed


def add_extra_usage(db: Session, shop: Shop, micros: int) -> None:
    """Add optional purchased extra (clears on weekly reset)."""
    row = get_billing(db, shop)
    row.extra_usage_micros = max(0, int(row.extra_usage_micros) + max(0, int(micros)))
    row.warned_80 = False
    row.exhausted_notified = False
    db.flush()


def add_prepaid_credit(db: Session, shop: Shop, micros: int) -> None:
    """Add non-expiring prepaid credit (converted balances / legacy top-ups)."""
    row = get_billing(db, shop)
    row.prepaid_credit_micros = max(0, int(row.prepaid_credit_micros or 0) + max(0, int(micros)))
    row.warned_80 = False
    row.exhausted_notified = False
    db.flush()


def get_usage(db: Session, shop: Shop, now: datetime) -> ShopUsageMonthly:
    """Compatibility shim for callers that still hold a monthly row for warn flags."""
    period = now.astimezone(timezone.utc).strftime("%Y-%m")
    row = db.query(ShopUsageMonthly).filter(
        ShopUsageMonthly.shop_id == shop.id, ShopUsageMonthly.period == period
    ).first()
    if row is None:
        row = ShopUsageMonthly(shop_id=shop.id, period=period, ai_replies=0)
        db.add(row)
        db.flush()
    billing = get_billing(db, shop, now)
    row.warned_80 = billing.warned_80
    row.exhausted_notified = billing.exhausted_notified
    return row


def mark_exhausted_notified(db: Session, shop: Shop, now: datetime | None = None) -> bool:
    """Return True if this is the first exhaustion notice for the current windows."""
    row = get_billing(db, shop, now)
    if row.exhausted_notified:
        return False
    row.exhausted_notified = True
    db.flush()
    return True
