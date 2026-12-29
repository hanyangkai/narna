"""Organization profile stored in the tenant workspace."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .atomic_file import write_text_atomic

_DEFAULT = {
    "name": "",
    "industry": "",
    "about": "",
    "timezone": "UTC",
    "budgetUsd": None,
    "updatedAt": None,
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


_TIMEZONE_ALIASES = {
    "Asia/Saigon": "Asia/Ho_Chi_Minh",
}


def valid_timezone(name: str) -> str:
    cleaned = str(name or "UTC").strip() or "UTC"
    candidates = [cleaned]
    alias = _TIMEZONE_ALIASES.get(cleaned)
    if alias:
        candidates.append(alias)
    for candidate in candidates:
        try:
            ZoneInfo(candidate)
            return cleaned
        except ZoneInfoNotFoundError:
            continue
    raise ValueError("timezone must be a valid IANA name")


def zone_info(name: str) -> ZoneInfo:
    cleaned = valid_timezone(name)
    try:
        return ZoneInfo(cleaned)
    except ZoneInfoNotFoundError:
        return ZoneInfo(_TIMEZONE_ALIASES[cleaned])


class OrgProfileStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.path = self.workspace / ".uap" / "org-profile.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def get(self) -> dict[str, Any]:
        if not self.path.exists():
            return dict(_DEFAULT)
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return dict(_DEFAULT)
        if not isinstance(data, dict):
            return dict(_DEFAULT)
        row = dict(_DEFAULT)
        row.update({key: data.get(key) for key in _DEFAULT})
        return row

    def save(
        self,
        *,
        name: str = "",
        industry: str = "",
        about: str = "",
        timezone_name: str = "UTC",
        budget_usd: float | None = None,
    ) -> dict[str, Any]:
        budget = None if budget_usd is None or str(budget_usd).strip() == "" else round(float(budget_usd), 2)
        if budget is not None and budget < 0:
            raise ValueError("budgetUsd must be zero or greater")
        row = {
            "name": " ".join(str(name or "").split())[:120],
            "industry": " ".join(str(industry or "").split())[:80],
            "about": str(about or "").strip()[:800],
            "timezone": valid_timezone(timezone_name),
            "budgetUsd": budget,
            "updatedAt": _now(),
        }
        write_text_atomic(self.path, json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return row
