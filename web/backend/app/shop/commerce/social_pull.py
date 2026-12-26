"""Pull recent social history through the official channel clients.

Messages are stored for the inbox. A history pull does not send a reply.
Threads keeps its existing reply poll, which is the channel's own sync path.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..engine import add_message, get_or_create_conversation
from ..models import Shop, ShopMessage
from ..channels import registry as channel_registry


def _store(db: Session, shop: Shop, ref: Any, channel: str, psid: str, name: str, text: str,
           mid: str | None, role: str) -> str:
    if not psid:
        return "ignored"
    body = (text or "").strip() or "[Khách gửi tệp đính kèm]"
    if mid and db.query(ShopMessage.id).filter(ShopMessage.mid == mid).first():
        return "duplicate"
    conv = get_or_create_conversation(db, shop, ref.page, psid, channel, name,
                                      "" if ref.page else ref.external_id)
    add_message(db, conv, role, body, mid=mid, meta={"source": "history_pull"},
                now=datetime.now(timezone.utc))
    if role == "customer":
        conv.last_customer_at = datetime.now(timezone.utc)
    return "stored"


def _meta_messages(db: Session, shop: Shop, ref: Any, channel: str, account_id: str,
                   conversations: list[dict[str, Any]], prefix: str) -> dict[str, int]:
    stored = duplicate = 0
    for conv in conversations:
        participants = ((conv.get("participants") or {}).get("data") or [])
        customer = next((p for p in participants if str(p.get("id") or "") != str(account_id)), None)
        messages = ((conv.get("messages") or {}).get("data") or [])
        # Graph returns newest first. Store oldest first so the thread reads in order.
        for msg in reversed(list(messages)):
            sender = str((msg.get("from") or {}).get("id") or "")
            text = str(msg.get("message") or "")
            raw_id = str(msg.get("id") or "")
            mid = f"{prefix}{raw_id}" if raw_id else None
            if sender and sender == str(account_id):
                psid = str((customer or {}).get("id") or "")
                result = _store(db, shop, ref, channel, psid, "", text, mid, "owner")
            else:
                psid = sender or str((customer or {}).get("id") or "")
                name = str((msg.get("from") or {}).get("name") or (customer or {}).get("name") or "")
                result = _store(db, shop, ref, channel, psid, name, text, mid, "customer")
            if result == "stored":
                stored += 1
            elif result == "duplicate":
                duplicate += 1
    return {"stored": stored, "duplicate": duplicate, "conversations": len(conversations)}


def pull_facebook(db: Session, shop: Shop) -> dict[str, Any]:
    from ..services.facebook.graph import get_graph

    adapter = channel_registry.get("facebook")
    graph = get_graph()
    totals = {"stored": 0, "duplicate": 0, "conversations": 0, "accounts": 0}
    for ref in adapter.accounts(db, shop.id):
        totals["accounts"] += 1
        rows = graph.list_conversations(ref.token, ref.external_id, "messenger")
        part = _meta_messages(db, shop, ref, adapter.conversation_channel, ref.external_id, rows, "")
        for key in ("stored", "duplicate", "conversations"):
            totals[key] += part[key]
    db.commit()
    return totals


def pull_instagram(db: Session, shop: Shop) -> dict[str, Any]:
    from ..channels.instagram import get_ig_client

    adapter = channel_registry.get("instagram")
    client = get_ig_client()
    totals = {"stored": 0, "duplicate": 0, "conversations": 0, "accounts": 0}
    for ref in adapter.accounts(db, shop.id):
        totals["accounts"] += 1
        page_id = ref.page.page_id if ref.page is not None else ref.external_id
        rows = client.list_conversations(ref.token, page_id)
        part = _meta_messages(db, shop, ref, adapter.conversation_channel, ref.external_id, rows, "ig:")
        for key in ("stored", "duplicate", "conversations"):
            totals[key] += part[key]
    db.commit()
    return totals


def pull_zalo(db: Session, shop: Shop) -> dict[str, Any]:
    from ..channels.zalo import get_zalo_client

    adapter = channel_registry.get("zalo")
    client = get_zalo_client()
    totals = {"stored": 0, "duplicate": 0, "conversations": 0, "accounts": 0, "limit": 10}
    for ref in adapter.accounts(db, shop.id):
        totals["accounts"] += 1
        recent = adapter._call_with_token(ref, lambda tok: client.list_recent_chats(tok, 0, 10))
        user_ids: list[str] = []
        for item in recent:
            src = int(item.get("src") or 0)
            uid = str(item.get("from_id") if src == 1 else item.get("to_id") or "")
            if uid and uid not in user_ids:
                user_ids.append(uid)
        totals["conversations"] += len(user_ids)
        for uid in user_ids:
            rows = adapter._call_with_token(ref, lambda tok, user=uid: client.list_conversation(tok, user, 0, 10))
            for item in reversed(list(rows)):
                src = int(item.get("src") or 0)
                text = str(item.get("message") or "")
                raw_id = str(item.get("message_id") or "")
                mid = f"zalo:{raw_id}" if raw_id else None
                name = str(item.get("from_display_name") or "") if src == 1 else ""
                role = "customer" if src == 1 else "owner"
                result = _store(db, shop, ref, adapter.conversation_channel, uid, name, text, mid, role)
                if result == "stored":
                    totals["stored"] += 1
                elif result == "duplicate":
                    totals["duplicate"] += 1
    db.commit()
    return totals


def pull_threads(db: Session, shop: Shop) -> dict[str, Any]:
    from ..channels import threads

    results = threads.sync_replies(db, shop)
    return {"accounts": len(channel_registry.get("threads").accounts(db, shop.id)),
            "events": len(results), "results": results}


def pull_social(db: Session, shop: Shop, key: str) -> dict[str, Any]:
    if key == "facebook":
        detail = pull_facebook(db, shop)
    elif key == "instagram":
        detail = pull_instagram(db, shop)
    elif key == "zalo":
        detail = pull_zalo(db, shop)
    elif key == "threads":
        detail = pull_threads(db, shop)
    else:
        return {"ok": True, "connector": key, "pulled": False, "mode": "webhook",
                "note": "Kênh này chưa có đường kéo lịch sử qua API chính thức trong bản này."}
    return {"ok": True, "connector": key, "pulled": True, "mode": "official_api",
            "replied": key == "threads", "result": detail}
