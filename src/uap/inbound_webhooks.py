"""Inbound webhooks that fire a workflow event when the secret matches."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .ids import new_id

_HOOK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


class InboundWebhookStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.path = self.workspace / ".uap" / "inbound-webhooks.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _load(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return []
        return data if isinstance(data, list) else []

    def _save(self, rows: list[dict[str, Any]]) -> None:
        self.path.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def list_webhooks(self) -> list[dict[str, Any]]:
        return [
            {k: v for k, v in row.items() if k != "secretHash"}
            for row in self._load()
            if isinstance(row, dict) and row.get("webhookId")
        ]

    def create(self, *, name: str, event: str) -> dict[str, Any]:
        cleaned_name = " ".join(str(name or "").split())[:80]
        cleaned_event = " ".join(str(event or "").split())[:80]
        if not cleaned_name or not cleaned_event:
            raise ValueError("name and event are required")
        secret = secrets.token_urlsafe(24)
        row = {
            "webhookId": new_id("hook"),
            "name": cleaned_name,
            "event": cleaned_event,
            "secretHash": _hash_secret(secret),
            "createdAt": _now(),
            "lastFiredAt": None,
        }
        rows = self._load()
        rows.append(row)
        self._save(rows)
        public = {k: v for k, v in row.items() if k != "secretHash"}
        public["secret"] = secret
        return public

    def accept(self, webhook_id: str, secret: str) -> dict[str, Any]:
        if not _HOOK_ID_RE.fullmatch(str(webhook_id or "")):
            raise PermissionError("webhook secret is invalid")
        offered = _hash_secret(str(secret or ""))
        rows = self._load()
        for row in rows:
            if str(row.get("webhookId") or "") != webhook_id:
                continue
            stored = str(row.get("secretHash") or "")
            if not stored or not hmac.compare_digest(stored, offered):
                raise PermissionError("webhook secret is invalid")
            row["lastFiredAt"] = _now()
            self._save(rows)
            return {k: v for k, v in row.items() if k != "secretHash"}
        raise PermissionError("webhook secret is invalid")
