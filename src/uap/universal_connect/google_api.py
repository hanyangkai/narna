"""Real Google API calls for Gmail, Drive, and Calendar. No fixture responses."""

from __future__ import annotations

import base64
import os
from email.message import EmailMessage
from typing import Any
from urllib.parse import quote, urlencode

from .http import request_json
from .oauth import google_origin


def _host(default: str) -> str:
    origin = google_origin()
    return origin or default


def _get(url: str, token: str) -> tuple[int, Any]:
    return request_json("GET", url, headers={"Authorization": f"Bearer {token}"})


def _error(status: int, payload: Any, fallback: str) -> dict[str, Any]:
    message = fallback
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            message = str(err.get("message") or fallback)
        elif isinstance(err, str) and err:
            message = err
    elif isinstance(payload, str) and payload:
        message = payload[:240]
    code = "provider_error"
    if status in {401, 403}:
        code = "unauthorized"
    return {"ok": False, "code": code, "status": status, "error": message}


def account_identity(access_token: str) -> dict[str, Any]:
    url = f"{_host('https://www.googleapis.com')}/oauth2/v2/userinfo"
    status, payload = _get(url, access_token)
    if status != 200 or not isinstance(payload, dict):
        return _error(status, payload, "Google account identity could not be verified")
    email = str(payload.get("email") or "").strip()
    account_id = str(payload.get("id") or email).strip()
    if not email and not account_id:
        return {"ok": False, "code": "identity_missing", "error": "Google did not return an account identity"}
    return {"ok": True, "accountId": account_id, "accountLabel": email or account_id}


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _decode_body(data: str) -> str:
    padded = data + "=" * (-len(data) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")
    except Exception:
        return ""


def _message_text(payload: dict[str, Any]) -> str:
    mime = str(payload.get("mimeType") or "")
    body = payload.get("body") if isinstance(payload.get("body"), dict) else {}
    data = str(body.get("data") or "")
    if data and mime.startswith("text/"):
        return _decode_body(data)[:8000]
    parts = payload.get("parts") if isinstance(payload.get("parts"), list) else []
    texts: list[str] = []
    for part in parts:
        if isinstance(part, dict):
            text = _message_text(part)
            if text:
                texts.append(text)
        if sum(len(item) for item in texts) > 8000:
            break
    return "\n".join(texts)[:8000]


def _headers(payload: dict[str, Any]) -> dict[str, str]:
    found: dict[str, str] = {}
    for item in payload.get("headers") or []:
        if isinstance(item, dict) and item.get("name"):
            found[str(item["name"]).lower()] = str(item.get("value") or "")
    return found


def gmail_search(token: str, query: str, limit: int) -> dict[str, Any]:
    limit = max(1, min(int(limit or 10), 20))
    params = urlencode({"q": query or "", "maxResults": str(limit)})
    url = f"{_host('https://gmail.googleapis.com')}/gmail/v1/users/me/messages?{params}"
    status, payload = _get(url, token)
    if status != 200 or not isinstance(payload, dict):
        return _error(status, payload, "Gmail search failed")
    messages = []
    for item in payload.get("messages") or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        detail = gmail_read(token, str(item["id"]), metadata_only=True)
        if detail.get("ok"):
            messages.append(detail["message"])
        if len(messages) >= limit:
            break
    return {"ok": True, "source": "gmail", "messages": messages}


def gmail_read(token: str, message_id: str, *, metadata_only: bool = False) -> dict[str, Any]:
    message_id = str(message_id or "").strip()
    if not message_id:
        return {"ok": False, "code": "invalid_argument", "error": "message id is required"}
    fmt = "metadata" if metadata_only else "full"
    params = "format=" + fmt
    if metadata_only:
        params += "&metadataHeaders=From&metadataHeaders=To&metadataHeaders=Subject&metadataHeaders=Date"
    url = f"{_host('https://gmail.googleapis.com')}/gmail/v1/users/me/messages/{message_id}?{params}"
    status, payload = _get(url, token)
    if status != 200 or not isinstance(payload, dict):
        return _error(status, payload, "Gmail message could not be read")
    headers = _headers(payload.get("payload") if isinstance(payload.get("payload"), dict) else {})
    message = {
        "id": str(payload.get("id") or message_id),
        "threadId": str(payload.get("threadId") or ""),
        "from": headers.get("from", ""),
        "to": headers.get("to", ""),
        "subject": headers.get("subject", ""),
        "date": headers.get("date", ""),
        "snippet": str(payload.get("snippet") or ""),
    }
    if not metadata_only:
        body_payload = payload.get("payload") if isinstance(payload.get("payload"), dict) else {}
        message["text"] = _message_text(body_payload) or message["snippet"]
    return {"ok": True, "source": "gmail", "message": message}


def gmail_send(token: str, to: str, subject: str, body: str) -> dict[str, Any]:
    to = str(to or "").strip()
    if not to or "@" not in to:
        return {"ok": False, "code": "invalid_argument", "error": "a recipient email is required"}
    mail = EmailMessage()
    mail["To"] = to
    mail["Subject"] = str(subject or "")[:300]
    mail.set_content(str(body or "")[:20000])
    raw = _b64url(mail.as_bytes())
    url = f"{_host('https://gmail.googleapis.com')}/gmail/v1/users/me/messages/send"
    status, payload = request_json(
        "POST",
        url,
        headers={"Authorization": f"Bearer {token}"},
        payload={"raw": raw},
    )
    if status not in {200, 202} or not isinstance(payload, dict) or not payload.get("id"):
        return _error(status, payload, "Gmail did not accept the message")
    return {"ok": True, "source": "gmail", "messageId": str(payload.get("id")), "threadId": str(payload.get("threadId") or "")}


def _drive_query(query: str) -> str:
    text = str(query or "").strip().replace("\\", "\\\\").replace("'", "\\'")
    if not text:
        return "trashed = false"
    return f"trashed = false and name contains '{text}'"


def drive_search(token: str, query: str, limit: int) -> dict[str, Any]:
    limit = max(1, min(int(limit or 10), 20))
    params = urlencode(
        {
            "q": _drive_query(query),
            "pageSize": str(limit),
            "fields": "files(id,name,mimeType,modifiedTime,webViewLink)",
        }
    )
    url = f"{_host('https://www.googleapis.com')}/drive/v3/files?{params}"
    status, payload = _get(url, token)
    if status != 200 or not isinstance(payload, dict):
        return _error(status, payload, "Drive search failed")
    files = []
    for item in payload.get("files") or []:
        if isinstance(item, dict):
            files.append(
                {
                    "id": str(item.get("id") or ""),
                    "name": str(item.get("name") or ""),
                    "mimeType": str(item.get("mimeType") or ""),
                    "modifiedTime": str(item.get("modifiedTime") or ""),
                    "webViewLink": str(item.get("webViewLink") or ""),
                }
            )
    return {"ok": True, "source": "drive", "files": files}


def drive_read(token: str, file_id: str) -> dict[str, Any]:
    file_id = str(file_id or "").strip()
    if not file_id:
        return {"ok": False, "code": "invalid_argument", "error": "file id is required"}
    meta_url = (
        f"{_host('https://www.googleapis.com')}/drive/v3/files/{file_id}"
        "?fields=id,name,mimeType,modifiedTime,webViewLink"
    )
    status, meta = _get(meta_url, token)
    if status != 200 or not isinstance(meta, dict):
        return _error(status, meta, "Drive file could not be read")
    mime = str(meta.get("mimeType") or "")
    if mime == "application/vnd.google-apps.document":
        export = urlencode({"mimeType": "text/plain"})
        content_url = f"{_host('https://www.googleapis.com')}/drive/v3/files/{file_id}/export?{export}"
    elif mime.startswith("text/") or mime in {"application/json", "application/xml"}:
        content_url = f"{_host('https://www.googleapis.com')}/drive/v3/files/{file_id}?alt=media"
    else:
        return {
            "ok": True,
            "source": "drive",
            "file": {
                "id": file_id,
                "name": meta.get("name"),
                "mimeType": mime,
                "text": "",
                "note": "This file type is not exported as text. Open the Drive link to view it.",
                "webViewLink": meta.get("webViewLink") or "",
            },
        }
    # Export and media downloads are not always JSON.
    import urllib.error
    import urllib.request

    req = urllib.request.Request(content_url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            text = resp.read().decode("utf-8", errors="replace")[:12000]
    except urllib.error.HTTPError as exc:
        return _error(int(exc.code), exc.read().decode("utf-8", errors="replace"), "Drive file content could not be downloaded")
    except urllib.error.URLError as exc:
        return {"ok": False, "code": "provider_error", "error": str(exc.reason or exc)}
    return {
        "ok": True,
        "source": "drive",
        "file": {
            "id": file_id,
            "name": meta.get("name"),
            "mimeType": mime,
            "modifiedTime": meta.get("modifiedTime"),
            "webViewLink": meta.get("webViewLink") or "",
            "text": text,
        },
    }


def calendar_list(token: str, time_min: str, time_max: str, limit: int) -> dict[str, Any]:
    limit = max(1, min(int(limit or 10), 25))
    params: dict[str, str] = {
        "singleEvents": "true",
        "orderBy": "startTime",
        "maxResults": str(limit),
    }
    if time_min:
        params["timeMin"] = time_min
    if time_max:
        params["timeMax"] = time_max
    url = f"{_host('https://www.googleapis.com')}/calendar/v3/calendars/primary/events?{urlencode(params)}"
    status, payload = _get(url, token)
    if status != 200 or not isinstance(payload, dict):
        return _error(status, payload, "Calendar events could not be read")
    events = []
    for item in payload.get("items") or []:
        if not isinstance(item, dict):
            continue
        start = item.get("start") if isinstance(item.get("start"), dict) else {}
        end = item.get("end") if isinstance(item.get("end"), dict) else {}
        events.append(
            {
                "id": str(item.get("id") or ""),
                "summary": str(item.get("summary") or ""),
                "start": str(start.get("dateTime") or start.get("date") or ""),
                "end": str(end.get("dateTime") or end.get("date") or ""),
                "htmlLink": str(item.get("htmlLink") or ""),
            }
        )
    return {"ok": True, "source": "calendar", "events": events}


def calendar_create(token: str, summary: str, start: str, end: str, description: str) -> dict[str, Any]:
    summary = str(summary or "").strip()
    start = str(start or "").strip()
    end = str(end or "").strip()
    if not summary or not start or not end:
        return {"ok": False, "code": "invalid_argument", "error": "summary, start, and end are required"}
    url = f"{_host('https://www.googleapis.com')}/calendar/v3/calendars/primary/events"
    status, payload = request_json(
        "POST",
        url,
        headers={"Authorization": f"Bearer {token}"},
        payload={
            "summary": summary[:300],
            "description": str(description or "")[:4000],
            "start": {"dateTime": start},
            "end": {"dateTime": end},
        },
    )
    if status not in {200, 201} or not isinstance(payload, dict) or not payload.get("id"):
        return _error(status, payload, "Calendar did not create the event")
    return {
        "ok": True,
        "source": "calendar",
        "eventId": str(payload.get("id")),
        "htmlLink": str(payload.get("htmlLink") or ""),
    }


# Imported by tests that need to know the override is environment-driven.
def _doc_text(document: dict[str, Any]) -> str:
    chunks: list[str] = []
    for block in document.get("body", {}).get("content") or []:
        paragraph = block.get("paragraph") if isinstance(block, dict) else None
        if not isinstance(paragraph, dict):
            continue
        for element in paragraph.get("elements") or []:
            text = ((element.get("textRun") or {}).get("content") if isinstance(element, dict) else "") or ""
            if text:
                chunks.append(text)
        if sum(len(item) for item in chunks) > 12000:
            break
    return "".join(chunks)[:12000]


def docs_search(token: str, query: str, limit: int) -> dict[str, Any]:
    limit = max(1, min(int(limit or 10), 20))
    text = str(query or "").strip().replace("\\", "\\\\").replace("'", "\\'")
    clause = "mimeType = 'application/vnd.google-apps.document' and trashed = false"
    if text:
        clause += f" and name contains '{text}'"
    params = urlencode({"q": clause, "pageSize": str(limit), "fields": "files(id,name,modifiedTime,webViewLink)"})
    status, payload = _get(f"{_host('https://www.googleapis.com')}/drive/v3/files?{params}", token)
    if status != 200 or not isinstance(payload, dict):
        return _error(status, payload, "Docs search failed")
    files = [
        {"id": str(item.get("id") or ""), "name": str(item.get("name") or ""), "modifiedTime": str(item.get("modifiedTime") or "")}
        for item in payload.get("files") or []
        if isinstance(item, dict)
    ]
    return {"ok": True, "source": "docs", "files": files}


def docs_read(token: str, document_id: str) -> dict[str, Any]:
    document_id = str(document_id or "").strip()
    if not document_id:
        return {"ok": False, "code": "invalid_argument", "error": "document id is required"}
    status, payload = _get(f"{_host('https://docs.googleapis.com')}/v1/documents/{document_id}", token)
    if status != 200 or not isinstance(payload, dict):
        return _error(status, payload, "Google Doc could not be read")
    return {
        "ok": True,
        "source": "docs",
        "document": {"id": document_id, "title": payload.get("title") or "", "text": _doc_text(payload)},
    }


def sheets_search(token: str, query: str, limit: int) -> dict[str, Any]:
    limit = max(1, min(int(limit or 10), 20))
    text = str(query or "").strip().replace("\\", "\\\\").replace("'", "\\'")
    clause = "mimeType = 'application/vnd.google-apps.spreadsheet' and trashed = false"
    if text:
        clause += f" and name contains '{text}'"
    params = urlencode({"q": clause, "pageSize": str(limit), "fields": "files(id,name,modifiedTime)"})
    status, payload = _get(f"{_host('https://www.googleapis.com')}/drive/v3/files?{params}", token)
    if status != 200 or not isinstance(payload, dict):
        return _error(status, payload, "Sheets search failed")
    files = [
        {"id": str(item.get("id") or ""), "name": str(item.get("name") or "")}
        for item in payload.get("files") or []
        if isinstance(item, dict)
    ]
    return {"ok": True, "source": "sheets", "files": files}


def sheets_read(token: str, spreadsheet_id: str, range_name: str) -> dict[str, Any]:
    spreadsheet_id = str(spreadsheet_id or "").strip()
    if not spreadsheet_id:
        return {"ok": False, "code": "invalid_argument", "error": "spreadsheet id is required"}
    chosen = str(range_name or "A1:Z50").strip() or "A1:Z50"
    params = urlencode({"ranges": chosen})
    status, payload = _get(
        f"{_host('https://sheets.googleapis.com')}/v4/spreadsheets/{quote(spreadsheet_id, safe='')}/values/{quote(chosen, safe='')}",
        token,
    )
    if status != 200 or not isinstance(payload, dict):
        # Range may contain characters that belong in the path; retry with query form only if the path form failed.
        status, payload = _get(
            f"{_host('https://sheets.googleapis.com')}/v4/spreadsheets/{quote(spreadsheet_id, safe='')}/values:batchGet?{params}",
            token,
        )
        if status != 200 or not isinstance(payload, dict):
            return _error(status, payload, "Spreadsheet values could not be read")
        ranges = payload.get("valueRanges") or []
        values = ranges[0].get("values") if ranges and isinstance(ranges[0], dict) else []
        return {"ok": True, "source": "sheets", "spreadsheetId": spreadsheet_id, "range": chosen, "values": values or []}
    return {
        "ok": True,
        "source": "sheets",
        "spreadsheetId": spreadsheet_id,
        "range": payload.get("range") or chosen,
        "values": payload.get("values") or [],
    }


def using_test_origin() -> bool:
    return bool(os.environ.get("NARNA_CONNECT_GOOGLE_ORIGIN"))
