"""User-managed MCP servers. A server is stored only after tools/list succeeds.

What a server says about itself is not trusted. Every tool asks the owner before it runs, until the owner lets that
one tool run alone. The tools are pinned to what the owner saw: a tool that the server adds or changes later stays off
until the owner accepts it.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ..atomic_file import write_text_atomic
from .audit import record
from .mcp_schema import clean_text, fingerprint, model_schema
from .provider_api import public_https_url
from .providers import http_origin
from .vault import seal, unseal

_TOOL = re.compile(r"[^a-zA-Z0-9_-]+")
_MAX_REPLY = 4_000_000
_MAX_TOOLS = 200
_CHECK_EVERY = timedelta(hours=24)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect could carry the owner's token to another host, or reach an address inside our network."""

    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _path(workspace: Path) -> Path:
    path = workspace / ".uap" / "connect" / "mcp-servers.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _read(workspace: Path) -> dict[str, Any]:
    path = _path(workspace)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _write(workspace: Path, data: dict[str, Any]) -> None:
    path = _path(workspace)
    write_text_atomic(path, json.dumps(data, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o600)


def checked_mcp_url(raw: str) -> str:
    url = str(raw or "").strip()
    parsed = urlparse(url)
    origin = http_origin()
    if origin and url.startswith(origin + "/"):
        return url
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("MCP server URL must be a public https address")
    public_https_url(f"https://{parsed.hostname}")
    return url


def _stream_reply(raw: str, request_id: int | None) -> dict[str, Any] | None:
    """The answer to this request. A server may send progress messages in the same stream."""
    last = None
    for event in re.split(r"\r?\n\r?\n", raw):
        body = "\n".join(line[5:].lstrip() for line in event.splitlines() if line.startswith("data:"))
        if not body:
            continue
        try:
            message = json.loads(body)
        except ValueError:
            continue
        if isinstance(message, dict) and ("result" in message or "error" in message):
            if message.get("id") == request_id:
                return message
            last = message
    return last


def _rpc(url: str, token: str, method: str, params: dict[str, Any] | None, session: str, request_id: int | None) -> tuple[dict[str, Any], str]:
    payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
    if request_id is not None:
        payload["id"] = request_id
    if params is not None:
        payload["params"] = params
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if session:
        headers["Mcp-Session-Id"] = session
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    try:
        with _OPENER.open(req, timeout=30) as resp:
            data = resp.read(_MAX_REPLY + 1)
            if len(data) > _MAX_REPLY:
                raise RuntimeError("MCP server returned too much data")
            raw = data.decode("utf-8", errors="replace")
            content_type = str(resp.headers.get("Content-Type") or "")
            next_session = str(resp.headers.get("Mcp-Session-Id") or session)
            status = int(resp.status)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"MCP server returned HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(str(exc.reason or exc)) from exc
    if status >= 400:
        raise RuntimeError(f"MCP server returned HTTP {status}")
    if not raw:
        return {}, next_session
    if "text/event-stream" in content_type or raw.lstrip().startswith(("event:", "data:")):
        parsed = _stream_reply(raw, request_id)
        if parsed is None:
            return {}, next_session
    else:
        parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise RuntimeError("MCP server returned a non-object response")
    if parsed.get("error"):
        message = parsed["error"].get("message") if isinstance(parsed["error"], dict) else parsed["error"]
        raise RuntimeError(str(message or "MCP call failed"))
    result = parsed.get("result")
    return result if isinstance(result, dict) else {}, next_session


def _open(url: str, token: str) -> tuple[dict[str, Any], str]:
    initialized, session = _rpc(
        url,
        token,
        "initialize",
        {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "NARNA", "version": "1"},
        },
        "",
        1,
    )
    _rpc(url, token, "notifications/initialized", {}, session, None)
    return initialized, session


