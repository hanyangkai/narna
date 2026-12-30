"""Sales-channel tool requests. The worker writes files and never sees channel tokens."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .atomic_file import write_text_atomic
from .ids import new_id

_TOOLS = {
    "social_channels_list",
    "social_inbox_read",
    "social_draft_create",
    "social_schedule",
    "social_reply",
    "social_voucher",
}
# Quotes, debts and the cash book of the business. They draft, read, or write down what the person said
# happened, which can be removed again, so they need no approval.
CASH_TOOLS = {"cash_entry_add", "cash_book_read"}
MONEY_TOOLS = {"customer_quote_draft", "customer_quote_list", "debt_reminder_draft"} | CASH_TOOLS
# Pages that the person works in inside NARNA. Their rows only: no message leaves NARNA, and a removed row can still be seen.
SPACE_TOOLS = {"space_list", "space_read", "space_write"}
_TOOLS |= MONEY_TOOLS | SPACE_TOOLS
_WRITE = {"social_schedule", "social_reply", "social_voucher"}
_SAFE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_PROCESSOR: Callable[[Path, str], dict[str, Any]] | None = None

TOKEN_MARKERS = ("token", "access_token", "page_token", "token_enc", "EAAB")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def set_processor(processor: Callable[[Path, str], dict[str, Any]] | None) -> None:
    global _PROCESSOR
    _PROCESSOR = processor


def outbox_dir(workspace: str | Path) -> Path:
    path = Path(workspace) / ".uap" / "outbox"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _request_args(args: dict[str, Any] | None) -> dict[str, Any]:
    return _clean_args({k: v for k, v in dict(args or {}).items() if k not in {"approved", "approvalId"}})


def approval_covers(approval: dict[str, Any] | None, row: dict[str, Any]) -> bool:
    """The person said yes to this tool with exactly these arguments, and it has not run yet."""
    if not approval or approval.get("status") != "approved" or approval.get("tool") != row.get("tool"):
        return False
    asked, wanted = (json.dumps(_request_args(x.get("args")), sort_keys=True, ensure_ascii=False) for x in (approval, row))
    return asked == wanted


def _clean_args(args: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, value in dict(args or {}).items():
        lowered = str(key).lower()
        if any(marker in lowered for marker in ("token", "secret", "password", "key")):
            continue
        if isinstance(value, str) and value.startswith("EAAB"):
            continue
        cleaned[str(key)] = value
    return cleaned


def write_request(workspace: str | Path, tool: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    if tool not in _TOOLS:
        return {"ok": False, "error": f"unknown social tool: {tool}"}
    platform = str((args or {}).get("platform") or "").strip().lower()
    if tool == "social_reply" and platform in {"shopee", "shp"}:
        return {"ok": False, "error": "Shopee buyer chat cannot be automated."}
    request_id = new_id("out")
    row = {
        "requestId": request_id,
        "tool": tool,
        "args": _request_args(args),
        "approvalId": str((args or {}).get("approvalId") or ""),
        "status": "queued",
        "createdAt": _now(),
    }
    path = outbox_dir(workspace) / f"{request_id}.json"
    write_text_atomic(path, json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if _PROCESSOR is not None:
        return _PROCESSOR(Path(workspace), request_id)
    if (os.environ.get("NARNA_SOCIAL_OUTBOX_WAIT") or "").strip() == "1":
        return _wait_for_result(workspace, request_id)
    return {"ok": True, "queued": True, "requestId": request_id, "published": False}


def _wait_for_result(workspace: str | Path, request_id: str, timeout: float = 60) -> dict[str, Any]:
    """Sandbox workers have no channel tokens. Wait until the API process applies the request."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        row = load_request(workspace, request_id)
        if row and row.get("status") != "queued":
            result = row.get("result") if isinstance(row.get("result"), dict) else {}
            return public_result(dict(result))
        time.sleep(0.05)
    return {"ok": False, "error": "outbox request was not processed", "published": False, "requestId": request_id}


def load_request(workspace: str | Path, request_id: str) -> dict[str, Any] | None:
    if not _SAFE.fullmatch(str(request_id or "")):
        return None
    path = outbox_dir(workspace) / f"{request_id}.json"
    if not path.is_file():
        return None
    row = json.loads(path.read_text(encoding="utf-8"))
    return row if isinstance(row, dict) else None


def save_request(workspace: str | Path, row: dict[str, Any]) -> None:
    request_id = str(row.get("requestId") or "")
    if not _SAFE.fullmatch(request_id):
        raise ValueError("invalid outbox id")
    path = outbox_dir(workspace) / f"{request_id}.json"
    write_text_atomic(path, json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def org_id_from_workspace(workspace: str | Path) -> int | None:
    name = Path(workspace).name
    if not name.startswith("org_"):
        return None
    try:
        return int(name.split("_", 1)[1])
    except ValueError:
        return None


def needs_approval(tool: str) -> bool:
    return tool in _WRITE


def public_result(payload: dict[str, Any]) -> dict[str, Any]:
    """Drop token-like fields before a result is stored or returned."""
    cleaned: dict[str, Any] = {}
    for key, value in payload.items():
        lowered = str(key).lower()
        if any(marker in lowered for marker in ("token", "secret", "password")):
            continue
        if isinstance(value, str) and "EAAB" in value:
            continue
        if isinstance(value, dict):
            cleaned[key] = public_result(value)
        elif isinstance(value, list):
            cleaned[key] = [public_result(item) if isinstance(item, dict) else item for item in value]
        else:
            cleaned[key] = value
    return cleaned
