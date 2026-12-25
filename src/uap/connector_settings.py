"""Per-connector settings that a snapshot sync needs, such as a spreadsheet id."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic

_ALLOWED = {"spreadsheetId", "documentId", "instanceUrl"}


class ConnectorSettingsStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.path = self.workspace / ".uap" / "connector-settings.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    def get(self, connector_id: str) -> dict[str, Any]:
        row = self._read().get(connector_id)
        return dict(row) if isinstance(row, dict) else {}

    def save(self, connector_id: str, body: dict[str, Any]) -> dict[str, Any]:
        data = self._read()
        row = dict(data.get(connector_id) or {}) if isinstance(data.get(connector_id), dict) else {}
        for key in _ALLOWED:
            if key in body:
                value = str(body.get(key) or "").strip()[:300]
                if value:
                    row[key] = value
                else:
                    row.pop(key, None)
        data[connector_id] = row
        write_text_atomic(self.path, json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return row
