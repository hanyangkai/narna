"""Who the shop should message next, why, and a suggested text.

Everything comes from chats and orders already stored for the shop. Nothing is sent from here:
the owner approves each text (crm.router), or switches on automatic sending for two of the reasons (crm.autofollow).
One suggestion per customer, most useful first.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import config
from ..channels import registry, service, windows
from ..knowledge import match_products
from ..models import Shop, ShopConversation, ShopMessage
from ..orders import load_draft
from ..page_profiles import load_for_conversation
from ..plans import aware
from ..textutil import first_phrase, normalize
from .customers import Ctx, _iso, _money_text, _phone_of, load_ctx, loads_list
from .followup_log import messaged_customers
from .models import CrmFollowupDone
from .records import OrderRec, to_local

REASONS = ("waiting", "draft", "asked", "unpaid", "aftercare", "rebuy")
NO_CONTACT_TAG = "Không nhắn"

QUIET_AFTER = timedelta(hours=2)
ASK_LOOK_BACK = timedelta(days=7)
RECENT_BUYER = timedelta(days=30)
UNPAID_AGE = (timedelta(days=1), timedelta(days=30))
AFTERCARE_AGE = (timedelta(days=3), timedelta(days=14))
REBUY_DEFAULT = timedelta(days=30)
REBUY_MIN = timedelta(days=7)
REBUY_WINDOW = timedelta(days=60)
MESSAGES_PER_CUSTOMER = 30
CAPPED = "Khách này vừa được nhắn trong 24 giờ qua"
WINDOW_H = {"messenger": windows.MESSENGER_WINDOW_H, "instagram": windows.INSTAGRAM_WINDOW_H, "zalo": windows.ZALO_FREE_WINDOW_H}

# Marketplaces own the buyer relationship: buyers there are not contacted outside the marketplace.
MARKETPLACES = {"shopee", "lazada", "tiktok_shop", "tiktok"}

_STOP = ("đừng nhắn", "ngừng nhắn", "không nhắn nữa", "đừng gửi tin", "không nhận tin", "đừng làm phiền", "hủy đăng ký",
         "stop messaging", "unsubscribe")
_DECLINED = ("không mua nữa", "không lấy nữa", "không cần nữa", "không đặt nữa", "thôi không mua", "thôi không lấy",
             "mua chỗ khác", "mua nơi khác")


def _latest_conv(convs: Iterable[ShopConversation]) -> ShopConversation | None:
    rows = [c for c in convs if c.last_customer_at is not None]
    return max(rows, key=lambda c: aware(c.last_customer_at)) if rows else None


def _messages(db: Session, conv_ids: list[int], since: datetime) -> dict[int, list[ShopMessage]]:
    """Recent messages per conversation, oldest first."""
    out: dict[int, list[ShopMessage]] = {}
    if not conv_ids:
        return out
    q = db.query(ShopMessage).filter(ShopMessage.conversation_id.in_(conv_ids), ShopMessage.created_at >= since)
    for m in q.order_by(ShopMessage.id):
        out.setdefault(m.conversation_id, []).append(m)
    return out


def asked_products(knowledge: dict[str, Any], texts: list[str]) -> list[str]:
    """Shop products the customer named, latest first. A vague message that fits several products is left out."""
    names: list[str] = []
    for text in reversed(texts[-MESSAGES_PER_CUSTOMER:]):
        found, ambiguous = match_products(knowledge, text)
        if found and not ambiguous and found[0]["name"] not in names:
            names.append(found[0]["name"])
    return names


def customer_asked(db: Session, ctx: Ctx, shop: Shop, cid: int, now: datetime) -> list[str]:
    convs = ctx.convs_by_customer.get(cid, [])
    rows = [m for ms in _messages(db, [c.id for c in convs], now - timedelta(days=90)).values() for m in ms if m.role == "customer"]
    rows.sort(key=lambda m: m.id)
    return asked_products(load_for_conversation(db, shop, _latest_conv(convs)), [m.text or "" for m in rows])[:5]


def _items(o: OrderRec) -> str:
    return ", ".join([str(i["name"]) for i in o.items if i.get("name")][:2])


def _rebuy_gap(orders: list[OrderRec]) -> timedelta:
    """The customer's own rhythm when three or more orders show one, otherwise 30 days."""
    days = sorted(o.created_at for o in orders)
    gaps = [b - a for a, b in zip(days, days[1:])]
    return max(median(gaps), REBUY_MIN) if len(gaps) >= 2 else REBUY_DEFAULT


def _order_reason(orders: list[OrderRec], now: datetime) -> tuple[str, OrderRec, str] | None:
    own = sorted((o for o in orders if o.status != "canceled" and o.channel not in MARKETPLACES),
                 key=lambda o: o.created_at, reverse=True)
    if not own:
        return None
    for o in own:
        if o.payment_status in ("unpaid", "partial") and o.outstanding > 0 and UNPAID_AGE[0] <= now - o.created_at <= UNPAID_AGE[1]:
            return "unpaid", o, f"unpaid:{o.id}"
    last = own[0]
    age = now - last.created_at
    if last.shipping_status == "delivered" and AFTERCARE_AGE[0] <= age <= AFTERCARE_AGE[1]:
        return "aftercare", last, f"aftercare:{last.id}"
    # A marketplace order also counts as "bought recently", so it holds back the invitation to buy again.
    newest = max(o.created_at for o in orders if o.status != "canceled")
    gap = _rebuy_gap(own)
    if last.shipping_status not in ("returned", "failed") and gap <= now - newest <= gap + REBUY_WINDOW:
        return "rebuy", last, f"rebuy:{last.id}"
    return None


