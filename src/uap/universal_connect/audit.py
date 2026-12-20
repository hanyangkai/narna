"""Append-only connection activity. Message bodies and tokens are not written."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REDACT = ("token", "secret", "authorization", "password", "code")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _safe(detail: dict[str, Any] | None) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in (detail or {}).items():
        lowered = str(key).lower()
        if any(part in lowered for part in _REDACT):
            continue
        if isinstance(value, str) and len(value) > 240:
            clean[key] = value[:240]
        else:
            clean[key] = value
    return clean


def record(workspace: str | Path, event: str, detail: dict[str, Any] | None = None) -> None:
    path = Path(workspace) / ".uap" / "connect" / "audit.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"at": _now(), "event": event, **_safe(detail)}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def recent(workspace: str | Path, limit: int = 50) -> list[dict[str, Any]]:
    path = Path(workspace) / ".uap" / "connect" / "audit.jsonl"
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            item = json.loads(line)
        except Exception:
            continue
        if isinstance(item, dict):
            rows.append(item)
    return rows[-max(1, min(limit, 200)) :]
