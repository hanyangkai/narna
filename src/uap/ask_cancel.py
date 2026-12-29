"""Cooperative cancel flags for in-flight Ask turns."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic

_TURN_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class TurnCancelStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "ask-turns"
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, turn_id: str) -> Path:
        if not _TURN_RE.fullmatch(str(turn_id or "")):
            raise ValueError("invalid turn id")
        return self.root / f"{turn_id}.json"

    def request(self, turn_id: str) -> dict[str, Any]:
        row = {"turnId": turn_id, "cancelRequested": True, "updatedAt": _now()}
        write_text_atomic(self._path(turn_id), json.dumps(row) + "\n", encoding="utf-8")
        return row

    def cancelled(self, turn_id: str | None) -> bool:
        if not turn_id:
            return False
        try:
            path = self._path(turn_id)
        except ValueError:
            return False
        if not path.exists():
            return False
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return False
        return bool(isinstance(row, dict) and row.get("cancelRequested"))
