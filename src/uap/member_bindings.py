"""Maps a joined device onto the organizations it can open."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic


class MemberBindingStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "member-bindings.json"

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"bindings": {}, "invites": {}, "memberships": {}, "homes": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"bindings": {}, "invites": {}, "memberships": {}, "homes": {}}
        if not isinstance(data, dict):
            return {"bindings": {}, "invites": {}, "memberships": {}, "homes": {}}
        data.setdefault("bindings", {})
        data.setdefault("invites", {})
        data.setdefault("memberships", {})
        data.setdefault("homes", {})
        return data

    def _write(self, data: dict[str, Any]) -> None:
        write_text_atomic(self.path, json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def org_for(self, principal: str) -> int | None:
        raw = (self._read().get("bindings") or {}).get(str(principal or ""))
        try:
            return int(raw)
        except Exception:
            return None

    def home_for(self, principal: str) -> int | None:
        raw = (self._read().get("homes") or {}).get(str(principal or ""))
        try:
            return int(raw)
        except Exception:
            return None

    def memberships_for(self, principal: str) -> list[int]:
        raw = (self._read().get("memberships") or {}).get(str(principal or "")) or []
        ids: list[int] = []
        if isinstance(raw, list):
            for item in raw:
                try:
                    ids.append(int(item))
                except Exception:
                    continue
        bound = self.org_for(principal)
        if bound is not None and bound not in ids:
            ids.append(bound)
        home = self.home_for(principal)
        if home is not None and home not in ids:
            ids.append(home)
        return ids

    def remember_home(self, principal: str, org_id: int) -> None:
        data = self._read()
        homes = dict(data.get("homes") or {})
        homes[str(principal)] = int(org_id)
        data["homes"] = homes
        memberships = dict(data.get("memberships") or {})
        current = [int(item) for item in (memberships.get(str(principal)) or []) if str(item).isdigit() or isinstance(item, int)]
        if int(org_id) not in current:
            current.append(int(org_id))
        memberships[str(principal)] = current
        data["memberships"] = memberships
        self._write(data)

    def bind(self, principal: str, org_id: int, *, home_org_id: int | None = None) -> None:
        data = self._read()
        bindings = dict(data.get("bindings") or {})
        bindings[str(principal)] = int(org_id)
        data["bindings"] = bindings
        memberships = dict(data.get("memberships") or {})
        current: list[int] = []
        for item in memberships.get(str(principal)) or []:
            try:
                current.append(int(item))
            except Exception:
                continue
        if int(org_id) not in current:
            current.append(int(org_id))
        if home_org_id is not None and int(home_org_id) not in current:
            current.append(int(home_org_id))
        memberships[str(principal)] = current
        data["memberships"] = memberships
        if home_org_id is not None:
            homes = dict(data.get("homes") or {})
            homes[str(principal)] = int(home_org_id)
            data["homes"] = homes
        self._write(data)

    def activate(self, principal: str, org_id: int) -> None:
        allowed = set(self.memberships_for(principal))
        home = self.home_for(principal)
        if home is not None:
            allowed.add(home)
        if int(org_id) not in allowed:
            raise PermissionError("organization is not available to this device")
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
