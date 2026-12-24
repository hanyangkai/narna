"""Execute a connector action only after connection, scope, and approval checks."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import google_api, provider_api
from .audit import recent, record
from .manifests import CONNECTORS, action_index, catalog, manifest
from .oauth import refresh_access_token
from .providers import connector_ready
from .vault import ConnectVault

_ACTIONS = action_index()
READ_ACTIONS = {
    action_id: (row["connectorId"], row["scope"])
    for action_id, row in _ACTIONS.items()
    if row["access"] == "read"
}
WRITE_ACTIONS = {
    action_id: (row["connectorId"], row["scope"])
    for action_id, row in _ACTIONS.items()
    if row["access"] == "write"
}
TOOL_ACTIONS = {row["tool"]: action_id for action_id, row in _ACTIONS.items()}

_TOOL_PARAMS = {
    "gmail_search": {"query": "string", "limit": "number"},
    "gmail_read": {"message_id": "string"},
    "gmail_send": {"to": "string", "subject": "string", "body": "string"},
    "drive_search": {"query": "string", "limit": "number"},
    "drive_read": {"file_id": "string"},
    "calendar_list": {"time_min": "string", "time_max": "string", "limit": "number"},
    "calendar_create": {"summary": "string", "start": "string", "end": "string", "description": "string"},
    "docs_search": {"query": "string", "limit": "number"},
    "docs_read": {"document_id": "string"},
    "sheets_search": {"query": "string", "limit": "number"},
    "sheets_read": {"spreadsheet_id": "string", "range": "string"},
    "outlook_search": {"query": "string", "limit": "number"},
    "outlook_read": {"message_id": "string"},
    "outlook_send": {"to": "string", "subject": "string", "body": "string"},
    "onedrive_search": {"query": "string", "limit": "number"},
    "onedrive_read": {"file_id": "string"},
    "ms_calendar_list": {"limit": "number"},
    "ms_calendar_create": {"summary": "string", "start": "string", "end": "string"},
    "teams_list": {},
    "excel_search": {"query": "string", "limit": "number"},
    "excel_read": {"file_id": "string"},
    "sharepoint_search": {"query": "string"},
    "slack_channels": {"limit": "number"},
    "slack_history": {"channel_id": "string", "limit": "number"},
    "slack_send": {"channel_id": "string", "text": "string"},
    "notion_search": {"query": "string", "limit": "number"},
    "notion_read": {"page_id": "string"},
    "linear_issues": {"limit": "number"},
    "asana_tasks": {"limit": "number"},
    "hubspot_contacts": {"limit": "number"},
    "hubspot_update": {"contact_id": "string", "email": "string"},
    "salesforce_contacts": {"limit": "number"},
    "trello_boards": {},
    "trello_cards": {"board_id": "string"},
    "shopify_products": {"limit": "number"},
    "shopify_orders": {"limit": "number"},
    "woocommerce_orders": {"limit": "number"},
    "telegram_me": {},
    "telegram_updates": {"limit": "number"},
    "telegram_send": {"chat_id": "string", "text": "string"},
    "stripe_balance": {},
    "stripe_charges": {"limit": "number"},
    "discord_me": {},
    "discord_guilds": {},
    "discord_send": {"channel_id": "string", "text": "string"},
}

TOOL_SPECS = []
for _spec in CONNECTORS.values():
    for _action in _spec["actions"]:
        TOOL_SPECS.append(
            {
                "name": _action["tool"],
                "description": f"{_spec['name']}: {_action['summary']}. If the account is not connected, the result says so.",
                "parameters": _TOOL_PARAMS.get(_action["tool"], {}),
            }
        )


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
    any_ready = False
    for row in payload["connectors"]:
        account = accounts.get(row["id"])
        ready, missing = connector_ready(row["id"], str(workspace))
        row["missing"] = missing
        if not row.get("implemented"):
            row["status"] = "not_available"
        elif account:
            row["status"] = account.get("status") or "connected"
            row["account"] = account
        elif row["authType"] == "shop":
            row["status"] = "managed_in_shop"
        elif not ready:
            row["status"] = "needs_operator_credentials"
        else:
            row["status"] = "disconnected"
            any_ready = True
        if ready and row.get("implemented"):
            any_ready = True
    from .oauth_apps import configured_providers

    payload["oauthConfigured"] = any_ready
    payload["accounts"] = list(accounts.values())
    payload["oauthApps"] = configured_providers(workspace)
    return payload


def _scope_ok(account: dict[str, Any], scope: str) -> bool:
    granted = [str(item) for item in (account.get("scopes") or [])]
    if scope in granted:
        return True
    return any(item.endswith("/" + scope) or item.endswith(scope) for item in granted)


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
            "connectPath": "/connections",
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
        result = _dispatch(action, token, args, account.get("meta") or {}, vault.tokens(connector_id) or {})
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
    from uap.secret_scrub import scrub

    cleaned = scrub(result)
    return cleaned if isinstance(cleaned, dict) else result


def _dispatch(action: str, token: str, args: dict[str, Any], meta: dict[str, Any], secrets: dict[str, str]) -> dict[str, Any]:
    limit = args.get("limit") or 10
    if action == "docs.search":
        return google_api.docs_search(token, str(args.get("query") or ""), int(limit))
    if action == "docs.read":
        return google_api.docs_read(token, str(args.get("document_id") or args.get("id") or ""))
    if action == "sheets.search":
        return google_api.sheets_search(token, str(args.get("query") or ""), int(limit))
    if action == "sheets.read":
        return google_api.sheets_read(token, str(args.get("spreadsheet_id") or ""), str(args.get("range") or ""))
    if action == "outlook.search":
        return provider_api.outlook_search(token, str(args.get("query") or ""), int(limit))
    if action == "outlook.read":
        return provider_api.outlook_read(token, str(args.get("message_id") or ""))
    if action == "outlook.send":
        return provider_api.outlook_send(token, str(args.get("to") or ""), str(args.get("subject") or ""), str(args.get("body") or ""))
    if action == "onedrive.search":
        return provider_api.onedrive_search(token, str(args.get("query") or ""), int(limit))
    if action == "onedrive.read":
        return provider_api.onedrive_read(token, str(args.get("file_id") or ""))
    if action == "ms_calendar.list":
        return provider_api.ms_calendar_list(token, int(limit))
    if action == "ms_calendar.create":
        return provider_api.ms_calendar_create(token, str(args.get("summary") or ""), str(args.get("start") or ""), str(args.get("end") or ""))
    if action == "teams.list":
        return provider_api.teams_list(token)
    if action == "excel.search":
        return provider_api.excel_search(token, str(args.get("query") or ""), int(limit))
    if action == "excel.read":
        return provider_api.excel_read(token, str(args.get("file_id") or ""))
    if action == "sharepoint.search":
        return provider_api.sharepoint_search(token, str(args.get("query") or ""))
    if action == "slack.channels":
        return provider_api.slack_channels(token, int(limit))
    if action == "slack.history":
        return provider_api.slack_history(token, str(args.get("channel_id") or ""), int(limit))
    if action == "slack.send":
        return provider_api.slack_send(token, str(args.get("channel_id") or ""), str(args.get("text") or ""))
    if action == "notion.search":
        return provider_api.notion_search(token, str(args.get("query") or ""), int(limit))
    if action == "notion.read":
        return provider_api.notion_read(token, str(args.get("page_id") or ""))
    if action == "linear.issues":
        return provider_api.linear_issues(token, int(limit))
    if action == "asana.tasks":
        return provider_api.asana_tasks(token, int(limit))
    if action == "hubspot.contacts":
        return provider_api.hubspot_contacts(token, int(limit))
    if action == "hubspot.update":
        return provider_api.hubspot_update(token, str(args.get("contact_id") or ""), str(args.get("email") or ""))
    if action == "salesforce.contacts":
        return provider_api.salesforce_contacts(token, str(meta.get("instanceUrl") or ""), int(limit))
    if action == "trello.boards":
        return provider_api.trello_boards(token, str(secrets.get("refreshToken") or ""))
    if action == "trello.cards":
        return provider_api.trello_cards(token, str(secrets.get("refreshToken") or ""), str(args.get("board_id") or ""))
    if action == "shopify.products":
        return provider_api.shopify_products(str(meta.get("shop") or ""), token, int(limit))
    if action == "shopify.orders":
        return provider_api.shopify_orders(str(meta.get("shop") or ""), token, int(limit))
    if action == "woocommerce.orders":
        return provider_api.woocommerce_orders(str(meta.get("storeUrl") or ""), token, str(secrets.get("refreshToken") or ""), int(limit))
    if action == "telegram.me":
        return provider_api.telegram_identity(token)
    if action == "telegram.updates":
        return provider_api.telegram_updates(token, int(limit))
    if action == "telegram.send":
        return provider_api.telegram_send(token, str(args.get("chat_id") or ""), str(args.get("text") or ""))
    if action == "stripe.balance":
        return provider_api.stripe_balance(token)
    if action == "stripe.charges":
        return provider_api.stripe_charges(token, int(limit))
    if action == "discord.me":
        return provider_api.discord_identity(token)
    if action == "discord.guilds":
        return provider_api.discord_guilds(token)
    if action == "discord.send":
        return provider_api.discord_send(token, str(args.get("channel_id") or ""), str(args.get("text") or ""))
    # Google actions that existed before the multi-provider dispatch.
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
    spec = CONNECTORS.get(connector_id)
    if spec is None or not spec.get("implemented") or spec.get("authType") == "shop":
        return {"ok": False, "code": "not_available", "error": "This connector cannot be tested from Connections."}
    vault = ConnectVault(workspace)
    account = vault.public_account(connector_id)
    if not account:
        return {"ok": False, "code": "not_connected", "error": "Connect the account before testing it."}
    try:
        token = refresh_access_token(workspace, connector_id)
        provider = str(CONNECTORS[connector_id]["provider"])
        if CONNECTORS[connector_id]["authType"] == "api_key":
            identity = {"ok": True, "accountId": account.get("accountId"), "accountLabel": account.get("accountLabel")}
            # Re-verify credential connectors with a live provider call.
            secrets_row = vault.tokens(connector_id) or {}
            meta = account.get("meta") or {}
            if connector_id == "trello":
                identity = provider_api.trello_identity(token, str(secrets_row.get("refreshToken") or ""))
            elif connector_id == "shopify":
                identity = provider_api.shopify_identity(str(meta.get("shop") or ""), token)
            elif connector_id == "woocommerce":
                identity = provider_api.woocommerce_identity(str(meta.get("storeUrl") or ""), token, str(secrets_row.get("refreshToken") or ""))
            elif connector_id == "telegram":
                identity = provider_api.telegram_identity(token)
            elif connector_id == "stripe":
                identity = provider_api.stripe_identity(token)
            elif connector_id == "discord":
                identity = provider_api.discord_identity(token)
        else:
            identity = provider_api.identity_for(provider, token, account.get("meta") or {})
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
