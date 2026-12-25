"""Bind an owner phone chat to the signed-in workspace."""

from __future__ import annotations

import json
import secrets
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime | None = None) -> str:
    return (moment or _now()).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class OwnerBindStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.path = self.root / "owner-channel-binds.json"
        self.root.mkdir(parents=True, exist_ok=True)

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"pending": {}, "binds": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"pending": {}, "binds": {}}
        if not isinstance(data, dict):
            return {"pending": {}, "binds": {}}
        data.setdefault("pending", {})
        data.setdefault("binds", {})
        return data

    def _write(self, data: dict[str, Any]) -> None:
        self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    @staticmethod
    def key(channel: str, external_id: str) -> str:
        return f"{channel}:{external_id}"

    def issue(self, *, org_id: int, channel: str) -> dict[str, Any]:
        channel = str(channel or "").strip().lower()
        if channel not in {"telegram", "whatsapp"}:
            raise ValueError("channel must be telegram or whatsapp")
        code = "NARNA-" + "".join(secrets.choice(_ALPHABET) for _ in range(6))
        row = {
            "orgId": int(org_id),
            "channel": channel,
            "expiresAt": _iso(_now() + timedelta(minutes=30)),
            "createdAt": _iso(),
        }
        with _LOCK:
            data = self._read()
            pending = data["pending"]
            for old, item in list(pending.items()):
                if int(item.get("orgId") or 0) == int(org_id) and item.get("channel") == channel:
                    pending.pop(old, None)
            pending[code] = row
            self._write(data)
        return {"code": code, "channel": channel, "expiresAt": row["expiresAt"]}

    def confirm(self, *, channel: str, external_id: str, text: str) -> dict[str, Any] | None:
        raw = " ".join(str(text or "").split()).upper()
        if not raw.startswith("NARNA-"):
            return None
        code = raw.split()[0]
        with _LOCK:
            data = self._read()
            pending = (data.get("pending") or {}).get(code)
            if not pending or pending.get("channel") != channel:
                return None
            if str(pending.get("expiresAt") or "") < _iso():
                data["pending"].pop(code, None)
                self._write(data)
                return None
            data["pending"].pop(code, None)
            bind = {
                "orgId": int(pending["orgId"]),
                "channel": channel,
                "externalId": str(external_id),
                "boundAt": _iso(),
            }
            data["binds"][self.key(channel, str(external_id))] = bind
            self._write(data)
        return bind

    def org_for(self, channel: str, external_id: str) -> int | None:
        data = self._read()
        row = (data.get("binds") or {}).get(self.key(channel, str(external_id)))
        if not row:
            return None
        try:
            return int(row.get("orgId"))
        except (TypeError, ValueError):
            return None

    def status(self, org_id: int) -> dict[str, Any]:
        data = self._read()
        bound: dict[str, str] = {}
        for row in (data.get("binds") or {}).values():
            if int(row.get("orgId") or 0) != int(org_id):
                continue
            channel = str(row.get("channel") or "")
            external = str(row.get("externalId") or "")
            if channel and external:
                bound[channel] = external[-4:].rjust(len(external), "•") if len(external) > 4 else "••••"
        return {"bound": bound}
