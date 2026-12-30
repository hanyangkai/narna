"""Provider API calls for Universal Connect. Every function performs a real HTTP request."""

from __future__ import annotations

import base64
import ipaddress
import os
import socket
from typing import Any
from urllib.parse import quote, urlencode, urlparse

from .http import request_json
from .oauth import google_origin
from .providers import http_origin


def _origin(default: str) -> str:
    return http_origin() or google_origin() or default


def _fail(status: int, payload: Any, fallback: str) -> dict[str, Any]:
    message = fallback
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            message = str(err.get("message") or fallback)
        elif isinstance(err, str) and err:
            message = err
        elif payload.get("message"):
            message = str(payload.get("message"))
        elif payload.get("error_description"):
            message = str(payload.get("error_description"))
    code = "unauthorized" if status in {401, 403} else "provider_error"
    return {"ok": False, "code": code, "status": status, "error": message}


def _get(url: str, token: str, headers: dict[str, str] | None = None) -> tuple[int, Any]:
    merged = {"Authorization": f"Bearer {token}"}
    if headers:
        merged.update(headers)
    return request_json("GET", url, headers=merged)


def _limit(value: Any, default: int = 10, cap: int = 20) -> int:
    try:
        number = int(value or default)
    except Exception:
        number = default
    return max(1, min(number, cap))


def public_https_url(raw: str) -> str:
    parsed = urlparse(str(raw or "").strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Store URL must be an https address without credentials")
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        raise ValueError("Store URL must be a public host")
    try:
        infos = socket.getaddrinfo(host, 443)
    except socket.gaierror as exc:
        raise ValueError("Store host could not be resolved") from exc
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if address.is_private or address.is_loopback or address.is_link_local or address.is_reserved:
            raise ValueError("Store URL must be a public host")
    return f"https://{host}"


def shopify_host(raw: str) -> str:
    host = str(raw or "").strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0]
    if http_origin():
        if not host:
            raise ValueError("Shop domain is required")
        return host
    if not host.endswith(".myshopify.com") or host.count(".") != 2:
        raise ValueError("Shop domain must be a myshopify.com host")
    return host


# --- identity ---

def microsoft_identity(token: str) -> dict[str, Any]:
    status, payload = _get(f"{_origin('https://graph.microsoft.com')}/v1.0/me", token)
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Microsoft account identity could not be verified")
    label = str(payload.get("mail") or payload.get("userPrincipalName") or payload.get("displayName") or "")
    account_id = str(payload.get("id") or label)
    if not account_id:
        return {"ok": False, "error": "Microsoft did not return an account identity"}
    return {"ok": True, "accountId": account_id, "accountLabel": label or account_id}


def slack_identity(token: str) -> dict[str, Any]:
    status, payload = request_json("POST", f"{_origin('https://slack.com')}/api/auth.test", headers={"Authorization": f"Bearer {token}"})
    if status != 200 or not isinstance(payload, dict) or not payload.get("ok"):
        return _fail(status, payload, "Slack account identity could not be verified")
    label = str(payload.get("user") or payload.get("team") or "")
    return {"ok": True, "accountId": str(payload.get("user_id") or label), "accountLabel": label}


def notion_identity(token: str) -> dict[str, Any]:
    status, payload = _get(
        f"{_origin('https://api.notion.com')}/v1/users/me",
        token,
        {"Notion-Version": "2022-06-28"},
    )
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Notion account identity could not be verified")
    label = str(payload.get("name") or payload.get("id") or "")
    return {"ok": True, "accountId": str(payload.get("id") or label), "accountLabel": label}


def _linear_auth(token: str) -> str:
    # A key a person made goes in as it is. A token from the sign-in page needs the word Bearer.
    return token if token.startswith("lin_api_") else f"Bearer {token}"


