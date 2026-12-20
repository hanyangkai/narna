"""Durable commerce jobs executed by a server worker.

A queued job stays in the database if the browser closes. The worker claims one
job at a time and records the result or the error.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from ...database import SessionLocal
from ..models import Shop
from .models import CommerceJob
from .util import dumps, iso, loads

log = logging.getLogger("nana-shop")

KINDS = {"sync", "agent", "north_star"}
STALE_AFTER = timedelta(minutes=15)
_started = False
_lock = threading.Lock()


def job_dict(row: CommerceJob) -> dict[str, Any]:
    return {
        "id": row.id,
        "kind": row.kind,
        "status": row.status,
        "attempts": row.attempts,
        "payload": loads(row.payload_json, {}),
        "result": loads(row.result_json, {}),
        "last_error": row.last_error,
        "created_at": iso(row.created_at),
        "started_at": iso(row.started_at) if row.started_at else None,
        "finished_at": iso(row.finished_at) if row.finished_at else None,
    }


def enqueue(db: Session, shop: Shop, kind: str, payload: dict[str, Any]) -> CommerceJob:
    if kind not in KINDS:
        raise ValueError("unknown job")
    row = CommerceJob(
        shop_id=shop.id,
        org_id=shop.org_id,
        kind=kind,
        payload_json=dumps(payload),
        status="queued",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def list_jobs(db: Session, shop: Shop) -> list[dict[str, Any]]:
    rows = (
        db.query(CommerceJob)
        .filter(CommerceJob.shop_id == shop.id)
        .order_by(CommerceJob.id.desc())
        .limit(40)
        .all()
    )
    return [job_dict(row) for row in rows]


def get_job(db: Session, shop: Shop, job_id: int) -> CommerceJob | None:
    row = db.get(CommerceJob, job_id)
    if row is None or row.shop_id != shop.id:
        return None
    return row


def _recover_stale(db: Session) -> None:
    cutoff = datetime.now(timezone.utc) - STALE_AFTER
    rows = db.query(CommerceJob).filter(CommerceJob.status == "running").all()
    changed = False
    for row in rows:
        started = row.started_at
        if started is not None and started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        if started is None or started < cutoff:
            row.status = "queued"
            row.last_error = "worker restarted before the job finished"
            changed = True
    if changed:
        db.commit()


def _execute(db: Session, row: CommerceJob) -> None:
    from . import agents, northstar, sync

    shop = db.get(Shop, row.shop_id)
    if shop is None:
        raise LookupError("shop")
    payload = loads(row.payload_json, {})
    if row.kind == "sync":
        result = sync.sync_connector(db, shop, str(payload.get("connector") or ""), str(payload.get("resource") or "all"))
    elif row.kind == "agent":
        result = agents.run_agent(db, shop, str(payload.get("agent_key") or ""), str(payload.get("command") or ""))
    elif row.kind == "north_star":
        result = northstar.run(db, shop, str(payload.get("brief") or ""))
    else:
        raise ValueError("unknown job")
    row.result_json = dumps(result if isinstance(result, dict) else {"result": result})
    row.status = "done"
    row.last_error = ""
    row.finished_at = datetime.now(timezone.utc)
    db.commit()


def run_once() -> bool:
    """Claim and run one queued job. Returns True when a job was claimed."""
    db = SessionLocal()
    try:
        _recover_stale(db)
        row = (
            db.query(CommerceJob)
            .filter(CommerceJob.status == "queued")
            .order_by(CommerceJob.id.asc())
            .first()
        )
        if row is None:
            return False
        row.status = "running"
        row.attempts = (row.attempts or 0) + 1
        row.started_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row)
        try:
            _execute(db, row)
        except Exception as exc:  # job failure must stay on the row
            db.rollback()
            row = db.get(CommerceJob, row.id)
            if row is not None:
                row.status = "failed"
                row.last_error = str(exc)[:2000]
                row.finished_at = datetime.now(timezone.utc)
                db.commit()
            log.warning("commerce job %s failed: %s", getattr(row, "id", "?"), exc)
        return True
    finally:
        db.close()


def _loop() -> None:
    while True:
        try:
            worked = run_once()
        except Exception:
            log.exception("commerce job worker tick failed")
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
        threading.Thread(target=_loop, name="narna-commerce-jobs", daemon=True).start()
