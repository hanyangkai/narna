"""Persistent workforce tasks with checkpoints. Commerce agents keep their existing runners."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..models import Shop
from .models import CommerceWorkforceTask
from .util import dumps, iso, loads


def open_task(db: Session, shop: Shop, *, agent_key: str, request: str) -> CommerceWorkforceTask:
    row = CommerceWorkforceTask(
        shop_id=shop.id, org_id=shop.org_id, agent_key=agent_key, request=request,
        status="running", checkpoint_json="{}", attempts=1,
    )
    db.add(row)
    db.flush()
    return row


def checkpoint(db: Session, row: CommerceWorkforceTask, step: str, detail: Any) -> None:
    state = loads(row.checkpoint_json, {})
    done = list(state.get("completed") or [])
    done.append({"step": step, "detail": detail})
    state["completed"] = done
    state["last_step"] = step
    row.checkpoint_json = dumps(state)
    db.flush()


def finish(db: Session, row: CommerceWorkforceTask, status: str, result: dict[str, Any], error: str = "") -> None:
    row.status = status
    row.result_json = dumps(result)
    row.last_error = error[:2000]
    row.finished_at = datetime.now(timezone.utc)
    db.flush()


def task_dict(row: CommerceWorkforceTask) -> dict[str, Any]:
    return {
        "id": row.id, "agent_key": row.agent_key, "request": row.request, "status": row.status,
        "checkpoint": loads(row.checkpoint_json, {}), "attempts": row.attempts,
        "result": loads(row.result_json, {}), "last_error": row.last_error,
        "created_at": iso(row.created_at), "finished_at": iso(row.finished_at),
    }


def list_tasks(db: Session, shop: Shop) -> list[dict[str, Any]]:
    rows = (db.query(CommerceWorkforceTask).filter(CommerceWorkforceTask.shop_id == shop.id)
            .order_by(CommerceWorkforceTask.id.desc()).limit(40).all())
    return [task_dict(r) for r in rows]


def retry_task(db: Session, shop: Shop, task_id: int) -> dict[str, Any]:
    row = db.get(CommerceWorkforceTask, task_id)
    if row is None or row.shop_id != shop.id:
        raise LookupError("task")
    if row.status not in ("failed", "blocked"):
        raise ValueError("not_retryable")
    from . import agents
    row.attempts = (row.attempts or 1) + 1
    row.status = "running"
    row.last_error = ""
    db.flush()
    result = agents.run_agent(db, shop, row.agent_key, row.request, task=row)
    return result