def linear_identity(token: str) -> dict[str, Any]:
    status, payload = request_json(
        "POST",
        f"{_origin('https://api.linear.app')}/graphql",
        headers={"Authorization": _linear_auth(token)},
        payload={"query": "{ viewer { id name email } }"},
    )
    viewer = ((payload.get("data") or {}).get("viewer") if isinstance(payload, dict) else None) or {}
    if status != 200 or not viewer.get("id"):
        return _fail(status, payload, "Linear account identity could not be verified")
    return {"ok": True, "accountId": str(viewer["id"]), "accountLabel": str(viewer.get("email") or viewer.get("name") or viewer["id"])}


def asana_identity(token: str) -> dict[str, Any]:
    status, payload = _get(f"{_origin('https://app.asana.com')}/api/1.0/users/me", token)
    data = payload.get("data") if isinstance(payload, dict) else None
    if status != 200 or not isinstance(data, dict):
        return _fail(status, payload, "Asana account identity could not be verified")
    return {"ok": True, "accountId": str(data.get("gid") or ""), "accountLabel": str(data.get("email") or data.get("name") or "")}


def _hubspot_own_identity(token: str) -> dict[str, Any]:
    """HubSpot cannot name the owner of a key made in the account, so reading a contact is the check."""
    status, payload = _get(f"{_origin('https://api.hubapi.com')}/crm/v3/objects/contacts?limit=1", token)
    if status != 200:
        return _fail(status, payload, "HubSpot key could not be verified. It needs the contacts permission.")
    status, payload = _get(f"{_origin('https://api.hubapi.com')}/account-info/v3/details", token)
    portal = str(payload.get("portalId") or "") if status == 200 and isinstance(payload, dict) else ""
    return {"ok": True, "accountId": portal or "hubspot", "accountLabel": f"HubSpot {portal}".strip()}


def hubspot_identity(token: str) -> dict[str, Any]:
    if token.startswith("pat-"):
        return _hubspot_own_identity(token)
    status, payload = request_json("GET", f"{_origin('https://api.hubapi.com')}/oauth/v1/access-tokens/{quote(token)}")
    if status != 200 or not isinstance(payload, dict) or not (payload.get("hub_id") or payload.get("user")):
        return _fail(status, payload, "HubSpot account identity could not be verified")
    label = str(payload.get("user") or payload.get("hub_domain") or payload.get("hub_id"))
    return {"ok": True, "accountId": str(payload.get("hub_id") or label), "accountLabel": label}


def salesforce_identity(token: str, instance_url: str) -> dict[str, Any]:
    base = http_origin() or instance_url.rstrip("/")
    status, payload = _get(f"{base}/services/oauth2/userinfo", token)
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Salesforce account identity could not be verified")
    label = str(payload.get("email") or payload.get("preferred_username") or "")
    return {"ok": True, "accountId": str(payload.get("user_id") or label), "accountLabel": label or "Salesforce account"}


