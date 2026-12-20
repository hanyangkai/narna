"""Maps a joined device onto the organization that issued its invite."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class MemberBindingStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "member-bindings.json"

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"bindings": {}, "invites": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"bindings": {}, "invites": {}}
        if not isinstance(data, dict):
            return {"bindings": {}, "invites": {}}
        data.setdefault("bindings", {})
        data.setdefault("invites", {})
        return data

    def _write(self, data: dict[str, Any]) -> None:
        self.path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def org_for(self, principal: str) -> int | None:
        raw = (self._read().get("bindings") or {}).get(str(principal or ""))
        try:
            return int(raw)
        except Exception:
            return None

    def bind(self, principal: str, org_id: int) -> None:
        data = self._read()
        bindings = dict(data.get("bindings") or {})
        bindings[str(principal)] = int(org_id)
        data["bindings"] = bindings
        self._write(data)

    def remember_invite(self, token: str, org_id: int) -> None:
        data = self._read()
        invites = dict(data.get("invites") or {})
        invites[str(token)] = int(org_id)
        data["invites"] = invites
        self._write(data)

    def org_for_invite(self, token: str) -> int | None:
        raw = (self._read().get("invites") or {}).get(str(token or ""))
        try:
            return int(raw)
        except Exception:
            return None

    def forget_invite(self, token: str) -> None:
        data = self._read()
        invites = dict(data.get("invites") or {})
        invites.pop(str(token or ""), None)
        data["invites"] = invites
        self._write(data)
