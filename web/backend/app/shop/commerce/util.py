"""Small JSON / time helpers shared by commerce services."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return default
    if default is None:
        return value
    return value if isinstance(value, type(default)) else default


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def slug_sku(name: str, aliases: list[str] | None = None) -> str:
    for a in aliases or []:
        if a and a.strip():
            return a.strip()[:64]
    cleaned = "".join(ch.lower() if ch.isalnum() else "-" for ch in (name or "sku")).strip("-")
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    return (cleaned or "sku")[:64]
