"""TikTok Shop webhook parsing, idempotency and dispatch.

Payload envelope (Partner Center "Webhooks overview"):
`{"type": <int>, "tts_notification_id": str, "shop_id": str, "timestamp": int, "data": {...}}`.
The numeric `type` is only documented for some topics, so events are identified by a documented
numeric type *or* by the shape of `data`, never by the numeric type alone.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ....database import SessionLocal
from ...models import Shop
from .client import TikTokClient, get_client
from .connection import connection_for_tiktok_shop, mark_deauthorized
from .messaging import handle_inbound
from .models import CONNECTED, TikTokWebhookEvent
from .order_sync import sync_order_ids

logger = logging.getLogger("nana-shop.tiktok")

ORDER_STATUS_CHANGE = "ORDER_STATUS_CHANGE"
NEW_MESSAGE = "NEW_MESSAGE"
SELLER_DEAUTHORIZATION = "SELLER_DEAUTHORIZATION"
UPCOMING_AUTHORIZATION_EXPIRATION = "UPCOMING_AUTHORIZATION_EXPIRATION"

# Numeric `type` values printed on the topic pages: 1 order status, 6 deauthorization,
# 7 upcoming expiration, 14 new message. Everything else falls back to payload shape.
NUMERIC_TYPES = {
    1: ORDER_STATUS_CHANGE,
    6: SELLER_DEAUTHORIZATION,
    7: UPCOMING_AUTHORIZATION_EXPIRATION,
    14: NEW_MESSAGE,
}


@dataclass
class WebhookEvent:
    event_type: str
    notification_id: str = ""
    shop_id: str = ""
    timestamp: int = 0
    data: dict[str, Any] = field(default_factory=dict)
    numeric_type: int | None = None


def parse_event(raw_body: bytes) -> WebhookEvent:
    """Parse a *verified* webhook body. Raises ValueError for anything that is not a JSON object."""
    try:
        doc = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError("webhook body is not JSON") from e
    if not isinstance(doc, dict):
        raise ValueError("webhook body is not an object")
    data = doc.get("data") if isinstance(doc.get("data"), dict) else {}
    ntype = doc.get("type") if isinstance(doc.get("type"), int) and not isinstance(doc.get("type"), bool) else None
    event_type = str(doc.get("event_type") or "").upper() or NUMERIC_TYPES.get(ntype or -1, "")
    if not event_type:
        if "conversation_id" in data and "message_id" in data:
            event_type = NEW_MESSAGE
        elif "order_id" in data and "order_status" in data:
            event_type = ORDER_STATUS_CHANGE
        else:
            event_type = "UNKNOWN"
    return WebhookEvent(
        event_type=event_type, notification_id=str(doc.get("tts_notification_id") or ""),
        shop_id=str(doc.get("shop_id") or ""), timestamp=int(doc.get("timestamp") or 0), data=data,
        numeric_type=ntype,
    )


def record_event(db: Session, ev: WebhookEvent) -> TikTokWebhookEvent | None:
    """Insert the idempotency row. Returns None when this notification was already received."""
    row = TikTokWebhookEvent(notification_id=ev.notification_id or f"anon:{id(ev)}:{ev.timestamp}",
                             event_type=ev.event_type, external_shop_id=ev.shop_id)
    if not ev.notification_id:
        return row  # no id to dedupe on: process it (order sync and chat mids are idempotent anyway)
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return None
    return row


def process_event(db: Session, ev: WebhookEvent, client: TikTokClient | None = None,
                  now: datetime | None = None) -> dict[str, Any]:
    client = client or get_client()
    now = now or datetime.now(timezone.utc)
    conn = connection_for_tiktok_shop(db, ev.shop_id)
    if conn is None:
        logger.warning("tiktok webhook for unknown shop_id=%s type=%s", ev.shop_id, ev.event_type)
        return {"status": "ignored", "reason": "unknown_shop"}
    if ev.event_type == SELLER_DEAUTHORIZATION:
        mark_deauthorized(db, conn)
        return {"status": "processed", "action": "deauthorized"}
    if conn.status != CONNECTED:
        return {"status": "ignored", "reason": f"connection_{conn.status}"}
    shop = db.get(Shop, conn.shop_id)
    if shop is None:
        return {"status": "ignored", "reason": "shop_missing"}

    if ev.event_type == ORDER_STATUS_CHANGE:
        order_id = str(ev.data.get("order_id") or "")
        if not order_id:
            return {"status": "ignored", "reason": "no_order_id"}
        return {"status": "processed", **sync_order_ids(db, shop, conn, client, [order_id], now)}
    if ev.event_type == NEW_MESSAGE:
        return handle_inbound(db, shop, conn, client, ev.data, now)
    if ev.event_type == UPCOMING_AUTHORIZATION_EXPIRATION:
        try:
            conn.authorization_expires_at = int(ev.data.get("expiration_time"))
        except (TypeError, ValueError):
            pass
        db.commit()
        return {"status": "processed", "action": "reauthorization_reminder"}
    return {"status": "ignored", "reason": f"unhandled_event:{ev.event_type}"}


def run_event(ev: WebhookEvent, row_id: int | None) -> None:
    """Background entry point: own DB session, never raises (TikTok already got its 200)."""
    db = SessionLocal()
    try:
        try:
            result = process_event(db, ev)
            status, detail = ("processed" if result.get("status") not in ("ignored", "duplicate") else "ignored",
                              str(result.get("reason") or result.get("action") or result.get("status"))[:255])
        except Exception as e:  # noqa: BLE001
            logger.exception("tiktok webhook %s failed", ev.event_type)
            db.rollback()
            status, detail = "error", f"{type(e).__name__}: {e}"[:255]
        if row_id is not None:
            row = db.get(TikTokWebhookEvent, row_id)
            if row is not None:
                row.status, row.detail = status, detail
                db.commit()
    finally:
        db.close()
