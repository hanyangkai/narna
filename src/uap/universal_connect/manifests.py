"""Versioned connector manifests. Status here is capability, not a live connection."""

from __future__ import annotations

from typing import Any

MANIFEST_VERSION = "1"

# Phase-1 Google connectors can run when operator OAuth credentials exist.
# Every other row is listed so the catalog is honest about what is not wired yet.

GOOGLE_READ = {
    "gmail": ["https://www.googleapis.com/auth/gmail.readonly"],
    "drive": ["https://www.googleapis.com/auth/drive.readonly"],
    "calendar": ["https://www.googleapis.com/auth/calendar.readonly"],
}
GOOGLE_WRITE = {
    "gmail": ["https://www.googleapis.com/auth/gmail.send"],
    "drive": [],
    "calendar": ["https://www.googleapis.com/auth/calendar.events"],
}
IDENTITY_SCOPES = ["openid", "email"]


def _google(
    connector_id: str,
    name: str,
    description: str,
    actions: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "id": connector_id,
        "name": name,
        "category": "google",
        "description": description,
        "authType": "oauth2",
        "implemented": True,
        "pkce": True,
        "readScopes": GOOGLE_READ[connector_id],
        "writeScopes": GOOGLE_WRITE[connector_id],
        "actions": actions,
        "permissions": ["read"] + (["write"] if GOOGLE_WRITE[connector_id] else []),
    }


CONNECTORS: dict[str, dict[str, Any]] = {
    "gmail": _google(
        "gmail",
        "Gmail",
        "Read mail in the connected Google account. Sending requires approval.",
        [
            {"id": "gmail.search", "tool": "gmail_search", "access": "read", "summary": "Search messages"},
            {"id": "gmail.read", "tool": "gmail_read", "access": "read", "summary": "Read one message"},
            {"id": "gmail.send", "tool": "gmail_send", "access": "write", "summary": "Send a message after approval"},
        ],
    ),
    "drive": _google(
        "drive",
        "Google Drive",
        "Find files and read text or Google Docs content.",
        [
            {"id": "drive.search", "tool": "drive_search", "access": "read", "summary": "Search files"},
            {"id": "drive.read", "tool": "drive_read", "access": "read", "summary": "Read file text"},
        ],
    ),
    "calendar": _google(
        "calendar",
        "Google Calendar",
        "Read events on the primary calendar. Creating an event requires approval.",
        [
            {"id": "calendar.list", "tool": "calendar_list", "access": "read", "summary": "List events"},
            {"id": "calendar.create", "tool": "calendar_create", "access": "write", "summary": "Create an event after approval"},
        ],
    ),
}

# Catalog-only providers. They are not connectable in this release.
_PENDING = [
    ("docs", "Google Docs", "google", "Document read is not wired to Universal Connect yet."),
    ("sheets", "Google Sheets", "google", "Spreadsheet read is not wired to Universal Connect yet."),
    ("outlook", "Outlook", "microsoft", "Microsoft 365 connectors are not implemented yet."),
    ("onedrive", "OneDrive", "microsoft", "Microsoft 365 connectors are not implemented yet."),
    ("teams", "Microsoft Teams", "microsoft", "Microsoft 365 connectors are not implemented yet."),
    ("excel", "Excel", "microsoft", "Microsoft 365 connectors are not implemented yet."),
    ("sharepoint", "SharePoint", "microsoft", "Microsoft 365 connectors are not implemented yet."),
    ("slack", "Slack", "productivity", "Slack OAuth for the workspace is not implemented yet."),
    ("notion", "Notion", "productivity", "Notion page access is not implemented yet."),
    ("trello", "Trello", "productivity", "Trello is not implemented yet."),
    ("linear", "Linear", "productivity", "Linear is not implemented yet."),
    ("hubspot", "HubSpot", "business", "HubSpot CRM actions are not implemented yet."),
    ("salesforce", "Salesforce", "business", "Salesforce is not implemented yet."),
    ("shopify", "Shopify", "commerce", "Shopify requires a partner app and is not implemented yet."),
    ("meta", "Meta", "social", "Facebook and Instagram stay in the shop workspace."),
]


def pending_manifests() -> list[dict[str, Any]]:
    rows = []
    for connector_id, name, category, description in _PENDING:
        rows.append(
            {
                "id": connector_id,
                "name": name,
                "category": category,
                "description": description,
                "authType": "oauth2",
                "implemented": False,
                "actions": [],
                "permissions": [],
            }
        )
    return rows


def manifest(connector_id: str) -> dict[str, Any] | None:
    if connector_id in CONNECTORS:
        return CONNECTORS[connector_id]
    for row in pending_manifests():
        if row["id"] == connector_id:
            return row
    return None


def scopes_for(connector_id: str, access: str) -> list[str]:
    spec = CONNECTORS[connector_id]
    scopes = list(IDENTITY_SCOPES) + list(spec["readScopes"])
    if access == "read_write":
        scopes.extend(spec["writeScopes"])
    # Preserve order, drop duplicates.
    seen: set[str] = set()
    ordered: list[str] = []
    for scope in scopes:
        if scope not in seen:
            seen.add(scope)
            ordered.append(scope)
    return ordered


def catalog() -> dict[str, Any]:
    connectors = []
    for spec in list(CONNECTORS.values()) + pending_manifests():
        connectors.append(
            {
                "id": spec["id"],
                "name": spec["name"],
                "category": spec["category"],
                "description": spec["description"],
                "authType": spec["authType"],
                "implemented": spec["implemented"],
                "permissions": spec.get("permissions") or [],
                "actions": spec.get("actions") or [],
                "manifestVersion": MANIFEST_VERSION,
            }
        )
    return {"manifestVersion": MANIFEST_VERSION, "connectors": connectors}