def identity_for(provider: str, token: str, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    meta = meta or {}
    if provider == "google":
        from .google_api import account_identity

        return account_identity(token)
    if provider == "microsoft":
        return microsoft_identity(token)
    if provider == "slack":
        return slack_identity(token)
    if provider == "notion":
        return notion_identity(token)
    if provider == "linear":
        return linear_identity(token)
    if provider == "asana":
        return asana_identity(token)
    if provider == "hubspot":
        return hubspot_identity(token)
    if provider == "salesforce":
        return salesforce_identity(token, str(meta.get("instanceUrl") or ""))
    return {"ok": False, "error": "This provider has no OAuth identity check"}


# --- Microsoft ---

def outlook_search(token: str, query: str, limit: int) -> dict[str, Any]:
    params = {"$top": str(_limit(limit)), "$select": "id,subject,from,receivedDateTime,bodyPreview"}
    if query:
        params["$search"] = f'"{query}"'
    status, payload = _get(f"{_origin('https://graph.microsoft.com')}/v1.0/me/messages?{urlencode(params)}", token)
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Outlook search failed")
    messages = []
    for item in payload.get("value") or []:
        sender = ((item.get("from") or {}).get("emailAddress") or {}) if isinstance(item, dict) else {}
        messages.append({
            "id": item.get("id"),
            "subject": item.get("subject"),
            "from": sender.get("address"),
            "received": item.get("receivedDateTime"),
            "snippet": item.get("bodyPreview"),
        })
    return {"ok": True, "source": "outlook", "messages": messages}


def outlook_read(token: str, message_id: str) -> dict[str, Any]:
    if not message_id:
        return {"ok": False, "code": "invalid_argument", "error": "message id is required"}
    status, payload = _get(f"{_origin('https://graph.microsoft.com')}/v1.0/me/messages/{quote(message_id)}", token)
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Outlook message could not be read")
    sender = ((payload.get("from") or {}).get("emailAddress") or {})
    body = payload.get("body") if isinstance(payload.get("body"), dict) else {}
    return {"ok": True, "source": "outlook", "message": {
        "id": payload.get("id"), "subject": payload.get("subject"), "from": sender.get("address"),
        "text": str(body.get("content") or "")[:8000],
    }}


def outlook_send(token: str, to: str, subject: str, body: str) -> dict[str, Any]:
    if not to or "@" not in to:
        return {"ok": False, "code": "invalid_argument", "error": "a recipient email is required"}
    status, payload = request_json(
        "POST",
        f"{_origin('https://graph.microsoft.com')}/v1.0/me/sendMail",
        headers={"Authorization": f"Bearer {token}"},
        payload={"message": {"subject": subject[:300], "body": {"contentType": "Text", "content": body[:20000]}, "toRecipients": [{"emailAddress": {"address": to}}]}, "saveToSentItems": True},
    )
    if status not in {200, 202}:
        return _fail(status, payload, "Outlook did not accept the message")
    return {"ok": True, "source": "outlook", "sent": True}


def onedrive_search(token: str, query: str, limit: int) -> dict[str, Any]:
    q = quote(query or "")
    status, payload = _get(
        f"{_origin('https://graph.microsoft.com')}/v1.0/me/drive/root/search(q='{q}')?$top={_limit(limit)}",
        token,
    )
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "OneDrive search failed")
    files = [{"id": item.get("id"), "name": item.get("name"), "webUrl": item.get("webUrl")} for item in payload.get("value") or [] if isinstance(item, dict)]
    return {"ok": True, "source": "onedrive", "files": files}


