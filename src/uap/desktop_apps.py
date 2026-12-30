"""Shared apps (narna.org/a/<id>) in windows of their own, with an icon and a shortcut on this computer.

The app is code that a stranger wrote. Each one runs in a separate process that starts no local server, has no
bridge to Python, and shows only that one page. Nothing here is reachable over HTTP: apps are added, opened and
removed through DesktopBridge, from the app's own page.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SITE = "https://narna.org"
MAX_APPS = 50
_ID = re.compile(r"[A-Za-z0-9_-]{8,32}")
_LINK = re.compile(r"(?:https://)?(?:www\.)?narna\.org/a/([A-Za-z0-9_-]{8,32})/?(?:[?#].*)?", re.I)
# The same colours as the icon that narna.org draws (web/backend/app/shared_app_page.py).
_COLOURS = ("#0e7490", "#4338ca", "#b45309", "#15803d", "#be185d", "#1d4ed8")
_FONTS = (
    "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)


class AppError(Exception):
    """A reason that the person can read."""


def site() -> str:
    # Only the packaged-app check in CI may open another site.
    if os.environ.get("NARNA_WINDOW_SMOKE") == "1":
        return (os.environ.get("NARNA_APP_SITE") or SITE).rstrip("/")
    return SITE


def app_id(link: str) -> str:
    found = _LINK.fullmatch((link or "").strip())
    if not found:
        raise AppError("Link chưa đúng. Link app có dạng https://narna.org/a/…")
    return found[1]


def _known_id(value: str) -> str:
    if not _ID.fullmatch(value or ""):
        raise AppError("Không tìm thấy app này trên máy.")
    return value


def clean_title(title: Any) -> str:
    """A stranger chose the title, and it becomes a file name. Control and direction marks could disguise it."""
    text = "".join(" " if unicodedata.category(ch)[0] == "C" or ch in '<>:"/\\|?*' else ch for ch in str(title or ""))
    return " ".join(text.split())[:60].strip(". ") or "App"


# ------------------------------------------------------------------ list


def _folder(workspace: Path) -> Path:
    return Path(workspace) / "shared-apps"


def apps(workspace: Path) -> list[dict[str, Any]]:
    try:
        rows = json.loads((_folder(workspace) / "apps.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [row for row in rows if isinstance(row, dict) and _ID.fullmatch(str(row.get("id") or ""))] if isinstance(rows, list) else []


def _save(workspace: Path, rows: list[dict[str, Any]]) -> None:
    folder = _folder(workspace)
    folder.mkdir(parents=True, exist_ok=True)
    draft = folder / "apps.json.tmp"
    draft.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    draft.replace(folder / "apps.json")


def state(workspace: Path) -> list[dict[str, Any]]:
    return [{"id": row["id"], "title": clean_title(row.get("title")), "url": f"{SITE}/a/{row['id']}", "shortcut": bool(row.get("shortcuts"))} for row in apps(workspace)]


def fetch_title(identifier: str) -> str:
    """Asks NARNA for the name. Raises AppError when the link is off, and OSError without a connection."""
    request = urllib.request.Request(f"{site()}/a/{identifier}/manifest.webmanifest", headers={"User-Agent": "narna-desktop"})
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            data = json.loads(answer.read(100_000).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise AppError("Link này không còn mở được. Người tạo đã tắt link, hoặc app đang bị tạm dừng.") from exc
        raise OSError(f"HTTP {exc.code}") from exc
    except ValueError as exc:
        raise OSError("the answer is not a manifest") from exc
    return clean_title(data.get("name") if isinstance(data, dict) else "")


def add(workspace: Path, link: str) -> dict[str, Any]:
    identifier = app_id(link)
    try:
        title = fetch_title(identifier)
    except OSError as exc:
        raise AppError("Chưa kết nối được narna.org. Kiểm tra mạng rồi thử lại.") from exc
    rows = apps(workspace)
    old = next((row for row in rows if row["id"] == identifier), None)
    if old is None and len(rows) >= MAX_APPS:
        raise AppError(f"Máy đã có {MAX_APPS} app. Hãy gỡ bớt app không dùng.")
    if old is not None:
        _remove_shortcuts(workspace, old)
    row = {"id": identifier, "title": title, "addedAt": datetime.now(timezone.utc).isoformat(), "shortcuts": []}
    try:
        row["shortcuts"] = make_shortcuts(workspace, identifier, title)
    except Exception as exc:  # the app still opens from the list
        print(f"shortcut failed: {type(exc).__name__}: {exc}", file=sys.stderr)
    _save(workspace, [row, *(item for item in rows if item["id"] != identifier)])
    return row


def remove(workspace: Path, identifier: str) -> None:
    rows = apps(workspace)
    row = next((item for item in rows if item["id"] == _known_id(identifier)), None)
    if row is None:
        raise AppError("Không tìm thấy app này trên máy.")
    _remove_shortcuts(workspace, row)
    shutil.rmtree(_folder(workspace) / row["id"], ignore_errors=True)
    _save(workspace, [item for item in rows if item["id"] != row["id"]])


# ------------------------------------------------------------------ icon and shortcuts


def icon_file(workspace: Path, identifier: str, title: str) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    letter = next((ch for ch in title if ch.isalnum()), "N").upper()[:1]
    image = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((24, 24, 488, 488), radius=104, fill=_COLOURS[sum(map(ord, identifier)) % len(_COLOURS)])
    font = next((ImageFont.truetype(path, 270) for path in _FONTS if os.path.isfile(path)), None)
    if font is None:
        # The built-in font has no Vietnamese letters.
        letter = unicodedata.normalize("NFD", letter.replace("Đ", "D"))[:1]
        font = ImageFont.load_default(270)
    draw.text((256, 256), letter, font=font, fill="#ffffff", anchor="mm")
    folder = _folder(workspace) / _known_id(identifier)
    folder.mkdir(parents=True, exist_ok=True)
    if sys.platform.startswith("win"):
        path = folder / "icon.ico"
        image.save(path, sizes=[(size, size) for size in (16, 24, 32, 48, 64, 128, 256)])
    elif sys.platform == "darwin":
        path = folder / "icon.icns"
        image.save(path)
    else:
        path = folder / "icon.png"
        image.save(path)
    return path


def launch_command(identifier: str) -> list[str]:
    # One word with "=": an id may start with "-".
    start = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "uap.desktop_app"]
    return [*start, f"--app={_known_id(identifier)}"]


def _free_name(folder: Path, title: str, suffix: str) -> Path:
    """Never the name of a file that is already there. The mark also keeps a shared app from passing as another program."""
    folder.mkdir(parents=True, exist_ok=True)
    for number in ("", *(f" {n}" for n in range(2, 100))):
        path = folder / f"{title} (NARNA){number}{suffix}"
        if not path.exists():
            return path
    raise OSError("no free name")


def make_shortcuts(workspace: Path, identifier: str, title: str) -> list[str]:
    icon = icon_file(workspace, identifier, title)
    command = launch_command(identifier)
    if sys.platform.startswith("win"):
        return _windows_shortcuts(command, icon, identifier, title)
    if sys.platform == "darwin":
        return [_mac_app(command, icon, identifier, title)]
    return [_linux_entry(command, icon, title)]


def _remove_shortcuts(workspace: Path, row: dict[str, Any]) -> None:
    for item in row.get("shortcuts") or []:
        path = Path(str(item))
        # Only what make_shortcuts creates, even if the list was edited.
        if "(NARNA)" not in path.name or row["id"] not in _shortcut_text(path):
            continue
        if path.suffix == ".app" and path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
        elif path.suffix in (".lnk", ".desktop"):
            path.unlink(missing_ok=True)


def _shortcut_text(path: Path) -> str:
    source = path / "Contents" / "MacOS" / "open" if path.suffix == ".app" else path
    try:
        raw = source.read_bytes()[:20_000]
    except OSError:
        return ""
    return raw.decode("utf-16-le", "ignore") + raw[1:].decode("utf-16-le", "ignore") + raw.decode("latin-1")


def windows_app_id(identifier: str) -> str:
    return f"org.narna.app.{identifier}"


def _windows_shortcuts(command: list[str], icon: Path, identifier: str, title: str) -> list[str]:
    import ctypes
    from ctypes import wintypes

    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
    from comtypes.persist import IPersistFile
    from comtypes.shelllink import IShellLinkW, ShellLink

    class PropertyKey(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]

    class PropVariant(ctypes.Structure):
        # Padded to the full size of a PROPVARIANT; the text pointer comes after 8 bytes.
        _fields_ = [("vt", ctypes.c_ushort), ("pad", ctypes.c_ushort * 3), ("text", ctypes.c_wchar_p), ("more", ctypes.c_void_p)]

    class IPropertyStore(IUnknown):
        _iid_ = GUID("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetCount", (["out"], ctypes.POINTER(wintypes.DWORD))),
            COMMETHOD([], HRESULT, "GetAt", (["in"], wintypes.DWORD), (["out"], ctypes.POINTER(PropertyKey))),
            COMMETHOD([], HRESULT, "GetValue", (["in"], ctypes.POINTER(PropertyKey)), (["out"], ctypes.POINTER(PropVariant))),
            COMMETHOD([], HRESULT, "SetValue", (["in"], ctypes.POINTER(PropertyKey)), (["in"], ctypes.POINTER(PropVariant))),
            COMMETHOD([], HRESULT, "Commit"),
        ]

    def known_folder(number: int) -> Path:
        path = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        ctypes.windll.shell32.SHGetFolderPathW(None, number, None, 0, path)
        return Path(path.value)

    made: list[str] = []
    comtypes.CoInitialize()
    try:
        for folder in (known_folder(0x02), known_folder(0x10)):  # the Start menu's programs, the desktop
            link = comtypes.CoCreateInstance(ShellLink._reg_clsid_, interface=IShellLinkW)
            link.SetPath(command[0])
            link.SetArguments(subprocess.list2cmdline(command[1:]))
            link.SetWorkingDirectory(str(Path(command[0]).parent))
            link.SetIconLocation(str(icon), 0)
            # The same name as the window sets, so that a pinned icon opens this app and not NARNA.
            store = link.QueryInterface(IPropertyStore)
            key = PropertyKey(GUID("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), 5)
            value = PropVariant(vt=31, text=windows_app_id(identifier))
            store.SetValue(ctypes.byref(key), ctypes.byref(value))
            store.Commit()
            path = _free_name(folder, title, ".lnk")
            link.QueryInterface(IPersistFile).Save(str(path), True)
            made.append(str(path))
    finally:
        comtypes.CoUninitialize()
    return made


def _mac_app(command: list[str], icon: Path, identifier: str, title: str) -> str:
    """A small app bundle that starts NARNA with this one app."""
    import plistlib

    if "/AppTranslocation/" in command[0]:
        # macOS runs a downloaded app from a temporary place until the person moves it.
        raise OSError("NARNA.app is not in Applications yet")
    bundle = _free_name(Path.home() / "Applications", title, ".app")
    contents = bundle / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir()
    shutil.copyfile(icon, contents / "Resources" / "icon.icns")
    with (contents / "Info.plist").open("wb") as out:
        plistlib.dump({
            "CFBundleIdentifier": f"org.narna.app.{identifier.replace('_', '-')}", "CFBundleName": title, "CFBundleDisplayName": title,
            "CFBundleExecutable": "open", "CFBundleIconFile": "icon.icns", "CFBundlePackageType": "APPL",
            "CFBundleShortVersionString": "1.0", "CFBundleVersion": "1", "NSHighResolutionCapable": True,
            # Without this, a script in a bundle makes Apple Silicon ask for Rosetta.
            "LSArchitecturePriority": ["arm64", "x86_64"],
        }, out)
    script = contents / "MacOS" / "open"
    missing = 'display alert "Không tìm thấy NARNA" message "Mở lại NARNA trong Applications, rồi thêm app này lần nữa."'
    script.write_text(
        f"#!/bin/sh\nif [ ! -x {shlex.quote(command[0])} ]; then\n  exec /usr/bin/osascript -e {shlex.quote(missing)}\nfi\nexec {shlex.join(command)}\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return str(bundle)


def _linux_entry(command: list[str], icon: Path, title: str) -> str:
    path = _free_name(Path.home() / ".local" / "share" / "applications", title, ".desktop")

    def quoted(word: str) -> str:
        word = re.sub(r'(["`$\\])', r"\\\1", word).replace("%", "%%")
        # A backslash is read twice: once as text of the file, once as a command.
        return '"' + word.replace("\\", "\\\\") + '"'

    path.write_text(f"[Desktop Entry]\nType=Application\nName={title}\nExec={' '.join(map(quoted, command))}\nIcon={icon}\nTerminal=false\n", encoding="utf-8")
    return str(path)


# ------------------------------------------------------------------ window


def open_app(workspace: Path, identifier: str) -> None:
    """Starts the window in a process of its own. It ends when the person closes that window."""
    row = next((item for item in apps(workspace) if item["id"] == _known_id(identifier)), None)
    if row is None:
        raise AppError("Không tìm thấy app này trên máy.")
    bundle = next((item for item in row.get("shortcuts") or [] if str(item).endswith(".app") and Path(item).is_dir()), None)
    command = ["/usr/bin/open", str(bundle)] if sys.platform == "darwin" and bundle else launch_command(identifier)
    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    # These belong to the main window. An app window has no local server.
    for name in ("NARNA_DESKTOP_PORT", "NARNA_DESKTOP_MODE"):
        env.pop(name, None)
    subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def _offline_page(title: str, url: str) -> str:
    import html

    return (
        '<!doctype html><meta charset="utf-8"><style>body{font:16px/1.5 system-ui,sans-serif;display:grid;place-content:center;min-height:90vh;'
        'text-align:center;padding:24px;color:#18181b;background:#fff}a{color:#0e7490}@media(prefers-color-scheme:dark){body{background:#18181b;color:#f4f4f5}a{color:#67e8f9}}</style>'
        f'<h1 style="font-size:20px">Chưa mở được {html.escape(title)}</h1><p>Kiểm tra mạng rồi thử lại.</p><p><a href="{html.escape(url)}">Thử lại</a></p>'
    )


def _no_bridge(*_args: Any, **_kwargs: Any) -> None:
    """Every message from the page ends here, also one from a frame inside it."""


def fit_window(left: float, top: float, width: float, height: float) -> dict[str, int]:
    """A size and place inside the free part of the screen, so that a small laptop still shows the close button."""
    wide, high = int(min(1000, width)), int(min(760, height))
    return {"width": wide, "height": high, "x": int(left + (width - wide) / 2), "y": int(top + (height - high) / 2)}


def _window_place() -> dict[str, int]:
    if sys.platform.startswith("win"):
        try:
            import ctypes
            from ctypes import wintypes

            area, user32 = wintypes.RECT(), ctypes.windll.user32
            if user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0):  # SPI_GETWORKAREA: without the taskbar
                scale = user32.GetDpiForSystem() / 96
                return fit_window(*(value / scale for value in (area.left, area.top, area.right - area.left, area.bottom - area.top)))
        except Exception as exc:  # the usual size is still usable
            print(f"window place: {exc}", file=sys.stderr)
    return {"width": 1000, "height": 760}  # macOS keeps a window inside the screen by itself


def run_app_window(workspace: Path, identifier: str) -> int:
    identifier = _known_id(identifier)
    url = f"{site()}/a/{identifier}"
    saved = next((row for row in apps(workspace) if row["id"] == identifier), None)
    title, online = clean_title(saved.get("title")) if saved else "NARNA", True
    try:
        title = fetch_title(identifier)
    except AppError:
        pass  # the page itself says that the link is off
    except OSError:
        online = False

    if sys.platform.startswith("win"):
        import ctypes

        # A taskbar button of its own, apart from NARNA's.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(windows_app_id(identifier))
    elif sys.platform == "darwin":
        try:
            from Foundation import NSBundle

            NSBundle.mainBundle().infoDictionary()["CFBundleName"] = title
        except Exception as exc:  # only the name in the menu bar
            print(f"menu name: {exc}", file=sys.stderr)

    import webview
    import webview.util

    # Before the platform module is loaded: it takes this function by name. On macOS a frame inside the page can
    # call it too, so having no js_api would not be enough.
    webview.util.js_bridge_call = _no_bridge
    webview.settings["ALLOW_DOWNLOADS"] = True  # a save dialog asks each time
    webview.settings["ALLOW_FILE_URLS"] = False
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    page = {"url": url} if online else {"html": _offline_page(title, url)}
    window = webview.create_window(title, min_size=(360, 480), text_select=True, zoomable=True, **_window_place(), **page)

    returned = {"once": False}

    def on_loaded() -> None:
        here = str(window.get_current_url() or "")
        if here.startswith(url):
            # The app is installed already.
            window.run_js('var b=document.getElementById("install");if(b)b.hidden=true;')
        elif here.startswith(("http://", "https://")) and not returned["once"]:
            returned["once"] = True
            window.load_url(url)

    window.events.loaded += on_loaded

    def on_start() -> None:
        if os.environ.get("NARNA_WINDOW_SMOKE") == "1":
            import time

            window.events.loaded.wait(30)
            print(f"APP_WINDOW_OK at {window.x},{window.y} size {window.width}x{window.height}", file=sys.stderr, flush=True)
            time.sleep(12)
            window.destroy()

    folder = _folder(workspace) / identifier / "web"
    folder.mkdir(parents=True, exist_ok=True)
    gui = "edgechromium" if sys.platform.startswith("win") else None
    webview.start(on_start, gui=gui, private_mode=False, storage_path=str(folder), icon=str(icon_file(workspace, identifier, title)))
    return 0
