"""Pinned agents and projects for a workspace."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic


class PinStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.path = self.workspace / ".uap" / "pins.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def get(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"agents": [], "projects": []}
        try:
            row = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"agents": [], "projects": []}
        if not isinstance(row, dict):
            return {"agents": [], "projects": []}
        return {
            "agents": [str(item) for item in (row.get("agents") or []) if str(item).strip()][:20],
            "projects": [str(item) for item in (row.get("projects") or []) if str(item).strip()][:20],
        }

    def save(self, *, agents: list[str] | None = None, projects: list[str] | None = None) -> dict[str, Any]:
        current = self.get()
        if agents is not None:
            current["agents"] = [str(item).strip() for item in agents if str(item).strip()][:20]
        if projects is not None:
            current["projects"] = [str(item).strip() for item in projects if str(item).strip()][:20]
        write_text_atomic(self.path, json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return current