def onedrive_read(token: str, item_id: str) -> dict[str, Any]:
    if not item_id:
        return {"ok": False, "code": "invalid_argument", "error": "file id is required"}
    status, meta = _get(f"{_origin('https://graph.microsoft.com')}/v1.0/me/drive/items/{quote(item_id)}", token)
    if status != 200 or not isinstance(meta, dict):
        return _fail(status, meta, "OneDrive file could not be read")
    mime = str(((meta.get("file") or {}).get("mimeType")) or "")
    text = ""
    if mime.startswith("text/") or mime in {"application/json", ""}:
        import urllib.request
        req = urllib.request.Request(
            f"{_origin('https://graph.microsoft.com')}/v1.0/me/drive/items/{quote(item_id)}/content",
            headers={"Authorization": f"Bearer {token}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                text = resp.read().decode("utf-8", errors="replace")[:12000]
        except Exception as exc:
            return {"ok": False, "code": "provider_error", "error": str(exc)}
    return {"ok": True, "source": "onedrive", "file": {"id": item_id, "name": meta.get("name"), "mimeType": mime, "text": text, "webUrl": meta.get("webUrl")}}


def ms_calendar_list(token: str, limit: int) -> dict[str, Any]:
    status, payload = _get(
        f"{_origin('https://graph.microsoft.com')}/v1.0/me/events?$top={_limit(limit)}&$select=id,subject,start,end,webLink",
        token,
    )
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Microsoft Calendar could not be read")
    events = []
    for item in payload.get("value") or []:
        events.append({
            "id": item.get("id"),
            "summary": item.get("subject"),
            "start": ((item.get("start") or {}).get("dateTime")),
            "end": ((item.get("end") or {}).get("dateTime")),
        })
    return {"ok": True, "source": "microsoft_calendar", "events": events}


def ms_calendar_create(token: str, summary: str, start: str, end: str) -> dict[str, Any]:
    if not summary or not start or not end:
        return {"ok": False, "code": "invalid_argument", "error": "summary, start, and end are required"}
    status, payload = request_json(
        "POST",
        f"{_origin('https://graph.microsoft.com')}/v1.0/me/events",
        headers={"Authorization": f"Bearer {token}"},
        payload={"subject": summary[:300], "start": {"dateTime": start, "timeZone": "UTC"}, "end": {"dateTime": end, "timeZone": "UTC"}},
    )
    if status not in {200, 201} or not isinstance(payload, dict) or not payload.get("id"):
        return _fail(status, payload, "Microsoft Calendar did not create the event")
    return {"ok": True, "source": "microsoft_calendar", "eventId": payload.get("id")}


def teams_list(token: str) -> dict[str, Any]:
    status, payload = _get(f"{_origin('https://graph.microsoft.com')}/v1.0/me/joinedTeams", token)
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Teams could not be listed")
    teams = [{"id": item.get("id"), "name": item.get("displayName")} for item in payload.get("value") or [] if isinstance(item, dict)]
    return {"ok": True, "source": "teams", "teams": teams}


def excel_search(token: str, query: str, limit: int) -> dict[str, Any]:
    found = onedrive_search(token, query, limit)
    if not found.get("ok"):
        return found
    files = [item for item in found.get("files") or [] if str(item.get("name") or "").lower().endswith((".xlsx", ".xls"))]
    return {"ok": True, "source": "excel", "files": files}


def excel_read(token: str, item_id: str) -> dict[str, Any]:
    if not item_id:
        return {"ok": False, "code": "invalid_argument", "error": "workbook id is required"}
    status, payload = _get(
        f"{_origin('https://graph.microsoft.com')}/v1.0/me/drive/items/{quote(item_id)}/workbook/worksheets",
        token,
    )
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Excel workbook could not be read")
    sheets = payload.get("value") or []
    if not sheets:
        return {"ok": True, "source": "excel", "values": []}
    sheet = quote(str(sheets[0].get("name") or "Sheet1"))
    status, used = _get(
        f"{_origin('https://graph.microsoft.com')}/v1.0/me/drive/items/{quote(item_id)}/workbook/worksheets/{sheet}/usedRange",
        token,
    )
    if status != 200 or not isinstance(used, dict):
        return _fail(status, used, "Excel range could not be read")
    return {"ok": True, "source": "excel", "sheet": sheets[0].get("name"), "values": used.get("values") or []}


def sharepoint_search(token: str, query: str) -> dict[str, Any]:
    params = urlencode({"search": query or "*"})
    status, payload = _get(f"{_origin('https://graph.microsoft.com')}/v1.0/sites?{params}", token)
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "SharePoint search failed")
    sites = [{"id": item.get("id"), "name": item.get("displayName"), "webUrl": item.get("webUrl")} for item in payload.get("value") or [] if isinstance(item, dict)]
    return {"ok": True, "source": "sharepoint", "sites": sites}


# --- Slack, Notion, Linear, Asana, HubSpot, Salesforce ---

def slack_channels(token: str, limit: int) -> dict[str, Any]:
    status, payload = _get(f"{_origin('https://slack.com')}/api/conversations.list?limit={_limit(limit)}&types=public_channel", token)
    if status != 200 or not isinstance(payload, dict) or not payload.get("ok"):
        return _fail(status, payload, "Slack channels could not be listed")
    channels = [{"id": item.get("id"), "name": item.get("name")} for item in payload.get("channels") or [] if isinstance(item, dict)]
    return {"ok": True, "source": "slack", "channels": channels}


def slack_history(token: str, channel_id: str, limit: int) -> dict[str, Any]:
    if not channel_id:
        return {"ok": False, "code": "invalid_argument", "error": "channel id is required"}
    status, payload = _get(
        f"{_origin('https://slack.com')}/api/conversations.history?channel={quote(channel_id)}&limit={_limit(limit)}",
        token,
    )
    if status != 200 or not isinstance(payload, dict) or not payload.get("ok"):
        return _fail(status, payload, "Slack history could not be read")
    messages = [{"user": item.get("user"), "text": item.get("text"), "ts": item.get("ts")} for item in payload.get("messages") or [] if isinstance(item, dict)]
    return {"ok": True, "source": "slack", "messages": messages}


def slack_send(token: str, channel_id: str, text: str) -> dict[str, Any]:
    if not channel_id or not text:
        return {"ok": False, "code": "invalid_argument", "error": "channel id and text are required"}
    status, payload = request_json(
        "POST",
        f"{_origin('https://slack.com')}/api/chat.postMessage",
        headers={"Authorization": f"Bearer {token}"},
        payload={"channel": channel_id, "text": text[:4000]},
    )
    if status != 200 or not isinstance(payload, dict) or not payload.get("ok"):
        return _fail(status, payload, "Slack did not post the message")
    return {"ok": True, "source": "slack", "ts": payload.get("ts")}


def _notion_title(item: dict[str, Any]) -> str:
    """A database keeps its title at the top. A page keeps it in the one property of type title."""
    parts = item.get("title")
    if not isinstance(parts, list):
        properties = item.get("properties") if isinstance(item.get("properties"), dict) else {}
        parts = next((row.get("title") for row in properties.values() if isinstance(row, dict) and row.get("type") == "title"), None)
    return "".join(str(part.get("plain_text") or "") for part in parts or [] if isinstance(part, dict))[:200]


def notion_search(token: str, query: str, limit: int) -> dict[str, Any]:
    status, payload = request_json(
        "POST",
        f"{_origin('https://api.notion.com')}/v1/search",
        headers={"Authorization": f"Bearer {token}", "Notion-Version": "2022-06-28"},
        payload={"query": query or "", "page_size": _limit(limit)},
    )
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Notion search failed")
    pages = []
    for item in payload.get("results") or []:
        if isinstance(item, dict):
            pages.append({"id": item.get("id"), "title": _notion_title(item), "url": item.get("url"), "type": item.get("object")})
    return {"ok": True, "source": "notion", "results": pages}


def notion_read(token: str, page_id: str) -> dict[str, Any]:
    if not page_id:
        return {"ok": False, "code": "invalid_argument", "error": "page id is required"}
    status, payload = _get(
        f"{_origin('https://api.notion.com')}/v1/blocks/{quote(page_id)}/children?page_size=50",
        token,
        {"Notion-Version": "2022-06-28"},
    )
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Notion page could not be read")
    lines = []
    for block in payload.get("results") or []:
        if not isinstance(block, dict):
            continue
        kind = str(block.get("type") or "")
        rich = ((block.get(kind) or {}).get("rich_text")) if isinstance(block.get(kind), dict) else None
        if isinstance(rich, list):
            lines.append("".join(str(part.get("plain_text") or "") for part in rich if isinstance(part, dict)))
    return {"ok": True, "source": "notion", "pageId": page_id, "text": "\n".join(lines)[:8000]}


def linear_issues(token: str, limit: int) -> dict[str, Any]:
    status, payload = request_json(
        "POST",
        f"{_origin('https://api.linear.app')}/graphql",
        headers={"Authorization": _linear_auth(token)},
        payload={"query": "query($n:Int!){ issues(first:$n){ nodes { id identifier title state { name } } } }", "variables": {"n": _limit(limit)}},
    )
    nodes = (((payload.get("data") or {}).get("issues") or {}).get("nodes")) if isinstance(payload, dict) else None
    if status != 200 or not isinstance(nodes, list):
        return _fail(status, payload, "Linear issues could not be listed")
    return {"ok": True, "source": "linear", "issues": nodes}


def asana_tasks(token: str, limit: int) -> dict[str, Any]:
    status, payload = _get(f"{_origin('https://app.asana.com')}/api/1.0/workspaces?limit=5", token)
    workspaces = payload.get("data") if isinstance(payload, dict) else None
    if status != 200 or not isinstance(workspaces, list):
        return _fail(status, payload, "Asana workspaces could not be listed")
    tasks: list[Any] = []
    cap = _limit(limit)
    for workspace in workspaces:
        if not isinstance(workspace, dict) or not workspace.get("gid"):
            continue
        status, page = _get(
            f"{_origin('https://app.asana.com')}/api/1.0/tasks?assignee=me&workspace={quote(str(workspace['gid']))}&limit={cap}&opt_fields=name,completed,due_on",
            token,
        )
        if status != 200 or not isinstance(page, dict):
            return _fail(status, page, "Asana tasks could not be listed")
        tasks.extend(page.get("data") or [])
        if len(tasks) >= cap:
            break
    return {"ok": True, "source": "asana", "tasks": tasks[:cap]}


def hubspot_contacts(token: str, limit: int) -> dict[str, Any]:
    status, payload = _get(
        f"{_origin('https://api.hubapi.com')}/crm/v3/objects/contacts?limit={_limit(limit)}&properties=email,firstname,lastname,phone,company",
        token,
    )
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "HubSpot contacts could not be listed")
    return {"ok": True, "source": "hubspot", "contacts": payload.get("results") or []}


