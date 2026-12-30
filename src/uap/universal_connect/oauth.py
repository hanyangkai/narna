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
    return begin_oauth(workspace, connector_id, access=access, redirect=redirect, principal=principal)


def begin_oauth(
    workspace: Path,
    connector_id: str,
    *,
    access: str,
    redirect: str,
    principal: str,
) -> dict[str, Any]:
    if connector_id not in CONNECTORS:
        raise KeyError("connector is not implemented")
    spec = CONNECTORS[connector_id]
    if not spec.get("implemented"):
        raise ValueError("connector is not implemented")
    if spec["authType"] != "oauth2":
        raise ValueError("this connector does not use browser OAuth")
    if access not in {"read", "read_write"}:
        raise ValueError("access must be read or read_write")
    if access == "read_write" and not spec["writeScopes"]:
        raise ValueError("this connector has no write permission in this release")
    from .providers import oauth_credentials

    provider = str(spec["provider"])
    client_id, _secret, missing = oauth_credentials(provider, str(workspace))
    if missing:
        label = "Google" if provider == "google" else provider
        return {
            "ok": False,
            "ready": False,
            "connectorId": connector_id,
            "missing": missing,
            "redirectUri": redirect,
            "detail": f"{label} OAuth client credentials are not configured. Connection was not started.",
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
    }
    if scopes:
        query["scope"] = " ".join(scopes) if provider != "slack" else ",".join(scopes)
    if provider == "google":
        query.update({"access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"})
    if provider == "notion":
        query["owner"] = "user"
    if spec.get("pkce"):
        query["code_challenge"] = challenge
        query["code_challenge_method"] = "S256"
    if provider == "google":
        start = authorize_url()
    else:
        from .providers import endpoint

        start = endpoint(provider, "authorize")
    record(workspace, "oauth.started", {"connectorId": connector_id, "access": access, "principal": principal})
    return {
        "ok": True,
        "ready": False,
        "connectorId": connector_id,
        "authorizeUrl": f"{start}?{urlencode(query)}",
        "detail": "The account stays disconnected until the provider returns a token and the account identity is verified.",
    }


def pending_connect_state(state: str) -> bool:
    pending = _load_states().get(str(state or ""))
    return isinstance(pending, dict)


def drop_connect_state(state: str) -> None:
    states = _load_states()
    if str(state or "") in states:
        states.pop(str(state), None)
        _save_states(states)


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
    return finish_oauth(code=code, state=state)


