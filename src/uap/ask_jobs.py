"""Durable background Ask jobs with poll and cancel."""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .atomic_file import write_text_atomic
from .ids import new_id

_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class AskJobStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "ask-jobs"
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _path(self, job_id: str) -> Path:
        if not _JOB_ID_RE.fullmatch(str(job_id or "")):
            raise ValueError("invalid ask job id")
        return self.root / f"{job_id}.json"

    def _write(self, row: dict[str, Any]) -> None:
        row["updatedAt"] = _now()
        path = self._path(str(row["jobId"]))
        write_text_atomic(path, json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def get(self, job_id: str) -> dict[str, Any] | None:
        try:
            path = self._path(job_id)
        except ValueError:
            return None
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None

    def list_jobs(self, *, limit: int = 30) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for path in self.root.glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(row, dict) and row.get("jobId"):
                rows.append(row)
        rows.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
        return rows[: max(1, min(int(limit or 30), 100))]

    def create(self, *, message: str, session_id: str | None = None, owner: str | None = None) -> dict[str, Any]:
        text = str(message or "").strip()
        if not text:
            raise ValueError("message is required")
        row = {
            "jobId": new_id("askjob"),
            "message": text[:8000],
            "sessionId": session_id,
            "owner": owner,
            "status": "queued",
            "cancelRequested": False,
            "result": None,
            "error": None,
            "createdAt": _now(),
            "updatedAt": _now(),
        }
        self._write(row)
        return row

    def cancel(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.get(job_id)
            if not row:
                return None
            if row.get("status") in {"done", "error", "cancelled"}:
                return row
            row["cancelRequested"] = True
            if row.get("status") == "queued":
                row["status"] = "cancelled"
            self._write(row)
            return row

    def start(self, job_id: str, runner: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
        def _run() -> None:
            with self._lock:
                row = self.get(job_id)
                if not row or row.get("status") != "queued":
                    return
                if row.get("cancelRequested"):
                    row["status"] = "cancelled"
                    self._write(row)
                    return
                row["status"] = "running"
                self._write(row)
            try:
                current = self.get(job_id) or {}
                if current.get("cancelRequested"):
                    current["status"] = "cancelled"
                    self._write(current)
                    return
                result = runner(current)
                current = self.get(job_id) or current
                if current.get("cancelRequested"):
                    current["status"] = "cancelled"
                    current["result"] = result
                else:
                    current["status"] = "done"
                    current["result"] = result
                    current["sessionId"] = result.get("sessionId") or current.get("sessionId")
                self._write(current)
            except Exception as exc:
                current = self.get(job_id) or {"jobId": job_id}
                current["status"] = "error"
                current["error"] = str(exc)
                self._write(current)

        threading.Thread(target=_run, name=f"ask-job-{job_id}", daemon=True).start()
