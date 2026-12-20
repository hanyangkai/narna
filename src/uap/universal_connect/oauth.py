"""Google OAuth for Universal Connect. PKCE, single-use state, no fake success."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from .audit import record
from .http import request_json
from .manifests import CONNECTORS, scopes_for
from .vault import ConnectVault, seal, tenant_root, unseal

STATE_TTL = timedelta(minutes=10)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def google_origin() -> str:
    return (os.environ.get("NARNA_CONNECT_GOOGLE_ORIGIN") or "").strip().rstrip("/")


def authorize_url() -> str:
    origin = google_origin()
    if origin:
        return f"{origin}/o/oauth2/v2/auth"
    return "https://accounts.google.com/o/oauth2/v2/auth"


def token_url() -> str:
    origin = google_origin()
    if origin:
        return f"{origin}/token"
    return "https://oauth2.googleapis.com/token"


def revoke_url() -> str:
    origin = google_origin()
    if origin:
        return f"{origin}/revoke"
    return "https://oauth2.googleapis.com/revoke"


def client_credentials() -> tuple[str, str, list[str]]:
    pairs = [
        ("NARNA_GOOGLE_CLIENT_ID", "NARNA_GOOGLE_CLIENT_SECRET"),
        ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"),
        ("GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET"),
    ]
    missing_primary = ["NARNA_GOOGLE_CLIENT_ID", "NARNA_GOOGLE_CLIENT_SECRET"]
    for id_name, secret_name in pairs:
        client_id = (os.environ.get(id_name) or "").strip()
        secret = (os.environ.get(secret_name) or "").strip()
        if client_id and secret:
            return client_id, secret, []
    return "", "", missing_primary


def configured() -> bool:
    _client_id, _secret, missing = client_credentials()
    return not missing


def redirect_uri(fallback: str) -> str:
    explicit = (os.environ.get("NARNA_CONNECT_REDIRECT") or os.environ.get("UAP_OAUTH_REDIRECT") or "").strip()
    return explicit or fallback


def app_origin() -> str:
    return (os.environ.get("NARNA_APP_ORIGIN") or "").strip().rstrip("/")


def _state_path() -> Path:
    return tenant_root() / "connect-oauth-states.json"


def _load_states() -> dict[str, Any]:
    path = _state_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _save_states(data: dict[str, Any]) -> None:
    path = _state_path()
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


def begin_google_oauth(
    workspace: Path,
    connector_id: str,
    *,
    access: str,
    redirect: str,
    principal: str,
) -> dict[str, Any]:
    if connector_id not in CONNECTORS:
        raise KeyError("connector is not implemented")
    if access not in {"read", "read_write"}:
        raise ValueError("access must be read or read_write")
    if access == "read_write" and not CONNECTORS[connector_id]["writeScopes"]:
        raise ValueError("this connector has no write permission in this release")
    client_id, _secret, missing = client_credentials()
    if missing:
        return {
            "ok": False,
            "ready": False,
            "connectorId": connector_id,
            "missing": missing,
            "redirectUri": redirect,
            "detail": "Google OAuth client credentials are not configured. Connection was not started.",
        }
    verifier, challenge = _pkce()
    state = secrets.token_urlsafe(24)
    scopes = scopes_for(connector_id, access)
    states = _load_states()
    states[state] = {
        "connectorId": connector_id,
        "workspace": str(workspace),
        "principal": principal,
        "access": access,
        "scopes": scopes,
        "redirectUri": redirect,
        "verifier": seal(verifier),
        "createdAt": _iso(_now()),
        "expiresAt": _iso(_now() + STATE_TTL),
    }
    _save_states(states)
    query = {
        "client_id": client_id,
        "redirect_uri": redirect,
        "response_type": "code",
        "state": state,
        "scope": " ".join(scopes),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    record(workspace, "oauth.started", {"connectorId": connector_id, "access": access, "principal": principal})
    return {
        "ok": True,
        "ready": False,
        "connectorId": connector_id,
        "authorizeUrl": f"{authorize_url()}?{urlencode(query)}",
        "detail": "The account stays disconnected until Google returns a token and the account identity is verified.",
    }


def _consume_state(state: str) -> dict[str, Any]:
    states = _load_states()
    pending = states.pop(str(state or ""), None)
    _save_states(states)
    if not isinstance(pending, dict):
        raise ValueError("oauth state not found")
    expires = str(pending.get("expiresAt") or "")
    try:
        deadline = datetime.fromisoformat(expires.replace("Z", "+00:00"))
    except Exception as exc:
        raise ValueError("oauth state expired") from exc
    if deadline < _now():
        raise ValueError("oauth state expired")
    return pending


def finish_google_oauth(*, code: str, state: str) -> dict[str, Any]:
    pending = _consume_state(state)
    connector_id = str(pending.get("connectorId") or "")
    if connector_id not in CONNECTORS:
        raise ValueError("connector is not implemented")
    workspace = Path(str(pending.get("workspace") or ""))
    client_id, secret, missing = client_credentials()
    if missing:
        raise RuntimeError("Google OAuth client credentials are not configured")
    verifier = unseal(str(pending.get("verifier") or ""))
    status, payload = request_json(
        "POST",
        token_url(),
        form={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": str(pending.get("redirectUri") or ""),
            "client_id": client_id,
            "client_secret": secret,
            "code_verifier": verifier,
        },
    )
    if status != 200 or not isinstance(payload, dict):
        record(workspace, "oauth.failed", {"connectorId": connector_id, "status": status})
        raise RuntimeError("Google token exchange failed")
    access_token = str(payload.get("access_token") or "").strip()
    if not access_token:
        raise RuntimeError("Google did not return an access token")
    refresh_token = str(payload.get("refresh_token") or "").strip()
    expires_in = int(payload.get("expires_in") or 0)
    expires_at = _iso(_now() + timedelta(seconds=max(expires_in, 0)))
    granted = str(payload.get("scope") or "").split()
    requested = [str(item) for item in (pending.get("scopes") or [])]
    scopes = granted or requested
    from .google_api import account_identity

    identity = account_identity(access_token)
    if not identity.get("ok"):
        record(workspace, "oauth.identity_failed", {"connectorId": connector_id})
        raise RuntimeError(str(identity.get("error") or "Google account identity could not be verified"))
    vault = ConnectVault(workspace)
    account = vault.save(
        connector_id,
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=expires_at,
        scopes=scopes,
        access=str(pending.get("access") or "read"),
        account_id=str(identity.get("accountId") or ""),
        account_label=str(identity.get("accountLabel") or ""),
        status="connected",
    )
    record(
        workspace,
        "oauth.connected",
        {
            "connectorId": connector_id,
            "accountLabel": account.get("accountLabel"),
            "principal": pending.get("principal"),
        },
    )
    return {"ok": True, "connectorId": connector_id, "account": account, "workspace": str(workspace)}


def refresh_access_token(workspace: Path, connector_id: str) -> str:
    vault = ConnectVault(workspace)
    tokens = vault.tokens(connector_id)
    if not tokens:
        raise RuntimeError("connector is not connected")
    expires = tokens.get("expiresAt") or ""
    fresh = True
    if expires:
        try:
            deadline = datetime.fromisoformat(expires.replace("Z", "+00:00"))
            fresh = deadline > _now() + timedelta(seconds=60)
        except Exception:
            fresh = False
    if fresh:
        return tokens["accessToken"]
    if not tokens.get("refreshToken"):
        vault.mark(connector_id, status="error", lastError="Refresh token is missing. Reconnect the account.")
        raise RuntimeError("Refresh token is missing. Reconnect the account.")
    client_id, secret, missing = client_credentials()
    if missing:
        raise RuntimeError("Google OAuth client credentials are not configured")
    status, payload = request_json(
        "POST",
        token_url(),
        form={
            "grant_type": "refresh_token",
            "refresh_token": tokens["refreshToken"],
            "client_id": client_id,
            "client_secret": secret,
        },
    )
    if status != 200 or not isinstance(payload, dict) or not payload.get("access_token"):
        vault.mark(connector_id, status="error", lastError="Google token refresh failed. Reconnect the account.")
        record(workspace, "oauth.refresh_failed", {"connectorId": connector_id, "status": status})
        raise RuntimeError("Google token refresh failed. Reconnect the account.")
    expires_in = int(payload.get("expires_in") or 0)
    public = vault.public_account(connector_id) or {}
    vault.save(
        connector_id,
        access_token=str(payload["access_token"]),
        refresh_token=str(payload.get("refresh_token") or ""),
        expires_at=_iso(_now() + timedelta(seconds=max(expires_in, 0))),
        scopes=list(public.get("scopes") or []),
        access=str(public.get("access") or "read"),
        account_id=str(public.get("accountId") or ""),
        account_label=str(public.get("accountLabel") or ""),
        status="connected",
    )
    record(workspace, "oauth.refreshed", {"connectorId": connector_id})
    refreshed = vault.tokens(connector_id)
    assert refreshed is not None
    return refreshed["accessToken"]


def revoke_google(workspace: Path, connector_id: str) -> dict[str, Any]:
    vault = ConnectVault(workspace)
    tokens = vault.tokens(connector_id)
    revoked = False
    revoke_error = ""
    if tokens:
        token = tokens.get("refreshToken") or tokens.get("accessToken") or ""
        if token:
            status, _payload = request_json("POST", revoke_url(), form={"token": token})
            revoked = status in {200, 204}
            if not revoked:
                revoke_error = f"Google revoke returned HTTP {status}"
    removed = vault.delete(connector_id)
    record(
        workspace,
        "oauth.disconnected",
        {"connectorId": connector_id, "providerRevoked": revoked, "removed": removed},
    )
    return {"ok": removed, "removed": removed, "providerRevoked": revoked, "revokeError": revoke_error}