def salesforce_contacts(token: str, instance_url: str, limit: int) -> dict[str, Any]:
    base = http_origin() or instance_url.rstrip("/")
    query = quote(f"SELECT Id, Name, Email FROM Contact LIMIT {_limit(limit)}")
    status, payload = _get(f"{base}/services/data/v59.0/query?q={query}", token)
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Salesforce contacts could not be listed")
    return {"ok": True, "source": "salesforce", "contacts": payload.get("records") or []}


# --- credential connectors ---

def trello_identity(token: str, api_key: str) -> dict[str, Any]:
    key = api_key or (os.environ.get("NARNA_TRELLO_API_KEY") or os.environ.get("TRELLO_API_KEY") or "").strip()
    if not key:
        return {"ok": False, "error": "A Trello API key is required. Set NARNA_TRELLO_API_KEY or paste the key."}
    status, payload = request_json("GET", f"{_origin('https://api.trello.com')}/1/members/me?key={quote(key)}&token={quote(token)}")
    if status != 200 or not isinstance(payload, dict) or not payload.get("id"):
        return _fail(status, payload, "Trello token could not be verified")
    return {"ok": True, "accountId": str(payload["id"]), "accountLabel": str(payload.get("fullName") or payload.get("username") or payload["id"]), "apiKey": key}


