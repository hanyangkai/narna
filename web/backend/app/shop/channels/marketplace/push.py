"""Verified push/webhook intake shared by all marketplaces.

Flow: adapter verifies the platform signature -> body hash is recorded once (idempotency) -> the platform
gets its ack immediately -> events are processed in a background task with a fresh DB session.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any, Mapping

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ....database import SessionLocal
from ...models import Shop
from . import chat as chat_service
from . import service
from .base import MarketplaceAdapter, MarketplaceError, WebhookEvent
from .models import ShopMpAccount, ShopMpEvent
from .registry import get_adapter

logger = logging.getLogger("nana-shop")


def accept_push(db: Session, adapter: MarketplaceAdapter, *, url: str, headers: Mapping[str, str],
                body: bytes) -> tuple[bool, str]:
    """Verify + dedupe. Returns (process_now, event_key). Raises MarketplaceError(401/403/503) on bad pushes."""
    sig_ok = adapter.verify_webhook(url=url, headers=headers, body=body)
    if not sig_ok:
        raise MarketplaceError("invalid push signature", "bad_signature", 403)
    key = hashlib.sha256(body).hexdigest()
    row = db.query(ShopMpEvent).filter(ShopMpEvent.channel == adapter.channel, ShopMpEvent.event_key == key).first()
    if row is not None:
        return row.result != "processed", key
    db.add(ShopMpEvent(channel=adapter.channel, event_key=key, result="received"))
    try:
        db.commit()
    except IntegrityError:  # concurrent duplicate delivery
        db.rollback()
        return False, key
    return True, key


def process_push(channel: str, body: bytes, event_key: str) -> list[dict[str, Any]]:
    """Background task entry point (own session, never raises)."""
    db = SessionLocal()
    try:
        adapter = get_adapter(channel)
        events = adapter.parse_webhook(body)
        results = process_events(db, adapter, events)
        row = db.query(ShopMpEvent).filter(ShopMpEvent.channel == channel, ShopMpEvent.event_key == event_key).first()
        if row is not None:
            row.kind = ",".join(sorted({e.kind for e in events}))[:32]
            row.result = "error" if any(r.get("status") == "error" for r in results) else "processed"
            db.commit()
        return results
    except Exception:  # noqa: BLE001 - background task must not crash the worker
        logger.exception("marketplace push processing failed (%s)", channel)
        db.rollback()
        return [{"status": "error", "reason": "exception"}]
    finally:
        db.close()


def _account(db: Session, channel: str, external_shop_id: str) -> ShopMpAccount | None:
    return db.query(ShopMpAccount).filter(
        ShopMpAccount.channel == channel, ShopMpAccount.external_shop_id == str(external_shop_id)).first()


def process_events(db: Session, adapter: MarketplaceAdapter, events: list[WebhookEvent]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for ev in events:
        if ev.kind == "ignored":
            out.append({"status": "ignored", "reason": ev.payload.get("reason", "unhandled_event")})
            continue
        acc = _account(db, adapter.channel, ev.external_shop_id)
        if acc is None:
            out.append({"status": "ignored", "reason": "unknown_shop", "shop": ev.external_shop_id})
            continue
        try:
            out.append(_apply(db, adapter, acc, ev))
        except MarketplaceError as e:
            db.rollback()
            acc = db.get(ShopMpAccount, acc.id)
            if acc is not None:
                acc.last_error = f"{ev.kind}: {e}"[:500]
                db.commit()
            out.append({"status": "error", "kind": ev.kind, "code": e.code})
    return out


def _apply(db: Session, adapter: MarketplaceAdapter, acc: ShopMpAccount, ev: WebhookEvent) -> dict[str, Any]:
    if ev.kind == "authorization_revoked":
        service.disconnect(db, acc)
        return {"status": "ok", "kind": ev.kind}
    if ev.kind == "authorization_expiring":
        service.set_meta(acc, expiring=True)
        db.commit()
        return {"status": "ok", "kind": ev.kind}
    if ev.kind == "order":
        counts = service.sync_orders_by_id(db, acc, adapter, [ev.external_id])
        return {"status": "ok", "kind": ev.kind, "order": ev.external_id, **counts}
    if ev.kind in ("chat_message", "chat_session"):
        cap = adapter.capabilities().get("chat")
        if cap is None or not cap.enabled:
            return {"status": "ignored", "reason": "chat_disabled"}
        s = chat_service.upsert_session(db, acc, ev.payload["session"])
        res: dict[str, Any] = {"status": "ok", "kind": ev.kind}
        msg = ev.payload.get("message")
        if msg is not None:
            _, new = chat_service.ingest_message(db, s, msg)
            if new and msg.from_buyer:
                s.unread = (s.unread or 0) + 1
                shop = db.get(Shop, acc.shop_id)
                try:
                    chat_service.make_draft(db, shop, s, adapter.display_name)
                    res["drafted"] = True
                except MarketplaceError as e:
                    res["drafted"] = False
                    res["draft_error"] = e.code
        db.commit()
        return res
    return {"status": "ignored", "reason": "unhandled_event"}
