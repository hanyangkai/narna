"""Departments group agents, projects, and knowledge documents."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .ids import new_id

_DEPT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class DepartmentStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "departments"
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, department_id: str) -> Path:
        if not _DEPT_ID_RE.fullmatch(str(department_id or "")):
            raise ValueError("invalid department id")
        return self.root / f"{department_id}.json"

    def _write(self, row: dict[str, Any]) -> None:
        row["updatedAt"] = _now()
        write_text_atomic(self._path(str(row["departmentId"])),
            json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    def list_departments(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for path in self.root.glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(row, dict) and row.get("departmentId"):
                rows.append(row)
        rows.sort(key=lambda item: str(item.get("name") or "").lower())
        return rows

    def get(self, department_id: str) -> dict[str, Any] | None:
        try:
            path = self._path(department_id)
        except ValueError:
            return None
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def create(self, *, name: str, members: list[str] | None = None) -> dict[str, Any]:
        cleaned = " ".join(str(name or "").split())[:80]
        if not cleaned:
            raise ValueError("name is required")
        row = {
            "departmentId": new_id("dept"),
            "name": cleaned,
            "members": [str(m).strip() for m in (members or []) if str(m).strip()][:50],
            "agentIds": [],
            "projectIds": [],
            "createdAt": _now(),
            "updatedAt": _now(),
        }
        self._write(row)
        return row

    def update(
        self,
        department_id: str,
        *,
        name: str | None = None,
        members: list[str] | None = None,
        agent_ids: list[str] | None = None,
        project_ids: list[str] | None = None,
    ) -> dict[str, Any] | None:
        row = self.get(department_id)
        if not row:
            return None
        if name is not None:
            cleaned = " ".join(str(name).split())[:80]
            if not cleaned:
                raise ValueError("name is required")
            row["name"] = cleaned
        if members is not None:
            row["members"] = [str(m).strip() for m in members if str(m).strip()][:50]
        if agent_ids is not None:
            row["agentIds"] = [str(a).strip() for a in agent_ids if str(a).strip()][:50]
        if project_ids is not None:
            row["projectIds"] = [str(p).strip() for p in project_ids if str(p).strip()][:50]
        self._write(row)
        return row

    def delete(self, department_id: str) -> bool:
        row = self.get(department_id)
        if not row:
            return False
        self._path(department_id).unlink()
        return True

    def departments_for(self, principal: str | None) -> list[str]:
        if not principal:
            return []
        return [
            str(row["departmentId"])
            for row in self.list_departments()
            if principal in (row.get("members") or [])
        ]