def trello_boards(token: str, api_key: str) -> dict[str, Any]:
    status, payload = request_json("GET", f"{_origin('https://api.trello.com')}/1/members/me/boards?key={quote(api_key)}&token={quote(token)}&fields=id,name")
    if status != 200 or not isinstance(payload, list):
        return _fail(status, payload, "Trello boards could not be listed")
    return {"ok": True, "source": "trello", "boards": payload}


def trello_cards(token: str, api_key: str, board_id: str) -> dict[str, Any]:
    if not board_id:
        return {"ok": False, "code": "invalid_argument", "error": "board id is required"}
    status, payload = request_json(
        "GET",
        f"{_origin('https://api.trello.com')}/1/boards/{quote(board_id)}/cards?key={quote(api_key)}&token={quote(token)}&fields=id,name",
    )
    if status != 200 or not isinstance(payload, list):
        return _fail(status, payload, "Trello cards could not be listed")
    return {"ok": True, "source": "trello", "cards": payload}


def shopify_identity(shop: str, token: str) -> dict[str, Any]:
    host = shopify_host(shop)
    base = http_origin() or f"https://{host}"
    status, payload = request_json("GET", f"{base}/admin/api/2024-10/shop.json", headers={"X-Shopify-Access-Token": token})
    shop_row = payload.get("shop") if isinstance(payload, dict) else None
    if status != 200 or not isinstance(shop_row, dict):
        return _fail(status, payload, "Shopify shop could not be verified")
    return {"ok": True, "accountId": str(shop_row.get("id") or host), "accountLabel": str(shop_row.get("name") or host), "shop": host}


