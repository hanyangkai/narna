"""Other apps on the person's computer that they let the desktop agent use.

Follows the rules of ``computer_access``: only the desktop app has these tools, and only the
person changes the list, in the app window.

- An app must be on the list. Password managers, terminals, file managers, system settings,
  remote control apps and NARNA itself can never be on it.
- "ask" waits for approval before every step. "smart" lets steps through that only look around,
  such as opening a tab, and waits before anything else. "view" only reads.
- What the person approves is fixed: these items, in this window, with this text. When the
  window has changed since then, nothing runs.
- Password fields are never read or filled.
"""

from __future__ import annotations

import json
import re
import sys
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import app_control
from .app_control import ControlError, Item, Screen, clean, parse_keys, path_key
from .computer_access import AccessError as AppError
from .ids import new_id
from .text_fold import fold

LOOK_TOOLS = frozenset({"computer_apps", "computer_open_app", "computer_screen"})
ACT_TOOL = "computer_act"
APP_TOOLS = LOOK_TOOLS | {ACT_TOOL}
MODES = ("view", "ask", "smart")
_PAGE_CHARS = 5200
_MAX_STEPS = 12
_MAX_TEXT = 4000

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "computer_apps",
        "description": "Apps on the person's computer that they let you use, whether each is open, and what you may do in it.",
        "parameters": {},
    },
    {
        "name": "computer_open_app",
        "description": "Open one of the allowed apps on the person's computer, or bring it to the front. Then shows its window as text.",
        "parameters": {"app": "string"},
    },
    {
        "name": "computer_screen",
        "description": (
            "Read the window of an allowed app as text. Items you can use have a number: [12] button \"Save\". "
            "find keeps only the items with these words, also in menus. page starts at 1. Pictures cannot be seen."
        ),
        "parameters": {"app": "string", "find": "string", "page": "int"},
        "optional": ["find", "page"],
    },
    {
        "name": "computer_act",
        "description": (
            "Work in an allowed app. steps has one step per line, with item numbers from the last computer_screen: "
            "click 12 | type 13 = the text | key ctrl+s | wait 2. In a text, \\n is a new line. type replaces what a field holds, "
            "and adds at the cursor in a document. Send all steps you can already see in one call. "
            "Returns the window after the last step."
        ),
        "parameters": {"app": "string", "steps": "string"},
    },
]




# ---- Which apps -----------------------------------------------------------

_NEVER = re.compile(
    r"""narna
    |1password|bitwarden|lastpass|dashlane|keepass|enpass|roboform|proton\s?pass|nordpass|keychain|passwords|authenticator|authy
    |ledger\s?live|trezor|exodus|electrum|metamask|phantom
    |terminal|iterm|warp|powershell|\bpwsh\b|\bcmd\b|command\s?prompt|console|conhost|\bwt\b|alacritty|kitty|wezterm|hyper|\bbash\b|mintty|putty|git-bash
    |python|pythonw|\bnode\b|script\s?editor|automator|shortcuts|autohotkey|keyboard\s?maestro|\bwscript\b|\bmshta\b
    |\bfinder\b|\bexplorer\b|\bfile\s?explorer\b|windows\s?explorer|total\s?commander|system\s?settings|system\s?preferences|systemsettings|control\s?panel
    |regedit|registry|task\s?manager|taskmgr|activity\s?monitor|disk\s?utility|\bmmc\b|securityhealth|windows\s?security
    |teamviewer|anydesk|ultraviewer|rustdesk|remote\s?desktop|mstsc|parsec|screen\s?sharing|virtualbox|vmware|parallels|hyper-v
    """,
    re.VERBOSE,
)


def refused_app(name: str, path: str) -> bool:
    tail = "/".join(str(path).replace("\\", "/").split("/")[-1:])
    return any(_NEVER.search(fold(text)) for text in (name, tail))


