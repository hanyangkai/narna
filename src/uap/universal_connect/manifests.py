"""Versioned connector manifests. Status here is capability, not a live connection."""

from __future__ import annotations

from typing import Any

MANIFEST_VERSION = "2"

GOOGLE_IDENTITY = ["openid", "email"]


def _action(action_id: str, tool: str, access: str, summary: str, scope: str) -> dict[str, str]:
    return {"id": action_id, "tool": tool, "access": access, "summary": summary, "scope": scope}


def _connector(
    connector_id: str,
    name: str,
    category: str,
    description: str,
    *,
    auth_type: str,
    provider: str,
    actions: list[dict[str, str]],
    read_scopes: list[str],
    write_scopes: list[str] | None = None,
    credential_fields: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    writes = write_scopes or []
    return {
        "id": connector_id,
        "name": name,
        "category": category,
        "description": description,
        "authType": auth_type,
        "provider": provider,
        "implemented": True,
        "pkce": provider in {"google", "microsoft", "slack", "linear"},
        "readScopes": read_scopes,
        "writeScopes": writes,
        "actions": actions,
        "permissions": ["read"] + (["write"] if writes or any(item["access"] == "write" for item in actions) else []),
        "credentialFields": credential_fields or [],
    }


CONNECTORS: dict[str, dict[str, Any]] = {}


def _add(spec: dict[str, Any]) -> None:
    CONNECTORS[spec["id"]] = spec


_add(_connector(
    "gmail", "Gmail", "google",
    "Read mail in the connected Google account. Sending requires approval.",
    auth_type="oauth2", provider="google",
    read_scopes=["https://www.googleapis.com/auth/gmail.readonly"],
    write_scopes=["https://www.googleapis.com/auth/gmail.send"],
    actions=[
        _action("gmail.search", "gmail_search", "read", "Search messages", "https://www.googleapis.com/auth/gmail.readonly"),
        _action("gmail.read", "gmail_read", "read", "Read one message", "https://www.googleapis.com/auth/gmail.readonly"),
        _action("gmail.send", "gmail_send", "write", "Send a message after approval", "https://www.googleapis.com/auth/gmail.send"),
    ],
))
_add(_connector(
    "drive", "Google Drive", "google",
    "Find files and read text or Google Docs content.",
    auth_type="oauth2", provider="google",
    read_scopes=["https://www.googleapis.com/auth/drive.readonly"],
    actions=[
        _action("drive.search", "drive_search", "read", "Search files", "https://www.googleapis.com/auth/drive.readonly"),
        _action("drive.read", "drive_read", "read", "Read file text", "https://www.googleapis.com/auth/drive.readonly"),
    ],
))
_add(_connector(
    "calendar", "Google Calendar", "google",
    "Read events on the primary calendar. Creating an event requires approval.",
    auth_type="oauth2", provider="google",
    read_scopes=["https://www.googleapis.com/auth/calendar.readonly"],
    write_scopes=["https://www.googleapis.com/auth/calendar.events"],
    actions=[
        _action("calendar.list", "calendar_list", "read", "List events", "https://www.googleapis.com/auth/calendar.readonly"),
        _action("calendar.create", "calendar_create", "write", "Create an event after approval", "https://www.googleapis.com/auth/calendar.events"),
    ],
))
_add(_connector(
    "docs", "Google Docs", "google",
    "Find Google Docs and read their text.",
    auth_type="oauth2", provider="google",
    read_scopes=["https://www.googleapis.com/auth/documents.readonly", "https://www.googleapis.com/auth/drive.readonly"],
    actions=[
        _action("docs.search", "docs_search", "read", "Search documents", "https://www.googleapis.com/auth/drive.readonly"),
        _action("docs.read", "docs_read", "read", "Read document text", "https://www.googleapis.com/auth/documents.readonly"),
    ],
))
_add(_connector(
    "sheets", "Google Sheets", "google",
    "Find spreadsheets and read cell values.",
    auth_type="oauth2", provider="google",
    read_scopes=["https://www.googleapis.com/auth/spreadsheets.readonly", "https://www.googleapis.com/auth/drive.readonly"],
    actions=[
        _action("sheets.search", "sheets_search", "read", "Search spreadsheets", "https://www.googleapis.com/auth/drive.readonly"),
        _action("sheets.read", "sheets_read", "read", "Read spreadsheet values", "https://www.googleapis.com/auth/spreadsheets.readonly"),
    ],
))

_MS_READ = {
    "outlook": ["offline_access", "User.Read", "Mail.Read"],
    "onedrive": ["offline_access", "User.Read", "Files.Read"],
    "microsoft_calendar": ["offline_access", "User.Read", "Calendars.Read"],
    "teams": ["offline_access", "User.Read", "Team.ReadBasic.All"],
    "excel": ["offline_access", "User.Read", "Files.Read"],
    "sharepoint": ["offline_access", "User.Read", "Sites.Read.All"],
}
_MS_WRITE = {
    "outlook": ["Mail.Send"],
    "microsoft_calendar": ["Calendars.ReadWrite"],
}

_add(_connector(
    "outlook", "Outlook", "microsoft",
    "Read Outlook mail. Sending requires approval. Microsoft may require admin consent.",
    auth_type="oauth2", provider="microsoft",
    read_scopes=_MS_READ["outlook"], write_scopes=_MS_WRITE["outlook"],
    actions=[
        _action("outlook.search", "outlook_search", "read", "Search mail", "Mail.Read"),
        _action("outlook.read", "outlook_read", "read", "Read one message", "Mail.Read"),
        _action("outlook.send", "outlook_send", "write", "Send mail after approval", "Mail.Send"),
    ],
))
_add(_connector(
    "onedrive", "OneDrive", "microsoft",
    "Search OneDrive and read text files.",
    auth_type="oauth2", provider="microsoft",
    read_scopes=_MS_READ["onedrive"],
    actions=[
        _action("onedrive.search", "onedrive_search", "read", "Search files", "Files.Read"),
        _action("onedrive.read", "onedrive_read", "read", "Read a text file", "Files.Read"),
    ],
))
_add(_connector(
    "microsoft_calendar", "Microsoft Calendar", "microsoft",
    "Read calendar events. Creating an event requires approval.",
    auth_type="oauth2", provider="microsoft",
    read_scopes=_MS_READ["microsoft_calendar"], write_scopes=_MS_WRITE["microsoft_calendar"],
    actions=[
        _action("ms_calendar.list", "ms_calendar_list", "read", "List events", "Calendars.Read"),
        _action("ms_calendar.create", "ms_calendar_create", "write", "Create an event after approval", "Calendars.ReadWrite"),
    ],
))
_add(_connector(
    "teams", "Microsoft Teams", "microsoft",
    "List joined teams. Team.ReadBasic.All often needs admin consent.",
    auth_type="oauth2", provider="microsoft",
    read_scopes=_MS_READ["teams"],
    actions=[_action("teams.list", "teams_list", "read", "List joined teams", "Team.ReadBasic.All")],
))
_add(_connector(
    "excel", "Excel", "microsoft",
    "Find workbooks in OneDrive and read a used range.",
    auth_type="oauth2", provider="microsoft",
    read_scopes=_MS_READ["excel"],
    actions=[
        _action("excel.search", "excel_search", "read", "Search workbooks", "Files.Read"),
        _action("excel.read", "excel_read", "read", "Read workbook values", "Files.Read"),
    ],
))
_add(_connector(
    "sharepoint", "SharePoint", "microsoft",
    "Search SharePoint sites. Sites.Read.All often needs admin consent.",
    auth_type="oauth2", provider="microsoft",
    read_scopes=_MS_READ["sharepoint"],
    actions=[_action("sharepoint.search", "sharepoint_search", "read", "Search sites", "Sites.Read.All")],
))

_add(_connector(
    "slack", "Slack", "productivity",
    "List channels and read history. Posting a message requires approval.",
    auth_type="oauth2", provider="slack",
    read_scopes=["channels:read", "channels:history", "users:read"],
    write_scopes=["chat:write"],
    actions=[
        _action("slack.channels", "slack_channels", "read", "List channels", "channels:read"),
        _action("slack.history", "slack_history", "read", "Read channel history", "channels:history"),
        _action("slack.send", "slack_send", "write", "Post a message after approval", "chat:write"),
    ],
))
_add(_connector(
    "notion", "Notion", "productivity",
    "Search pages the Notion integration can access and read page text.",
    auth_type="oauth2", provider="notion",
    read_scopes=["read"],
    actions=[
        _action("notion.search", "notion_search", "read", "Search pages", "read"),
        _action("notion.read", "notion_read", "read", "Read a page", "read"),
    ],
))
_add(_connector(
    "linear", "Linear", "productivity",
    "List issues in the connected Linear workspace.",
    auth_type="oauth2", provider="linear",
    read_scopes=["read"],
    actions=[_action("linear.issues", "linear_issues", "read", "List issues", "read")],
))
_add(_connector(
    "asana", "Asana", "productivity",
    "List tasks assigned to the connected Asana user.",
    auth_type="oauth2", provider="asana",
    read_scopes=["default"],
    actions=[_action("asana.tasks", "asana_tasks", "read", "List tasks", "default")],
))
_add(_connector(
    "hubspot", "HubSpot", "business",
    "Read CRM contacts. Updating a contact requires approval.",
    auth_type="oauth2", provider="hubspot",
    read_scopes=["crm.objects.contacts.read"],
    write_scopes=["crm.objects.contacts.write"],
    actions=[
        _action("hubspot.contacts", "hubspot_contacts", "read", "List contacts", "crm.objects.contacts.read"),
        _action("hubspot.update", "hubspot_update", "write", "Update a contact after approval", "crm.objects.contacts.write"),
    ],
))
_add(_connector(
    "salesforce", "Salesforce", "business",
    "Query contacts in the connected Salesforce org.",
    auth_type="oauth2", provider="salesforce",
    read_scopes=["api", "refresh_token"],
    actions=[_action("salesforce.contacts", "salesforce_contacts", "read", "List contacts", "api")],
))
_add(_connector(
    "trello", "Trello", "productivity",
    "Connect with a Trello token and list boards and cards.",
    auth_type="api_key", provider="trello",
    read_scopes=["trello.read"],
    credential_fields=[
        {"id": "token", "label": "Trello token", "secret": True},
        {"id": "apiKey", "label": "Trello API key", "secret": True, "optional": True},
    ],
    actions=[
        _action("trello.boards", "trello_boards", "read", "List boards", "trello.read"),
        _action("trello.cards", "trello_cards", "read", "List cards on a board", "trello.read"),
    ],
))
_add(_connector(
    "shopify", "Shopify", "commerce",
    "Connect a Shopify Admin API token and read products and orders.",
    auth_type="api_key", provider="shopify",
    read_scopes=["shopify.read"],
    credential_fields=[
        {"id": "shop", "label": "Shop domain, for example store.myshopify.com", "secret": False},
        {"id": "token", "label": "Admin API access token", "secret": True},
    ],
    actions=[
        _action("shopify.products", "shopify_products", "read", "List products", "shopify.read"),
        _action("shopify.orders", "shopify_orders", "read", "List orders", "shopify.read"),
    ],
))
_add(_connector(
    "woocommerce", "WooCommerce", "commerce",
    "Connect WooCommerce REST keys and read orders.",
    auth_type="api_key", provider="woocommerce",
    read_scopes=["woocommerce.read"],
    credential_fields=[
        {"id": "storeUrl", "label": "Store URL", "secret": False},
        {"id": "consumerKey", "label": "Consumer key", "secret": True},
        {"id": "consumerSecret", "label": "Consumer secret", "secret": True},
    ],
    actions=[_action("woocommerce.orders", "woocommerce_orders", "read", "List orders", "woocommerce.read")],
))
_add(_connector(
    "meta", "Meta", "social",
    "Facebook Page connection stays in the shop workspace. This row reports that shop status.",
    auth_type="shop", provider="meta",
    read_scopes=[],
    actions=[],
))


def pending_manifests() -> list[dict[str, Any]]:
    return []


def manifest(connector_id: str) -> dict[str, Any] | None:
    return CONNECTORS.get(connector_id)


def scopes_for(connector_id: str, access: str) -> list[str]:
    spec = CONNECTORS[connector_id]
    if spec["provider"] == "notion":
        return []
    scopes = list(spec["readScopes"])
    if spec["provider"] == "google":
        scopes = GOOGLE_IDENTITY + scopes
    if access == "read_write":
        scopes.extend(spec["writeScopes"])
    seen: set[str] = set()
    ordered: list[str] = []
    for scope in scopes:
        if scope and scope not in seen:
            seen.add(scope)
            ordered.append(scope)
    return ordered


def action_index() -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for spec in CONNECTORS.values():
        for action in spec["actions"]:
            found[action["id"]] = {
                "connectorId": spec["id"],
                "scope": action["scope"],
                "access": action["access"],
                "tool": action["tool"],
            }
    return found


def catalog() -> dict[str, Any]:
    connectors = []
    for spec in CONNECTORS.values():
        connectors.append(
            {
                "id": spec["id"],
                "name": spec["name"],
                "category": spec["category"],
                "description": spec["description"],
                "authType": spec["authType"],
                "provider": spec["provider"],
                "implemented": True,
                "permissions": spec.get("permissions") or [],
                "actions": [
                    {key: action[key] for key in ("id", "tool", "access", "summary")}
                    for action in spec.get("actions") or []
                ],
                "credentialFields": spec.get("credentialFields") or [],
                "manifestVersion": MANIFEST_VERSION,
            }
        )
    return {"manifestVersion": MANIFEST_VERSION, "connectors": connectors}
