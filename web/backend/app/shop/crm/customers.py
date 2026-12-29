"""Customer profiles: stats, segments, list, detail and unified timeline."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..models import ShopConversation, ShopMessage
from ..plans import aware
from ..textutil import normalize
from .identity import IdentityIndex, sync_shop
from .models import CrmCustomer, CrmIdentity, CrmNote, CrmReminder
from .records import OrderRec, load_order_recs

SEGMENTS = ("new", "returning", "vip", "unpaid", "inactive", "lead")
DEFAULT_VIP_MIN = 5_000_000
DEFAULT_INACTIVE_DAYS = 30
DEFAULT_NEW_DAYS = 30
MAX_TAG_LEN = 32
MAX_TAGS = 20

ROLE_LABEL = {"customer": "Khách", "bot": "Bot NaNa", "owner": "Chủ shop"}


def _iso(dt: datetime | None) -> str | None:
    return aware(dt).isoformat() if dt else None


def loads_list(raw: str) -> list:
    try:
        v = json.loads(raw or "[]")
        return v if isinstance(v, list) else []
    except json.JSONDecodeError:
        return []


@dataclass
class Stats:
    orders: int = 0
    canceled: int = 0
    ltv: int = 0
    collected: int = 0
    outstanding: int = 0
    first_seen: datetime | None = None
    last_activity: datetime | None = None
    last_order_at: datetime | None = None
    channels: set[str] = field(default_factory=set)

    @property
    def aov(self) -> int:
        return round(self.ltv / self.orders) if self.orders else 0


def _touch(st: Stats, first: datetime | None, last: datetime | None) -> None:
    if first and (st.first_seen is None or first < st.first_seen):
        st.first_seen = first
    if last and (st.last_activity is None or last > st.last_activity):
        st.last_activity = last


def segments_for(st: Stats, now: datetime, vip_min: int = DEFAULT_VIP_MIN,
                 inactive_days: int = DEFAULT_INACTIVE_DAYS, new_days: int = DEFAULT_NEW_DAYS) -> list[str]:
    seg: list[str] = []
    if st.orders == 0:
        seg.append("lead")
    if st.first_seen and st.orders <= 1 and st.first_seen >= now - timedelta(days=new_days):
        seg.append("new")
    if st.orders >= 2:
        seg.append("returning")
    if st.ltv >= vip_min > 0:
        seg.append("vip")
    if st.outstanding > 0:
        seg.append("unpaid")
    if st.orders >= 1 and st.last_activity and st.last_activity < now - timedelta(days=inactive_days):
        seg.append("inactive")
    return seg


@dataclass
class Ctx:
    """Everything needed to render CRM views for one shop (loaded once per request)."""

    customers: dict[int, CrmCustomer]
    identities: dict[int, list[CrmIdentity]]
    convs_by_customer: dict[int, list[ShopConversation]]
    orders: list[OrderRec]
    stats: dict[int, Stats]
    index: IdentityIndex


def load_ctx(db: Session, shop_id: int, *, sync: bool = True) -> Ctx:
    idx = sync_shop(db, shop_id) if sync else IdentityIndex()
    customers = {c.id: c for c in db.query(CrmCustomer).filter(CrmCustomer.shop_id == shop_id)}
    identities: dict[int, list[CrmIdentity]] = {}
    for i in db.query(CrmIdentity).filter(CrmIdentity.shop_id == shop_id).order_by(CrmIdentity.id):
        identities.setdefault(i.customer_id, []).append(i)
    convs = db.query(ShopConversation).filter(
        ShopConversation.shop_id == shop_id, ShopConversation.channel != "playground").all()
    conv_by_id = {c.id: c for c in convs}
    convs_by_customer: dict[int, list[ShopConversation]] = {}
    for c in convs:
        cid = idx.handles.get(((c.channel or "unknown").lower(), c.psid))
        if cid is not None:
            convs_by_customer.setdefault(cid, []).append(c)
    orders = load_order_recs(db, shop_id)
    for o in orders:
        conv = conv_by_id.get(o.conversation_id) if o.conversation_id else None
        cid = idx.customer_for(phone=o.phone, channel=(conv.channel or "").lower() if conv else "",
                               handle=conv.psid if conv else "")
        o.customer_id = cid
        o.customer_key = f"c:{cid}" if cid else (f"p:{o.phone}" if o.phone else "")
    stats: dict[int, Stats] = {cid: Stats() for cid in customers}
    for cid, cs in convs_by_customer.items():
        st = stats.get(cid)
        if st is None:
            continue
        for c in cs:
            st.channels.add((c.channel or "unknown").lower())
            _touch(st, aware(c.created_at), aware(c.last_message_at))
    for o in orders:
        st = stats.get(o.customer_id) if o.customer_id else None
        if st is None:
            continue
        st.channels.add(o.channel)
        _touch(st, o.created_at, o.created_at)
        if o.status == "canceled":
            st.canceled += 1
            continue
        st.orders += 1
        st.ltv += o.total
        st.collected += o.paid_amount
        st.outstanding += o.outstanding
        if st.last_order_at is None or o.created_at > st.last_order_at:
            st.last_order_at = o.created_at
    return Ctx(customers, identities, convs_by_customer, orders, stats, idx)


def _phone_of(ctx: Ctx, cid: int, kind: str = "phone") -> str:
    return next((i.value for i in ctx.identities.get(cid, []) if i.kind == kind), "")


def _open_reminders(db: Session, shop_id: int) -> dict[int, list[CrmReminder]]:
    out: dict[int, list[CrmReminder]] = {}
    for r in db.query(CrmReminder).filter(CrmReminder.shop_id == shop_id, CrmReminder.done_at.is_(None)).order_by(CrmReminder.due_at):
        out.setdefault(r.customer_id, []).append(r)
    return out


def customer_summary(ctx: Ctx, cid: int, now: datetime, reminders: dict[int, list[CrmReminder]],
                     vip_min: int, inactive_days: int, new_days: int = DEFAULT_NEW_DAYS) -> dict[str, Any]:
    c, st = ctx.customers[cid], ctx.stats[cid]
    rem = reminders.get(cid, [])
    due = [r for r in rem if aware(r.due_at) <= now]
    phone = _phone_of(ctx, cid)
    return {
        "id": cid, "display_name": c.display_name or phone or f"Khách #{cid}", "phone": phone,
        "email": _phone_of(ctx, cid, "email"),
        "channels": sorted(st.channels), "tags": loads_list(c.tags_json),
        "segments": segments_for(st, now, vip_min, inactive_days, new_days),
        "orders": st.orders, "canceled_orders": st.canceled, "ltv": st.ltv, "avg_order_value": st.aov,
        "collected": st.collected, "outstanding": st.outstanding,
        "first_seen_at": _iso(st.first_seen), "last_activity_at": _iso(st.last_activity),
        "last_order_at": _iso(st.last_order_at),
        "open_reminders": len(rem), "due_reminders": len(due),
        "next_reminder_at": _iso(aware(rem[0].due_at)) if rem else None,
    }


def list_customers(db: Session, shop_id: int, *, segment: str = "", tag: str = "", q: str = "", sort: str = "ltv",
                   limit: int = 50, offset: int = 0, vip_min: int = DEFAULT_VIP_MIN,
                   inactive_days: int = DEFAULT_INACTIVE_DAYS, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    ctx = load_ctx(db, shop_id)
    reminders = _open_reminders(db, shop_id)
    rows = [customer_summary(ctx, cid, now, reminders, vip_min, inactive_days) for cid in ctx.customers]
    seg_counts = {s: sum(1 for r in rows if s in r["segments"]) for s in SEGMENTS}
    if segment:
        rows = [r for r in rows if segment in r["segments"]]
    if tag:
        rows = [r for r in rows if tag in r["tags"]]
    if q.strip():
        nq, dq = normalize(q), "".join(ch for ch in q if ch.isdigit())
        rows = [r for r in rows if (nq and nq in normalize(r["display_name"])) or (dq and dq in r["phone"])
                or any(nq and nq in normalize(i.value) for i in ctx.identities.get(r["id"], []) if i.kind != "phone")
                or any(nq and nq == normalize(t) for t in r["tags"])]
    keys = {
        "ltv": lambda r: (-r["ltv"], r["id"]),
        "orders": lambda r: (-r["orders"], r["id"]),
        "recent": lambda r: (-(datetime.fromisoformat(r["last_activity_at"]).timestamp() if r["last_activity_at"] else 0), r["id"]),
        "name": lambda r: (normalize(r["display_name"]), r["id"]),
    }
    rows.sort(key=keys.get(sort, keys["ltv"]))
    return {"total": len(rows), "segment_counts": seg_counts, "limit": limit, "offset": offset,
            "customers": rows[offset:offset + limit],
            "thresholds": {"vip_min": vip_min, "inactive_days": inactive_days, "new_days": DEFAULT_NEW_DAYS}}


def note_dict(n: CrmNote) -> dict[str, Any]:
    return {"id": n.id, "text": n.text, "created_at": _iso(n.created_at)}


def reminder_dict(r: CrmReminder, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    return {"id": r.id, "customer_id": r.customer_id, "text": r.text, "due_at": _iso(r.due_at),
            "done_at": _iso(r.done_at), "created_at": _iso(r.created_at),
            "overdue": r.done_at is None and aware(r.due_at) <= now}


def order_brief(o: OrderRec) -> dict[str, Any]:
    return {"id": o.id, "created_at": _iso(o.created_at), "status": o.status, "total": o.total, "channel": o.channel,
            "items": [{"name": i.get("name"), "qty": i.get("qty"), "unit_price": i.get("unit_price")} for i in o.items],
            "payment_status": o.payment_status or None, "payment_method": o.payment_method or None,
            "paid_amount": o.paid_amount, "shipping_status": o.shipping_status or None,
            "carrier": o.carrier or None, "tracking_code": o.tracking_code or None}


def customer_detail(db: Session, shop_id: int, cid: int, *, vip_min: int = DEFAULT_VIP_MIN,
                    inactive_days: int = DEFAULT_INACTIVE_DAYS, now: datetime | None = None) -> dict[str, Any] | None:
    now = now or datetime.now(timezone.utc)
    ctx = load_ctx(db, shop_id)
    if cid not in ctx.customers:
        return None
    reminders = _open_reminders(db, shop_id)
    d = customer_summary(ctx, cid, now, reminders, vip_min, inactive_days)
    d["identities"] = [{"id": i.id, "kind": i.kind, "channel": i.channel or None, "value": i.value} for i in ctx.identities.get(cid, [])]
    d["notes"] = [note_dict(n) for n in db.query(CrmNote).filter(CrmNote.customer_id == cid).order_by(CrmNote.id.desc())]
    d["reminders"] = [reminder_dict(r, now) for r in db.query(CrmReminder).filter(CrmReminder.customer_id == cid)
                      .order_by(CrmReminder.done_at.is_not(None), CrmReminder.due_at)]
    mine = sorted((o for o in ctx.orders if o.customer_id == cid), key=lambda o: o.created_at, reverse=True)
    d["recent_orders"] = [order_brief(o) for o in mine[:20]]
    d["merged_from"] = loads_list(ctx.customers[cid].merged_from_json)
    return d


def _fmt_items(o: OrderRec, en: bool = False) -> str:
    empty = "(no products)" if en else "(không có sản phẩm)"
    return "; ".join(f"{i.get('qty') or 1} × {i.get('name')}" for i in o.items) or empty


def _money_text(amount: int, currency: str) -> str:
    if (currency or "VND") == "VND":
        return f"{amount:,}đ".replace(",", ".")
    return f"{amount} {currency}"


def timeline(db: Session, shop_id: int, cid: int, *, limit: int = 50, before: datetime | None = None,
             lang: str = "vi", currency: str = "VND") -> dict[str, Any] | None:
    """Newest-first events across messages, orders, payments, shipments, notes and reminders."""
    ctx = load_ctx(db, shop_id)
    if cid not in ctx.customers:
        return None
    before = aware(before).astimezone(timezone.utc) if before else None
    en = (lang or "vi").lower() == "en"
    roles = {"customer": "Customer", "bot": "Nana bot", "owner": "Shop owner"} if en else ROLE_LABEL
    ev: list[dict[str, Any]] = []

    def add(kind: str, at: datetime | None, title: str, detail: str = "", **extra: Any) -> None:
        at = aware(at) if at else None
        if at is None or (before and at >= before):
            return
        ev.append({"type": kind, "at": at.isoformat(), "title": title, "detail": detail, **extra})

    convs = ctx.convs_by_customer.get(cid, [])
    if convs:
        conv_by_id = {c.id: c for c in convs}
        q = db.query(ShopMessage).filter(ShopMessage.conversation_id.in_(conv_by_id))
        if before:
            q = q.filter(ShopMessage.created_at < before)
        for m in q.order_by(ShopMessage.created_at.desc(), ShopMessage.id.desc()).limit(limit):
            add("message", m.created_at, roles.get(m.role, m.role), (m.text or "")[:300], role=m.role,
                channel=conv_by_id[m.conversation_id].channel, conversation_id=m.conversation_id)
    for o in (o for o in ctx.orders if o.customer_id == cid):
        add("order", o.created_at, f"Order #{o.id}" if en else f"Đơn #{o.id}",
            f"{_fmt_items(o, en)} — {_money_text(o.total, currency)}",
            order_id=o.id, amount=o.total, status=o.status, channel=o.channel)
        if o.paid_amount > 0 and o.paid_at:
            add("payment", o.paid_at, f"Payment received for order #{o.id}" if en else f"Đã nhận thanh toán đơn #{o.id}",
                o.payment_method or "", order_id=o.id, amount=o.paid_amount, method=o.payment_method or None)
        if o.shipping_status and not o.shipping_inferred:
            add("shipment", o.shipped_at or o.created_at, f"Shipment for order #{o.id}" if en else f"Vận chuyển đơn #{o.id}",
                o.tracking_code or "", order_id=o.id,
                status=o.shipping_status, carrier=o.carrier or None, tracking_code=o.tracking_code or None)
    for n in db.query(CrmNote).filter(CrmNote.customer_id == cid):
        add("note", n.created_at, "Note" if en else "Ghi chú", n.text, note_id=n.id)
    for r in db.query(CrmReminder).filter(CrmReminder.customer_id == cid):
        add("reminder", r.created_at, "Reminder" if en else "Nhắc việc", r.text, reminder_id=r.id, due_at=_iso(r.due_at), done_at=_iso(r.done_at))
    ev.sort(key=lambda e: e["at"], reverse=True)
    page = ev[:limit]
    return {"events": page, "next_before": page[-1]["at"] if len(ev) > limit else None}
