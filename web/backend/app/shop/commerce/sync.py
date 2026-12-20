"""Sync checkpoints, idempotent event keys, exponential backoff and a dead-letter queue.

Connector failures are recorded. They never silently overwrite catalog or order data.
"""

from __future__ import annotations

import hashlib
import time
from datetime import datetime, timezone
from typing import Any, Callable

from sqlalchemy.orm import Session

from ..models import Shop
from . import registry
from .models import CommerceDeadLetter, CommerceSyncState
from .sdk import ConnectorError, ConnectorUnavailable
from .util import dumps, iso, loads, utcnow

MAX_ATTEMPTS = 4
BASE_DELAY = 0.01  # seconds; tests stay fast. Production callers may wrap with a larger base.


def event_key(connector: str, payload: bytes | str) -> str:
    raw = payload if isinstance(payload, bytes) else payload.encode()
    return hashlib.sha256(connector.encode() + b":" + raw).hexdigest()[:40]


def backoff_seconds(attempt: int, base: float = BASE_DELAY) -> float:
    return min(base * (2 ** max(attempt - 1, 0)), 8.0)


def _state(db: Session, shop: Shop, connector: str, account_key: str = "") -> CommerceSyncState:
    row = (db.query(CommerceSyncState)
           .filter(CommerceSyncState.shop_id == shop.id, CommerceSyncState.connector == connector,
                   CommerceSyncState.account_key == account_key).first())
    if row is None:
        row = CommerceSyncState(shop_id=shop.id, connector=connector, account_key=account_key)
        db.add(row)
        db.flush()
    return row


def record_success(db: Session, shop: Shop, connector: str, cursor: str = "", account_key: str = "") -> CommerceSyncState:
    row = _state(db, shop, connector, account_key)
    now = utcnow()
    row.last_attempt_at = now
    row.last_success_at = now
    row.last_error = ""
    row.consecutive_failures = 0
    if cursor:
        row.cursor = cursor
    return row


def record_failure(db: Session, shop: Shop, connector: str, error: str, account_key: str = "",
                   event: str = "", payload: dict[str, Any] | None = None) -> CommerceSyncState:
    row = _state(db, shop, connector, account_key)
    row.last_attempt_at = utcnow()
    row.last_error = error[:2000]
    row.consecutive_failures = (row.consecutive_failures or 0) + 1
    if event:
        existing = (db.query(CommerceDeadLetter)
                    .filter(CommerceDeadLetter.shop_id == shop.id, CommerceDeadLetter.connector == connector,
                            CommerceDeadLetter.event_key == event).first())
        if existing is None:
            db.add(CommerceDeadLetter(shop_id=shop.id, connector=connector, event_key=event,
                                      payload_json=dumps(payload or {}), error=error[:2000], attempts=1))
        else:
            existing.attempts += 1
            existing.error = error[:2000]
    return row


def already_processed(db: Session, shop: Shop, connector: str, key: str) -> bool:
    row = (db.query(CommerceDeadLetter)
           .filter(CommerceDeadLetter.shop_id == shop.id, CommerceDeadLetter.connector == connector,
                   CommerceDeadLetter.event_key == key, CommerceDeadLetter.resolved.is_(True)).first())
    return row is not None


def run_with_retry(fn: Callable[[], Any], attempts: int = MAX_ATTEMPTS) -> Any:
    last: Exception | None = None
    for i in range(1, attempts + 1):
        try:
            return fn()
        except ConnectorError as exc:
            last = exc
            if not exc.retriable or i == attempts:
                raise
            time.sleep(backoff_seconds(i))
        except Exception as exc:  # noqa: BLE001 — normalize unexpected connector failures
            last = exc
            if i == attempts:
                raise ConnectorError(str(exc), "sync_failed", 502, retriable=False) from exc
            time.sleep(backoff_seconds(i))
    raise ConnectorError(str(last) if last else "sync_failed", "sync_failed", 502)


def sync_connector(db: Session, shop: Shop, connector_key: str, resource: str = "all") -> dict[str, Any]:
    connector = registry.get(connector_key)
    health = connector.health(db, shop)
    if health.status in ("pending", "unavailable"):
        record_failure(db, shop, connector_key, health.last_error or "pending")
        db.commit()
        raise ConnectorUnavailable(connector_key, "sync", health.last_error or "Kết nối chưa sẵn sàng.", "pending")
    if health.status == "not_connected":
        record_failure(db, shop, connector_key, "not_connected")
        db.commit()
        raise ConnectorUnavailable(connector_key, "sync", f"{connector.title} chưa kết nối.", "pending")
    try:
        result = run_with_retry(lambda: connector.sync(db, shop, resource))
    except (ConnectorError, ConnectorUnavailable) as exc:
        record_failure(db, shop, connector_key, str(exc), event=event_key(connector_key, str(exc)))
        db.commit()
        raise
    record_success(db, shop, connector_key)
    db.commit()
    return {"ok": True, "connector": connector_key, "result": result, "freshness": iso(utcnow())}


def health_dashboard(db: Session, shop: Shop) -> dict[str, Any]:
    items = []
    for c in registry.all_connectors():
        health = c.health(db, shop)
        state = (db.query(CommerceSyncState)
                 .filter(CommerceSyncState.shop_id == shop.id, CommerceSyncState.connector == c.key,
                         CommerceSyncState.account_key == "").first())
        items.append({
            "key": c.key, "title": c.title, "category": c.category,
            "implementation": c.describe().get("implementation"),
            "health": health.as_dict(),
            "checkpoint": {
                "cursor": state.cursor if state else "",
                "last_success_at": iso(state.last_success_at) if state else health.last_success_at,
                "last_attempt_at": iso(state.last_attempt_at) if state else None,
                "last_error": (state.last_error if state else "") or health.last_error,
                "consecutive_failures": state.consecutive_failures if state else 0,
                "quota": loads(state.quota_json, {}) if state else {},
            },
            "missing_credentials": health.missing_credentials,
            "capabilities": {k: v.as_dict() for k, v in c.capabilities().items()},
        })
    dlq = (db.query(CommerceDeadLetter)
           .filter(CommerceDeadLetter.shop_id == shop.id, CommerceDeadLetter.resolved.is_(False))
           .order_by(CommerceDeadLetter.id.desc()).limit(50).all())
    return {
        "connectors": items,
        "dead_letters": [{
            "id": r.id, "connector": r.connector, "event_key": r.event_key, "error": r.error,
            "attempts": r.attempts, "created_at": iso(r.created_at),
        } for r in dlq],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