def shopify_products(shop: str, token: str, limit: int) -> dict[str, Any]:
    base = http_origin() or f"https://{shopify_host(shop)}"
    status, payload = request_json(
        "GET",
        f"{base}/admin/api/2024-10/products.json?limit={_limit(limit)}",
        headers={"X-Shopify-Access-Token": token},
    )
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Shopify products could not be listed")
    return {"ok": True, "source": "shopify", "products": payload.get("products") or []}


def shopify_orders(shop: str, token: str, limit: int) -> dict[str, Any]:
    base = http_origin() or f"https://{shopify_host(shop)}"
    status, payload = request_json(
        "GET",
        f"{base}/admin/api/2024-10/orders.json?status=any&limit={_limit(limit)}",
        headers={"X-Shopify-Access-Token": token},
    )
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Shopify orders could not be listed")
    return {"ok": True, "source": "shopify", "orders": payload.get("orders") or []}


def woocommerce_identity(store_url: str, key: str, secret: str) -> dict[str, Any]:
    base = http_origin() or public_https_url(store_url)
    auth = base64.b64encode(f"{key}:{secret}".encode()).decode()
    status, payload = request_json(
        "GET",
        f"{base}/wp-json/wc/v3/system_status",
        headers={"Authorization": f"Basic {auth}"},
    )
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "WooCommerce store could not be verified")
    env = payload.get("environment") if isinstance(payload.get("environment"), dict) else {}
    label = str(env.get("site_url") or store_url)
    return {"ok": True, "accountId": label, "accountLabel": label, "storeUrl": public_https_url(store_url) if not http_origin() else store_url}


def telegram_identity(token: str) -> dict[str, Any]:
    base = http_origin() or "https://api.telegram.org"
    status, payload = request_json("GET", f"{base}/bot{quote(token, safe='')}/getMe")
    result = payload.get("result") if isinstance(payload, dict) else None
    if status != 200 or not isinstance(payload, dict) or not payload.get("ok") or not isinstance(result, dict):
        return _fail(status, payload, "Telegram bot could not be verified")
    label = str(result.get("username") or result.get("first_name") or "Telegram bot")
    return {"ok": True, "accountId": str(result.get("id") or ""), "accountLabel": label}


def telegram_updates(token: str, limit: int) -> dict[str, Any]:
    base = http_origin() or "https://api.telegram.org"
    status, payload = request_json("GET", f"{base}/bot{quote(token, safe='')}/getUpdates?limit={_limit(limit)}")
    if status != 200 or not isinstance(payload, dict) or not payload.get("ok"):
        return _fail(status, payload, "Telegram updates could not be listed")
    return {"ok": True, "source": "telegram", "updates": payload.get("result") or []}


def telegram_send(token: str, chat_id: str, text: str) -> dict[str, Any]:
    if not chat_id or not text:
        return {"ok": False, "code": "invalid_argument", "error": "chat id and text are required"}
    base = http_origin() or "https://api.telegram.org"
    status, payload = request_json(
        "POST",
        f"{base}/bot{quote(token, safe='')}/sendMessage",
        payload={"chat_id": chat_id, "text": text[:4000]},
    )
    if status != 200 or not isinstance(payload, dict) or not payload.get("ok"):
        return _fail(status, payload, "Telegram message was not sent")
    return {"ok": True, "source": "telegram", "result": payload.get("result") or {}}


