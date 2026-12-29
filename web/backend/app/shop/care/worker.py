"""Background loop: plans follow-up steps and bulk messages once a minute, sends what is due every few seconds."""

from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timezone

from ...database import SessionLocal
from ..loyalty import points
from . import jobs, plan

log = logging.getLogger("nana-shop")
PLAN_EVERY_S = 60
_lock = threading.Lock()
_started = False


def plan_once(now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    db = SessionLocal()
    try:
        plan.enroll_due(db, now)
        plan.start_due_campaigns(db, now)
        points.sync_all(db)
    finally:
        db.close()


def send_once(now: datetime | None = None) -> int:
    db = SessionLocal()
    try:
        return jobs.run_due(db, now)
    finally:
        db.close()


def _loop() -> None:
    planned = 0.0
    while True:
        sent = 0
        try:
            if time.monotonic() - planned >= PLAN_EVERY_S or not planned:
                planned = time.monotonic()
                plan_once()
            sent = send_once()
        except Exception:  # noqa: BLE001
            log.exception("care worker tick failed")
        time.sleep(0.5 if sent else 5.0)


def start_worker() -> None:
    global _started
    if os.environ.get("NARNA_DISABLE_JOB_WORKER") == "1":
        return
    with _lock:
        if _started:
            return
        _started = True
        threading.Thread(target=_loop, name="narna-care", daemon=True).start()
