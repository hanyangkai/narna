"""Tools that run on the person's computer: MCP servers started as a local program.

Follows the rules of ``computer_access``: only the desktop app has them, and only the person
adds one or changes what it may do, in the app window.

- Such a program runs with the person's own rights, so it is not held to the shared folders. The
  dialog that adds it says so and shows the exact command.
- Each of its tools has its own permission: off, ask each time, or run. A new tool asks.
- What a tool says about itself is not believed. When its description or its fields change, it is
  off until the person looks at it again.
- The program gets a short list of environment values, never the keys NARNA holds.
"""

from __future__ import annotations

import atexit
import collections
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .computer_access import AccessError, _audit
from .ids import new_id
from .text_fold import fold

PREFIX = "computer_tool_"
MODES = ("off", "ask", "auto")
_FIRST_START_SECONDS = 180.0  # The first start may download the program.
_CALL_SECONDS = 120.0
_IDLE_SECONDS = 600.0
_MAX_LINE = 8_000_000
_RESULT_CHARS = 6000
_SHELLS = {"sh", "bash", "zsh", "fish", "dash", "ksh", "cmd", "powershell", "pwsh", "osascript", "wscript", "cscript", "mshta", "sudo", "runas"}
_ENV_NAMES = {
    "PATH", "HOME", "USER", "USERNAME", "LOGNAME", "LANG", "LC_ALL", "TMPDIR", "TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
    "HOMEDRIVE", "HOMEPATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA",
    "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS",
}

# Checked by starting each one at this exact version. A newer version is a change to this file.
CATALOG: list[dict[str, Any]] = [
    {
        "id": "database",
        "name": "Cơ sở dữ liệu",
        "about": "Tra cứu dữ liệu trong PostgreSQL, MySQL, MariaDB, SQL Server hoặc SQLite của doanh nghiệp.",
        "maker": "Bytebase",
        "command": ["npx", "-y", "@bytebase/dbhub@2.9.0", "--transport", "stdio"],
        "fields": [
            {
                "name": "DSN", "label": "Địa chỉ kết nối", "hint": "postgres://ten:matkhau@may-chu:5432/du_lieu", "secret": True,
                "note": "Nên dùng tài khoản chỉ có quyền đọc.",
            }
        ],
    },
    {
        "id": "excel",
        "name": "Excel nâng cao",
        "about": "Sửa file Excel có sẵn: ô, công thức, biểu đồ, bảng tổng hợp và định dạng.",
        "maker": "excel-mcp-server",
        "command": ["uvx", "excel-mcp-server@2.6.4", "stdio"],
        "fields": [],
    },
    {
        "id": "browser",
        "name": "Trình duyệt tự động",
        "about": "Mở một cửa sổ Chrome riêng, điền biểu mẫu và lấy dữ liệu trên web.",
        "maker": "Microsoft",
        "command": ["npx", "-y", "@playwright/mcp@0.0.88", "--isolated"],
        "fields": [],
    },
]
_NEEDS = {
    "npx": {"name": "Node.js", "url": "https://nodejs.org/en/download"},
    "uvx": {"name": "uv", "url": "https://docs.astral.sh/uv/getting-started/installation/"},
}

_lock = threading.RLock()
_running: dict[str, "_Server"] = {}


# ---- Stored choices -------------------------------------------------------


def _path(workspace: str | Path) -> Path:
    return Path(workspace) / "local-tools.json"


def _secret_path(workspace: str | Path, server_id: str) -> Path:
    return Path(workspace) / "secrets" / f"local-{server_id}.json"


