"""Answer a slow request without the connection being cut.

The proxy drops a silent connection after 60 seconds and the iPhone app after 30, while a slow model may still be
writing. A quick result goes out as a normal reply with its own status code. A slow one starts early as 200 with
blank space, which JSON allows before the value, and the JSON follows when it is ready.
"""

from __future__ import annotations

import json
import queue
import threading
from collections.abc import Callable
from typing import Any

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse

QUICK_SECONDS = 15.0
BEAT_SECONDS = 10.0


def _failure(error: HTTPException) -> dict[str, Any]:
    detail = error.detail
    if isinstance(detail, dict):
        detail = detail.get("message") or detail.get("error") or "request failed"
    # The status line is already sent as 200. Older apps show only "answer", so the reason goes there too.
    return {"ok": False, "status": error.status_code, "error": str(detail), "detail": str(detail), "answer": str(detail)}


def patient_reply(work: Callable[[], dict[str, Any]], explain: Callable[[Exception], HTTPException]) -> Any:
    """Run work in a thread. Return its result, raise its error, or stream both when it is slow."""
    done: queue.Queue[tuple[dict[str, Any] | None, HTTPException | None]] = queue.Queue()

    def _run() -> None:
        try:
            done.put((work(), None))
        except HTTPException as exc:
            done.put((None, exc))
        except Exception as exc:  # noqa: BLE001 - the caller gets the reason
            done.put((None, explain(exc)))

    threading.Thread(target=_run, name="patient-reply", daemon=True).start()
    try:
        result, error = done.get(timeout=QUICK_SECONDS)
    except queue.Empty:
        pass
    else:
        if error:
            raise error
        return result

    def _slow():
        yield " "
        while True:
            try:
                result, error = done.get(timeout=BEAT_SECONDS)
            except queue.Empty:
                yield " "
                continue
            try:
                yield json.dumps(_failure(error) if error else jsonable_encoder(result), ensure_ascii=False)
            except (TypeError, ValueError):
                yield json.dumps(_failure(HTTPException(500, "The answer could not be sent.")))
            return

    return StreamingResponse(
        _slow(), media_type="application/json", headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"}
    )
