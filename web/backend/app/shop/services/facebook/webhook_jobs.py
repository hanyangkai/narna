"""Durable Facebook Page webhook queue.

Meta requires a fast HTTP 200. After signature verification we persist the payload,
ack immediately, then process AI replies in a background worker with retries and
idempotency (delivery_key + engine mid dedupe).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ....database import SessionLocal
from ...models import Shop, ShopFacebookWebhookEvent, ShopPage

log = logging.getLogger("nana-shop")

MAX_ATTEMPTS = 5
STALE_AFTER = timedelta(minutes=10)
_started = False
_lock = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def delivery_key_for(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def primary_page_id(payload: dict[str, Any]) -> str:
    for entry in payload.get("entry") or []:
        if isinstance(entry, dict) and entry.get("id"):
            return str(entry["id"])
    return ""


def process_webhook_payload(db: Session, payload: dict[str, Any], now: datetime | None = None) -> list[dict[str, Any]]:
    """Dispatch one verified Page webhook payload to Messenger / feed handlers."""
    from .graph import get_graph
    from .registry import WebhookContext, registry

    now = now or datetime.now(timezone.utc)
    results: list[dict[str, Any]] = []
    for entry in payload.get("entry") or []:
        page = db.query(ShopPage).filter(ShopPage.page_id == str(entry.get("id") or "")).first()
        if page is None:
            results.append({"status": "ignored", "reason": "unknown_page", "page_id": entry.get("id")})
            continue
        shop = db.get(Shop, page.shop_id)
        if shop is None:
            continue
        ctx = WebhookContext(db=db, shop=shop, page=page, graph=get_graph(), now=now)
        results.extend(registry.dispatch_entry(ctx, entry))
    return results


def enqueue(db: Session, body: bytes, payload: dict[str, Any]) -> ShopFacebookWebhookEvent | None:
    """Insert a queued row. Returns None when this delivery was already accepted."""
    key = delivery_key_for(body)
    row = ShopFacebookWebhookEvent(
        delivery_key=key,
        page_id=primary_page_id(payload),
        payload_json=json.dumps(payload, ensure_ascii=False),
        status="queued",
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return None
    db.refresh(row)
    return row


def process_row(db: Session, row_id: int) -> list[dict[str, Any]]:
    """Claim and process one webhook row. Safe to call from BackgroundTasks or the worker."""
    row = db.get(ShopFacebookWebhookEvent, row_id)
    if row is None:
        return []
    if row.status in ("processed", "ignored"):
        return []
    if row.status == "processing" and row.started_at is not None:
        started = row.started_at if row.started_at.tzinfo else row.started_at.replace(tzinfo=timezone.utc)
        if started > _now() - STALE_AFTER:
            return []
    row.status = "processing"
    row.attempts = (row.attempts or 0) + 1
    row.started_at = _now()
    db.commit()

    try:
        payload = json.loads(row.payload_json or "{}")
        if not isinstance(payload, dict):
            raise ValueError("payload is not an object")
        results = process_webhook_payload(db, payload)
        if not results:
            row.status = "ignored"
            row.detail = "empty"
        elif all(r.get("status") in ("ignored", "duplicate") for r in results):
            row.status = "ignored"
            row.detail = ",".join(str(r.get("status") or "?") for r in results)[:255]
        else:
            row.status = "processed"
            row.detail = ",".join(str(r.get("status") or "?") for r in results)[:255]
        row.finished_at = _now()
        db.commit()
        return results
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        row = db.get(ShopFacebookWebhookEvent, row_id)
        if row is not None:
            row.status = "error" if (row.attempts or 0) >= MAX_ATTEMPTS else "queued"
            row.detail = f"{type(exc).__name__}: {exc}"[:255]
            row.finished_at = _now() if row.status == "error" else None
            db.commit()
        log.exception("facebook webhook row %s failed", row_id)
        return [{"status": "error", "reason": "processing_failed"}]


def run_row(row_id: int) -> None:
    """Background entry: own DB session, never raises to the ASGI server."""
    db = SessionLocal()
    try:
        process_row(db, row_id)
    except Exception:  # noqa: BLE001
        log.exception("facebook webhook background row %s crashed", row_id)
    finally:
        db.close()


def _recover_stale(db: Session) -> None:
    cutoff = _now() - STALE_AFTER
    changed = False
    for row in db.query(ShopFacebookWebhookEvent).filter(ShopFacebookWebhookEvent.status == "processing").all():
        started = row.started_at
        if started is not None and started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        if started is None or started < cutoff:
            row.status = "queued"
            row.detail = "worker restarted before the webhook finished"
            changed = True
    if changed:
        db.commit()


def run_once() -> bool:
    db = SessionLocal()
    try:
        _recover_stale(db)
        row = (
            db.query(ShopFacebookWebhookEvent)
            .filter(ShopFacebookWebhookEvent.status == "queued")
            .order_by(ShopFacebookWebhookEvent.id.asc())
            .first()
        )
        if row is None:
            return False
        process_row(db, row.id)
        return True
    finally:
        db.close()


def _loop() -> None:
    while True:
        try:
            worked = run_once()
        except Exception:  # noqa: BLE001
            log.exception("facebook webhook worker tick failed")
            worked = False
        time.sleep(0.2 if worked else 1.0)


def start_worker() -> None:
    global _started
    if os.environ.get("NARNA_DISABLE_JOB_WORKER") == "1":
        return
    with _lock:
        if _started:
            return
        _started = True
        threading.Thread(target=_loop, name="narna-facebook-webhooks", daemon=True).start()
