"""Assemble the 'Tổng quan kinh doanh' payload (schema_version 1)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from .. import config
from ..models import Shop, ShopConversation, ShopUsageMonthly
from ..plans import aware, effective_plan
from ..usage import quota_status
from . import metrics as m
from .customers import load_ctx
from .models import CrmLead, CrmReminder
from ..commerce.locale import shop_locale
from .records import active_tz, active_tz_name, load_conv_recs, load_msg_recs, to_local, use_shop_timezone

SCHEMA_VERSION = 1
MAX_RANGE_DAYS = 400
DEFAULT_RANGE_DAYS = 30


def today_local(now: datetime | None = None) -> date:
    return to_local(now or datetime.now(timezone.utc)).date()


def resolve_range(start: date | None, end: date | None, now: datetime | None = None) -> tuple[date, date]:
    end = end or today_local(now)
    start = start or end - timedelta(days=DEFAULT_RANGE_DAYS - 1)
    if start > end:
        raise ValueError("`from` must not be after `to`")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise ValueError(f"range too long (max {MAX_RANGE_DAYS} days)")
    return start, end


def _utc(d: date, end_of_day: bool = False) -> datetime:
    t = datetime.combine(d + timedelta(days=1 if end_of_day else 0), time.min, tzinfo=active_tz())
    return t.astimezone(timezone.utc)


def _kpis(orders, convs, msgs, start: date, end: date) -> dict[str, Any]:
    active = m.active_conversations(convs, msgs, start, end)
    k = m.totals(orders, start, end)
    k.update(m.conversion(orders, active, start, end))
    k.update(m.new_vs_returning(orders, start, end))
    return k


def build_dashboard(db: Session, shop: Shop, start: date, end: date, granularity: str = "day",
                    now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    use_shop_timezone(shop)
    if granularity not in m.GRANULARITIES:
        raise ValueError("granularity must be day, week or month")
    pstart, pend = m.previous_range(start, end)
    ctx = load_ctx(db, shop.id)
    orders = ctx.orders
    convs = load_conv_recs(db, shop.id)
    msgs = load_msg_recs(db, shop.id, _utc(pstart) - timedelta(days=1), _utc(end, True))

    cur, prev = _kpis(orders, convs, msgs, start, end), _kpis(orders, convs, msgs, pstart, pend)
    deltas = {k: m.delta_pct(cur[k], prev[k]) for k in ("revenue", "orders", "avg_order_value", "conversion_rate",
                                                         "new_customers", "returning_customers")}
    active = m.active_conversations(convs, msgs, start, end)
    new_contacts = sum(1 for st in ctx.stats.values() if st.first_seen and m.in_range(st.first_seen, start, end))
    leads = [kind for kind, at in db.query(CrmLead.kind, CrmLead.created_at).filter(
        CrmLead.shop_id == shop.id, CrmLead.created_at >= _utc(start), CrmLead.created_at < _utc(end, True))]
    bot = m.bot_stats(msgs, start, end)
    conv_rows = db.query(ShopConversation.status, ShopConversation.created_at).filter(
        ShopConversation.shop_id == shop.id, ShopConversation.channel != "playground").all()
    needs_human = sum(1 for r in conv_rows if r[0] == "needs_human")
    bot["needs_human_now"] = needs_human

    usage = {u.period: u.ai_replies for u in db.query(ShopUsageMonthly).filter(ShopUsageMonthly.shop_id == shop.id)}
    quota = {**quota_status(db, shop, now), "plan": effective_plan(shop, now)}
    history = [{"period": p, "ai_replies": n} for p, n in sorted(usage.items())[-6:]]

    rem = db.query(CrmReminder).filter(CrmReminder.shop_id == shop.id, CrmReminder.done_at.is_(None)).all()
    due = sum(1 for r in rem if aware(r.due_at) <= now)

    return {
        "schema_version": SCHEMA_VERSION, "shop_id": shop.id, "generated_at": now.isoformat(),
        "mode": config.shop_mode(), "currency": shop_locale(shop)["currency"], "timezone": active_tz_name(),
        "range": {"from": start.isoformat(), "to": end.isoformat(), "days": (end - start).days + 1,
                  "granularity": granularity, "previous": {"from": pstart.isoformat(), "to": pend.isoformat()}},
        "is_empty": not orders and not convs,
        "kpis": {**cur, "new_contacts": new_contacts, "phones_captured": leads.count("phone"),
                 "emails_captured": leads.count("email"), "previous": prev, "delta_pct": deltas},
        "series": m.revenue_series(orders, start, end, granularity),
        "by_channel": m.by_channel(orders, convs, active, start, end),
        "conversion": m.conversion(orders, active, start, end),
        "top_products": m.top_products(orders, start, end),
        "customers": m.new_vs_returning(orders, start, end),
        "receivables": m.receivables(orders),
        "payments": m.payments_received(orders, start, end),
        "shipping": m.shipping_counts(orders, start, end),
        "bot": bot,
        "quota": quota, "quota_history": history,
        "followups": {"open": len(rem), "due": due},
    }
