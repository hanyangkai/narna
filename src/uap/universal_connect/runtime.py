"""Execute a connector action only after connection, scope, and approval checks."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import google_api
from .audit import recent, record
from .manifests import CONNECTORS, catalog, manifest
from .oauth import configured, refresh_access_token
from .vault import ConnectVault

READ_ACTIONS = {
    "gmail.search": ("gmail", "https://www.googleapis.com/auth/gmail.readonly"),
    "gmail.read": ("gmail", "https://www.googleapis.com/auth/gmail.readonly"),
    "drive.search": ("drive", "https://www.googleapis.com/auth/drive.readonly"),
    "drive.read": ("drive", "https://www.googleapis.com/auth/drive.readonly"),
    "calendar.list": ("calendar", "https://www.googleapis.com/auth/calendar.readonly"),
}
WRITE_ACTIONS = {
    "gmail.send": ("gmail", "https://www.googleapis.com/auth/gmail.send"),
    "calendar.create": ("calendar", "https://www.googleapis.com/auth/calendar.events"),
}
TOOL_ACTIONS = {
    "gmail_search": "gmail.search",
    "gmail_read": "gmail.read",
    "gmail_send": "gmail.send",
    "drive_search": "drive.search",
    "drive_read": "drive.read",
    "calendar_list": "calendar.list",
    "calendar_create": "calendar.create",
}

TOOL_SPECS = [
    {
        "name": "gmail_search",
        "description": "Search the connected Gmail account. Returns message ids, subjects, and snippets. If Gmail is not connected, the result says so.",
        "parameters": {"query": "string", "limit": "number"},
    },
    {
        "name": "gmail_read",
        "description": "Read one Gmail message from the connected account.",
        "parameters": {"message_id": "string"},
    },
    {
        "name": "gmail_send",
        "description": "Send an email from the connected Gmail account. This action requires approval and the send permission.",
        "parameters": {"to": "string", "subject": "string", "body": "string"},
    },
    {
        "name": "drive_search",
        "description": "Search Google Drive files by name in the connected account.",
        "parameters": {"query": "string", "limit": "number"},
    },
    {
        "name": "drive_read",
        "description": "Read text from a Google Drive file or Google Doc.",
        "parameters": {"file_id": "string"},
    },
    {
        "name": "calendar_list",
        "description": "List events on the connected primary Google Calendar. time_min and time_max are optional RFC3339 timestamps.",
        "parameters": {"time_min": "string", "time_max": "string", "limit": "number"},
    },
    {
        "name": "calendar_create",
        "description": "Create an event on the connected primary Google Calendar. This action requires approval and the calendar write permission.",
        "parameters": {"summary": "string", "start": "string", "end": "string", "description": "string"},
    },
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def list_accounts(workspace: str | Path) -> list[dict[str, Any]]:
    return ConnectVault(workspace).list_public()


def list_tools(workspace: str | Path) -> list[dict[str, Any]]:
    connected = {row["connectorId"] for row in list_accounts(workspace) if row.get("status") == "connected"}
    tools = []
    for spec in CONNECTORS.values():
        for action in spec["actions"]:
            tools.append(
                {
                    "tool": action["tool"],
                    "action": action["id"],
                    "connectorId": spec["id"],
                    "access": action["access"],
                    "connected": spec["id"] in connected,
                }
            )
    return tools


def connection_catalog(workspace: str | Path) -> dict[str, Any]:
    accounts = {row["connectorId"]: row for row in list_accounts(workspace)}
    payload = catalog()
    oauth_ready = configured()
    for row in payload["connectors"]:
        account = accounts.get(row["id"])
        if not row["implemented"]:
            row["status"] = "not_available"
        elif account:
            row["status"] = account.get("status") or "connected"
            row["account"] = account
        elif not oauth_ready:
            row["status"] = "needs_operator_credentials"
        else:
            row["status"] = "disconnected"
    payload["oauthConfigured"] = oauth_ready
    payload["accounts"] = list(accounts.values())
    return payload


def _scope_ok(account: dict[str, Any], scope: str) -> bool:
    granted = {str(item) for item in (account.get("scopes") or [])}
    return scope in granted


def execute_action(
    workspace: str | Path,
    action: str,
    args: dict[str, Any] | None = None,
    *,
    approved: bool = False,
    actor: str = "workspace",
) -> dict[str, Any]:
    args = dict(args or {})
    workspace = Path(workspace)
    spec = READ_ACTIONS.get(action) or WRITE_ACTIONS.get(action)
    if not spec:
        known = manifest(action)
        if known and not known.get("implemented"):
            return {"ok": False, "code": "not_available", "error": f"{known['name']} is not available to connect yet."}
        return {"ok": False, "code": "unknown_action", "error": f"unknown action: {action}"}
    connector_id, scope = spec
    if action in WRITE_ACTIONS and not approved:
        record(workspace, "action.approval_required", {"action": action, "connectorId": connector_id, "actor": actor})
        return {
            "ok": False,
            "code": "approval_required",
            "needsApproval": True,
            "connectorId": connector_id,
            "error": "This action changes an external account and needs approval before it runs.",
        }
    vault = ConnectVault(workspace)
    account = vault.public_account(connector_id)
    if not account:
        record(workspace, "action.not_connected", {"action": action, "connectorId": connector_id, "actor": actor})
        return {
            "ok": False,
            "code": "not_connected",
            "connectorId": connector_id,
            "connectPath": "/app/connections",
            "error": f"{CONNECTORS[connector_id]['name']} is not connected. Connect it in Connections.",
        }
    if not _scope_ok(account, scope):
        record(workspace, "action.insufficient_scope", {"action": action, "connectorId": connector_id, "actor": actor})
        return {
            "ok": False,
            "code": "insufficient_scope",
            "connectorId": connector_id,
            "requiredScope": scope,
            "error": f"The connected {CONNECTORS[connector_id]['name']} account did not grant {scope}. Reconnect and allow that permission.",
        }
    try:
        token = refresh_access_token(workspace, connector_id)
        result = _dispatch(action, token, args)
    except Exception as exc:
        result = {"ok": False, "code": "execution_failed", "error": str(exc)}
    vault.mark(
        connector_id,
        lastUsedAt=_now(),
        lastError="" if result.get("ok") else str(result.get("error") or "action failed"),
        status="connected" if result.get("ok") else account.get("status") or "connected",
    )
    record(
        workspace,
        "action.completed" if result.get("ok") else "action.failed",
        {
            "action": action,
            "connectorId": connector_id,
            "actor": actor,
            "ok": bool(result.get("ok")),
            "code": result.get("code") or "",
            "accountLabel": account.get("accountLabel") or "",
        },
    )
    result["connectorId"] = connector_id
    result["accountLabel"] = account.get("accountLabel") or ""
    return result


def _dispatch(action: str, token: str, args: dict[str, Any]) -> dict[str, Any]:
    if action == "gmail.search":
        return google_api.gmail_search(token, str(args.get("query") or ""), int(args.get("limit") or 10))
    if action == "gmail.read":
        return google_api.gmail_read(token, str(args.get("message_id") or args.get("id") or ""))
    if action == "gmail.send":
        return google_api.gmail_send(token, str(args.get("to") or ""), str(args.get("subject") or ""), str(args.get("body") or ""))
    if action == "drive.search":
        return google_api.drive_search(token, str(args.get("query") or ""), int(args.get("limit") or 10))
    if action == "drive.read":
        return google_api.drive_read(token, str(args.get("file_id") or args.get("id") or ""))
    if action == "calendar.list":
        return google_api.calendar_list(
            token,
            str(args.get("time_min") or ""),
            str(args.get("time_max") or ""),
            int(args.get("limit") or 10),
        )
    if action == "calendar.create":
        return google_api.calendar_create(
            token,
            str(args.get("summary") or ""),
            str(args.get("start") or ""),
            str(args.get("end") or ""),
            str(args.get("description") or ""),
        )
    return {"ok": False, "code": "unknown_action", "error": f"unknown action: {action}"}


def test_connection(workspace: str | Path, connector_id: str) -> dict[str, Any]:
    workspace = Path(workspace)
    if connector_id not in CONNECTORS:
        return {"ok": False, "code": "not_available", "error": "This connector cannot be tested because it is not implemented."}
    vault = ConnectVault(workspace)
    account = vault.public_account(connector_id)
    if not account:
        return {"ok": False, "code": "not_connected", "error": "Connect the account before testing it."}
    try:
        token = refresh_access_token(workspace, connector_id)
        identity = google_api.account_identity(token)
    except Exception as exc:
        identity = {"ok": False, "error": str(exc)}
    ok = bool(identity.get("ok"))
    vault.mark(
        connector_id,
        lastTestAt=_now(),
        status="connected" if ok else "error",
        lastError="" if ok else str(identity.get("error") or "connection test failed"),
        accountLabel=identity.get("accountLabel") or account.get("accountLabel"),
        accountId=identity.get("accountId") or account.get("accountId"),
    )
    record(workspace, "connection.tested", {"connectorId": connector_id, "ok": ok})
    public = vault.public_account(connector_id)
    return {"ok": ok, "account": public, "error": "" if ok else str(identity.get("error") or "connection test failed")}


def activity(workspace: str | Path, limit: int = 50) -> list[dict[str, Any]]:
    return recent(workspace, limit)
