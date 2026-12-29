"""Claude-style usage: rolling 5-hour session + weekly limit, metered in AI-cost micros.

Account-wide (every shop of an org shares one wallet). Users never see message/token counts —
quota_status() returns progress bars and reset times only.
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
    # Next Monday 00:00 local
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
    """Reset session (5h from first use) and weekly buckets. Extra usage clears on weekly reset."""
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
        row.extra_usage_micros = 0  # optional extra lasts until weekly reset
        row.warned_80 = False
        row.exhausted_notified = False
        row.session_started_at = None
        row.session_used_micros = 0
    db.flush()


def _limits(shop: Shop, now: datetime) -> tuple[int, int]:
    spec = plan_spec(shop, now)
    return int(spec["session_micros"]), int(spec["weekly_micros"])


def _pct(used: int, limit: int) -> float:
    if limit <= 0:
        return 100.0
    return round(100.0 * min(used, limit) / limit, 1)


def quota_status(db: Session, shop: Shop, now: datetime | None = None) -> dict[str, Any]:
    """Dashboard-facing status: progress bars + reset times. No message/token counts."""
    now = now or datetime.now(timezone.utc)
    downgrade_if_expired(shop, now)
    row = get_billing(db, shop, now)
    session_limit, weekly_limit = _limits(shop, now)
    weekly_cap = weekly_limit + max(row.extra_usage_micros, 0)
    session_cap = session_limit  # session is plan-only; extra still helps weekly
    session_pct = _pct(row.session_used_micros, session_cap)
    weekly_pct = _pct(row.week_used_micros, weekly_cap)
    session_reset = (aware(row.session_started_at) or now) + timedelta(hours=SESSION_HOURS)
    if row.session_started_at is None:
        session_reset = now  # not started — UI can say "chưa bắt đầu phiên"
    exhausted = row.session_used_micros >= session_cap or row.week_used_micros >= weekly_cap
    # Combined percent for legacy callers that expect a single bar.
    percent = max(session_pct, weekly_pct)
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
        "has_extra": row.extra_usage_micros > 0,
        "renewal_at": aware(shop.plan_expires_at).isoformat() if aware(shop.plan_expires_at) else None,
        # Legacy keys kept so older UI/tests degrade softly until updated.
        "period": row.week_key,
        "used": 0,
        "limit": 100,
        "remaining": 0 if exhausted else 1,
        "free_limit": weekly_limit,
        "free_remaining": max(weekly_cap - row.week_used_micros, 0),
        "credits": max(row.extra_usage_micros, 0),
    }


def can_consume(db: Session, shop: Shop, micros: int, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    q = quota_status(db, shop, now)
    if q["exhausted"]:
        return False
    row = get_billing(db, shop, now)
    session_limit, weekly_limit = _limits(shop, now)
    weekly_cap = weekly_limit + max(row.extra_usage_micros, 0)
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

    if row.session_started_at is None:
        row.session_started_at = now
        db.flush()

    # Atomic bump: never push session or week past the hard cap in concurrent writers.
    # Extra usage expands the weekly cap only.
    weekly_cap_expr = weekly_limit + ShopOrgBilling.extra_usage_micros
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
        # Soft-path: still record attempted use for audit when already at cap (caller should have checked).
        db.add(ShopUsageLedger(
            org_id=shop.org_id, shop_id=shop.id, micros=0, source=f"{source}_blocked",
            model=str((trace or {}).get("model") or ""),
            tokens_in=int((trace or {}).get("tokensIn") or 0),
            tokens_out=int((trace or {}).get("tokensOut") or 0),
        ))
        db.flush()
        return row, False

    db.add(ShopUsageLedger(
        org_id=shop.org_id, shop_id=shop.id, micros=units, source=source,
        model=str((trace or {}).get("model") or ""),
        tokens_in=int((trace or {}).get("tokensIn") or 0),
        tokens_out=int((trace or {}).get("tokensOut") or 0),
    ))
    # Keep legacy monthly counter for dashboards that still chart reply counts.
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
    row = get_billing(db, shop)
    row.extra_usage_micros = max(0, int(row.extra_usage_micros) + max(0, int(micros)))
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
