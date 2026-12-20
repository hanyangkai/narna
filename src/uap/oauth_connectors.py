"""OAuth state, token exchange, and stored connector credentials."""

from __future__ import annotations

import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .workspace_crypto import open_text, seal_text

CONNECTORS = {
    "gmail": {
        "client": ("GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET"),
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scope": "https://www.googleapis.com/auth/gmail.readonly",
    },
    "drive": {
        "client": ("GOOGLE_DRIVE_CLIENT_ID", "GOOGLE_DRIVE_CLIENT_SECRET"),
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scope": "https://www.googleapis.com/auth/drive.readonly",
    },
    "calendar": {
        "client": ("GOOGLE_CALENDAR_CLIENT_ID", "GOOGLE_CALENDAR_CLIENT_SECRET"),
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scope": "https://www.googleapis.com/auth/calendar.readonly",
    },
    "sheets": {
        "client": ("GOOGLE_SHEETS_CLIENT_ID", "GOOGLE_SHEETS_CLIENT_SECRET"),
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scope": "https://www.googleapis.com/auth/spreadsheets.readonly",
    },
    "docs": {
        "client": ("GOOGLE_DOCS_CLIENT_ID", "GOOGLE_DOCS_CLIENT_SECRET"),
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "scope": "https://www.googleapis.com/auth/documents.readonly",
    },
    "github": {
        "client": ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET"),
        "authorize": "https://github.com/login/oauth/authorize",
        "token": "https://github.com/login/oauth/access_token",
        "scope": "repo",
    },
    "notion": {
        "client": ("NOTION_CLIENT_ID", "NOTION_CLIENT_SECRET"),
        "authorize": "https://api.notion.com/v1/oauth/authorize",
        "token": "https://api.notion.com/v1/oauth/token",
        "scope": "",
    },
    "slack-oauth": {
        "client": ("SLACK_CLIENT_ID", "SLACK_CLIENT_SECRET"),
        "authorize": "https://slack.com/oauth/v2/authorize",
        "token": "https://slack.com/api/oauth.v2.access",
        "scope": "channels:read",
    },
    "teams": {
        "client": ("TEAMS_CLIENT_ID", "TEAMS_CLIENT_SECRET"),
        "authorize": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "scope": "offline_access User.Read",
    },
    "linear": {
        "client": ("LINEAR_CLIENT_ID", "LINEAR_CLIENT_SECRET"),
        "authorize": "https://linear.app/oauth/authorize",
        "token": "https://api.linear.app/oauth/token",
        "scope": "read",
    },
    "hubspot": {
        "client": ("HUBSPOT_CLIENT_ID", "HUBSPOT_CLIENT_SECRET"),
        "authorize": "https://app.hubspot.com/oauth/authorize",
        "token": "https://api.hubapi.com/oauth/v1/token",
        "scope": "crm.objects.contacts.read",
    },
    "salesforce": {
        "client": ("SALESFORCE_CLIENT_ID", "SALESFORCE_CLIENT_SECRET"),
        "authorize": "https://login.salesforce.com/services/oauth2/authorize",
        "token": "https://login.salesforce.com/services/oauth2/token",
        "scope": "api refresh_token",
    },
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _state_root() -> Path:
    raw = os.environ.get("UAP_TENANT_ROOT") or os.environ.get("NARNA_TENANT_ROOT")
    root = Path(raw) if raw else Path.cwd() / ".uap" / "tenants"
    root.mkdir(parents=True, exist_ok=True)
    return root


class OAuthTokenStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.path = self.workspace / ".uap" / "oauth-tokens.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    def token(self, connector_id: str) -> str | None:
        row = self._read().get(connector_id)
        if not isinstance(row, dict):
            return None
        try:
            value = open_text(row).strip()
        except ValueError:
            return None
        return value or None

    def ready(self, connector_id: str) -> bool:
        return bool(self.token(connector_id))

    def save(self, connector_id: str, token: str) -> None:
        data = self._read()
        sealed = seal_text(token)
        data[connector_id] = {**sealed, "updatedAt": _now()}
        self.path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def revoke(self, connector_id: str) -> bool:
        data = self._read()
        if connector_id not in data:
            return False
        data.pop(connector_id, None)
        self.path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        return True

    def health(self, connector_id: str) -> dict[str, Any]:
        ready = self.ready(connector_id)
        return {
            "connectorId": connector_id,
            "ready": ready,
            "status": "ready" if ready else "needs_credentials",
        }


def begin_oauth(workspace: Path, connector_id: str, *, principal: str) -> dict[str, Any]:
    spec = CONNECTORS.get(connector_id)
    if not spec:
        raise KeyError("connector not found")
    client_id_name, secret_name = spec["client"]
    missing = [name for name in (client_id_name, secret_name) if not (os.environ.get(name) or "").strip()]
    redirect = (os.environ.get("UAP_OAUTH_REDIRECT") or "").strip()
    if not redirect:
        missing.append("UAP_OAUTH_REDIRECT")
    if missing:
        return {
            "ok": False,
            "ready": False,
            "connectorId": connector_id,
            "missing": missing,
            "detail": "OAuth client credentials are not configured",
        }
    state = secrets.token_urlsafe(24)
    pending = {
        "state": state,
        "connectorId": connector_id,
        "workspace": str(workspace),
        "principal": principal,
        "createdAt": _now(),
    }
    path = _state_root() / "oauth-states.json"
    data: dict[str, Any] = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            data = {}
    data[state] = pending
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    query = {
        "client_id": os.environ[client_id_name],
        "redirect_uri": redirect,
        "response_type": "code",
        "state": state,
    }
    if spec.get("scope"):
        query["scope"] = spec["scope"]
    return {
        "ok": True,
        "ready": False,
        "connectorId": connector_id,
        "authorizeUrl": f"{spec['authorize']}?{urllib.parse.urlencode(query)}",
        "detail": "Connector stays unready until the provider token is stored",
    }


def finish_oauth(*, code: str, state: str) -> dict[str, Any]:
    path = _state_root() / "oauth-states.json"
    if not path.exists():
        raise ValueError("oauth state not found")
    data = json.loads(path.read_text(encoding="utf-8"))
    from urllib.parse import unquote

    pending = data.pop(unquote(str(state or "")), None) if isinstance(data, dict) else None
    path.write_text(json.dumps(data if isinstance(data, dict) else {}, indent=2) + "\n", encoding="utf-8")
    if not isinstance(pending, dict):
        raise ValueError("oauth state not found")
    connector_id = str(pending.get("connectorId") or "")
    spec = CONNECTORS.get(connector_id)
    if not spec:
        raise ValueError("connector not found")
    client_id_name, secret_name = spec["client"]
    redirect = (os.environ.get("UAP_OAUTH_REDIRECT") or "").strip()
    token_url = (os.environ.get("UAP_OAUTH_TOKEN_URL") or spec["token"]).strip()
    body = urllib.parse.urlencode(
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect,
            "client_id": os.environ.get(client_id_name) or "",
            "client_secret": os.environ.get(secret_name) or "",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        token_url,
        data=body,
        headers={"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"token exchange failed: {detail}") from exc
    token = str(payload.get("refresh_token") or payload.get("access_token") or "").strip()
    if not token:
        raise RuntimeError("provider did not return a token")
    workspace = Path(str(pending.get("workspace") or ""))
    OAuthTokenStore(workspace).save(connector_id, token)
    instance = str(payload.get("instance_url") or "").strip()
    if instance:
        from .connector_settings import ConnectorSettingsStore

        ConnectorSettingsStore(workspace).save(connector_id, {"instanceUrl": instance})
    return {"ok": True, "ready": True, "connectorId": connector_id, "workspace": str(workspace)}