def _message(reason: str, name: str, products: list[str], order: OrderRec | None, currency: str) -> str:
    title, _, rest = name.partition(" ")
    if rest and title.lower() in ("anh", "chị", "cô", "chú", "bác", "bạn", "em"):
        name = f"{title.lower()} {rest}"
    hello = f"Dạ {name} ơi" if name else "Dạ mình ơi"
    if reason == "draft":
        what = f"đơn {products[0]}" if products else "đơn hàng"
        return f"{hello}, {what} của mình còn thiếu chút thông tin để shop gửi hàng. Mình muốn đặt tiếp thì nhắn em nhé."
    if reason == "asked":
        what = products[0] if products else "sản phẩm bên em"
        return f"{hello}, mình còn quan tâm {what} không ạ? Cần tư vấn thêm gì mình cứ nhắn em nhé."
    if order is None:
        return ""
    items = _items(order)
    day = to_local(order.created_at).strftime("%d/%m")
    if reason == "unpaid":
        return (f"{hello}, đơn ngày {day}{f' ({items})' if items else ''} còn {_money_text(order.outstanding, currency)} "
                "chưa thanh toán. Mình kiểm tra giúp em nhé, nếu đã chuyển rồi mình báo em với ạ.")
    if reason == "aftercare":
        return f"{hello}, mình nhận {items or 'hàng'} đặt ngày {day} rồi, mình dùng có ổn không ạ? Có gì chưa ưng mình nhắn em xử lý nhé."
    return f"{hello}, lần trước mình có mua {items or 'hàng'} bên em. Mình có cần lấy thêm không ạ?"


def last_direct_message(db: Session, conv: ShopConversation) -> datetime | None:
    """When the customer last wrote in the chat itself. A comment lets the shop send one private reply; the
    messaging window opens only when the person writes back."""
    row = db.query(ShopMessage.created_at).filter(
        ShopMessage.conversation_id == conv.id, ShopMessage.role == "customer",
        ShopMessage.meta_json.notlike('%"source": "comment"%')).order_by(ShopMessage.id.desc()).first()
    return aware(row[0]) if row else None


def _send_state(db: Session, shop: Shop, conv: ShopConversation | None, now: datetime) -> dict[str, Any]:
    """Whether NARNA can deliver a message in this chat right now, and until when."""
    if conv is None:
        return {"allowed": False, "why": "Khách chưa từng nhắn tin cho shop trên kênh đã nối", "until": None}
    adapter = registry.adapter_for_conversation_channel(conv.channel)
    demo = not config.is_live() and (conv.psid or "").startswith("demo-")
    if not demo and (adapter is None or service.ref_for_conversation(db, shop, conv) is None):
        return {"allowed": False, "why": "Kênh của khách này chưa được kết nối", "until": None}
    try:
        windows.plan_owner_reply(conv, now)
    except windows.WindowError as e:
        return {"allowed": False, "why": e.detail, "until": None}
    why = adapter.can_free_text(db, conv) if adapter is not None else None
    if why:
        return {"allowed": False, "why": why, "until": None}
    hours = WINDOW_H.get(conv.channel)
    if hours is None:
        return {"allowed": True, "why": None, "until": None}
    # Standard messages only: Meta's human-agent tag and Zalo's paid messages are never used from here.
    last = last_direct_message(db, conv)
    if last is None:
        return {"allowed": False, "why": "Khách mới bình luận, chưa nhắn tin lại cho shop", "until": None}
    until = last + timedelta(hours=hours)
    if until <= now:
        return {"allowed": False, "why": f"Đã quá {hours} giờ kể từ tin nhắn cuối của khách", "until": None}
    return {"allowed": True, "why": None, "until": _iso(until)}


