"""Encrypted per-workspace credential vault. Tokens never leave this module in API payloads."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from ..atomic_file import write_text_atomic


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def tenant_root() -> Path:
    raw = os.environ.get("UAP_TENANT_ROOT") or os.environ.get("NARNA_TENANT_ROOT")
    root = Path(raw) if raw else Path.cwd() / ".uap" / "tenants"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _fernet() -> Fernet:
    raw = (os.environ.get("UAP_WORKSPACE_KEY") or os.environ.get("NARNA_CONNECT_KEY") or "").strip()
    if not raw:
        path = tenant_root() / ".connect-key"
        if path.exists():
            raw = path.read_text(encoding="utf-8").strip()
        else:
            raw = secrets.token_urlsafe(32)
            write_text_atomic(path, raw + "\n", encoding="utf-8")
            os.chmod(path, 0o600)
    digest = hashlib.sha256(raw.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def seal(value: str) -> str:
    return _fernet().encrypt(str(value or "").encode("utf-8")).decode("ascii")


def unseal(token: str) -> str:
    try:
        return _fernet().decrypt(str(token or "").encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("stored credential could not be decrypted") from exc


class ConnectVault:
    def __init__(self, workspace: str | Path) -> None:
        self.workspace = Path(workspace)
        self.path = self.workspace / ".uap" / "connect" / "accounts.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, data: dict[str, Any]) -> None:
        write_text_atomic(self.path, json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.chmod(self.path, 0o600)

    def raw(self, connector_id: str) -> dict[str, Any] | None:
        row = self._read().get(connector_id)
        return row if isinstance(row, dict) else None

    def public_account(self, connector_id: str) -> dict[str, Any] | None:
        row = self.raw(connector_id)
        if not row:
            return None
        return {
            "connectorId": connector_id,
            "accountId": row.get("accountId") or "",
            "accountLabel": row.get("accountLabel") or "",
            "status": row.get("status") or "connected",
            "access": row.get("access") or "read",
            "scopes": list(row.get("scopes") or []),
            "connectedAt": row.get("connectedAt"),
            "lastUsedAt": row.get("lastUsedAt"),
            "lastTestAt": row.get("lastTestAt"),
            "lastError": row.get("lastError") or "",
            "expiresAt": row.get("expiresAt") or "",
            "meta": dict(row.get("meta") or {}),
        }

    def list_public(self) -> list[dict[str, Any]]:
        rows = []
        for connector_id in sorted(self._read()):
            item = self.public_account(connector_id)
            if item:
                rows.append(item)
        return rows

    def save(
        self,
        connector_id: str,
        *,
        access_token: str,
        refresh_token: str,
        expires_at: str,
        scopes: list[str],
        access: str,
        account_id: str,
        account_label: str,
        status: str = "connected",
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        data = self._read()
        previous = data.get(connector_id) if isinstance(data.get(connector_id), dict) else {}
        refresh = refresh_token or ""
        if not refresh and previous.get("refreshToken"):
            # Keep the previous refresh token when Google omits it on reconnect.
            data[connector_id] = {
                **previous,
                "accessToken": seal(access_token),
                "expiresAt": expires_at,
                "scopes": scopes,
                "access": access,
                "accountId": account_id,
                "accountLabel": account_label,
                "status": status,
                "lastError": "",
                "meta": meta if meta is not None else dict(previous.get("meta") or {}),
                "updatedAt": _now(),
            }
        else:
            data[connector_id] = {
                "accessToken": seal(access_token),
                "refreshToken": seal(refresh) if refresh else "",
                "expiresAt": expires_at,
                "scopes": scopes,
                "access": access,
                "accountId": account_id,
                "accountLabel": account_label,
                "status": status,
                "connectedAt": previous.get("connectedAt") or _now(),
                "lastUsedAt": previous.get("lastUsedAt"),
                "lastTestAt": previous.get("lastTestAt"),
                "lastError": "",
                "meta": meta if meta is not None else dict(previous.get("meta") or {}),
                "updatedAt": _now(),
            }
        self._write(data)
        public = self.public_account(connector_id)
        assert public is not None
        return public

    def tokens(self, connector_id: str) -> dict[str, str] | None:
        row = self.raw(connector_id)
        if not row or not row.get("accessToken"):
            return None
        refresh = ""
        if row.get("refreshToken"):
            refresh = unseal(str(row["refreshToken"]))
        return {
            "accessToken": unseal(str(row["accessToken"])),
            "refreshToken": refresh,
            "expiresAt": str(row.get("expiresAt") or ""),
        }

    def mark(self, connector_id: str, **fields: Any) -> None:
        data = self._read()
        row = data.get(connector_id)
        if not isinstance(row, dict):
            return
        row.update(fields)
        row["updatedAt"] = _now()
        data[connector_id] = row
        self._write(data)

    def delete(self, connector_id: str) -> bool:
        data = self._read()
        if connector_id not in data:
            return False
        data.pop(connector_id, None)
        self._write(data)
        return True