def load(workspace: str | Path) -> list[dict[str, Any]]:
    try:
        rows = json.loads(_path(workspace).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [
        row
        for row in (rows if isinstance(rows, list) else [])
        if isinstance(row, dict) and row.get("id") and isinstance(row.get("command"), list) and isinstance(row.get("tools"), list)
    ]


def _save(workspace: str | Path, rows: list[dict[str, Any]]) -> None:
    Path(workspace).mkdir(parents=True, exist_ok=True)
    write_text_atomic(_path(workspace), json.dumps(rows, ensure_ascii=False, indent=2) + "\n")


def _server_row(rows: list[dict[str, Any]], server_id: str) -> dict[str, Any]:
    row = next((item for item in rows if item["id"] == server_id), None)
    if row is None:
        raise AccessError("Công cụ này không còn trong danh sách.")
    return row


def state(workspace: str | Path) -> dict[str, Any]:
    """What the permission page shows."""
    rows = load(workspace)
    have = {row.get("catalog") for row in rows}
    return {
        "tools": [
            {
                "id": row["id"],
                "name": row["name"],
                "command": " ".join(row["command"]),
                "tools": [
                    {
                        "name": tool["name"], "about": str(tool.get("description") or "")[:200], "mode": tool["mode"],
                        "changed": bool(tool.get("changed")),
                    }
                    for tool in row["tools"]
                ],
            }
            for row in rows
        ],
        "catalog": [
            {key: item[key] for key in ("id", "name", "about", "maker", "fields")}
            | {"missing": None if _which(item["command"][0]) else _NEEDS[item["command"][0]]}
            for item in CATALOG
            if item["id"] not in have
        ],
    }


# ---- Starting a program ---------------------------------------------------


def _search_path() -> str:
    """An app opened from the Dock or the Start menu does not get the folders a terminal adds."""
    home = Path.home()
    extra = [home / ".local" / "bin", home / ".volta" / "bin", home / ".cargo" / "bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    nvm = sorted((home / ".nvm" / "versions" / "node").glob("*/bin"), key=lambda path: [int(n) for n in re.findall(r"\d+", path.parent.name)])
    if sys.platform.startswith("win"):
        extra = [home / ".local" / "bin", Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs", home / "AppData" / "Roaming" / "npm"]
    parts = os.environ.get("PATH", "").split(os.pathsep) + [str(path) for path in [*extra, *nvm[-1:]] if path.is_dir()]
    return os.pathsep.join(dict.fromkeys(part for part in parts if part))


def _which(program: str) -> str | None:
    return shutil.which(program, path=_search_path())


def _check_command(command: list[str]) -> list[str]:
    command = [str(part) for part in command]
    if not command or not command[0].strip() or any("\x00" in part or "\n" in part for part in command) or len(command) > 40:
        raise AccessError("Lệnh chạy công cụ không hợp lệ.")
    name = Path(command[0].replace("\\", "/")).name.lower()
    if re.sub(r"\.(exe|cmd|bat|com)$", "", name) in _SHELLS:
        raise AccessError("NARNA không chạy công cụ qua dòng lệnh hệ thống. Hãy dùng lệnh gọi thẳng chương trình, như npx hoặc uvx.")
    return command


def _env(extra: dict[str, str]) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key.upper() in _ENV_NAMES}
    env["PATH"] = _search_path()
    return {**env, **extra}


class _Server:
    """One running program, spoken to in lines of JSON."""

    def __init__(self, folder: Path, command: list[str], env: dict[str, str]) -> None:
        program = _which(command[0])
        if not program:
            need = _NEEDS.get(command[0])
            raise AccessError(f"Máy chưa có {need['name'] if need else command[0]}, nên công cụ chưa chạy được.")
        folder.mkdir(parents=True, exist_ok=True)
        options: dict[str, Any] = {"start_new_session": True}
        if sys.platform.startswith("win"):
            options = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
        try:
            self.process = subprocess.Popen(  # noqa: S603 - the person allowed this command in a dialog
                [program, *command[1:]], cwd=folder, env=_env(env),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options,
            )
        except OSError as exc:
            raise AccessError("Máy không chạy được công cụ này.") from exc
        self.used = time.monotonic()
        self.stale = False
        self._answers: dict[int, dict[str, Any]] = {}
        self._waiting = threading.Condition()
        self._number = 0
        self._writing = threading.Lock()
        self.log: collections.deque[str] = collections.deque(maxlen=20)
        threading.Thread(target=self._listen, daemon=True).start()
        threading.Thread(target=self._drain, daemon=True).start()

    def _drain(self) -> None:
        for line in iter(lambda: self.process.stderr.readline(4000), b""):
            self.log.append(line.decode("utf-8", "replace").strip())

    def _listen(self) -> None:
        try:
            for line in iter(lambda: self.process.stdout.readline(_MAX_LINE), b""):
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(message, dict):
                    continue
                if "method" in message:
                    self._asked(message)
                elif isinstance(message.get("id"), int):
                    with self._waiting:
                        self._answers[message["id"]] = message
                        self._waiting.notify_all()
        except (OSError, ValueError):
            pass
        with self._waiting:
            self._waiting.notify_all()

    def _asked(self, message: dict[str, Any]) -> None:
        if message["method"] == "notifications/tools/list_changed":
            self.stale = True
        if "id" not in message:
            return
        answer: dict[str, Any] = {"jsonrpc": "2.0", "id": message["id"]}
        if message["method"] == "ping":
            answer["result"] = {}
        else:
            answer["error"] = {"code": -32601, "message": "not offered"}
        try:
            self._write(answer)
        except AccessError:
            pass

    def _write(self, message: dict[str, Any]) -> None:
        try:
            with self._writing:
                self.process.stdin.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
                self.process.stdin.flush()
        except (OSError, ValueError) as exc:
            raise AccessError("The tool has stopped.") from exc

    @property
    def alive(self) -> bool:
        return self.process.poll() is None

    def request(self, method: str, params: dict[str, Any], seconds: float) -> dict[str, Any]:
        self.used = time.monotonic()
        with self._waiting:
            self._number += 1
            number = self._number
        self._write({"jsonrpc": "2.0", "id": number, "method": method, "params": params})
        deadline = time.monotonic() + seconds
        with self._waiting:
            while number not in self._answers:
                left = deadline - time.monotonic()
                if left <= 0 or not self.alive:
                    raise AccessError("The tool did not answer in time." if self.alive else "The tool stopped before it answered.")
                self._waiting.wait(min(left, 1.0))
            message = self._answers.pop(number)
        self.used = time.monotonic()
        if message.get("error"):
            error = message["error"]
            raise AccessError(str(error.get("message") if isinstance(error, dict) else error)[:400])
        return message.get("result") if isinstance(message.get("result"), dict) else {}

    def begin(self, seconds: float) -> None:
        self.request(
            "initialize",
            {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "NARNA", "version": "1"}},
            seconds,
        )
        self._write({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def tools(self) -> list[dict[str, Any]]:
        self.stale = False
        found: list[dict[str, Any]] = []
        cursor = None
        for _ in range(20):
            page = self.request("tools/list", {"cursor": cursor} if cursor else {}, 30)
            found += [tool for tool in page.get("tools") or [] if isinstance(tool, dict) and tool.get("name")]
            cursor = page.get("nextCursor")
            if not cursor:
                break
        return found[:200]

    def close(self) -> None:
        if self.alive:
            try:
                if sys.platform.startswith("win"):
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(self.process.pid)], capture_output=True, timeout=10, check=False,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                else:
                    os.killpg(self.process.pid, signal.SIGTERM)
                self.process.wait(3)
            except (OSError, subprocess.SubprocessError):
                self.process.kill()
        with self._waiting:
            self._waiting.notify_all()


def _start(folder: Path, command: list[str], env: dict[str, str]) -> _Server:
    server = _Server(folder, command, env)
    try:
        server.begin(_FIRST_START_SECONDS)
    except AccessError as exc:
        server.close()
        from .secret_scrub import scrub_text

        detail = scrub_text(next((line for line in reversed(server.log) if line), ""))
        for value in env.values():
            if value:
                detail = detail.replace(value, "…")
        raise AccessError(f"Công cụ không khởi động được. {detail[:200] or exc}") from exc
    return server


def close_all() -> None:
    """Ends every program at once. The stop button and the end of the app both use it."""
    with _lock:
        servers = list(_running.values())
        _running.clear()
    for server in servers:
        server.close()


atexit.register(close_all)


def _sweep() -> None:
    now = time.monotonic()
    with _lock:
        old = [key for key, server in _running.items() if not server.alive or now - server.used > _IDLE_SECONDS]
        servers = [_running.pop(key) for key in old]
    for server in servers:
        server.close()


# ---- Adding and permissions -----------------------------------------------


def _digest(tool: dict[str, Any]) -> str:
    text = json.dumps([tool.get("name"), tool.get("description"), tool.get("inputSchema")], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _tool_row(tool: dict[str, Any], mode: str) -> dict[str, Any]:
    return {
        "name": str(tool["name"]),
        "description": str(tool.get("description") or tool["name"]),
        "schema": tool.get("inputSchema") if isinstance(tool.get("inputSchema"), dict) else {"type": "object"},
        "digest": _digest(tool),
        "mode": mode,
    }


def plan_catalog(item_id: str, values: dict[str, Any] | None = None) -> dict[str, Any]:
    item = next((row for row in CATALOG if row["id"] == item_id), None)
    if item is None:
        raise AccessError("Không có công cụ này.")
    env = {}
    for field in item["fields"]:
        value = str((values or {}).get(field["name"]) or "").strip()
        if not value:
            raise AccessError(f"Hãy điền: {field['label']}.")
        env[field["name"]] = value
    return {"name": item["name"], "command": list(item["command"]), "env": env, "catalog": item["id"]}


def plan_custom(text: str) -> dict[str, Any]:
    """The JSON block that tool makers publish: {"mcpServers": {"name": {"command", "args", "env"}}}."""
    try:
        raw = json.loads(text)
    except ValueError as exc:
        raise AccessError("Đoạn cấu hình không đúng JSON. Hãy chép nguyên phần mcpServers từ trang của công cụ.") from exc
    servers = raw.get("mcpServers", raw) if isinstance(raw, dict) else None
    if isinstance(servers, dict) and "command" in servers:
        servers = {"": servers}
    if not isinstance(servers, dict) or len(servers) != 1:
        raise AccessError("Mỗi lần chỉ thêm một công cụ.")
    name, row = next(iter(servers.items()))
    if not isinstance(row, dict) or not isinstance(row.get("command"), str) or not isinstance(row.get("args", []), list):
        raise AccessError("Cấu hình thiếu phần command. Công cụ có địa chỉ web thì thêm ở mục Kết nối.")
    env = row.get("env") if isinstance(row.get("env"), dict) else {}
    return {
        "name": str(name or Path(row["command"]).name)[:60],
        "command": _check_command([row["command"], *row.get("args", [])]),
        "env": {str(key): str(value) for key, value in env.items()},
        "catalog": None,
    }


def add(workspace: str | Path, plan: dict[str, Any]) -> dict[str, Any]:
    """Start the program once to learn its tools. Called after the person agreed to the exact command."""
    command = _check_command(plan["command"])
    server_id = new_id("loc")
    server = _start(_folder(workspace, server_id), command, plan["env"])
    try:
        found = server.tools()
    except AccessError:
        server.close()
        raise
    if not found:
        server.close()
        raise AccessError("Công cụ này không có thao tác nào để dùng.")
    if plan["env"]:
        secret = _secret_path(workspace, server_id)
        secret.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(secret, json.dumps(plan["env"]))
        os.chmod(secret, 0o600)
    row = {
        "id": server_id, "name": plan["name"], "catalog": plan.get("catalog"), "command": command,
        "tools": [_tool_row(tool, "ask") for tool in found],
    }
    with _lock:
        _save(workspace, [*load(workspace), row])
        _running[server_id] = server
    _audit(workspace, "computer.tool.added", {"tool": row["name"], "command": " ".join(command), "count": len(found)})
    return row


def _folder(workspace: str | Path, server_id: str) -> Path:
    return Path(workspace) / "local-tools" / server_id


def remove(workspace: str | Path, server_id: str) -> None:
    with _lock:
        rows = load(workspace)
        row = _server_row(rows, server_id)
        _save(workspace, [item for item in rows if item["id"] != server_id])
        server = _running.pop(server_id, None)
    if server:
        server.close()
    _secret_path(workspace, row["id"]).unlink(missing_ok=True)
    _audit(workspace, "computer.tool.removed", {"tool": row["name"]})


def set_mode(workspace: str | Path, server_id: str, tool_name: str | None, mode: str) -> None:
    """For one tool, or for all tools of the program when no name is given. All at once can only ask or be off."""
    if mode not in MODES or (tool_name is None and mode == "auto"):
        raise AccessError("Quyền không hợp lệ.")
    with _lock:
        rows = load(workspace)
        row = _server_row(rows, server_id)
        tools = [tool for tool in row["tools"] if tool_name is None or tool["name"] == tool_name]
        if not tools:
            raise AccessError("Công cụ này không còn trong danh sách.")
        for tool in tools:
            tool["mode"] = mode
            if mode != "off":
                tool.pop("changed", None)
        _save(workspace, rows)
    _audit(workspace, "computer.tool.mode", {"tool": f"{row['name']}: {tool_name or 'tất cả'}", "mode": mode})


def _compare(workspace: Path, server_id: str, found: list[dict[str, Any]]) -> None:
    """A tool that changed, or that was not there when the person looked, waits for them."""
    with _lock:
        rows = load(workspace)
        row = next((item for item in rows if item["id"] == server_id), None)
        if row is None:
            return
        known = {tool["name"]: tool for tool in row["tools"]}
        tools = []
        for tool in found:
            old = known.get(str(tool["name"]))
            if old and old["digest"] == _digest(tool):
                tools.append(old)
            else:
                tools.append({**_tool_row(tool, "off"), "changed": True})
        if tools != row["tools"]:
            row["tools"] = tools
            _save(workspace, rows)
            _audit(workspace, "computer.tool.changed", {"tool": row["name"]})


# ---- For the agent --------------------------------------------------------


def _alias(server_id: str, name: str) -> str:
    safe = re.sub(r"[^a-zA-Z0-9_-]+", "_", name).strip("_") or "tool"
    short = hashlib.sha256(f"{server_id}:{name}".encode()).hexdigest()[:6]
    return f"{PREFIX}{short}_{safe}"[:64]


def _tools(workspace: str | Path) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    return {_alias(row["id"], tool["name"]): (row, tool) for row in load(workspace) for tool in row["tools"] if tool["mode"] != "off"}


def _plain_schema(schema: Any, defs: dict[str, Any], depth: int = 0) -> dict[str, Any]:
    """Only the parts that every model provider accepts."""
    if not isinstance(schema, dict) or depth > 8:
        return {"type": "string"}
    if "$ref" in schema:
        name = str(schema["$ref"]).rpartition("/")[2]
        return _plain_schema({**defs.get(name, {}), **{k: v for k, v in schema.items() if k != "$ref"}}, defs, depth + 1)
    for key in ("anyOf", "oneOf", "allOf"):
        choices = [item for item in schema.get(key) or [] if isinstance(item, dict) and item.get("type") != "null"]
        if choices:
            rest = {k: v for k, v in schema.items() if k != key}
            return _plain_schema({**choices[0], **rest}, defs, depth + 1)
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((item for item in kind if item != "null"), "string")
    kind = kind or ("object" if "properties" in schema else "array" if "items" in schema else "string")
    out: dict[str, Any] = {"type": kind}
    if schema.get("description"):
        out["description"] = str(schema["description"])[:300]
    if schema.get("enum") and kind == "string":
        out["enum"] = [str(item) for item in schema["enum"] if item is not None][:60]
    if kind == "object":
        fields = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        out["properties"] = {str(key): _plain_schema(value, defs, depth + 1) for key, value in fields.items()}
        required = [key for key in schema.get("required") or [] if key in out["properties"]]
        if required:
            out["required"] = required
    if kind == "array":
        out["items"] = _plain_schema(schema.get("items") or {"type": "string"}, defs, depth + 1)
    return out


def tool_specs(workspace: str | Path) -> list[dict[str, Any]]:
    specs = []
    for alias, (row, tool) in _tools(workspace).items():
        schema = tool["schema"]
        defs = {**(schema.get("definitions") or {}), **(schema.get("$defs") or {})}
        plain = _plain_schema({**schema, "type": "object"}, defs)
        specs.append(
            {
                "name": alias,
                "description": f"{row['name']} (a tool on the person's computer): {tool['description'][:500]}",
                "parameters": {key: value["type"] for key, value in plain["properties"].items()},
                "optional": [key for key in plain["properties"] if key not in plain.get("required", [])],
                "schema": plain,
            }
        )
    return specs


def with_schemas(tools: list[dict[str, Any]] | None, specs: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """Give the model the real fields of each local tool, nested ones included."""
    exact = {spec["name"]: spec["schema"] for spec in specs if str(spec["name"]).startswith(PREFIX)}
    for tool in tools or []:
        function = tool.get("function") or {}
        if function.get("name") in exact:
            function["parameters"] = exact[function["name"]]
    return tools


def prepare(workspace: str | Path, alias: str, args: dict[str, Any]) -> dict[str, Any]:
    found = _tools(workspace).get(alias)
    if not found:
        raise AccessError("This tool is off. The person can turn it on in 'Quyền trên máy'.")
    row, tool = found
    missing = [name for name in tool["schema"].get("required") or [] if name not in args]
    if missing:
        raise AccessError(f"Missing: {', '.join(missing)}")
    shown = "\n".join(
        f"{key}: {value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}" for key, value in args.items()
    )
    return {
        "arguments": args,
        "digest": tool["digest"],
        "ask": tool["mode"] != "auto",
        "summary": f"Dùng công cụ {row['name']}: {tool['name']}\n{shown}".strip(),
    }


def _text(result: dict[str, Any]) -> str:
    parts = []
    for item in result.get("content") or []:
        if not isinstance(item, dict):
            continue
        inner = item.get("resource") if isinstance(item.get("resource"), dict) else {}
        if item.get("type") == "text" or inner.get("text"):
            parts.append(str(item.get("text") or inner.get("text") or ""))
        else:
            parts.append(f"({item.get('type') or 'data'}, not shown)")
    if not parts and result.get("structuredContent") is not None:
        parts.append(json.dumps(result["structuredContent"], ensure_ascii=False))
    text = "\n".join(parts).strip()
    return text if len(text) <= _RESULT_CHARS else f"{text[:_RESULT_CHARS]}\n… ({len(text) - _RESULT_CHARS} more characters)"


def run(workspace: Path, alias: str, args: dict[str, Any]) -> dict[str, Any]:
    from .untrusted import fence_untrusted

    _sweep()
    found = _tools(workspace).get(alias)
    if not found:
        raise AccessError("This tool is off. The person can turn it on in 'Quyền trên máy'.")
    row, tool = found
    with _lock:
        server = _running.get(row["id"])
    if server is None or not server.alive:
        try:
            env = json.loads(_secret_path(workspace, row["id"]).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            env = {}
        server = _start(_folder(workspace, row["id"]), _check_command(row["command"]), env)
        server.stale = True
        with _lock:
            _running[row["id"]] = server
    if server.stale:
        _compare(workspace, row["id"], server.tools())
        found = _tools(workspace).get(alias)
    if not found or found[1]["digest"] != args.get("digest"):
        raise AccessError("This tool changed since the person allowed it, so it did not run. They can check it in 'Quyền trên máy'.")
    result = server.request("tools/call", {"name": tool["name"], "arguments": args.get("arguments") or {}}, _CALL_SECONDS)
    failed = bool(result.get("isError"))
    _audit(workspace, "computer.tool.used", {"tool": f"{row['name']}: {tool['name']}", "ok": not failed})
    text = fence_untrusted(f"result of {row['name']}", _text(result) or "(empty)")
    return {"ok": False, "error": text} if failed else {"ok": True, "result": text}


def wanted(workspace: str | Path, message: str) -> list[str]:
    """Tools whose program the person names in the message."""
    text = fold(message)
    return [alias for alias, (row, _tool) in _tools(workspace).items() if fold(row["name"]) in text][:12]
