"""Tamper-evident audit log for approvals and consequential actions."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .hashing import ZERO_HASH, sha256_obj
from .ids import new_id

_SECRET_KEYS = {
    "token",
    "secret",
    "password",
    "apikey",
    "api_key",
    "authorization",
    "refresh_token",
    "access_token",
    "client_secret",
    "llmapikey",
    "hooksecret",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).replace("-", "_").lower()
            compact = lowered.replace("_", "")
            if lowered in _SECRET_KEYS or compact in _SECRET_KEYS or lowered.endswith("_secret") or lowered.endswith("_token"):
                out[key] = "[redacted]"
            else:
                out[key] = _redact(item)
        return out
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


class AuditChain:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.path = self.workspace / ".uap" / "audit" / "chain.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _entries(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        rows: list[dict[str, Any]] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except Exception:
                continue
            if isinstance(row, dict):
                rows.append(row)
        return rows

    def append(self, *, kind: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        prev = ZERO_HASH
        entries = self._entries()
        if entries:
            prev = str(entries[-1].get("eventHash") or ZERO_HASH)
        body = {
            "eventId": new_id("aud"),
            "sequence": len(entries),
            "kind": str(kind or "event"),
            "payload": _redact(payload or {}),
            "ts": _now(),
            "hashPrev": prev,
        }
        body["eventHash"] = sha256_obj(body)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(body, ensure_ascii=False) + "\n")
        return body

    def list_events(self, *, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._entries()
        return rows[-max(1, min(int(limit or 50), 500)) :]

    def verify(self) -> dict[str, Any]:
        prev = ZERO_HASH
        violations: list[str] = []
        entries = self._entries()
        for index, row in enumerate(entries):
            if row.get("sequence") != index:
                violations.append(f"sequence gap at {index}")
            if row.get("hashPrev") != prev:
                violations.append(f"hashPrev mismatch at {index}")
            body = {k: v for k, v in row.items() if k != "eventHash"}
            expected = sha256_obj(body)
            if row.get("eventHash") != expected:
                violations.append(f"eventHash mismatch at {index}")
            prev = str(row.get("eventHash") or "")
        return {
            "ok": not violations,
            "count": len(entries),
            "violations": violations,
            "tipHash": prev if entries else ZERO_HASH,
        }