def discover(url: str, token: str) -> dict[str, Any]:
    checked = checked_mcp_url(url)
    initialized, session = _open(checked, token)
    tools: list[dict[str, Any]] = []
    cursor = ""
    for page in range(10):
        listed, session = _rpc(checked, token, "tools/list", {"cursor": cursor} if cursor else {}, session, 2 + page)
        for item in listed.get("tools") or []:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            annotations = item.get("annotations") if isinstance(item.get("annotations"), dict) else {}
            tool = {
                "name": str(item.get("name")),
                "description": clean_text(item.get("description") or item.get("name")),
                "readOnly": annotations.get("readOnlyHint") is True and annotations.get("destructiveHint") is not True,
                "inputSchema": model_schema(item.get("inputSchema")),
            }
            tools.append({**tool, "fingerprint": fingerprint({**tool, "description": str(item.get("description") or "")})})
        cursor = str(listed.get("nextCursor") or "")
        if not cursor or len(tools) >= _MAX_TOOLS:
            break
    server = initialized.get("serverInfo") if isinstance(initialized.get("serverInfo"), dict) else {}
    return {
        "url": checked,
        "serverName": clean_text(server.get("name"), 80),
        "tools": tools[:_MAX_TOOLS],
        "session": session,
    }


def _public_tool(tool: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": tool.get("name") or "",
        "description": tool.get("description") or "",
        "readOnly": bool(tool.get("readOnly")),
        "autoRun": bool(tool.get("autoRun")),
        "review": bool(tool.get("review")),
    }


def _public(server_id: str, row: dict[str, Any]) -> dict[str, Any]:
    tools = [_public_tool(tool) for tool in row.get("tools") or [] if isinstance(tool, dict)]
    return {
        "id": server_id,
        "name": row.get("name") or server_id,
        "url": row.get("url") or "",
        "serverName": row.get("serverName") or "",
        "status": row.get("status") or "connected",
        "tools": tools,
        "needsReview": any(tool["review"] for tool in tools),
        "lastError": row.get("lastError") or "",
    }


def list_servers(workspace: str | Path) -> list[dict[str, Any]]:
    workspace = Path(workspace)
    return [_public(server_id, row) for server_id, row in sorted(_read(workspace).items()) if isinstance(row, dict)]


def connect_server(workspace: str | Path, name: str, url: str, token: str) -> dict[str, Any]:
    workspace = Path(workspace)
    discovered = discover(url, token)
    server_id = secrets.token_hex(4)
    data = _read(workspace)
    data[server_id] = {
        "name": clean_text(name or discovered.get("serverName") or "MCP server", 80),
        "url": discovered["url"],
        "serverName": discovered.get("serverName") or "",
        "status": "connected",
        "tools": discovered["tools"],
        "token": seal(token) if token else "",
        "lastError": "",
        "checkedAt": _now().isoformat(),
    }
    _write(workspace, data)
    record(workspace, "mcp.connected", {"serverId": server_id, "toolCount": len(discovered["tools"])})
    return _public(server_id, data[server_id])