def list_followups(db: Session, shop: Shop, *, now: datetime | None = None, limit: int = 50,
                   only_customer: int | None = None, opted_out: set[int] | None = None) -> dict[str, Any]:
    """`opted_out`, when given, collects the customers left out because they do not want messages."""
    now = now or datetime.now(timezone.utc)
    opted_out = set() if opted_out is None else opted_out
    capped = messaged_customers(db, shop.id, now)
    ctx = load_ctx(db, shop.id)
    knowledge: dict[int | None, dict[str, Any]] = {}  # by Page: each has its own products
    done = {(d.customer_id, d.key) for d in db.query(CrmFollowupDone).filter(CrmFollowupDone.shop_id == shop.id)}
    orders: dict[int, list[OrderRec]] = {}
    for o in ctx.orders:
        if o.customer_id:
            orders.setdefault(o.customer_id, []).append(o)
    cids = [cid for cid in ctx.customers if only_customer in (None, cid)]
    convs = {cid: _latest_conv(ctx.convs_by_customer.get(cid, [])) for cid in cids}
    messages = _messages(db, [c.id for cid in cids for c in ctx.convs_by_customer.get(cid, [])], now - timedelta(days=90))

    rows: list[dict[str, Any]] = []
    for cid in cids:
        customer, conv = ctx.customers[cid], convs[cid]
        if any(normalize(t) == normalize(NO_CONTACT_TAG) for t in loads_list(customer.tags_json)):
            opted_out.add(cid)
            continue
        said = [m.text or "" for c in ctx.convs_by_customer.get(cid, []) for m in messages.get(c.id, []) if m.role == "customer"]
        if any(first_phrase(t, _STOP) for t in said):
            opted_out.add(cid)
            continue
        mine = orders.get(cid, [])
        found = _chat_reason(conv, messages.get(conv.id, []) if conv else [], mine, now) if conv else None
        if found is None or (cid, found[1]) in done:
            by_order = _order_reason(mine, now)
            if by_order is None or (cid, by_order[2]) in done:
                continue
            reason, order, key = by_order
        else:
            (reason, key), order = found, None
        products: list[str] = []
        if reason in ("waiting", "asked", "draft") and conv is not None:
            products = [str(i["name"]) for i in load_draft(conv).get("items") or [] if isinstance(i, dict) and i.get("name")]
            chat = [m.text or "" for m in messages.get(conv.id, []) if m.role == "customer"]
            if conv.page_pk not in knowledge:
                knowledge[conv.page_pk] = load_for_conversation(db, shop, conv)
            products += [p for p in asked_products(knowledge[conv.page_pk], chat) if p not in products]
        name = customer.display_name.strip()
        send = _send_state(db, shop, conv, now)
        # Answering a customer who is waiting is not a follow-up, so it is never held back.
        if send["allowed"] and reason != "waiting" and cid in capped:
            send = {"allowed": False, "why": CAPPED, "until": send["until"]}
        rows.append({
            "customer_id": cid, "name": name or _phone_of(ctx, cid) or f"Khách #{cid}", "phone": _phone_of(ctx, cid),
            "channel": conv.channel if conv else (order.channel if order else ""), "conversation_id": conv.id if conv else None,
            "reason": reason, "key": key, "asked": products[:3],
            "last_customer_message": next((t[:300] for t in reversed([m.text or "" for m in messages.get(conv.id, []) if m.role == "customer"]) if t), "") if conv else "",
            "last_customer_at": _iso(conv.last_customer_at) if conv else None,
            "order": {"id": order.id, "created_at": _iso(order.created_at), "items": _items(order), "total": order.total,
                      "outstanding": order.outstanding} if order else None,
            "suggested_text": _message(reason, name, products, order, shop.currency),
            "send": {**send, "capped": send["why"] == CAPPED},
        })
    # Chats that can still be answered come first, the one closing soonest on top.
    rows.sort(key=lambda r: (REASONS.index(r["reason"]) if r["reason"] == "waiting" else 1, not r["send"]["allowed"],
                             r["send"]["until"] or "9", REASONS.index(r["reason"]), r["customer_id"]))
    counts = {reason: sum(1 for r in rows if r["reason"] == reason) for reason in REASONS}
    return {"total": len(rows), "counts": counts, "sendable": sum(1 for r in rows if r["send"]["allowed"]),
            "no_contact_tag": NO_CONTACT_TAG, "followups": rows[:limit]}


def _chat_reason(conv: ShopConversation, messages: list[ShopMessage], orders: list[OrderRec],
                 now: datetime) -> tuple[str, str] | None:
    last = aware(conv.last_customer_at)
    age = now - last
    if conv.status == "closed" or age > ASK_LOOK_BACK:
        return None
    stamp = int(last.timestamp())
    answered = any(m.role == "owner" and aware(m.created_at) >= last for m in messages)
    if conv.status == "needs_human" and not answered:
        return "waiting", f"waiting:{conv.id}:{stamp}"
    if now - max(last, aware(conv.last_message_at)) < QUIET_AFTER:
        return None
    if any(o.status != "canceled" and now - o.created_at <= RECENT_BUYER for o in orders):
        return None
    recent = [m.text or "" for m in messages if m.role == "customer"][-3:]
    if any(first_phrase(t, _DECLINED) for t in recent):
        return None
    if load_draft(conv).get("items"):
        return "draft", f"draft:{conv.id}:{stamp}"
    return "asked", f"asked:{conv.id}:{stamp}"


def mark_done(db: Session, shop_id: int, customer_id: int, key: str) -> bool:
    """Record that this suggestion was handled. False when it already was (double click, second device)."""
    db.add(CrmFollowupDone(shop_id=shop_id, customer_id=customer_id, key=key))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return False
    return True


def unmark(db: Session, shop_id: int, customer_id: int, key: str) -> None:
    db.query(CrmFollowupDone).filter(CrmFollowupDone.shop_id == shop_id, CrmFollowupDone.customer_id == customer_id,
                                     CrmFollowupDone.key == key).delete(synchronize_session=False)
    db.commit()
