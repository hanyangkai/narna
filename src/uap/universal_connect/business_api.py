"""Writes to documents, task lists and customer lists. Each one runs only after the owner approved it."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from .http import request_json
from .provider_api import _fail, _get, _limit, _origin, asana_identity, hubspot_identity, linear_identity, notion_identity, slack_identity

_NUMBER = re.compile(r"-?(0|[1-9]\d{0,14})(\.\d{1,10})?")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_NOTION = {"Notion-Version": "2022-06-28"}


def _bad(message: str) -> dict[str, Any]:
    return {"ok": False, "code": "invalid_argument", "error": message}


def _send(method: str, url: str, token: str, payload: dict[str, Any], headers: dict[str, str] | None = None) -> tuple[int, Any]:
    return request_json(method, url, headers={"Authorization": f"Bearer {token}", **(headers or {})}, payload=payload)


def _id(value: Any) -> str:
    return quote(str(value or "").strip(), safe="")


# --- Google ---

def _cell(value: Any) -> Any:
    """A plain number stays a number so that sums work. A phone number such as 0912 keeps its zero."""
    if isinstance(value, bool) or isinstance(value, (int, float)):
        return value
    text = "" if value is None else str(value)
    if _NUMBER.fullmatch(text):
        return float(text) if "." in text else int(text)
    return text


def _rows(raw: Any) -> list[list[Any]] | None:
    if not isinstance(raw, list) or not raw or len(raw) > 500:
        return None
    rows = raw if all(isinstance(row, list) for row in raw) else [raw]
    if any(isinstance(cell, (list, dict)) for row in rows for cell in row):
        return None
    return [[_cell(cell) for cell in row] for row in rows]


def _sheet_url(spreadsheet_id: Any, range_name: str) -> str:
    return f"{_origin('https://sheets.googleapis.com')}/v4/spreadsheets/{_id(spreadsheet_id)}/values/{quote(range_name, safe='')}"


def sheets_append(token: str, args: dict[str, Any]) -> dict[str, Any]:
    rows = _rows(args.get("rows"))
    if not args.get("spreadsheet_id") or rows is None:
        return _bad("spreadsheet_id and 1 to 500 rows are required")
    # RAW: text that starts with "=" stays text, so a customer's message cannot plant a formula.
    url = _sheet_url(args["spreadsheet_id"], str(args.get("range") or "A1")) + ":append?valueInputOption=RAW&insertDataOption=INSERT_ROWS"
    status, payload = _send("POST", url, token, {"values": rows})
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Google Sheets did not add the rows")
    updates = payload.get("updates") or {}
    return {"ok": True, "source": "sheets", "range": updates.get("updatedRange") or "", "rowsAdded": updates.get("updatedRows") or len(rows)}


def sheets_create(token: str, args: dict[str, Any]) -> dict[str, Any]:
    title = str(args.get("title") or "").strip()
    if not title:
        return _bad("title is required")
    status, payload = _send("POST", f"{_origin('https://sheets.googleapis.com')}/v4/spreadsheets", token, {"properties": {"title": title[:200]}})
    if status != 200 or not isinstance(payload, dict) or not payload.get("spreadsheetId"):
        return _fail(status, payload, "Google Sheets did not make the spreadsheet")
    return {"ok": True, "source": "sheets", "spreadsheetId": payload["spreadsheetId"], "url": payload.get("spreadsheetUrl") or ""}


def sheets_update(token: str, args: dict[str, Any]) -> dict[str, Any]:
    rows = _rows(args.get("rows"))
    if not args.get("spreadsheet_id") or not args.get("range") or rows is None:
        return _bad("spreadsheet_id, range, and 1 to 500 rows are required")
    url = _sheet_url(args["spreadsheet_id"], str(args["range"])) + "?valueInputOption=RAW"
    status, payload = _send("PUT", url, token, {"values": rows})
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Google Sheets did not change the cells")
    return {"ok": True, "source": "sheets", "range": payload.get("updatedRange") or "", "cellsChanged": payload.get("updatedCells") or 0}


def drive_create(token: str, args: dict[str, Any]) -> dict[str, Any]:
    """A new text file or Google Doc. The permission covers only files that NARNA itself made."""
    name, text = str(args.get("name") or "").strip(), str(args.get("text") or "")
    if not name or not text:
        return _bad("name and text are required")
    metadata: dict[str, Any] = {"name": name[:200]}
    if args.get("google_doc"):
        metadata["mimeType"] = "application/vnd.google-apps.document"
    if args.get("folder_id"):
        metadata["parents"] = [str(args["folder_id"])]
    status, payload = _multipart(f"{_origin('https://www.googleapis.com')}/upload/drive/v3/files?uploadType=multipart&fields=id,name,webViewLink", token, metadata, text)
    if status != 200 or not isinstance(payload, dict) or not payload.get("id"):
        return _fail(status, payload, "Google Drive did not create the file")
    return {"ok": True, "source": "drive", "fileId": payload["id"], "name": payload.get("name") or name, "webViewLink": payload.get("webViewLink") or ""}


def _multipart(url: str, token: str, metadata: dict[str, Any], text: str) -> tuple[int, Any]:
    import json
    import secrets

    mark = f"narna{secrets.token_hex(12)}"
    body = (
        f"--{mark}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(metadata)}\r\n"
        f"--{mark}\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n{text}\r\n--{mark}--"
    )
    return request_json(
        "POST",
        url,
        headers={"Authorization": f"Bearer {token}", "Content-Type": f"multipart/related; boundary={mark}"},
        body=body.encode("utf-8"),
    )


# --- Notion ---

def _paragraphs(text: str) -> list[dict[str, Any]]:
    """One block for each line. Notion takes 2,000 characters in a block."""
    parts = [line[start : start + 1900] for line in text.splitlines() if line.strip() for start in range(0, len(line), 1900)]
    return [{"object": "block", "type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": part}}]}} for part in parts]


def notion_create(token: str, args: dict[str, Any]) -> dict[str, Any]:
    title, parent = str(args.get("title") or "").strip(), str(args.get("parent_id") or "").strip()
    if not title or not parent:
        return _bad("title and parent_id are required")
    blocks = _paragraphs(str(args.get("text") or ""))
    if len(blocks) > 100:
        return _bad("The text is too long for one page. Use at most 100 paragraphs.")
    kind = "database_id" if args.get("in_database") else "page_id"
    status, payload = _send(
        "POST",
        f"{_origin('https://api.notion.com')}/v1/pages",
        token,
        {"parent": {kind: parent}, "properties": {"title": {"title": [{"text": {"content": title[:1900]}}]}}, "children": blocks},
        _NOTION,
    )
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Notion did not create the page")
    return {"ok": True, "source": "notion", "pageId": payload.get("id"), "url": payload.get("url") or ""}


def notion_append(token: str, args: dict[str, Any]) -> dict[str, Any]:
    blocks = _paragraphs(str(args.get("text") or ""))
    if not args.get("page_id") or not blocks or len(blocks) > 100:
        return _bad("page_id and 1 to 100 paragraphs of text are required")
    status, payload = _send(
        "PATCH", f"{_origin('https://api.notion.com')}/v1/blocks/{_id(args['page_id'])}/children", token, {"children": blocks}, _NOTION
    )
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Notion did not add the text")
    return {"ok": True, "source": "notion", "pageId": args["page_id"], "paragraphsAdded": len(blocks)}


# --- Task lists ---

def _due(args: dict[str, Any]) -> str | None:
    """The due date, an empty string when there is none, or None when it is not a date."""
    due = str(args.get("due_on") or "").strip()
    return due if not due or _DATE.fullmatch(due) else None


def trello_lists(token: str, api_key: str, args: dict[str, Any]) -> dict[str, Any]:
    if not args.get("board_id"):
        return _bad("board_id is required")
    status, payload = request_json(
        "GET", f"{_origin('https://api.trello.com')}/1/boards/{_id(args['board_id'])}/lists?key={_id(api_key)}&token={_id(token)}&fields=id,name"
    )
    if status != 200 or not isinstance(payload, list):
        return _fail(status, payload, "Trello lists could not be read")
    return {"ok": True, "source": "trello", "lists": payload}


def trello_create(token: str, api_key: str, args: dict[str, Any]) -> dict[str, Any]:
    due = _due(args)
    if not args.get("list_id") or not args.get("name") or due is None:
        return _bad("list_id and name are required, and due_on must look like 2026-12-31")
    body = {"idList": str(args["list_id"]), "name": str(args["name"])[:500], "desc": str(args.get("notes") or "")[:16000]}
    if due:
        body["due"] = due
    status, payload = request_json("POST", f"{_origin('https://api.trello.com')}/1/cards?key={_id(api_key)}&token={_id(token)}", payload=body)
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Trello did not create the card")
    return {"ok": True, "source": "trello", "cardId": payload.get("id"), "url": payload.get("shortUrl") or ""}


def asana_projects(token: str, args: dict[str, Any]) -> dict[str, Any]:
    base = f"{_origin('https://app.asana.com')}/api/1.0"
    status, payload = _get(f"{base}/workspaces?limit=5", token)
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Asana workspaces could not be listed")
    projects: list[dict[str, Any]] = []
    cap = _limit(args.get("limit"))
    for workspace in payload.get("data") or []:
        status, page = _get(f"{base}/projects?workspace={_id(workspace.get('gid'))}&archived=false&limit={cap}&opt_fields=name", token)
        if status != 200 or not isinstance(page, dict):
            return _fail(status, page, "Asana projects could not be listed")
        projects += [{"id": row.get("gid"), "name": row.get("name"), "workspace": workspace.get("name")} for row in page.get("data") or []]
    return {"ok": True, "source": "asana", "projects": projects[:cap]}


def asana_create(token: str, args: dict[str, Any]) -> dict[str, Any]:
    due = _due(args)
    if not args.get("project_id") or not args.get("name") or due is None:
        return _bad("project_id and name are required, and due_on must look like 2026-12-31")
    data: dict[str, Any] = {"name": str(args["name"])[:500], "notes": str(args.get("notes") or "")[:16000], "projects": [str(args["project_id"])]}
    if due:
        data["due_on"] = due
    status, payload = _send("POST", f"{_origin('https://app.asana.com')}/api/1.0/tasks?opt_fields=permalink_url", token, {"data": data})
    row = payload.get("data") if isinstance(payload, dict) else None
    if status not in {200, 201} or not isinstance(row, dict):
        return _fail(status, payload, "Asana did not create the task")
    return {"ok": True, "source": "asana", "taskId": row.get("gid"), "url": row.get("permalink_url") or ""}


def _clickup(method: str, path: str, token: str, payload: dict[str, Any] | None = None) -> tuple[int, Any]:
    # ClickUp takes a personal token without the word Bearer.
    return request_json(method, f"{_origin('https://api.clickup.com')}/api/v2/{path}", headers={"Authorization": token}, payload=payload)


def _clickup_fail(status: int, payload: Any, fallback: str) -> dict[str, Any]:
    if isinstance(payload, dict) and payload.get("err"):
        payload = {"error": str(payload["err"])}
    return _fail(status, payload, fallback)


def clickup_identity(token: str) -> dict[str, Any]:
    status, payload = _clickup("GET", "user", token)
    user = payload.get("user") if isinstance(payload, dict) else None
    if status != 200 or not isinstance(user, dict) or not user.get("id"):
        return _clickup_fail(status, payload, "ClickUp token could not be verified")
    return {"ok": True, "accountId": str(user["id"]), "accountLabel": str(user.get("email") or user.get("username") or user["id"])}


def _clickup_teams(token: str) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    status, payload = _clickup("GET", "team", token)
    if status != 200 or not isinstance(payload, dict):
        return [], _clickup_fail(status, payload, "ClickUp workspaces could not be listed")
    return [row for row in payload.get("teams") or [] if isinstance(row, dict)], None


def clickup_lists(token: str) -> dict[str, Any]:
    teams, error = _clickup_teams(token)
    if error:
        return error
    found: list[dict[str, Any]] = []
    spaces: list[dict[str, Any]] = []
    for team in teams[:3]:
        status, payload = _clickup("GET", f"team/{_id(team.get('id'))}/space?archived=false", token)
        if status != 200 or not isinstance(payload, dict):
            return _clickup_fail(status, payload, "ClickUp spaces could not be listed")
        spaces += payload.get("spaces") or []
    for space in spaces[:8]:
        for path, folder_key in (("list", ""), ("folder", "folders")):
            status, payload = _clickup("GET", f"space/{_id(space.get('id'))}/{path}?archived=false", token)
            if status != 200 or not isinstance(payload, dict):
                return _clickup_fail(status, payload, "ClickUp lists could not be listed")
            groups = payload.get(folder_key) or [] if folder_key else [payload]
            for group in groups:
                found += [
                    {"id": row.get("id"), "name": row.get("name"), "folder": group.get("name") or "", "space": space.get("name")}
                    for row in group.get("lists") or []
                ]
    return {"ok": True, "source": "clickup", "lists": found[:60], "moreSpaces": len(spaces) > 8}


def clickup_tasks(token: str, args: dict[str, Any]) -> dict[str, Any]:
    if args.get("list_id"):
        paths = [f"list/{_id(args['list_id'])}/task"]
    else:
        teams, error = _clickup_teams(token)
        if error:
            return error
        paths = [f"team/{_id(team.get('id'))}/task" for team in teams[:3]]
    tasks: list[dict[str, Any]] = []
    for path in paths:
        status, payload = _clickup("GET", f"{path}?page=0", token)
        if status != 200 or not isinstance(payload, dict):
            return _clickup_fail(status, payload, "ClickUp tasks could not be listed")
        tasks += [
            {
                "id": row.get("id"),
                "name": row.get("name"),
                "status": (row.get("status") or {}).get("status"),
                "dueDateMs": row.get("due_date"),
                "list": (row.get("list") or {}).get("name"),
                "url": row.get("url"),
            }
            for row in payload.get("tasks") or []
        ]
    return {"ok": True, "source": "clickup", "tasks": tasks[: _limit(args.get("limit"))]}


def clickup_create(token: str, args: dict[str, Any]) -> dict[str, Any]:
    from datetime import datetime, timezone

    due = _due(args)
    if not args.get("list_id") or not args.get("name") or due is None:
        return _bad("list_id and name are required, and due_on must look like 2026-12-31")
    body: dict[str, Any] = {"name": str(args["name"])[:500], "description": str(args.get("notes") or "")[:16000]}
    if due:
        try:
            moment = datetime.fromisoformat(due).replace(hour=4, tzinfo=timezone.utc)
        except ValueError:
            return _bad("due_on is not a real date")
        body.update({"due_date": int(moment.timestamp() * 1000), "due_date_time": False})
    status, payload = _clickup("POST", f"list/{_id(args['list_id'])}/task", token, body)
    if status != 200 or not isinstance(payload, dict) or not payload.get("id"):
        return _clickup_fail(status, payload, "ClickUp did not create the task")
    return {"ok": True, "source": "clickup", "taskId": payload["id"], "url": payload.get("url") or ""}


# --- Customers ---

_HUBSPOT_FIELDS = {"email": "email", "first_name": "firstname", "last_name": "lastname", "phone": "phone", "company": "company"}


def hubspot_save(token: str, args: dict[str, Any], *, create: bool) -> dict[str, Any]:
    fields = {theirs: str(args[ours]).strip() for ours, theirs in _HUBSPOT_FIELDS.items() if str(args.get(ours) or "").strip()}
    if create and not fields.get("email") and not fields.get("phone"):
        return _bad("An email or a phone number is required")
    if not create and (not args.get("contact_id") or not fields):
        return _bad("contact_id and at least one field to change are required")
    base = f"{_origin('https://api.hubapi.com')}/crm/v3/objects/contacts"
    status, payload = _send("POST" if create else "PATCH", base if create else f"{base}/{_id(args['contact_id'])}", token, {"properties": fields})
    if status not in {200, 201} or not isinstance(payload, dict):
        return _fail(status, payload, "HubSpot did not save the contact")
    return {"ok": True, "source": "hubspot", "contactId": payload.get("id")}


def _pipedrive(method: str, path: str, token: str, payload: dict[str, Any] | None = None) -> tuple[int, Any]:
    return request_json(method, f"{_origin('https://api.pipedrive.com')}/{path}", headers={"x-api-token": token}, payload=payload)


def _pipedrive_rows(token: str, path: str, message: str) -> tuple[Any, dict[str, Any] | None]:
    status, payload = _pipedrive("GET", path, token)
    if status != 200 or not isinstance(payload, dict) or payload.get("success") is False:
        return None, _fail(status, payload, message)
    return payload.get("data"), None


def pipedrive_identity(token: str) -> dict[str, Any]:
    user, error = _pipedrive_rows(token, "v1/users/me", "Pipedrive token could not be verified")
    if error or not isinstance(user, dict):
        return error or {"ok": False, "error": "Pipedrive did not return an account"}
    return {"ok": True, "accountId": str(user.get("id") or ""), "accountLabel": str(user.get("email") or user.get("name") or user.get("id"))}


def pipedrive_deals(token: str, args: dict[str, Any]) -> dict[str, Any]:
    rows, error = _pipedrive_rows(token, f"api/v2/deals?limit={_limit(args.get('limit'))}&sort_by=update_time&sort_direction=desc", "Pipedrive deals could not be listed")
    if error:
        return error
    keep = ("id", "title", "value", "currency", "status", "stage_id", "person_id", "expected_close_date")
    return {"ok": True, "source": "pipedrive", "deals": [{key: row.get(key) for key in keep} for row in rows or []]}


def pipedrive_people(token: str, args: dict[str, Any]) -> dict[str, Any]:
    rows, error = _pipedrive_rows(token, f"api/v2/persons?limit={_limit(args.get('limit'))}", "Pipedrive contacts could not be listed")
    if error:
        return error
    return {"ok": True, "source": "pipedrive", "contacts": [{key: row.get(key) for key in ("id", "name", "emails", "phones")} for row in rows or []]}


def pipedrive_create(token: str, args: dict[str, Any], kind: str) -> dict[str, Any]:
    if kind == "person":
        if not args.get("name"):
            return _bad("name is required")
        path, body = "api/v2/persons", {"name": str(args["name"])[:200]}
        for ours, theirs in (("email", "emails"), ("phone", "phones")):
            if args.get(ours):
                body[theirs] = [{"value": str(args[ours]), "primary": True}]
    else:
        if not args.get("title"):
            return _bad("title is required")
        path, body = "api/v2/deals", {"title": str(args["title"])[:200]}
        try:
            if args.get("person_id"):
                body["person_id"] = int(args["person_id"])
            if args.get("value") not in (None, ""):
                body["value"] = float(args["value"])
        except (TypeError, ValueError):
            return _bad("person_id and value must be numbers")
        if args.get("currency"):
            body["currency"] = str(args["currency"]).upper()[:3]
    status, payload = _pipedrive("POST", path, token, body)
    row = payload.get("data") if isinstance(payload, dict) else None
    if status not in {200, 201} or not isinstance(row, dict):
        return _fail(status, payload, "Pipedrive did not save it")
    return {"ok": True, "source": "pipedrive", "id": row.get("id")}


# --- Airtable ---

def _airtable(token: str, path: str) -> tuple[int, Any]:
    return _get(f"{_origin('https://api.airtable.com')}/v0/{path}", token)


def airtable_identity(token: str) -> dict[str, Any]:
    status, payload = _airtable(token, "meta/whoami")
    if status != 200 or not isinstance(payload, dict) or not payload.get("id"):
        return _fail(status, payload, "Airtable token could not be verified")
    return {"ok": True, "accountId": str(payload["id"]), "accountLabel": str(payload.get("email") or "Airtable")}


def airtable_tables(token: str, args: dict[str, Any]) -> dict[str, Any]:
    """The bases, or the tables and field names of one base."""
    if not args.get("base_id"):
        status, payload = _airtable(token, "meta/bases")
        if status != 200 or not isinstance(payload, dict):
            return _fail(status, payload, "Airtable bases could not be listed")
        return {"ok": True, "source": "airtable", "bases": [{"id": row.get("id"), "name": row.get("name")} for row in payload.get("bases") or []]}
    status, payload = _airtable(token, f"meta/bases/{_id(args['base_id'])}/tables")
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Airtable tables could not be listed")
    tables = [
        {"id": row.get("id"), "name": row.get("name"), "fields": [{"name": f.get("name"), "type": f.get("type")} for f in row.get("fields") or []]}
        for row in payload.get("tables") or []
    ]
    return {"ok": True, "source": "airtable", "tables": tables}


def airtable_records(token: str, args: dict[str, Any]) -> dict[str, Any]:
    if not args.get("base_id") or not args.get("table"):
        return _bad("base_id and table are required")
    status, payload = _airtable(token, f"{_id(args['base_id'])}/{_id(args['table'])}?pageSize={_limit(args.get('limit'))}")
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Airtable records could not be read")
    return {"ok": True, "source": "airtable", "records": [{"id": row.get("id"), "fields": row.get("fields")} for row in payload.get("records") or []]}


def airtable_create(token: str, args: dict[str, Any]) -> dict[str, Any]:
    records = args.get("records")
    fields: list[dict[str, Any]] = []
    for record in records if isinstance(records, list) else []:
        pairs = record.get("fields") if isinstance(record, dict) else None
        if isinstance(pairs, list):
            fields.append({str(pair["name"]): pair.get("value") for pair in pairs if isinstance(pair, dict) and pair.get("name")})
        elif isinstance(pairs, dict):
            fields.append(pairs)
    if not args.get("base_id") or not args.get("table") or not fields or len(fields) != len(records) or len(fields) > 10 or not all(fields):
        return _bad("base_id, table, and 1 to 10 records with fields are required")
    status, payload = _send(
        "POST",
        f"{_origin('https://api.airtable.com')}/v0/{_id(args['base_id'])}/{_id(args['table'])}",
        token,
        # Airtable turns text such as "12" into the type of the column.
        {"records": [{"fields": row} for row in fields], "typecast": True},
    )
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "Airtable did not add the records")
    return {"ok": True, "source": "airtable", "recordsAdded": len(payload.get("records") or [])}


# --- WhatsApp ---

def _graph(path: str) -> str:
    import os

    version = (os.environ.get("NARNA_WHATSAPP_GRAPH_VERSION") or "v27.0").strip()
    return f"{_origin('https://graph.facebook.com')}/{version}/{path}"


def whatsapp_identity(token: str, meta: dict[str, Any]) -> dict[str, Any]:
    phone_id, account_id = str(meta.get("phoneNumberId") or ""), str(meta.get("businessAccountId") or "")
    if not phone_id.isdigit() or not account_id.isdigit():
        return _bad("Phone number ID and WhatsApp Business Account ID are numbers")
    status, payload = _get(_graph(f"{phone_id}?fields=display_phone_number,verified_name"), token)
    if status != 200 or not isinstance(payload, dict) or not payload.get("id"):
        return _fail(status, payload, "WhatsApp token could not be verified")
    checked = whatsapp_templates(token, meta)
    if not checked.get("ok"):
        return checked
    label = " ".join(str(payload.get(key) or "") for key in ("verified_name", "display_phone_number")).strip()
    return {"ok": True, "accountId": phone_id, "accountLabel": label or phone_id}


def whatsapp_templates(token: str, meta: dict[str, Any]) -> dict[str, Any]:
    fields = "name,language,status,components"
    status, payload = _get(_graph(f"{_id(meta.get('businessAccountId'))}/message_templates?status=APPROVED&limit=50&fields={fields}"), token)
    if status != 200 or not isinstance(payload, dict):
        return _fail(status, payload, "WhatsApp templates could not be listed")
    rows = [
        {
            "name": row.get("name"), "language": row.get("language"),
            "text": next((part.get("text") for part in row.get("components") or [] if part.get("type") == "BODY"), ""),
        }
        for row in payload.get("data") or []
    ]
    return {"ok": True, "source": "whatsapp", "templates": rows}


def whatsapp_send(token: str, meta: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    to = re.sub(r"[\s().+-]", "", str(args.get("to") or ""))
    text, template = str(args.get("text") or "").strip(), str(args.get("template") or "").strip()
    if not re.fullmatch(r"[1-9]\d{7,14}", to):
        return _bad("to must be a phone number with its country code, for example 84912345678")
    if bool(text) == bool(template):
        return _bad("Give either text or a template")
    body: dict[str, Any] = {"messaging_product": "whatsapp", "to": to}
    if template:
        values = args.get("values") if isinstance(args.get("values"), list) else []
        part: dict[str, Any] = {"name": template, "language": {"code": str(args.get("language") or "vi")}}
        if values:
            part["components"] = [{"type": "body", "parameters": [{"type": "text", "text": str(value)} for value in values]}]
        body.update({"type": "template", "template": part})
    else:
        body.update({"type": "text", "text": {"body": text[:4096]}})
    status, payload = _send("POST", _graph(f"{_id(meta.get('phoneNumberId'))}/messages"), token, body)
    sent = payload.get("messages") if isinstance(payload, dict) else None
    if status != 200 or not sent:
        return _fail(status, payload, "WhatsApp did not accept the message")
    # Meta answers before the message arrives, so this is not yet a delivery.
    return {"ok": True, "source": "whatsapp", "messageId": sent[0].get("id"), "state": "accepted, delivery not confirmed"}


# Apps that connect with one pasted token.
TOKEN_IDENTITY = {
    "clickup": clickup_identity, "pipedrive": pipedrive_identity, "airtable": airtable_identity,
    "slack": slack_identity, "notion": notion_identity, "linear": linear_identity, "asana": asana_identity, "hubspot": hubspot_identity,
}