def _merged(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """The new tool list with the owner's choices kept, and the names that changed since the owner last looked."""
    known = {str(tool.get("name")): tool for tool in old if isinstance(tool, dict)}
    merged, changed = [], []
    for tool in new:
        before = known.get(tool["name"])
        if before is not None and before.get("fingerprint"):
            same = before["fingerprint"] == tool["fingerprint"]
        else:
            # Saved before fingerprints existed: only the description and the read-only mark can be compared.
            same = (
                before is not None
                and clean_text(before.get("description")) == tool["description"]
                and bool(before.get("readOnly")) == tool["readOnly"]
            )
        if same:
            merged.append({**tool, "autoRun": bool(before.get("autoRun")), "review": bool(before.get("review"))})
        else:
            merged.append({**tool, "autoRun": False, "review": True})
            changed.append(tool["name"])
    return merged, changed


def test_server(workspace: str | Path, server_id: str) -> dict[str, Any]:
    workspace = Path(workspace)
    row = _read(workspace).get(server_id)
    if not isinstance(row, dict):
        return {"ok": False, "error": "MCP server is not connected"}
    token = unseal(str(row["token"])) if row.get("token") else ""
    error = ""
    discovered: dict[str, Any] = {}
    try:
        discovered = discover(str(row.get("url") or ""), token)
    except Exception as exc:
        error = str(exc)
    # Read again: the owner may have changed a choice while the server was answering.
    data = _read(workspace)
    row = data.get(server_id)
    if not isinstance(row, dict):
        return {"ok": False, "error": "MCP server is not connected"}
    if error:
        row["status"] = "error"
        row["lastError"] = error
        _write(workspace, data)
        record(workspace, "mcp.test_failed", {"serverId": server_id})
        return {"ok": False, "error": error, "server": _public(server_id, row)}
    row["tools"], changed = _merged(row.get("tools") or [], discovered["tools"])
    row["status"] = "connected"
    row["lastError"] = ""
    row["checkedAt"] = _now().isoformat()
    row["serverName"] = discovered.get("serverName") or row.get("serverName") or ""
    _write(workspace, data)
    record(workspace, "mcp.tested", {"serverId": server_id, "ok": True})
    if changed:
        record(workspace, "mcp.tools_changed", {"serverId": server_id, "count": len(changed)})
    return {"ok": True, "server": _public(server_id, row), "changed": changed}


def accept_tools(workspace: str | Path, server_id: str) -> dict[str, Any]:
    """The owner looked at the changed tools and lets the agent use them again."""
    workspace = Path(workspace)
    data = _read(workspace)
    row = data.get(server_id)
    if not isinstance(row, dict):
        raise KeyError("MCP server is not connected")
    for tool in row.get("tools") or []:
        tool["review"] = False
    _write(workspace, data)
    record(workspace, "mcp.tools_accepted", {"serverId": server_id})
    return _public(server_id, row)


def set_auto_run(workspace: str | Path, server_id: str, tool_name: str, on: bool) -> dict[str, Any]:
    """Let one tool run without asking. Only a tool that says it just reads can be chosen."""
    workspace = Path(workspace)
    data = _read(workspace)
    row = data.get(server_id)
    tool = next((item for item in (row or {}).get("tools") or [] if item.get("name") == tool_name), None)
    if tool is None:
        raise KeyError("MCP tool is not connected")
    if on and (tool.get("review") or not tool.get("readOnly")):
        raise ValueError("Only a reviewed tool that just reads can run without asking")
    tool["autoRun"] = bool(on)
    _write(workspace, data)
    record(workspace, "mcp.auto_run", {"serverId": server_id, "tool": tool_name, "on": bool(on)})
    return _public(server_id, row)


def disconnect_server(workspace: str | Path, server_id: str) -> dict[str, Any]:
    workspace = Path(workspace)
    data = _read(workspace)
    removed = data.pop(server_id, None) is not None
    _write(workspace, data)
    record(workspace, "mcp.disconnected", {"serverId": server_id, "removed": removed})
    return {"ok": removed, "removed": removed}


def _alias(server_id: str, tool_name: str) -> str:
    safe = _TOOL.sub("_", tool_name).strip("_") or "tool"
    alias = f"mcp_{server_id}_{safe}"
    if len(alias) <= 64:
        return alias
    # Two long names can share a beginning, so the end tells them apart.
    return f"{alias[:55]}_{hashlib.sha256(tool_name.encode('utf-8')).hexdigest()[:8]}"


def tool_specs(workspace: str | Path) -> list[dict[str, Any]]:
    specs = []
    for server_id, row in sorted(_read(Path(workspace)).items()):
        if not isinstance(row, dict) or (row.get("status") or "connected") != "connected":
            continue
        for tool in row.get("tools") or []:
            if tool.get("review"):
                continue
            specs.append(
                {
                    "name": _alias(server_id, str(tool.get("name") or "")),
                    "description": f"MCP {row.get('name') or server_id}: {tool.get('description') or tool.get('name')}",
                    "parameters": {},
                    "inputSchema": tool.get("inputSchema") or {"type": "object", "properties": {}},
                }
            )
    return specs


def _resolve(workspace: Path, alias: str) -> tuple[str, dict[str, Any], dict[str, Any]] | None:
    for server_id, row in _read(workspace).items():
        if not isinstance(row, dict):
            continue
        for tool in row.get("tools") or []:
            if _alias(server_id, str(tool.get("name") or "")) == alias:
                return server_id, row, tool
    return None


def runs_without_asking(workspace: str | Path, alias: str) -> bool:
    """True only when the owner chose this. The server's own read-only mark is not enough."""
    found = _resolve(Path(workspace), alias)
    return bool(found and found[2].get("autoRun") and found[2].get("readOnly") and not found[2].get("review"))


def tool_label(workspace: str | Path, alias: str) -> str:
    """Words for the approval card, in place of the internal name."""
    found = _resolve(Path(workspace), alias)
    return f"{found[1].get('name') or 'MCP'} · {found[2].get('name')}" if found else alias


def _arguments(args: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    """The arguments themselves. Some models wrap them in one "arguments" field, as an object or as JSON text."""
    # The approval step adds these for our own tools. A strict server refuses fields it does not know.
    args = {key: value for key, value in args.items() if key not in {"approved", "approvalId"}}
    if set(args) != {"arguments"} or "arguments" in (schema.get("properties") or {}):
        return args
    inner = args["arguments"]
    if isinstance(inner, str):
        try:
            inner = json.loads(inner or "{}")
        except ValueError:
            return args
    return inner if isinstance(inner, dict) else args


def _stale(row: dict[str, Any]) -> bool:
    try:
        return _now() - datetime.fromisoformat(str(row.get("checkedAt"))) > _CHECK_EVERY
    except (TypeError, ValueError):
        return True


def _reply(result: dict[str, Any]) -> dict[str, Any]:
    texts = [str(item.get("text") or "") for item in result.get("content") or [] if isinstance(item, dict) and item.get("type") == "text"]
    if result.get("isError"):
        return {"ok": False, "code": "execution_failed", "error": "\n".join(texts)[:2000] or "The tool reported an error."}
    return {"ok": True, "result": result}


def call_tool(workspace: str | Path, alias: str, args: dict[str, Any]) -> dict[str, Any]:
    workspace = Path(workspace)
    found = _resolve(workspace, alias)
    if found and _stale(found[1]):
        # The tool may no longer be the one the owner saw.
        checked = test_server(workspace, found[0])
        if not checked.get("ok"):
            return {"ok": False, "code": "execution_failed", "error": str(checked.get("error") or "MCP server did not answer")}
        found = _resolve(workspace, alias)
    if not found:
        return {"ok": False, "code": "not_connected", "error": "This MCP tool is not connected.", "connectPath": "/connections"}
    _server_id, row, tool = found
    if tool.get("review"):
        return {
            "ok": False,
            "code": "needs_review",
            "connectPath": "/connections/setup",
            "error": f"{row.get('name')} changed this tool. Nothing ran. Ask the person to review it under Connections, Setup.",
        }
    token = unseal(str(row["token"])) if row.get("token") else ""
    url = str(row.get("url") or "")
    try:
        checked_mcp_url(url)
        _initialized, session = _open(url, token)
        result, _session = _rpc(
            url,
            token,
            "tools/call",
            {"name": str(tool.get("name")), "arguments": _arguments(dict(args or {}), tool.get("inputSchema") or {})},
            session,
            2,
        )
    except Exception as exc:
        record(workspace, "mcp.call_failed", {"tool": alias})
        return {"ok": False, "code": "execution_failed", "error": str(exc)}
    out = _reply(result)
    record(workspace, "mcp.call" if out["ok"] else "mcp.call_failed", {"tool": alias, "ok": out["ok"]})
    return {**out, "source": "mcp", "accountLabel": row.get("name") or "MCP server"}
