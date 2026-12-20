"""Unified inbox, listening signals and customer intelligence.

Identity is resolved only with existing CRM evidence (phone or same-channel handle).
Two social accounts are never merged just because the display names look similar.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..models import Shop, ShopComment, ShopConversation, ShopMessage, ShopOrder
from ..textutil import normalize
from .canonical import backfill_legacy_interactions, index_records
from .util import iso, loads

INTENT_RULES = (
    ("purchase", ("mua", "dat", "chot", "lay", "order", "gia bao nhieu")),
    ("complaint", ("loi", "hong", "tre", "khong nhan", "that vong", "kem")),
    ("faq", ("ship", "giao", "doi tra", "bao hanh", "size")),
    ("lead", ("tu van", "inbox", "quan tam")),
)

SENTIMENT_NEG = ("te", "kem", "gian", "that vong", "lua", "hong")
SENTIMENT_POS = ("tot", "dep", "ok", "cam on", "thich", "ung")


def classify_text(text: str) -> dict[str, str]:
    n = normalize(text)
    intent = "other"
    for name, keys in INTENT_RULES:
        if any(k in n for k in keys):
            intent = name
            break
    sentiment = "neutral"
    if any(k in n for k in SENTIMENT_NEG):
        sentiment = "negative"
    elif any(k in n for k in SENTIMENT_POS):
        sentiment = "positive"
    priority = "high" if intent in ("complaint", "purchase") or sentiment == "negative" else "normal"
    return {"intent": intent, "sentiment": sentiment, "priority": priority}


def unified_inbox(db: Session, shop: Shop) -> dict[str, Any]:
    backfill_legacy_interactions(db, shop)
    canonical = index_records(db, shop, "interaction")
    convs = (db.query(ShopConversation)
             .filter(ShopConversation.shop_id == shop.id, ShopConversation.channel != "playground")
             .order_by(ShopConversation.last_message_at.desc()).limit(100).all())
    items = []
    unanswered = 0
    for c in convs:
        last = (db.query(ShopMessage).filter(ShopMessage.conversation_id == c.id)
                .order_by(ShopMessage.id.desc()).first())
        text = last.text if last else ""
        record = canonical.get((c.channel or "messenger", f"conv-{c.id}"))
        fields = loads(record.fields_json, {}) if record is not None else {}
        preview = fields.get("preview") if fields.get("preview") else text
        status = fields.get("status") or c.status
        labels = classify_text(preview)
        waiting = status in ("open", "needs_human") and (last is None or last.role == "customer")
        if waiting:
            unanswered += 1
        items.append({
            "id": c.id, "kind": "conversation", "platform": c.channel, "customer": fields.get("customer") or c.customer_name or c.psid,
            "preview": preview, "status": status, "assigned_human": status == "needs_human",
            "assigned_agent": None if c.bot_paused else "customer_support",
            "bot_paused": c.bot_paused, **labels, "last_message_at": iso(c.last_message_at),
            "canonical_id": None if record is None else record.id,
        })
    comments = (db.query(ShopComment).filter(ShopComment.shop_id == shop.id)
                .order_by(ShopComment.id.desc()).limit(50).all())
    comment_items = []
    for cm in comments:
        record = canonical.get(("facebook", f"comment-{cm.id}"))
        fields = loads(record.fields_json, {}) if record is not None else {}
        labels = classify_text(fields.get("preview") or cm.message)
        comment_items.append({
            "id": cm.id, "kind": "comment", "platform": "facebook",
            "customer": fields.get("customer") or cm.from_name,
            "preview": fields.get("preview") or cm.message,
            "status": fields.get("status") or cm.status, **labels, "created_at": iso(cm.created_at),
            "canonical_id": None if record is None else record.id,
        })
    marketplace_chats = _marketplace_chats(db, shop)
    return {
        "conversations": items, "comments": comment_items, "marketplace_chats": marketplace_chats,
        "unanswered": unanswered,
        "limitations": [
            "Shopee không cho bên thứ ba đọc chat người mua.",
            "Threads không có tin nhắn trực tiếp.",
            "Nền tảng đang pending không xuất hiện như đã kết nối.",
        ],
    }


def _marketplace_chats(db: Session, shop: Shop) -> list[dict[str, Any]]:
    try:
        from ..channels.marketplace.models import ShopMpChatSession
    except Exception:
        return []
    rows = (db.query(ShopMpChatSession).filter(ShopMpChatSession.shop_id == shop.id)
            .order_by(ShopMpChatSession.id.desc()).limit(50).all())
    return [{"id": r.id, "kind": "marketplace_chat", "platform": r.channel, "customer": r.title or r.buyer_id,
             "preview": r.draft_text, "status": "needs_human" if r.needs_human else "open",
             "unread": r.unread} for r in rows]


def listening(db: Session, shop: Shop) -> dict[str, Any]:
    inbox = unified_inbox(db, shop)
    comments = inbox["comments"]
    intents: dict[str, int] = {}
    sentiments: dict[str, int] = {}
    faqs, leads, complaints = [], [], []
    for row in comments + inbox["conversations"]:
        intents[row["intent"]] = intents.get(row["intent"], 0) + 1
        sentiments[row["sentiment"]] = sentiments.get(row["sentiment"], 0) + 1
        if row["intent"] == "faq":
            faqs.append(row)
        if row["intent"] in ("lead", "purchase"):
            leads.append(row)
        if row["intent"] == "complaint" or row["sentiment"] == "negative":
            complaints.append(row)
    return {
        "source": "authorized_connected_channels",
        "brand_monitoring_public_web": {"status": "unavailable",
                                        "reason": "Chưa có nguồn lắng nghe công khai được ủy quyền."},
        "intents": intents, "sentiments": sentiments,
        "faqs": faqs[:20], "leads": leads[:20], "complaints": complaints[:20],
    }


def customer_profiles(db: Session, shop: Shop) -> dict[str, Any]:
    from ..crm.identity import sync_shop
    from ..crm.models import CrmCustomer, CrmIdentity
    sync_shop(db, shop.id)
    customers = db.query(CrmCustomer).filter(CrmCustomer.shop_id == shop.id).all()
    identities = db.query(CrmIdentity).filter(CrmIdentity.shop_id == shop.id).all()
    by_c: dict[int, list] = {}
    for i in identities:
        by_c.setdefault(i.customer_id, []).append({"kind": i.kind, "channel": i.channel, "value": i.value})
    orders = db.query(ShopOrder).filter(ShopOrder.shop_id == shop.id, ShopOrder.source != "playground").all()
    profiles = []
    for c in customers:
        ids = by_c.get(c.id, [])
        phones = {i["value"] for i in ids if i["kind"] == "phone"}
        related = [o for o in orders if o.phone and o.phone in phones]
        revenue = sum(o.total_amount for o in related if o.status != "canceled")
        profiles.append({
            "id": c.id, "name": c.display_name, "identities": ids,
            "orders": len(related), "lifetime_value": revenue if related else None,
            "lifetime_value_note": None if related else "Chưa khớp được đơn bằng số điện thoại.",
            "match_policy": "Chỉ gộp khi trùng SĐT hoặc cùng handle trên cùng kênh.",
        })
    return {"customers": profiles, "count": len(profiles)}
