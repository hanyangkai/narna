"""Pure business metrics. No DB access: everything takes the records from `records.py`.

Conventions (also documented in docs/CRM-DASHBOARD.md):
- Days are Vietnam local days (UTC+7). A range is inclusive on both ends.
- Revenue = sum of `total` of non-canceled orders ("booked"); money actually collected is reported
  separately under payments.
- Playground (bot test) data is never loaded, so it can't pollute numbers.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any, Iterable

from .records import ConvRec, MsgRec, OrderRec, to_local

GRANULARITIES = ("day", "week", "month")


def in_range(dt: datetime | None, start: date, end: date) -> bool:
    return dt is not None and start <= to_local(dt).date() <= end


def bucket_start(d: date, gran: str) -> date:
    if gran == "week":
        return d - timedelta(days=d.weekday())
    if gran == "month":
        return d.replace(day=1)
    return d


def _next_bucket(d: date, gran: str) -> date:
    if gran == "week":
        return d + timedelta(days=7)
    if gran == "month":
        return (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    return d + timedelta(days=1)


def bucket_starts(start: date, end: date, gran: str) -> list[date]:
    out: list[date] = []
    d = bucket_start(start, gran)
    while d <= end:
        out.append(d)
        d = _next_bucket(d, gran)
    return out


def pct(n: float, d: float, digits: int = 1) -> float:
    return round(100 * n / d, digits) if d else 0.0


def delta_pct(cur: float, prev: float) -> float | None:
    return None if not prev else round(100 * (cur - prev) / prev, 1)


def previous_range(start: date, end: date) -> tuple[date, date]:
    days = (end - start).days + 1
    return start - timedelta(days=days), start - timedelta(days=1)


def counted(orders: Iterable[OrderRec], start: date, end: date) -> list[OrderRec]:
    return [o for o in orders if o.counts and in_range(o.created_at, start, end)]


def revenue_series(orders: list[OrderRec], start: date, end: date, gran: str = "day") -> list[dict[str, Any]]:
    rev: dict[date, int] = defaultdict(int)
    cnt: dict[date, int] = defaultdict(int)
    per_ch: dict[date, dict[str, dict[str, int]]] = defaultdict(lambda: defaultdict(lambda: {"revenue": 0, "orders": 0}))
    for o in counted(orders, start, end):
        b = bucket_start(to_local(o.created_at).date(), gran)
        rev[b] += o.total
        cnt[b] += 1
        per_ch[b][o.channel]["revenue"] += o.total
        per_ch[b][o.channel]["orders"] += 1
    return [{"bucket": b.isoformat(), "revenue": rev[b], "orders": cnt[b], "by_channel": dict(per_ch[b])}
            for b in bucket_starts(start, end, gran)]


def totals(orders: list[OrderRec], start: date, end: date) -> dict[str, Any]:
    rows = counted(orders, start, end)
    revenue = sum(o.total for o in rows)
    canceled = sum(1 for o in orders if o.status == "canceled" and in_range(o.created_at, start, end))
    return {"revenue": revenue, "orders": len(rows), "avg_order_value": round(revenue / len(rows)) if rows else 0,
            "canceled_orders": canceled}


def by_channel(orders: list[OrderRec], convs: list[ConvRec], active_conv_ids: set[int], start: date, end: date) -> list[dict[str, Any]]:
    rows = counted(orders, start, end)
    total_rev = sum(o.total for o in rows)
    conv_by_id = {c.id: c for c in convs}
    active: Counter[str] = Counter(conv_by_id[i].channel for i in active_conv_ids if i in conv_by_id)
    converted: Counter[str] = Counter()
    seen: set[int] = set()
    for o in rows:
        if o.conversation_id in active_conv_ids and o.conversation_id not in seen and o.conversation_id in conv_by_id:
            seen.add(o.conversation_id)
            converted[conv_by_id[o.conversation_id].channel] += 1
    agg: dict[str, dict[str, int]] = defaultdict(lambda: {"revenue": 0, "orders": 0})
    for o in rows:
        agg[o.channel]["revenue"] += o.total
        agg[o.channel]["orders"] += 1
    for ch in active:
        agg.setdefault(ch, {"revenue": 0, "orders": 0})
    out = []
    for ch, v in agg.items():
        out.append({"channel": ch, "revenue": v["revenue"], "orders": v["orders"],
                    "avg_order_value": round(v["revenue"] / v["orders"]) if v["orders"] else 0,
                    "revenue_share_pct": pct(v["revenue"], total_rev), "conversations": active.get(ch, 0),
                    "converted": converted.get(ch, 0), "conversion_rate": pct(converted.get(ch, 0), active.get(ch, 0))})
    return sorted(out, key=lambda r: (-r["revenue"], r["channel"]))


def active_conversations(convs: list[ConvRec], msgs: list[MsgRec], start: date, end: date) -> set[int]:
    """Conversations that were opened in range or where the customer wrote in range."""
    ids = {c.id for c in convs if in_range(c.created_at, start, end)}
    ids |= {m.conv_id for m in msgs if m.role == "customer" and in_range(m.created_at, start, end)}
    known = {c.id for c in convs}
    return ids & known


def conversion(orders: list[OrderRec], active_ids: set[int], start: date, end: date) -> dict[str, Any]:
    converted = {o.conversation_id for o in counted(orders, start, end) if o.conversation_id in active_ids}
    return {"conversations": len(active_ids), "converted": len(converted),
            "conversion_rate": pct(len(converted), len(active_ids))}


def top_products(orders: list[OrderRec], start: date, end: date, limit: int = 10) -> list[dict[str, Any]]:
    agg: dict[str, dict[str, int]] = defaultdict(lambda: {"qty": 0, "revenue": 0, "orders": 0})
    for o in counted(orders, start, end):
        for it in o.items:
            name = str(it.get("name") or "").strip()
            if not name:
                continue
            qty = int(it.get("qty") or 1)
            a = agg[name]
            a["qty"] += qty
            a["revenue"] += int(it.get("unit_price") or 0) * qty
            a["orders"] += 1
    rows = [{"name": k, **v} for k, v in agg.items()]
    return sorted(rows, key=lambda r: (-r["revenue"], -r["qty"], r["name"]))[:limit]


def new_vs_returning(orders: list[OrderRec], start: date, end: date) -> dict[str, Any]:
    """A buyer is `new` when they have no counted order before the range start, else `returning`."""
    first_before: set[str] = {o.customer_key for o in orders
                              if o.counts and o.customer_key and to_local(o.created_at).date() < start}
    new_keys: set[str] = set()
    ret_keys: set[str] = set()
    new_rev = ret_rev = 0
    for o in counted(orders, start, end):
        if not o.customer_key:
            continue
        if o.customer_key in first_before:
            ret_keys.add(o.customer_key)
            ret_rev += o.total
        else:
            new_keys.add(o.customer_key)
            new_rev += o.total
    buyers = len(new_keys | ret_keys)
    return {"new_customers": len(new_keys), "returning_customers": len(ret_keys), "new_revenue": new_rev,
            "returning_revenue": ret_rev, "repeat_rate": pct(len(ret_keys), buyers)}


def receivables(orders: list[OrderRec]) -> dict[str, Any]:
    """Snapshot of money still to collect across all open orders (not range-bound)."""
    unpaid = [o for o in orders if o.counts and o.payment_status in ("unpaid", "partial")]
    cod = [o for o in orders if o.counts and o.payment_status == "cod"]
    unknown = [o for o in orders if o.counts and not o.payment_status]
    ua, ca = sum(o.outstanding for o in unpaid), sum(o.outstanding for o in cod)
    return {"unpaid_orders": len(unpaid), "unpaid_amount": ua, "cod_orders": len(cod), "cod_amount": ca,
            "total_outstanding": ua + ca, "unknown_payment_orders": len(unknown),
            "oldest_unpaid_at": min((o.created_at.isoformat() for o in unpaid + cod), default=None)}


def payments_received(orders: list[OrderRec], start: date, end: date) -> dict[str, Any]:
    paid = [o for o in orders if o.counts and o.paid_amount > 0 and in_range(o.paid_at or o.created_at, start, end)]
    by_m: dict[str, dict[str, int]] = defaultdict(lambda: {"amount": 0, "count": 0})
    for o in paid:
        m = o.payment_method or "unknown"
        by_m[m]["amount"] += o.paid_amount
        by_m[m]["count"] += 1
    vq = by_m.get("vietqr", {"amount": 0, "count": 0})
    return {"vietqr_received_amount": vq["amount"], "vietqr_received_count": vq["count"],
            "total_received_amount": sum(o.paid_amount for o in paid), "total_received_count": len(paid),
            "by_method": sorted(({"method": k, **v} for k, v in by_m.items()), key=lambda r: -r["amount"])}


def shipping_counts(orders: list[OrderRec], start: date, end: date) -> dict[str, Any]:
    rows = counted(orders, start, end)
    c = Counter(o.shipping_status or "unknown" for o in rows)
    return {"counts": dict(c), "total": len(rows), "inferred": sum(1 for o in rows if o.shipping_inferred)}


def _stats(vals: list[float]) -> dict[str, Any]:
    if not vals:
        return {"n": 0, "median_seconds": None, "avg_seconds": None}
    return {"n": len(vals), "median_seconds": round(median(vals), 1), "avg_seconds": round(sum(vals) / len(vals), 1)}


def bot_stats(msgs: list[MsgRec], start: date, end: date) -> dict[str, Any]:
    """Auto vs human replies and response time (first reply after each customer message burst)."""
    by_conv: dict[int, list[MsgRec]] = defaultdict(list)
    for m in sorted(msgs, key=lambda m: m.created_at):
        by_conv[m.conv_id].append(m)
    bot_n = human_n = cust_n = 0
    waits: dict[str, list[float]] = {"bot": [], "owner": []}
    for conv_msgs in by_conv.values():
        pending: datetime | None = None
        for m in conv_msgs:
            if m.role == "customer":
                if in_range(m.created_at, start, end):
                    cust_n += 1
                if pending is None:
                    pending = m.created_at
            elif m.role in ("bot", "owner"):
                if in_range(m.created_at, start, end):
                    bot_n += m.role == "bot"
                    human_n += m.role == "owner"
                    if pending is not None:
                        waits[m.role].append((m.created_at - pending).total_seconds())
                pending = None
    replies = bot_n + human_n
    return {"customer_messages": cust_n, "bot_replies": bot_n, "human_replies": human_n,
            "auto_rate": pct(bot_n, replies), "response_time": {"bot": _stats(waits["bot"]), "human": _stats(waits["owner"])}}
