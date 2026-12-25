"""Permissioned memory categories separate from Decision Memory outcomes."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .ids import new_id
from .workspace_crypto import open_text, seal_text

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
        rows = []
        for row in data if isinstance(data, list) else []:
            if not isinstance(row, dict):
                continue
            if row.get("encrypted"):
                try:
                    row = dict(row)
                    row["text"] = open_text(row)
                except ValueError:
                    continue
            rows.append(row)
        return rows

    def _write(self, rows: list[dict[str, Any]]) -> None:
        write_text_atomic(self.path, json.dumps(rows[-400:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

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
        sealed = seal_text(body[:4000])
        row = {
            "memoryId": new_id("mem"),
            "category": kind,
            "text": "" if sealed.get("encrypted") else body[:4000],
            "ciphertext": sealed.get("ciphertext"),
            "encrypted": bool(sealed.get("encrypted")),
            "principal": principal,
            "visibility": vis,
            "projectId": project_id or None,
            "agentId": agent_id or None,
            "createdAt": _now(),
        }
        rows = []
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                rows = [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
            except Exception:
                rows = []
        rows.append(row)
        self._write(rows)
        opened = dict(row)
        if opened.get("encrypted"):
            opened["text"] = body[:4000]
        return opened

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

    def _owned(self, memory_id: str, principal: str) -> tuple[list[dict[str, Any]], int]:
        rows: list[dict[str, Any]] = []
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                rows = [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
            except Exception:
                rows = []
        for index, row in enumerate(rows):
            if row.get("memoryId") != memory_id:
                continue
            if row.get("visibility") != "tenant" and row.get("principal") != principal:
                break
            return rows, index
        raise KeyError("memory not found")

    def update(self, memory_id: str, *, principal: str, text: str) -> dict[str, Any]:
        body = " ".join(str(text or "").split())
        if not body:
            raise ValueError("text is required")
        rows, index = self._owned(memory_id, principal)
        sealed = seal_text(body[:4000])
        row = dict(rows[index])
        row["text"] = "" if sealed.get("encrypted") else body[:4000]
        row["ciphertext"] = sealed.get("ciphertext")
        row["encrypted"] = bool(sealed.get("encrypted"))
        row["updatedAt"] = _now()
        rows[index] = row
        self._write(rows)
        opened = dict(row)
        if opened.get("encrypted"):
            opened["text"] = body[:4000]
        return opened

    def forget(self, memory_id: str, *, principal: str) -> None:
        rows, index = self._owned(memory_id, principal)
        del rows[index]
        self._write(rows)
