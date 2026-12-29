"""Inbound webhook inbox. Events are stored only after the workspace secret matches."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from pathlib import Path
from typing import Any

from ..atomic_file import write_text_atomic
from .audit import record
from .vault import tenant_root


def _index_path() -> Path:
    return tenant_root() / "connect-hook-index.json"


def _load_index() -> dict[str, str]:
    path = _index_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _save_index(data: dict[str, str]) -> None:
    path = _index_path()
    write_text_atomic(path, json.dumps(data, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o600)


def _hook_path(workspace: Path) -> Path:
    path = workspace / ".uap" / "connect" / "hook.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def ensure_hook(workspace: str | Path) -> dict[str, Any]:
    workspace = Path(workspace)
    path = _hook_path(workspace)
    if path.exists():
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            row = {}
        if isinstance(row, dict) and row.get("hookId") and row.get("secretHash"):
            return {"hookId": row["hookId"], "path": f"/v1/connect/hooks/{row['hookId']}", "secretSet": True}
    return {"hookId": "", "path": "", "secretSet": False}


def rotate_hook(workspace: str | Path, *, reveal: bool = True) -> dict[str, Any]:
    workspace = Path(workspace)
    previous = {}
    path = _hook_path(workspace)
    if path.exists():
        try:
            previous = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            previous = {}
    hook_id = str(previous.get("hookId") or secrets.token_urlsafe(12))
    secret = secrets.token_urlsafe(24)
    write_text_atomic(path, json.dumps({"hookId": hook_id, "secretHash": _hash(secret)}, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o600)
    index = _load_index()
    index[hook_id] = str(workspace)
    _save_index(index)
    record(workspace, "webhook.secret_rotated", {"hookId": hook_id})
    payload = {"hookId": hook_id, "path": f"/v1/connect/hooks/{hook_id}", "secretSet": True}
    if reveal:
        payload["secret"] = secret
    return payload


def accept_hook(hook_id: str, secret: str, payload: dict[str, Any]) -> dict[str, Any]:
    workspace_raw = _load_index().get(str(hook_id or ""))
    if not workspace_raw:
        raise PermissionError("webhook secret rejected")
    workspace = Path(workspace_raw)
    path = _hook_path(workspace)
    if not path.exists():
        raise PermissionError("webhook secret rejected")
    try:
        row = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise PermissionError("webhook secret rejected") from exc
    expected = str(row.get("secretHash") or "")
    if not secret or not hmac.compare_digest(expected, _hash(secret)):
        record(workspace, "webhook.rejected", {"hookId": hook_id})
        raise PermissionError("webhook secret rejected")
    event_type = str(payload.get("type") or payload.get("event") or "event")[:80]
    record(workspace, "webhook.received", {"hookId": hook_id, "type": event_type})
    return {"ok": True, "accepted": True}
