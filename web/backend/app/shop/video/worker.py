"""One background thread renders one video at a time."""

from __future__ import annotations

import logging
import os
import threading
import time

from ...database import SessionLocal
from . import service

logger = logging.getLogger("nana-shop")
_lock = threading.Lock()
_started = False


def run_once() -> bool:
    db = SessionLocal()
    try:
        edit = service.claim_next(db)
        if edit is None:
            return False
        service.run_edit(db, edit)
        return True
    finally:
        db.close()


def _with_db(fn) -> None:  # noqa: ANN001
    db = SessionLocal()
    try:
        fn(db)
    finally:
        db.close()


def _loop() -> None:
    next_cleanup = 0.0
    recovered = False
    while True:
        worked = False
        try:
            if not recovered:
                _with_db(service.requeue_interrupted)
                recovered = True
            if time.time() >= next_cleanup:
                next_cleanup = time.time() + 3600
                _with_db(service.cleanup)
            worked = run_once()
        except Exception:  # noqa: BLE001
            logger.exception("video worker")
            time.sleep(5)
        time.sleep(0.2 if worked else 2.0)


def start_worker() -> None:
    global _started
    if os.environ.get("NARNA_DISABLE_JOB_WORKER") == "1":
        return
    with _lock:
        if _started:
            return
        _started = True
        threading.Thread(target=_loop, name="narna-shop-video", daemon=True).start()
