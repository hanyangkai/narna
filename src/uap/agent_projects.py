"""Business projects: a named goal, status, and linked conversation."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .ids import new_id

_PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_STATUSES = {"open", "active", "done"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class ProjectStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "projects"
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, project_id: str) -> Path:
        if not _PROJECT_ID_RE.fullmatch(str(project_id or "")):
            raise ValueError("invalid project id")
        return self.root / f"{project_id}.json"

    def list_projects(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for path in self.root.glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(row, dict) and row.get("projectId"):
                rows.append(row)
        rows.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
        return rows

    def get(self, project_id: str) -> dict[str, Any] | None:
        try:
            path = self._path(project_id)
        except ValueError:
            return None
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def create(
        self,
        *,
        name: str,
        goal: str = "",
        instructions: str = "",
        company_id: str | None = None,
    ) -> dict[str, Any]:
        cleaned = " ".join(str(name or "").split())[:80]
        if not cleaned:
            raise ValueError("name is required")
        row = {
            "projectId": new_id("proj"),
            "companyId": company_id,
            "name": cleaned,
            "goal": str(goal or "").strip()[:2000],
            "instructions": str(instructions or "").strip()[:4000],
            "status": "open",
            "ownerEmployeeId": None,
            "employeeIds": [],
            "knowledgeDocIds": [],
            "memory": [],
            "doneCriteria": [],
            "sessionId": None,
            "sessionIds": [],
            "scheduleJobIds": [],
            "createdAt": _now(),
            "updatedAt": _now(),
        }
        self._write(row)
        return row

    def update(
        self,
        project_id: str,
        *,
        name: str | None = None,
        goal: str | None = None,
        status: str | None = None,
        session_id: str | None = None,
        instructions: str | None = None,
        memory: list[Any] | None = None,
        knowledge_doc_ids: list[str] | None = None,
    ) -> dict[str, Any] | None:
        row = self.get(project_id)
        if not row:
            return None
        if name is not None:
            cleaned = " ".join(str(name).split())[:80]
            if not cleaned:
                raise ValueError("name is required")
            row["name"] = cleaned
        if goal is not None:
            row["goal"] = str(goal).strip()[:2000]
        if status is not None:
            if status not in _STATUSES:
                raise ValueError("status must be open, active, or done")
            row["status"] = status
        if session_id is not None:
            row["sessionId"] = session_id or None
            sessions = [str(item) for item in (row.get("sessionIds") or []) if str(item).strip()]
            if session_id and session_id not in sessions:
                sessions.append(session_id)
            row["sessionIds"] = sessions
        if instructions is not None:
            row["instructions"] = str(instructions).strip()[:4000]
        if memory is not None:
            row["memory"] = memory
        if knowledge_doc_ids is not None:
            row["knowledgeDocIds"] = [str(item) for item in knowledge_doc_ids if str(item).strip()]
        row["updatedAt"] = _now()
        self._write(row)
        return row

    def _write(self, row: dict[str, Any]) -> None:
        write_text_atomic(self._path(str(row["projectId"])),
            json.dumps(row, indent=2) + "\n", encoding="utf-8"
        )
