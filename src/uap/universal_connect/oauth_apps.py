"""Workspace-owned OAuth app credentials. Secrets are sealed and never listed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .vault import seal, unseal

PROVIDERS = ("google", "microsoft", "slack", "notion", "github", "linear", "hubspot", "salesforce", "asana", "dropbox")


def _path(workspace: str | Path) -> Path:
    root = Path(workspace) / ".uap"
    root.mkdir(parents=True, exist_ok=True)
    return root / "connect-oauth-apps.json"


def _read(workspace: str | Path) -> dict[str, Any]:
    path = _path(workspace)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def save_oauth_app(workspace: str | Path, *, provider: str, client_id: str, client_secret: str) -> dict[str, Any]:
    name = str(provider or "").strip().lower()
    if name not in PROVIDERS:
        raise ValueError("provider is not an OAuth application NARNA can use")
    cid = str(client_id or "").strip()
    secret = str(client_secret or "").strip()
    if not cid or not secret:
        raise ValueError("client id and client secret are required")
    data = _read(workspace)
    data[name] = {"clientId": seal(cid), "clientSecret": seal(secret)}
    _path(workspace).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return {"provider": name, "configured": True}


def load_oauth_app(workspace: str | Path | None, provider: str) -> tuple[str, str] | None:
    if workspace is None:
        return None
    row = _read(workspace).get(str(provider or "").strip().lower())
    if not isinstance(row, dict):
        return None
    try:
        client_id = unseal(str(row.get("clientId") or ""))
        secret = unseal(str(row.get("clientSecret") or ""))
    except Exception:
        return None
    if client_id and secret:
        return client_id, secret
    return None


def configured_providers(workspace: str | Path) -> list[str]:
    return sorted(name for name in PROVIDERS if load_oauth_app(workspace, name))