def clean_rows(raw: Any) -> list[dict[str, Any]]:
    rows = []
    for row in raw if isinstance(raw, list) else []:
        if isinstance(row, dict) and row.get("id") and row.get("path") and row.get("name"):
            rows.append(
                {
                    "id": str(row["id"]),
                    "name": str(row["name"]),
                    "path": str(row["path"]),
                    "mode": row.get("mode") if row.get("mode") in MODES else "view",
                    "addedAt": row.get("addedAt"),
                }
            )
    return rows


def _rows(workspace: str | Path) -> list[dict[str, Any]]:
    from . import computer_access

    rows = [row for row in computer_access.load(workspace)["apps"] if not refused_app(row["name"], row["path"])]
    return [{**row, "key": path_key(row["path"])} for row in rows]


def candidates(workspace: str | Path) -> list[dict[str, str]]:
    """Open apps the person can add. Shown to the person only."""
    have = {row["key"] for row in _rows(workspace)}
    rows = [
        {"name": row["name"], "path": row["path"]}
        for row in app_control.call(app_control.backend.running)
        if row["name"].strip() and path_key(row["path"]) not in have and not refused_app(row["name"], row["path"])
    ]
    return sorted(rows, key=lambda row: fold(row["name"]))


def add_app(workspace: str | Path, path: str) -> dict[str, Any]:
    """Only an app that is open now can be added, so its name comes from the system and not from the caller."""
    from . import computer_access

    found = next((row for row in app_control.call(app_control.backend.running) if row["path"] == path), None)
    if found is None:
        raise AppError("Ứng dụng này không còn mở. Hãy mở lại rồi thêm.")
    if refused_app(found["name"], found["path"]):
        raise AppError("Ứng dụng này không cấp được, vì nó giữ mật khẩu hoặc điều khiển được cả máy.")

    def change(data: dict[str, Any]) -> dict[str, Any]:
        row = next((item for item in data["apps"] if path_key(item["path"]) == path_key(path)), None)
        if row is None:
            taken = {fold(item["name"]) for item in data["apps"]}
            name, number = clean(found["name"], 60), 2
            while fold(name) in taken:
                name, number = f"{clean(found['name'], 60)} ({number})", number + 1
            row = {
                "id": new_id("app"), "name": name, "path": path, "mode": "ask",
                "addedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            data["apps"].append(row)
        return row

    row = computer_access.update(workspace, change)
    computer_access._audit(workspace, "computer.app.granted", {"app": row["name"], "mode": row["mode"]})
    return row


def remove_app(workspace: str | Path, app_id: str) -> None:
    from . import computer_access

    def change(data: dict[str, Any]) -> None:
        data["apps"] = [row for row in data["apps"] if row["id"] != app_id]

    computer_access.update(workspace, change)
    computer_access._audit(workspace, "computer.app.revoked", {"appId": str(app_id)})


def set_app_mode(workspace: str | Path, app_id: str, mode: str) -> None:
    from . import computer_access

    if mode not in MODES:
        raise AppError("Quyền không hợp lệ.")

    def change(data: dict[str, Any]) -> str:
        row = next((item for item in data["apps"] if item["id"] == app_id), None)
        if row is None:
            raise AppError("Ứng dụng này không còn trong danh sách.")
        row["mode"] = mode
        return row["name"]

    name = computer_access.update(workspace, change)
    computer_access._audit(workspace, "computer.app.mode", {"app": name, "mode": mode})


def _app(workspace: str | Path, name: Any) -> dict[str, Any]:
    rows = _rows(workspace)
    if not rows:
        raise AppError("No app is allowed yet. Ask the person to open the app, then add it in 'Quyền trên máy' in the left menu.")
    wanted = fold(str(name or "")).strip()
    exact = [row for row in rows if fold(row["name"]) == wanted]
    near = exact or [row for row in rows if wanted and (wanted in fold(row["name"]) or fold(row["name"]) in wanted)]
    if len(near) != 1:
        raise AppError(
            f"The person has not allowed that app. Allowed: {', '.join(row['name'] for row in rows)}. "
            "They can add another one in 'Quyền trên máy'."
        )
    return near[0]


def prompt_note(workspace: str | Path) -> str:
    rows = _rows(workspace)
    if not rows:
        return ""
    how = {"view": "read only", "ask": "you may work in it", "smart": "you may work in it"}
    names = ", ".join(f"{row['name']} ({how[row['mode']]})" for row in rows)
    return (
        f" Apps on this computer that the person lets you use: {names}. Read the window with computer_screen before you act, "
        "and send the steps you can already see in one call. Prefer a connected account or a file tool when it does the same work. "
        "Say that a step is done only when the window shows it."
    )


# ---- Reading a window -----------------------------------------------------

_PLAIN = {"text", "image", "column"}
_seen: dict[str, list[dict[str, Any]]] = {}


def _signatures(screen: Screen) -> list[dict[str, Any] | None]:
    """How to find each item again: what it is, what stands before it, and its place among equal ones."""
    counts: dict[tuple[str, str], int] = {}
    out: list[dict[str, Any] | None] = []
    near = ""
    for item in screen.items:
        if item.role in _PLAIN:
            near = item.label or near
            out.append(None)
            continue
        key = (item.role, item.label)
        place = counts.get(key, 0)
        counts[key] = place + 1
        out.append({"role": item.role, "label": item.label, "near": near, "place": place})
        near = item.label or near
    for row in out:
        if row is not None:
            row["count"] = counts[(row["role"], row["label"])]
    return out


def _find_again(screen: Screen, wanted: dict[str, Any]) -> Item | None:
    rows = [
        (item, row)
        for item, row in zip(screen.items, _signatures(screen))
        if row is not None and row["role"] == wanted["role"] and row["label"] == wanted["label"]
    ]
    if wanted["count"] == 1:
        return rows[0][0] if len(rows) == 1 else None
    same = [item for item, row in rows if row["near"] == wanted["near"]]
    if len(same) == 1:
        return same[0]
    if len(rows) == wanted["count"] and rows[wanted["place"]][1]["near"] == wanted["near"]:
        return rows[wanted["place"]][0]
    return None


def _title(text: str) -> str:
    """Without the marks for unsaved changes and unread messages, which come and go."""
    return re.sub(r"^(?:[*●•]\s*|\(\d+\+?\)\s*)+", "", text).strip()


def _traces(screen: Screen) -> list[int]:
    texts = {f"{item.role}:{item.label}" for item in screen.items if item.label and item.role not in {"menu", "menuitem"}}
    return sorted(zlib.crc32(text.encode("utf-8")) for text in texts)[:400]


def _same_view(before: list[int], after: list[int]) -> bool:
    one, two = set(before), set(after)
    return not one or len(one & two) >= 0.7 * len(one | two)


def _where(screen: Screen, item: Item) -> str:
    return screen.windows[item.window] if item.window < len(screen.windows) else ""


def _read(app: dict[str, Any]) -> Screen:
    return app_control.call(lambda: app_control.backend.screen(app))


def _show(app: dict[str, Any], screen: Screen, *, find: str = "", page: int = 1) -> dict[str, Any]:
    from .untrusted import fence_untrusted

    words = fold(find).split()
    signatures = _signatures(screen)
    numbers: list[dict[str, Any]] = []
    lines: list[str] = []
    window = -1
    last = ""
    for item, row in zip(screen.items, signatures):
        number = 0
        if row is not None:
            numbers.append(row)
            number = len(numbers)
        hidden_menu = item.role == "menuitem" and not words and app_control.backend.name == "macos"
        if words and not all(word in fold(f"{item.label} {item.value}") for word in words):
            continue
        if hidden_menu or (item.role in _PLAIN | {"cell", "row"} and not item.label and not item.value) or item.role == "image":
            continue
        value = " ".join(item.value.split())
        if item.role == "text" and item.label == last:
            continue
        last = item.label
        if item.window != window:
            window = item.window
            title = _where(screen, item)
            lines.append(f"Window: {title or '(no title)'}" if window < len(screen.windows) else "Menus:")
        if row is None:
            lines.append(item.label or value)
            continue
        line = f"[{number}] {item.role} \"{item.label}\""
        if item.secure:
            line += " (password, off limits)"
        elif value:
            line += f" = \"{value[:300]}{'…' if len(value) > 300 else ''}\""
        lines.append(line if item.enabled else f"{line} (off)")
    _seen[app["id"]] = numbers
    pages: list[str] = [""]
    for line in lines:
        if len(pages[-1]) + len(line) > _PAGE_CHARS and pages[-1]:
            pages.append("")
        pages[-1] += line + "\n"
    page = min(max(1, page), len(pages))
    out: dict[str, Any] = {"ok": True, "app": app["name"], "screen": fence_untrusted(f"window of {app['name']}", pages[page - 1] or "(nothing found)")}
    if page < len(pages):
        out["nextPage"] = page + 1
    if not screen.complete:
        out["note"] = "The window is very large, so some of it is missing. Use find."
    elif not lines and not words:
        out["note"] = "This app does not describe its window, so NARNA cannot work in it."
    return out


# ---- Steps ----------------------------------------------------------------

# Compared without tone marks. A button is safe only by its exact name. Anything unknown is asked first.
_SAFE_BUTTONS = {
    "back", "quay lai", "tro lai", "forward", "refresh", "reload", "tai lai", "lam moi", "cancel", "huy", "huy bo", "view", "xem", "show more",
    "xem them", "see more", "search", "tim", "tim kiem", "find", "zoom in", "zoom out", "minimize window", "filter", "bo loc",
}
_SAFE_ROLES = {"tab", "treeitem", "listitem", "row", "cell", "menu", "combobox", "field", "document"}
_RISKY = re.compile(
    r"(?<!\w)(?:send|gui|delete|remove|xoa|erase|clear|pay\w*|thanh toan|buy|mua|order|dat hang|purchase|checkout|transfer|chuyen (?:tien|khoan)"
    r"|post|publish|dang|share|chia se|submit|nop|confirm|xac nhan|accept|dong y|approve|duyet|sign|ky|install|cai dat|uninstall|go bo"
    r"|run|chay|execute|macro|enable|bat|disable|tat|reset|format|replace|thay the|overwrite|ghi de|save|luu|import|export|invite|moi"
    r"|block|chan|report|bao cao|call|goi|unsubscribe|log ?out|dang xuat|sign ?out|quit|thoat|close|dong|ok|yes|co|allow|cho phep)(?!\w)"
)
_SAFE_KEYS = {"tab", "up", "down", "left", "right", "home", "end", "pageup", "pagedown", "esc"}


def _risky(step: dict[str, Any], item: Item | None) -> bool:
    if step["do"] == "wait":
        return False
    if step["do"] == "key":
        chord = step["keys"]
        return chord[-1] not in _SAFE_KEYS or not set(chord[:-1]) <= {"shift"}
    assert item is not None
    if step["do"] == "type":
        # Filling an empty field changes nothing until something is sent. Everything else could lose text or send it.
        return item.role != "field" or bool(item.value.strip()) or "\n" in step["text"]
    label = fold(item.label).strip()
    if not label:
        return item.role not in {"field", "document"}
    if item.role == "button":
        return label not in _SAFE_BUTTONS
    return item.role not in _SAFE_ROLES or bool(_RISKY.search(label))


def _parse(text: str) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    for raw in str(text or "").splitlines():
        line = re.sub(r"^\s*(?:[-*]|\d+[.)])\s+(?=[a-zA-Z])", "", raw).strip()
        if not line:
            continue
        click = re.fullmatch(r"(?:click|press|select|open)\s+\[?(\d+)\]?.*", line, re.IGNORECASE)
        typed = re.fullmatch(r"type\s+\[?(\d+)\]?\s*[=:]\s*(.*)", line, re.IGNORECASE)
        key = re.fullmatch(r"keys?\s+(.+)", line, re.IGNORECASE)
        wait = re.fullmatch(r"wait(?:\s+(\d+(?:\.\d+)?))?\s*\w*", line, re.IGNORECASE)
        if typed:
            text_value = typed[2].replace("\\n", "\n")
            if len(text_value) > _MAX_TEXT:
                raise AppError("The text is too long for one step.")
            steps.append({"do": "type", "number": int(typed[1]), "text": text_value})
        elif click:
            steps.append({"do": "click", "number": int(click[1])})
        elif key:
            steps.append({"do": "key", "keys": list(parse_keys(key[1]))})
        elif wait:
            steps.append({"do": "wait", "seconds": min(10.0, float(wait[1] or 1))})
        else:
            raise AppError(f"This step is not clear: {line[:120]}. Write: click 12 | type 13 = text | key ctrl+s | wait 2")
    if not steps:
        raise AppError("steps is required")
    if len(steps) > _MAX_STEPS:
        raise AppError(f"At most {_MAX_STEPS} steps in one call.")
    return steps


_ROLE_NAMES = {
    "button": "nút", "link": "liên kết", "menu": "menu", "menuitem": "mục menu", "tab": "thẻ", "checkbox": "ô chọn", "radio": "lựa chọn",
    "field": "ô", "document": "vùng văn bản", "combobox": "ô chọn", "listitem": "mục", "row": "dòng", "cell": "ô bảng", "treeitem": "mục",
}


def _say(step: dict[str, Any], item: Item | None) -> str:
    if step["do"] == "wait":
        return f"Đợi {step['seconds']:g} giây"
    if step["do"] == "key":
        names = [("Cmd" if part == "ctrl" and sys.platform == "darwin" and step["keys"][-1] != "tab" else part.capitalize()) for part in step["keys"]]
        return f"Nhấn phím {'+'.join(names)}"
    assert item is not None
    what = f"{_ROLE_NAMES.get(item.role, 'mục')} \"{item.label}\"" if item.label else f"{_ROLE_NAMES.get(item.role, 'mục')} không có tên"
    near = step["target"]["near"]
    if (not item.label or step["target"]["count"] > 1) and near:
        what += f" (cạnh \"{clean(near, 60)}\")"
    if step["do"] == "click":
        return f"Bấm {what}"
    if item.role != "document" and item.value.strip():
        return f"Thay nội dung {what}, đang là \"{clean(item.value, 80)}\", bằng: {step['text']}"
    return f"Gõ vào {what}: {step['text']}"


def prepare(workspace: str | Path, args: dict[str, Any]) -> dict[str, Any]:
    """Check the steps against the window as it is now, and fix what exactly the person approves."""
    try:
        app = _app(workspace, args.get("app"))
        if app["mode"] == "view":
            raise AppError(f"{app['name']} is read only. Ask the person to change it in 'Quyền trên máy'.")
        steps = _parse(str(args.get("steps") or ""))
        known = _seen.get(app["id"])
        if any("number" in step for step in steps) and not known:
            raise AppError("Read the window with computer_screen first.")
        screen = _read(app)
        risky = app["mode"] == "ask"
        lines = []
        windows: list[str] = []
        for step in steps:
            item = None
            if "number" in step:
                number = step.pop("number")
                if not 1 <= number <= len(known or []):
                    raise AppError(f"There is no item {number}. Read the window again.")
                step["target"] = (known or [])[number - 1]
                item = _find_again(screen, step["target"])
                if item is None:
                    raise AppError(f"Item {number} is not in the window any more. Read the window again.")
                if item.secure:
                    raise AppError("Password fields are off limits. Ask the person to type the password themselves.")
                if step["do"] == "type" and item.role not in {"field", "document", "combobox", "cell", "spinner"}:
                    raise AppError(f"Item {number} does not take text.")
                title = _where(screen, item)
                if title and title not in windows:
                    windows.append(title)
            risky = risky or _risky(step, item)
            lines.append(_say(step, item))
    except ControlError as exc:
        raise AppError(str(exc)) from exc
    front = windows or [title for title in screen.windows[:1] if title]
    place = f"{app['name']}, cửa sổ \"{clean(front[0], 80)}\"" if front else app["name"]
    return {
        "app": app["name"],
        "appId": app["id"],
        "plan": json.dumps(steps, ensure_ascii=False),
        "windows": [_title(title) for title in windows],
        "view": _traces(screen),
        "ask": risky,
        "summary": f"Trong {place}:\n" + "\n".join(f"{number}. {line}" for number, line in enumerate(lines, 1)),
    }


def must_ask(args: dict[str, Any]) -> bool:
    return args.get("ask") is not False


def _apps(workspace: Path, _args: dict[str, Any]) -> dict[str, Any]:
    rows = _rows(workspace)
    if not rows:
        _app(workspace, "")
    running = {path_key(row["path"]) for row in app_control.call(app_control.backend.running)}
    return {"ok": True, "apps": [{"name": row["name"], "open": row["key"] in running, "canAct": row["mode"] != "view"} for row in rows]}


def _open(workspace: Path, args: dict[str, Any]) -> dict[str, Any]:
    app = _app(workspace, args.get("app"))
    app_control.call(lambda: app_control.backend.open(app))
    error = "The app is starting. Read its window in a moment."
    for _ in range(20):
        try:
            screen = _read(app)
            if screen.items:
                return _show(app, screen)
        except ControlError as exc:
            error = str(exc)
        time.sleep(0.5)
    return {"ok": True, "app": app["name"], "note": error}


def _screen(workspace: Path, args: dict[str, Any]) -> dict[str, Any]:
    app = _app(workspace, args.get("app"))
    try:
        page = int(float(args.get("page") or 1))
    except (TypeError, ValueError):
        page = 1
    return _show(app, _read(app), find=str(args.get("find") or ""), page=page)


def _act(workspace: Path, args: dict[str, Any]) -> dict[str, Any]:
    from . import computer_access

    app = next((row for row in _rows(workspace) if row["id"] == args.get("appId")), None)
    if app is None or app["mode"] == "view":
        raise AppError("The person took this permission back.")
    steps = json.loads(str(args.get("plan") or "[]"))
    backend = app_control.backend
    screen = _read(app)
    titles = [_title(title) for title in screen.windows]
    if any(title not in titles for title in args.get("windows") or []) or not _same_view(args.get("view") or [], _traces(screen)):
        raise AppError("The window changed since these steps were planned, so nothing was done. Read the window again.")
    done = 0
    error = ""
    for step in steps:
        if computer_access.stopped():
            error = "The person pressed stop."
            break
        try:
            if step["do"] == "wait":
                time.sleep(float(step["seconds"]))
            elif step["do"] == "key":
                app_control.call(lambda: backend.keys(app, tuple(step["keys"])))
            else:
                item = _find_again(screen, step["target"])
                for _ in range(6):
                    if item is not None and item.enabled:
                        break
                    time.sleep(0.5)
                    screen = _read(app)
                    item = _find_again(screen, step["target"])
                if item is None or not item.enabled:
                    raise ControlError("the item is gone or off")
                if item.secure:
                    raise ControlError("password fields are off limits")
                if step["do"] == "click":
                    app_control.call(lambda: backend.press(app, item))
                else:
                    app_control.call(lambda: backend.type(app, item, step["text"]))
            done += 1
            time.sleep(0.35)
            screen = _read(app)
        except ControlError as exc:
            error = str(exc)
            break
    computer_access._audit(workspace, "computer.app.used", {"app": app["name"], "steps": done, "of": len(steps)})
    out: dict[str, Any] = {"ok": not error, "stepsDone": done, "stepsPlanned": len(steps)}
    if error:
        out["error"] = f"Stopped after {done} of {len(steps)} steps: {error}"
    try:
        out = {**_show(app, _read(app)), **out}
    except ControlError as exc:
        out["note"] = f"The window cannot be read now: {exc}"
    return out


_RUN = {"computer_apps": _apps, "computer_open_app": _open, "computer_screen": _screen, ACT_TOOL: _act}


def run(workspace: Path, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    try:
        return _RUN[tool](workspace, args)
    except (AppError, ControlError) as exc:
        return {"ok": False, "error": str(exc)}
