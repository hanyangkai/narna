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
    own_token: str = "",
) -> dict[str, Any]:
    """``own_token`` names the token a person can make in the app itself, for an app that also has a sign-in page.

    The sign-in page needs an app that NARNA registered with the provider. The token works without one.
    """
    if own_token:
        credential_fields = [{"id": "token", "label": own_token, "secret": True}]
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
        "ownToken": bool(own_token),
        "managedIn": "",
        "setupNote": "",
        "popular": False,
    }


def _directory(
    connector_id: str,
    name: str,
    category: str,
    description: str,
    *,
    auth_type: str,
    provider: str,
    implemented: bool,
    managed_in: str = "",
    setup_note: str = "",
    popular: bool = False,
) -> dict[str, Any]:
    """A catalog row. Unimplemented rows have no actions and cannot be authorized."""
    return {
        "id": connector_id,
        "name": name,
        "category": category,
        "description": description,
        "authType": auth_type,
        "provider": provider,
        "implemented": implemented,
        "pkce": False,
        "readScopes": [],
        "writeScopes": [],
        "actions": [],
        "permissions": [],
        "credentialFields": [],
        "managedIn": managed_in,
        "setupNote": setup_note,
        "popular": popular,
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
    "Find files and read text or Google Docs content. Creating a file or a Google Doc requires approval.",
    auth_type="oauth2", provider="google",
    read_scopes=["https://www.googleapis.com/auth/drive.readonly"],
    # This permission covers only the files that NARNA makes, not the rest of the Drive.
    write_scopes=["https://www.googleapis.com/auth/drive.file"],
    actions=[
        _action("drive.search", "drive_search", "read", "Search files", "https://www.googleapis.com/auth/drive.readonly"),
        _action("drive.read", "drive_read", "read", "Read file text", "https://www.googleapis.com/auth/drive.readonly"),
        _action("drive.create", "drive_create", "write", "Create a file or Google Doc after approval", "https://www.googleapis.com/auth/drive.file"),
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
    "Find spreadsheets and read cell values. Adding rows or changing cells requires approval.",
    auth_type="oauth2", provider="google",
    read_scopes=["https://www.googleapis.com/auth/spreadsheets.readonly", "https://www.googleapis.com/auth/drive.readonly"],
    write_scopes=["https://www.googleapis.com/auth/spreadsheets"],
    actions=[
        _action("sheets.search", "sheets_search", "read", "Search spreadsheets", "https://www.googleapis.com/auth/drive.readonly"),
        _action("sheets.read", "sheets_read", "read", "Read spreadsheet values", "https://www.googleapis.com/auth/spreadsheets.readonly"),
        _action("sheets.create", "sheets_create", "write", "Make a new spreadsheet after approval", "https://www.googleapis.com/auth/spreadsheets"),
        _action("sheets.append", "sheets_append", "write", "Add rows after approval", "https://www.googleapis.com/auth/spreadsheets"),
        _action("sheets.update", "sheets_update", "write", "Change cells after approval", "https://www.googleapis.com/auth/spreadsheets"),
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
    own_token="Slack bot token (xoxb-...)",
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
    "Search pages the Notion integration can access and read page text. Creating a page or adding text requires approval.",
    auth_type="oauth2", provider="notion",
    own_token="Notion integration secret (ntn_...)",
    read_scopes=["read"],
    write_scopes=["write"],
    actions=[
        _action("notion.search", "notion_search", "read", "Search pages", "read"),
        _action("notion.read", "notion_read", "read", "Read a page", "read"),
        _action("notion.create", "notion_create", "write", "Create a page after approval", "write"),
        _action("notion.append", "notion_append", "write", "Add text to a page after approval", "write"),
    ],
))
_add(_connector(
    "linear", "Linear", "productivity",
    "List issues in the connected Linear workspace.",
    auth_type="oauth2", provider="linear",
    own_token="Linear API key (lin_api_...)",
    read_scopes=["read"],
    actions=[_action("linear.issues", "linear_issues", "read", "List issues", "read")],
))
_add(_connector(
    "asana", "Asana", "productivity",
    "List tasks assigned to the connected Asana user. Creating a task requires approval.",
    auth_type="oauth2", provider="asana",
    own_token="Asana personal access token",
    read_scopes=["default"],
    write_scopes=["default"],
    actions=[
        _action("asana.tasks", "asana_tasks", "read", "List tasks", "default"),
        _action("asana.projects", "asana_projects", "read", "List projects", "default"),
        _action("asana.create", "asana_create", "write", "Create a task after approval", "default"),
    ],
))
_add(_connector(
    "hubspot", "HubSpot", "business",
    "Read CRM contacts. Adding or updating a contact requires approval.",
    auth_type="oauth2", provider="hubspot",
    own_token="HubSpot service key or private app token (pat-...)",
    read_scopes=["crm.objects.contacts.read"],
    write_scopes=["crm.objects.contacts.write"],
    actions=[
        _action("hubspot.contacts", "hubspot_contacts", "read", "List contacts", "crm.objects.contacts.read"),
        _action("hubspot.create", "hubspot_create", "write", "Add a contact after approval", "crm.objects.contacts.write"),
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
    "Connect with a Trello token and list boards and cards. Creating a card requires approval.",
    auth_type="api_key", provider="trello",
    read_scopes=["trello.read"],
    write_scopes=["trello.write"],
    credential_fields=[
        {"id": "token", "label": "Trello token", "secret": True},
        {"id": "apiKey", "label": "Trello API key", "secret": True, "optional": True},
    ],
    actions=[
        _action("trello.boards", "trello_boards", "read", "List boards", "trello.read"),
        _action("trello.cards", "trello_cards", "read", "List cards on a board", "trello.read"),
        _action("trello.lists", "trello_lists", "read", "List columns on a board", "trello.read"),
        _action("trello.create", "trello_create", "write", "Create a card after approval", "trello.write"),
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
    "telegram", "Telegram", "productivity",
    "Connect a Telegram bot token. Reading updates is available. Sending a message waits for approval.",
    auth_type="api_key", provider="telegram",
    read_scopes=["telegram.read"],
    write_scopes=["telegram.write"],
    credential_fields=[{"id": "token", "label": "Telegram bot token", "secret": True}],
    actions=[
        _action("telegram.me", "telegram_me", "read", "Show the connected bot", "telegram.read"),
        _action("telegram.updates", "telegram_updates", "read", "List recent bot updates", "telegram.read"),
        _action("telegram.send", "telegram_send", "write", "Send a Telegram message after approval", "telegram.write"),
    ],
))
_add(_connector(
    "stripe", "Stripe", "analytics",
    "Connect a Stripe secret key and read balance and recent charges. This connector does not move money.",
    auth_type="api_key", provider="stripe",
    read_scopes=["stripe.read"],
    credential_fields=[{"id": "secretKey", "label": "Stripe secret key", "secret": True}],
    actions=[
        _action("stripe.balance", "stripe_balance", "read", "Read the Stripe balance", "stripe.read"),
        _action("stripe.charges", "stripe_charges", "read", "List recent charges", "stripe.read"),
    ],
))
_add(_connector(
    "discord", "Discord", "productivity",
    "Connect a Discord bot token. Listing servers is available. Sending a message waits for approval.",
    auth_type="api_key", provider="discord",
    read_scopes=["discord.read"],
    write_scopes=["discord.write"],
    credential_fields=[{"id": "token", "label": "Discord bot token", "secret": True}],
    actions=[
        _action("discord.me", "discord_me", "read", "Show the connected bot", "discord.read"),
        _action("discord.guilds", "discord_guilds", "read", "List servers", "discord.read"),
        _action("discord.send", "discord_send", "write", "Send a Discord message after approval", "discord.write"),
    ],
))
_add(_connector(
    "clickup", "ClickUp", "productivity",
    "Connect with a ClickUp personal token to read lists and tasks. Creating a task requires approval.",
    auth_type="api_key", provider="clickup",
    read_scopes=["clickup.read"],
    write_scopes=["clickup.write"],
    credential_fields=[{"id": "token", "label": "ClickUp personal token (pk_...)", "secret": True}],
    actions=[
        _action("clickup.lists", "clickup_lists", "read", "List task lists", "clickup.read"),
        _action("clickup.tasks", "clickup_tasks", "read", "List tasks", "clickup.read"),
        _action("clickup.create", "clickup_create", "write", "Create a task after approval", "clickup.write"),
    ],
))
_add(_connector(
    "pipedrive", "Pipedrive", "business",
    "Connect with a Pipedrive API token to read deals and contacts. Adding a deal or a contact requires approval.",
    auth_type="api_key", provider="pipedrive",
    read_scopes=["pipedrive.read"],
    write_scopes=["pipedrive.write"],
    credential_fields=[{"id": "token", "label": "Pipedrive API token", "secret": True}],
    actions=[
        _action("pipedrive.deals", "pipedrive_deals", "read", "List deals", "pipedrive.read"),
        _action("pipedrive.contacts", "pipedrive_contacts", "read", "List contacts", "pipedrive.read"),
        _action("pipedrive.create_contact", "pipedrive_create_contact", "write", "Add a contact after approval", "pipedrive.write"),
        _action("pipedrive.create_deal", "pipedrive_create_deal", "write", "Add a deal after approval", "pipedrive.write"),
    ],
))
_add(_connector(
    "airtable", "Airtable", "productivity",
    "Connect with an Airtable personal access token to read tables. Adding records requires approval.",
    auth_type="api_key", provider="airtable",
    read_scopes=["airtable.read"],
    write_scopes=["airtable.write"],
    credential_fields=[{"id": "token", "label": "Airtable personal access token (pat...)", "secret": True}],
    actions=[
        _action("airtable.tables", "airtable_tables", "read", "List bases and tables", "airtable.read"),
        _action("airtable.records", "airtable_records", "read", "Read records", "airtable.read"),
        _action("airtable.create", "airtable_create", "write", "Add records after approval", "airtable.write"),
    ],
))
_add(_connector(
    "ga4", "Google Analytics", "analytics",
    "Read visitors, traffic sources, pages and revenue of a website.",
    auth_type="oauth2", provider="google",
    read_scopes=["https://www.googleapis.com/auth/analytics.readonly"],
    actions=[
        _action("ga4.properties", "ga4_properties", "read", "List websites and apps", "https://www.googleapis.com/auth/analytics.readonly"),
        _action("ga4.report", "ga4_report", "read", "Read the traffic report", "https://www.googleapis.com/auth/analytics.readonly"),
    ],
))
_add(_connector(
    "search_console", "Google Search Console", "analytics",
    "Read which searches and pages bring people from Google.",
    auth_type="oauth2", provider="google",
    read_scopes=["https://www.googleapis.com/auth/webmasters.readonly"],
    actions=[
        _action("search_console.sites", "search_console_sites", "read", "List websites", "https://www.googleapis.com/auth/webmasters.readonly"),
        _action("search_console.report", "search_console_report", "read", "Read the Google search report", "https://www.googleapis.com/auth/webmasters.readonly"),
    ],
))
_add(_connector(
    "google_forms", "Google Forms", "google",
    "Read the answers people sent in a form.",
    auth_type="oauth2", provider="google",
    read_scopes=["https://www.googleapis.com/auth/forms.body.readonly", "https://www.googleapis.com/auth/forms.responses.readonly"],
    actions=[_action("forms.responses", "forms_responses", "read", "Read the answers of a form", "https://www.googleapis.com/auth/forms.responses.readonly")],
))
_add(_connector(
    "google_contacts", "Google Contacts", "google",
    "Find contacts. Adding a contact requires approval.",
    auth_type="oauth2", provider="google",
    read_scopes=["https://www.googleapis.com/auth/contacts.readonly"],
    write_scopes=["https://www.googleapis.com/auth/contacts"],
    actions=[
        _action("contacts.search", "contacts_search", "read", "Find contacts", "https://www.googleapis.com/auth/contacts.readonly"),
        _action("contacts.create", "contacts_create", "write", "Add a contact after approval", "https://www.googleapis.com/auth/contacts"),
    ],
))
_add(_connector(
    "whatsapp", "WhatsApp Business", "social",
    "Connect with a WhatsApp Cloud API token to list message templates. Sending a message requires approval.",
    auth_type="api_key", provider="whatsapp",
    read_scopes=["whatsapp.read"],
    write_scopes=["whatsapp.write"],
    credential_fields=[
        {"id": "token", "label": "Permanent access token", "secret": True},
        {"id": "phoneNumberId", "label": "Phone number ID", "secret": False},
        {"id": "businessAccountId", "label": "WhatsApp Business Account ID", "secret": False},
    ],
    actions=[
        _action("whatsapp.templates", "whatsapp_templates", "read", "List approved message templates", "whatsapp.read"),
        _action("whatsapp.send", "whatsapp_send", "write", "Send a WhatsApp message after approval", "whatsapp.write"),
    ],
))
_add(_connector(
    "meta", "Facebook Pages", "social",
    "Facebook Page connection stays in Social business. This row reports the connected Page, and never copies its token.",
    auth_type="shop", provider="meta",
    read_scopes=[],
    actions=[],
))
CONNECTORS["meta"]["managedIn"] = "channels"
CONNECTORS["meta"]["popular"] = True
CONNECTORS["gmail"]["popular"] = True
CONNECTORS["drive"]["popular"] = True
CONNECTORS["slack"]["popular"] = True
CONNECTORS["shopify"]["popular"] = True
CONNECTORS["hubspot"]["popular"] = True

_SHOP = "channels"
_SHIP = "shipping"
for _row in (
    _directory("messenger", "Facebook Messenger", "social", "Page inbox stays in Social business. A connected Facebook Page is what activates Messenger.", auth_type="shop", provider="meta", implemented=True, managed_in=_SHOP),
    _directory("instagram", "Instagram Business", "social", "Instagram Business accounts are connected in Social business. Connections only reports that account.", auth_type="shop", provider="instagram", implemented=True, managed_in=_SHOP, popular=True),
    _directory("threads", "Threads", "social", "Threads accounts are connected in Social business. Connections only reports that account.", auth_type="shop", provider="threads", implemented=True, managed_in=_SHOP),
    _directory("zalo", "Zalo OA", "social", "Zalo Official Accounts are connected in Social business. Connections only reports that account.", auth_type="shop", provider="zalo", implemented=True, managed_in=_SHOP),
    _directory("shopee", "Shopee", "commerce", "Shopee seller connection stays in Social business. Buyer chat is not offered here.", auth_type="shop", provider="shopee", implemented=True, managed_in=_SHOP),
    _directory("lazada", "Lazada", "commerce", "Lazada seller connection stays in Social business.", auth_type="shop", provider="lazada", implemented=True, managed_in=_SHOP),
    _directory("tiktok_shop", "TikTok Shop", "commerce", "TikTok Shop seller connection stays in Social business.", auth_type="shop", provider="tiktok_shop", implemented=True, managed_in=_SHOP),
    _directory("ghn", "GHN", "shipping", "GHN carrier accounts are connected in Social business shipping.", auth_type="shop", provider="ghn", implemented=True, managed_in=_SHIP),
    _directory("ghtk", "GHTK", "shipping", "GHTK carrier accounts are connected in Social business shipping.", auth_type="shop", provider="ghtk", implemented=True, managed_in=_SHIP),
    _directory("microsoft_word", "Microsoft Word", "microsoft", "Word documents are not a Universal Connect adapter. OneDrive can already find files.", auth_type="oauth2", provider="microsoft", implemented=False, setup_note="No Microsoft Word adapter is registered."),
    _directory("tiktok", "TikTok", "social", "TikTok creator publishing is separate from TikTok Shop and is not implemented.", auth_type="oauth2", provider="tiktok", implemented=False, setup_note="Requires TikTok developer approval. No adapter is registered."),
    _directory("linkedin", "LinkedIn", "social", "LinkedIn posting and messaging are not implemented.", auth_type="oauth2", provider="linkedin", implemented=False, setup_note="Requires LinkedIn product approval. No adapter is registered."),
    _directory("x", "X", "social", "X posting and messages are not a Universal Connect adapter.", auth_type="oauth2", provider="x", implemented=False, setup_note="No X adapter is registered."),
    _directory("amazon", "Amazon Seller Central", "commerce", "Amazon Seller Central is not implemented.", auth_type="oauth2", provider="amazon", implemented=False, setup_note="Requires Amazon SP-API approval. No adapter is registered."),
    _directory("zoho", "Zoho CRM", "business", "Zoho CRM is not implemented.", auth_type="oauth2", provider="zoho", implemented=False, setup_note="No Zoho CRM adapter is registered."),
    _directory("google_ads", "Google Ads", "analytics", "Google Ads reads are not implemented.", auth_type="oauth2", provider="google", implemented=False, setup_note="Requires a Google Ads developer token. No adapter is registered."),
    _directory("meta_ads", "Meta Ads", "analytics", "Meta Ads reporting stays in Sales after an ad account is connected. This catalog row does not copy the ad token.", auth_type="shop", provider="meta", implemented=False, managed_in="channels", setup_note="Connect the ad account in Sales. Universal Connect does not run Meta Ads actions."),
    _directory("tiktok_ads", "TikTok Ads", "analytics", "TikTok Ads reads are not implemented.", auth_type="oauth2", provider="tiktok", implemented=False, setup_note="No TikTok Ads adapter is registered."),
    _directory("linkedin_ads", "LinkedIn Ads", "analytics", "LinkedIn Ads reads are not implemented.", auth_type="oauth2", provider="linkedin", implemented=False, setup_note="No LinkedIn Ads adapter is registered."),
    _directory("dhl", "DHL", "shipping", "DHL is not implemented in Social business shipping.", auth_type="api_key", provider="dhl", implemented=False, setup_note="No DHL adapter is registered."),
    _directory("fedex", "FedEx", "shipping", "FedEx is not implemented in Social business shipping.", auth_type="api_key", provider="fedex", implemented=False, setup_note="No FedEx adapter is registered."),
    _directory("viettelpost", "Viettel Post", "shipping", "Viettel Post is listed in Social business shipping and every operation is still unavailable.", auth_type="api_key", provider="viettelpost", implemented=False, managed_in=_SHIP, setup_note="The shipping adapter is a planned stub."),
    _directory("jt", "J&T Express", "shipping", "J&T Express is listed in Social business shipping and every operation is still unavailable.", auth_type="api_key", provider="jt", implemented=False, managed_in=_SHIP, setup_note="The shipping adapter is a planned stub."),
):
    _add(_row)


def pending_manifests() -> list[dict[str, Any]]:
    return [spec for spec in CONNECTORS.values() if not spec.get("implemented")]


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
                "implemented": bool(spec.get("implemented")),
                "permissions": spec.get("permissions") or [],
                "actions": [
                    {key: action[key] for key in ("id", "tool", "access", "summary")}
                    for action in spec.get("actions") or []
                ],
                "credentialFields": spec.get("credentialFields") or [],
                "ownToken": bool(spec.get("ownToken")),
                "managedIn": spec.get("managedIn") or "",
                "setupNote": spec.get("setupNote") or "",
                "popular": bool(spec.get("popular")),
                "manifestVersion": MANIFEST_VERSION,
            }
        )
    return {"manifestVersion": MANIFEST_VERSION, "connectors": connectors}
