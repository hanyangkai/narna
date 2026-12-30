"""OAuth and credential settings for each Universal Connect provider."""

from __future__ import annotations

import os
from typing import Any

from .manifests import CONNECTORS


def http_origin() -> str:
    return (os.environ.get("NARNA_CONNECT_HTTP_ORIGIN") or "").strip().rstrip("/")


def _env(*names: str) -> str:
    for name in names:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return ""


OAUTH_PROVIDERS: dict[str, dict[str, Any]] = {
    "microsoft": {
        "client": ("NARNA_MICROSOFT_CLIENT_ID", "NARNA_MICROSOFT_CLIENT_SECRET"),
        "authorize": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "token": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "revoke": "",
        "pkce": True,
        "tokenAuth": "body",
    },
    "slack": {
        "client": ("NARNA_SLACK_CLIENT_ID", "NARNA_SLACK_CLIENT_SECRET", "SLACK_CLIENT_ID", "SLACK_CLIENT_SECRET"),
        "authorize": "https://slack.com/oauth/v2/authorize",
        "token": "https://slack.com/api/oauth.v2.access",
        "revoke": "https://slack.com/api/auth.revoke",
        "pkce": True,
        "tokenAuth": "body",
    },
    "notion": {
        "client": ("NARNA_NOTION_CLIENT_ID", "NARNA_NOTION_CLIENT_SECRET", "NOTION_CLIENT_ID", "NOTION_CLIENT_SECRET"),
        "authorize": "https://api.notion.com/v1/oauth/authorize",
        "token": "https://api.notion.com/v1/oauth/token",
        "revoke": "",
        "pkce": False,
        "tokenAuth": "basic",
    },
    "linear": {
        "client": ("NARNA_LINEAR_CLIENT_ID", "NARNA_LINEAR_CLIENT_SECRET", "LINEAR_CLIENT_ID", "LINEAR_CLIENT_SECRET"),
        "authorize": "https://linear.app/oauth/authorize",
        "token": "https://api.linear.app/oauth/token",
        "revoke": "",
        "pkce": True,
        "tokenAuth": "body",
    },
    "asana": {
        "client": ("NARNA_ASANA_CLIENT_ID", "NARNA_ASANA_CLIENT_SECRET"),
        "authorize": "https://app.asana.com/-/oauth_authorize",
        "token": "https://app.asana.com/-/oauth_token",
        "revoke": "",
        "pkce": False,
        "tokenAuth": "body",
    },
    "hubspot": {
        "client": ("NARNA_HUBSPOT_CLIENT_ID", "NARNA_HUBSPOT_CLIENT_SECRET", "HUBSPOT_CLIENT_ID", "HUBSPOT_CLIENT_SECRET"),
        "authorize": "https://app.hubspot.com/oauth/authorize",
        "token": "https://api.hubapi.com/oauth/v1/token",
        "revoke": "",
        "pkce": False,
        "tokenAuth": "body",
    },
    "salesforce": {
        "client": ("NARNA_SALESFORCE_CLIENT_ID", "NARNA_SALESFORCE_CLIENT_SECRET", "SALESFORCE_CLIENT_ID", "SALESFORCE_CLIENT_SECRET"),
        "authorize": "https://login.salesforce.com/services/oauth2/authorize",
        "token": "https://login.salesforce.com/services/oauth2/token",
        "revoke": "https://login.salesforce.com/services/oauth2/revoke",
        "pkce": False,
        "tokenAuth": "body",
    },
}


def provider_of(connector_id: str) -> str:
    return str(CONNECTORS[connector_id]["provider"])


def oauth_credentials(provider: str, workspace: str | None = None) -> tuple[str, str, list[str]]:
    from .oauth_apps import load_oauth_app

    owned = load_oauth_app(workspace, provider)
    if owned:
        return owned[0], owned[1], []
    if provider == "google":
        from .oauth import client_credentials

        return client_credentials()
    spec = OAUTH_PROVIDERS[provider]
    names = list(spec["client"])
    client_id = _env(names[0], names[2] if len(names) > 2 else "")
    secret = _env(names[1], names[3] if len(names) > 3 else "")
    if client_id and secret:
        return client_id, secret, []
    return "", "", [names[0], names[1]]


def connector_ready(connector_id: str, workspace: str | None = None) -> tuple[bool, list[str]]:
    spec = CONNECTORS[connector_id]
    if not spec.get("implemented"):
        return False, []
    if spec["authType"] == "shop":
        return True, []
    if spec["authType"] == "api_key":
        if connector_id == "trello" and not _env("NARNA_TRELLO_API_KEY", "TRELLO_API_KEY"):
            # A caller may still paste a key with the token. The operator key is optional.
            return True, []
        return True, []
    missing = sign_in_missing(connector_id, workspace)
    if missing and spec.get("ownToken"):
        return True, []
    return not missing, missing


def sign_in_missing(connector_id: str, workspace: str | None = None) -> list[str]:
    """What is still not set for the provider's own sign-in page to open."""
    _client_id, _secret, missing = oauth_credentials(CONNECTORS[connector_id]["provider"], workspace)
    return missing


def endpoint(provider: str, kind: str) -> str:
    origin = http_origin()
    spec = OAUTH_PROVIDERS[provider]
    if origin:
        return f"{origin}/{provider}/{kind}"
    return str(spec[kind])
