"""Durable Ask runs and per-call idempotency locks."""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .ids import new_id

_LOCKS: dict[str, threading.Lock] = {}
_GUARD = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _lock_for(path: Path) -> threading.Lock:
    key = str(path)
    with _GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _LOCKS[key] = lock
        return lock


class RunStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "runs"
        self.locks = self.root / "locks"
        self.root.mkdir(parents=True, exist_ok=True)
        self.locks.mkdir(parents=True, exist_ok=True)

    def _path(self, run_id: str) -> Path:
        return self.root / f"{run_id}.json"

    def create(self, **fields: Any) -> dict[str, Any]:
        row = {
            "runId": new_id("run"),
            "status": "running",
            "sessionId": fields.get("sessionId"),
            "skillId": fields.get("skillId"),
            "projectId": fields.get("projectId"),
            "goal": fields.get("goal") or "",
            "parentRunId": fields.get("parentRunId"),
            "childRunIds": [],
            "messages": [],
            "toolTrace": [],
            "pendingApprovalId": None,
            "pendingCall": None,
            "inFlight": None,
            "answer": "",
            "owner": fields.get("owner"),
            "createdAt": _now(),
            "updatedAt": _now(),
        }
        self.save(row)
        return row

    def get(self, run_id: str) -> dict[str, Any] | None:
        path = self._path(run_id)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def list_runs(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for path in self.root.glob("run_*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(row, dict) and row.get("runId"):
                rows.append(row)
        return rows

    def save(self, row: dict[str, Any]) -> dict[str, Any]:
        row = dict(row)
        row["updatedAt"] = _now()
        path = self._path(str(row["runId"]))
        with _lock_for(path):
            write_text_atomic(path, json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return row

    def claim_call(self, run_id: str, call_id: str) -> bool:
        """Return True only for the first claim of this runId + callId."""
        path = self.locks / f"{run_id}_{call_id}.lock"
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return False
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(_now())
        return True

    def call_claimed(self, run_id: str, call_id: str) -> bool:
        return (self.locks / f"{run_id}_{call_id}.lock").exists()
