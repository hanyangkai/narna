"""Business tasks linked to projects and conversations."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .ids import new_id

_TASK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_STATUSES = {"open", "active", "done", "blocked"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _clean_criteria(items: list[str] | None) -> list[str]:
    """Keep up to three short checks that say when the task is done."""
    rows = [" ".join(str(item).split())[:240] for item in (items or [])]
    return [item for item in rows if item][:3]


class TaskStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "tasks"
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, task_id: str) -> Path:
        if not _TASK_ID_RE.fullmatch(str(task_id or "")):
            raise ValueError("invalid task id")
        return self.root / f"{task_id}.json"

    def _write(self, row: dict[str, Any]) -> None:
        row["updatedAt"] = _now()
        write_text_atomic(self._path(str(row["taskId"])),
            json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    def list_tasks(
        self,
        *,
        project_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for path in self.root.glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(row, dict) or not row.get("taskId"):
                continue
            if project_id and row.get("projectId") != project_id:
                continue
            if status and row.get("status") != status:
                continue
            rows.append(row)
        rows.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
        return rows

    def get(self, task_id: str) -> dict[str, Any] | None:
        try:
            path = self._path(task_id)
        except ValueError:
            return None
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def create(
        self,
        *,
        title: str,
        detail: str = "",
        project_id: str | None = None,
        session_id: str | None = None,
        assignee: str | None = None,
        depends_on: list[str] | None = None,
        done_criteria: list[str] | None = None,
    ) -> dict[str, Any]:
        cleaned = " ".join(str(title or "").split())[:160]
        if not cleaned:
            raise ValueError("title is required")
        row = {
            "taskId": new_id("task"),
            "title": cleaned,
            "detail": str(detail or "").strip()[:4000],
            "status": "open",
            "projectId": project_id or None,
            "sessionId": session_id or None,
            "assignee": (str(assignee).strip()[:80] if assignee else None),
            "priority": "normal",
            "dueAt": None,
            "dependsOn": [str(item) for item in (depends_on or []) if str(item).strip()][:12],
            "doneCriteria": _clean_criteria(done_criteria),
            "comments": [],
            "attachments": [],
            "createdAt": _now(),
            "updatedAt": _now(),
        }
        self._write(row)
        return row

    def update(
        self,
        task_id: str,
        *,
        title: str | None = None,
        detail: str | None = None,
        status: str | None = None,
        project_id: str | None = None,
        session_id: str | None = None,
        assignee: str | None = None,
        priority: str | None = None,
        due_at: str | None = None,
        depends_on: list[str] | None = None,
        done_criteria: list[str] | None = None,
    ) -> dict[str, Any] | None:
        row = self.get(task_id)
        if not row:
            return None
        if title is not None:
            cleaned = " ".join(str(title).split())[:160]
            if not cleaned:
                raise ValueError("title is required")
            row["title"] = cleaned
        if detail is not None:
            row["detail"] = str(detail).strip()[:4000]
        if status is not None:
            if status not in _STATUSES:
                raise ValueError("status must be open, active, done, or blocked")
            row["status"] = status
        if project_id is not None:
            row["projectId"] = project_id or None
        if session_id is not None:
            row["sessionId"] = session_id or None
        if assignee is not None:
            row["assignee"] = str(assignee).strip()[:80] or None
        if priority is not None:
            if priority not in {"low", "normal", "high"}:
                raise ValueError("priority must be low, normal, or high")
            row["priority"] = priority
        if due_at is not None:
            row["dueAt"] = str(due_at).strip()[:40] or None
        if depends_on is not None:
            row["dependsOn"] = [str(item) for item in depends_on if str(item).strip()][:12]
        if done_criteria is not None:
            row["doneCriteria"] = _clean_criteria(done_criteria)
        self._write(row)
        return row

    def comment(self, task_id: str, *, author: str, text: str) -> dict[str, Any] | None:
        row = self.get(task_id)
        if not row:
            return None
        cleaned = " ".join(str(text or "").split())
        if not cleaned:
            raise ValueError("comment is required")
        comments = list(row.get("comments") or [])
        comments.append({"author": str(author or "member")[:80], "text": cleaned[:1000], "createdAt": _now()})
        row["comments"] = comments[-40:]
        self._write(row)
        return row

    def attach(self, task_id: str, *, doc_id: str) -> dict[str, Any] | None:
        row = self.get(task_id)
        if not row:
            return None
        attachments = [str(item) for item in (row.get("attachments") or [])]
        if doc_id and doc_id not in attachments:
            attachments.append(doc_id)
        row["attachments"] = attachments[:20]
        self._write(row)
        return row

    def delete(self, task_id: str) -> bool:
        row = self.get(task_id)
        if not row:
            return False
        self._path(task_id).unlink()
        return True


def task_report(workspace: str | Path) -> dict[str, Any]:
    from .agent_artifacts import ArtifactStore

    tasks = TaskStore(workspace).list_tasks()
    lines = ["# Báo cáo việc", ""]
    if not tasks:
        lines.append("Chưa có việc nào được lưu.")
    for task in tasks:
        deps = ", ".join(task.get("dependsOn") or []) or "không"
        lines.append(
            f"- {task.get('title')} [{task.get('status')}] · {task.get('assignee') or 'chưa giao'} · phụ thuộc: {deps}"
        )
    text = "\n".join(lines)
    artifact = ArtifactStore(workspace).save(title="Báo cáo việc", text=text, kind="report")
    return {"artifact": artifact, "text": text, "count": len(tasks)}