def stripe_identity(secret: str) -> dict[str, Any]:
    base = http_origin() or "https://api.stripe.com"
    auth = base64.b64encode(f"{secret}:".encode()).decode()
    status, payload = request_json("GET", f"{base}/v1/balance", headers={"Authorization": f"Basic {auth}"})
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Stripe account could not be verified")
    return {"ok": True, "accountId": "stripe", "accountLabel": "Stripe", "livemode": bool(payload.get("livemode"))}


def stripe_balance(secret: str) -> dict[str, Any]:
    identity = stripe_identity(secret)
    if not identity.get("ok"):
        return identity
    base = http_origin() or "https://api.stripe.com"
    auth = base64.b64encode(f"{secret}:".encode()).decode()
    status, payload = request_json("GET", f"{base}/v1/balance", headers={"Authorization": f"Basic {auth}"})
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Stripe balance could not be read")
    return {
        "ok": True,
        "source": "stripe",
        "available": payload.get("available") or [],
        "pending": payload.get("pending") or [],
        "livemode": bool(payload.get("livemode")),
    }


def stripe_charges(secret: str, limit: int) -> dict[str, Any]:
    base = http_origin() or "https://api.stripe.com"
    auth = base64.b64encode(f"{secret}:".encode()).decode()
    status, payload = request_json(
        "GET",
        f"{base}/v1/charges?limit={_limit(limit)}",
        headers={"Authorization": f"Basic {auth}"},
    )
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Stripe charges could not be listed")
    rows = []
    for item in payload.get("data") or []:
        if not isinstance(item, dict):
            continue
        rows.append(
            {
                "id": item.get("id"),
                "amount": item.get("amount"),
                "currency": item.get("currency"),
                "status": item.get("status"),
                "paid": item.get("paid"),
            }
        )
    return {"ok": True, "source": "stripe", "charges": rows}


def discord_identity(token: str) -> dict[str, Any]:
    base = http_origin() or "https://discord.com/api/v10"
    status, payload = request_json("GET", f"{base}/users/@me", headers={"Authorization": f"Bot {token}"})
    if status != 200 or not isinstance(payload, dict) or not payload.get("id"):
        return _fail(status, payload, "Discord bot could not be verified")
    label = str(payload.get("username") or "Discord bot")
    return {"ok": True, "accountId": str(payload.get("id")), "accountLabel": label}


def discord_guilds(token: str) -> dict[str, Any]:
    base = http_origin() or "https://discord.com/api/v10"
    status, payload = request_json("GET", f"{base}/users/@me/guilds", headers={"Authorization": f"Bot {token}"})
    if status != 200 or not isinstance(payload, list):
        return _fail(status, payload, "Discord servers could not be listed")
    return {"ok": True, "source": "discord", "guilds": [{"id": row.get("id"), "name": row.get("name")} for row in payload if isinstance(row, dict)]}


def discord_send(token: str, channel_id: str, text: str) -> dict[str, Any]:
    if not channel_id or not text:
        return {"ok": False, "code": "invalid_argument", "error": "channel id and text are required"}
    base = http_origin() or "https://discord.com/api/v10"
    status, payload = request_json(
        "POST",
        f"{base}/channels/{quote(channel_id)}/messages",
        headers={"Authorization": f"Bot {token}"},
        payload={"content": text[:1900]},
    )
    if status not in {200, 201} or not isinstance(payload, dict):
        return _fail(status, payload, "Discord message was not sent")
    return {"ok": True, "source": "discord", "messageId": payload.get("id")}


def woocommerce_orders(store_url: str, key: str, secret: str, limit: int) -> dict[str, Any]:
    base = http_origin() or public_https_url(store_url)
    auth = base64.b64encode(f"{key}:{secret}".encode()).decode()
    status, payload = request_json(
        "GET",
        f"{base}/wp-json/wc/v3/orders?per_page={_limit(limit)}",
        headers={"Authorization": f"Basic {auth}"},
    )
    if status != 200 or not isinstance(payload, list):
        return _fail(status, payload, "WooCommerce orders could not be listed")
    return {"ok": True, "source": "woocommerce", "orders": payload}
