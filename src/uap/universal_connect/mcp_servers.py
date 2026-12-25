"""User-managed MCP servers. A server is stored only after tools/list succeeds."""

from __future__ import annotations

import json
import re
import secrets
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ..atomic_file import write_text_atomic
from .audit import record
from .provider_api import public_https_url
from .providers import http_origin
from .vault import seal, unseal

_TOOL = re.compile(r"[^a-zA-Z0-9_-]+")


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
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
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
    body = raw
    if "text/event-stream" in content_type or raw.lstrip().startswith("event:") or raw.lstrip().startswith("data:"):
        data_lines = [line[5:].strip() for line in raw.splitlines() if line.startswith("data:")]
        body = data_lines[-1] if data_lines else ""
    if not body:
        return {}, next_session
    parsed = json.loads(body)
    if not isinstance(parsed, dict):
        raise RuntimeError("MCP server returned a non-object response")
    if parsed.get("error"):
        message = parsed["error"].get("message") if isinstance(parsed["error"], dict) else parsed["error"]
        raise RuntimeError(str(message or "MCP call failed"))
    result = parsed.get("result")
    return result if isinstance(result, dict) else {}, next_session


def discover(url: str, token: str) -> dict[str, Any]:
    checked = checked_mcp_url(url)
    initialized, session = _rpc(
        checked,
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
    _rpc(checked, token, "notifications/initialized", {}, session, None)
    listed, session = _rpc(checked, token, "tools/list", {}, session, 2)
    tools = []
    for item in listed.get("tools") or []:
        if not isinstance(item, dict) or not item.get("name"):
            continue
        annotations = item.get("annotations") if isinstance(item.get("annotations"), dict) else {}
        tools.append(
            {
                "name": str(item.get("name")),
                "description": str(item.get("description") or item.get("name")),
                "readOnly": bool(annotations.get("readOnlyHint")),
            }
        )
    server = initialized.get("serverInfo") if isinstance(initialized.get("serverInfo"), dict) else {}
    return {
        "url": checked,
        "serverName": str(server.get("name") or ""),
        "tools": tools,
        "session": session,
    }


def _public(server_id: str, row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": server_id,
        "name": row.get("name") or server_id,
        "url": row.get("url") or "",
        "serverName": row.get("serverName") or "",
        "status": row.get("status") or "connected",
        "tools": list(row.get("tools") or []),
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
        "name": str(name or discovered.get("serverName") or "MCP server")[:80],
        "url": discovered["url"],
        "serverName": discovered.get("serverName") or "",
        "status": "connected",
        "tools": discovered["tools"],
        "token": seal(token) if token else "",
        "lastError": "",
    }
    _write(workspace, data)
    record(workspace, "mcp.connected", {"serverId": server_id, "toolCount": len(discovered["tools"])})
    return _public(server_id, data[server_id])


def test_server(workspace: str | Path, server_id: str) -> dict[str, Any]:
    workspace = Path(workspace)
    data = _read(workspace)
    row = data.get(server_id)
    if not isinstance(row, dict):
        return {"ok": False, "error": "MCP server is not connected"}
    token = unseal(str(row["token"])) if row.get("token") else ""
    try:
        discovered = discover(str(row.get("url") or ""), token)
    except Exception as exc:
        row["status"] = "error"
        row["lastError"] = str(exc)
        data[server_id] = row
        _write(workspace, data)
        record(workspace, "mcp.test_failed", {"serverId": server_id})
        return {"ok": False, "error": str(exc), "server": _public(server_id, row)}
    row["status"] = "connected"
    row["lastError"] = ""
    row["tools"] = discovered["tools"]
    row["serverName"] = discovered.get("serverName") or row.get("serverName") or ""
    data[server_id] = row
    _write(workspace, data)
    record(workspace, "mcp.tested", {"serverId": server_id, "ok": True})
    return {"ok": True, "server": _public(server_id, row)}


def disconnect_server(workspace: str | Path, server_id: str) -> dict[str, Any]:
    workspace = Path(workspace)
    data = _read(workspace)
    removed = data.pop(server_id, None) is not None
    _write(workspace, data)
    record(workspace, "mcp.disconnected", {"serverId": server_id, "removed": removed})
    return {"ok": removed, "removed": removed}


def _alias(server_id: str, tool_name: str) -> str:
    safe = _TOOL.sub("_", tool_name).strip("_") or "tool"
    return f"mcp_{server_id}_{safe}"[:64]


def tool_specs(workspace: str | Path) -> list[dict[str, Any]]:
    specs = []
    for server in list_servers(workspace):
        if server.get("status") != "connected":
            continue
        for tool in server.get("tools") or []:
            specs.append(
                {
                    "name": _alias(server["id"], str(tool.get("name") or "")),
                    "description": f"MCP {server['name']}: {tool.get('description') or tool.get('name')}",
                    "parameters": {"arguments": "object"},
                }
            )
    return specs


def _resolve(workspace: Path, alias: str) -> tuple[dict[str, Any], str] | None:
    for server_id, row in _read(workspace).items():
        if not isinstance(row, dict):
            continue
        for tool in row.get("tools") or []:
            if _alias(server_id, str(tool.get("name") or "")) == alias:
                return row, str(tool.get("name"))
    return None


def tool_is_read_only(workspace: str | Path, alias: str) -> bool:
    found = _resolve(Path(workspace), alias)
    if not found:
        return False
    row, tool_name = found
    for tool in row.get("tools") or []:
        if str(tool.get("name")) == tool_name:
            return bool(tool.get("readOnly"))
    return False


def call_tool(workspace: str | Path, alias: str, args: dict[str, Any]) -> dict[str, Any]:
    workspace = Path(workspace)
    found = _resolve(workspace, alias)
    if not found:
        return {"ok": False, "code": "not_connected", "error": "This MCP tool is not connected.", "connectPath": "/connections"}
    row, tool_name = found
    token = unseal(str(row["token"])) if row.get("token") else ""
    arguments = args.get("arguments") if isinstance(args.get("arguments"), dict) else args
    try:
        _initialized, session = _rpc(
            str(row.get("url") or ""),
            token,
            "initialize",
            {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "NARNA", "version": "1"}},
            "",
            1,
        )
        result, _session = _rpc(
            str(row.get("url") or ""),
            token,
            "tools/call",
            {"name": tool_name, "arguments": arguments},
            session,
            2,
        )
    except Exception as exc:
        record(workspace, "mcp.call_failed", {"tool": alias})
        return {"ok": False, "code": "execution_failed", "error": str(exc)}
    record(workspace, "mcp.call", {"tool": alias, "ok": True})
    return {"ok": True, "source": "mcp", "accountLabel": row.get("name") or "MCP server", "result": result}