def finish_oauth(*, code: str, state: str) -> dict[str, Any]:
    pending = _consume_state(state)
    connector_id = str(pending.get("connectorId") or "")
    if connector_id not in CONNECTORS:
        raise ValueError("connector is not implemented")
    workspace = Path(str(pending.get("workspace") or ""))
    provider = str(CONNECTORS[connector_id]["provider"])
    from .providers import endpoint, oauth_credentials

    client_id, secret, missing = oauth_credentials(provider, str(workspace))
    if missing:
        raise RuntimeError("OAuth client credentials are not configured")
    verifier = unseal(str(pending.get("verifier") or ""))
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": str(pending.get("redirectUri") or ""),
        "client_id": client_id,
        "client_secret": secret,
    }
    if CONNECTORS[connector_id].get("pkce"):
        form["code_verifier"] = verifier
    token_endpoint = token_url() if provider == "google" else endpoint(provider, "token")
    headers = None
    payload_json = None
    if provider == "notion":
        import base64

        basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
        headers = {"Authorization": f"Basic {basic}"}
        payload_json = {"grant_type": "authorization_code", "code": code, "redirect_uri": form["redirect_uri"]}
        form = None
    status, payload = request_json("POST", token_endpoint, headers=headers, form=form, payload=payload_json)
    if status != 200 or not isinstance(payload, dict) or payload.get("ok") is False:
        record(workspace, "oauth.failed", {"connectorId": connector_id, "status": status})
        raise RuntimeError("Provider token exchange failed")
    access_token = str(payload.get("access_token") or "").strip()
    if not access_token and isinstance(payload.get("authed_user"), dict):
        access_token = str(payload["authed_user"].get("access_token") or "").strip()
    if not access_token:
        raise RuntimeError("Provider did not return an access token")
    refresh_token = str(payload.get("refresh_token") or "").strip()
    expires_in = int(payload.get("expires_in") or 0)
    expires_at = _iso(_now() + timedelta(seconds=expires_in)) if expires_in else ""
    granted_raw = str(payload.get("scope") or "")
    granted = [item for item in granted_raw.replace(",", " ").split() if item]
    requested = [str(item) for item in (pending.get("scopes") or [])]
    scopes = granted or requested
    if not scopes:
        # Notion has no scopes and names none. What the owner chose is all there is to keep.
        spec = CONNECTORS[connector_id]
        scopes = [*spec["readScopes"], *(spec["writeScopes"] if pending.get("access") == "read_write" else [])]
    meta: dict[str, Any] = {}
    if payload.get("instance_url"):
        meta["instanceUrl"] = str(payload.get("instance_url"))
    from .provider_api import identity_for

    identity = identity_for(provider, access_token, meta)
    if not identity.get("ok"):
        record(workspace, "oauth.identity_failed", {"connectorId": connector_id})
        raise RuntimeError(str(identity.get("error") or "Account identity could not be verified"))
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
        meta=meta,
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
    if fresh or not expires:
        return tokens["accessToken"]
    if not tokens.get("refreshToken"):
        vault.mark(connector_id, status="error", lastError="Refresh token is missing. Reconnect the account.")
        raise RuntimeError("Refresh token is missing. Reconnect the account.")
    provider = str(CONNECTORS[connector_id]["provider"])
    from .providers import endpoint, oauth_credentials

    client_id, secret, missing = oauth_credentials(provider, str(workspace))
    if missing:
        raise RuntimeError("OAuth client credentials are not configured")
    refresh_form = {
        "grant_type": "refresh_token",
        "refresh_token": tokens["refreshToken"],
        "client_id": client_id,
        "client_secret": secret,
    }
    if provider == "microsoft":
        refresh_form["scope"] = " ".join(str(item) for item in (vault.public_account(connector_id) or {}).get("scopes") or [])
    status, payload = request_json(
        "POST",
        token_url() if provider == "google" else endpoint(provider, "token"),
        form=refresh_form,
    )
    if status != 200 or not isinstance(payload, dict) or not payload.get("access_token"):
        vault.mark(connector_id, status="error", lastError="Token refresh failed. Reconnect the account.")
        record(workspace, "oauth.refresh_failed", {"connectorId": connector_id, "status": status})
        raise RuntimeError("Token refresh failed. Reconnect the account.")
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
    return revoke_connection(workspace, connector_id)


def revoke_connection(workspace: Path, connector_id: str) -> dict[str, Any]:
    vault = ConnectVault(workspace)
    tokens = vault.tokens(connector_id)
    revoked = False
    revoke_error = ""
    provider = str((CONNECTORS.get(connector_id) or {}).get("provider") or "")
    if tokens and provider == "google":
        token = tokens.get("refreshToken") or tokens.get("accessToken") or ""
        if token:
            status, _payload = request_json("POST", revoke_url(), form={"token": token})
            revoked = status in {200, 204}
            if not revoked:
                revoke_error = f"Google revoke returned HTTP {status}"
    elif tokens and ((vault.public_account(connector_id) or {}).get("meta") or {}).get("ownToken"):
        # The person made this token and may use it elsewhere, so only the copy here goes.
        revoke_error = "The token still works in the app. Delete it there if nothing else uses it."
    elif tokens and provider in {"slack", "salesforce"}:
        from .providers import endpoint, http_origin

        token = tokens.get("accessToken") or ""
        target = endpoint(provider, "revoke") if http_origin() or provider == "salesforce" else ""
        if provider == "slack" and not http_origin():
            target = "https://slack.com/api/auth.revoke"
        if token and target:
            status, payload = request_json("POST", target, form={"token": token})
            revoked = status in {200, 204} and (not isinstance(payload, dict) or payload.get("ok", True))
            if not revoked:
                revoke_error = f"Provider revoke returned HTTP {status}"
    elif tokens:
        revoke_error = "This provider has no revoke call in this release. The local credential was removed."
    removed = vault.delete(connector_id)
    record(
        workspace,
        "oauth.disconnected",
        {"connectorId": connector_id, "providerRevoked": revoked, "removed": removed},
    )
    return {"ok": removed, "removed": removed, "providerRevoked": revoked, "revokeError": revoke_error}
