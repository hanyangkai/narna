"""Permissioned memory categories separate from Decision Memory outcomes."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .ids import new_id

CATEGORIES = (
    "user",
    "organization",
    "project",
    "agent",
    "conversation",
    "decision",
    "procedural",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class ScopedMemoryStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.path = self.workspace / ".uap" / "scoped-memory.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _read(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return []
        return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []

    def _write(self, rows: list[dict[str, Any]]) -> None:
        self.path.write_text(json.dumps(rows[-400:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def remember(
        self,
        *,
        category: str,
        text: str,
        principal: str,
        visibility: str = "private",
        project_id: str | None = None,
        agent_id: str | None = None,
    ) -> dict[str, Any]:
        kind = str(category or "").strip().lower()
        if kind not in CATEGORIES:
            raise ValueError("unknown memory category")
        body = " ".join(str(text or "").split())
        if not body:
            raise ValueError("text is required")
        vis = str(visibility or "private").strip().lower()
        if vis not in {"private", "tenant"}:
            raise ValueError("visibility must be private or tenant")
        row = {
            "memoryId": new_id("mem"),
            "category": kind,
            "text": body[:4000],
            "principal": principal,
            "visibility": vis,
            "projectId": project_id or None,
            "agentId": agent_id or None,
            "createdAt": _now(),
        }
        rows = self._read()
        rows.append(row)
        self._write(rows)
        return row

    def visible(self, *, principal: str, category: str | None = None, query: str | None = None) -> list[dict[str, Any]]:
        needle = (query or "").strip().lower()
        rows = []
        for row in self._read():
            if row.get("visibility") != "tenant" and row.get("principal") != principal:
                continue
            if category and row.get("category") != category:
                continue
            if needle and needle not in str(row.get("text") or "").lower():
                continue
            rows.append(row)
        rows.reverse()
        return rows
