"""Reads and works the windows of other apps through the accessibility service of the system.

Windows uses UI Automation and macOS uses the Accessibility API, the same ways screen readers
work. An item is pressed as itself, never as a point on the screen, so a step cannot land on
another app. This module knows nothing about permission: ``computer_apps`` decides what may run.
"""

from __future__ import annotations

import concurrent.futures
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

MAX_ITEMS = 1500
_READ_SECONDS = 12.0
_CALL_SECONDS = 45.0


class ControlError(RuntimeError):
    """The step could not be done. The text is safe to show."""


@dataclass
class Item:
    role: str
    label: str = ""
    value: str = ""
    window: int = 0
    secure: bool = False
    enabled: bool = True
    ref: Any = field(default=None, repr=False, compare=False)


@dataclass
class Screen:
    windows: list[str]
    items: list[Item]
    complete: bool = True


KEY_NAMES = {
    "enter", "tab", "esc", "space", "backspace", "delete", "up", "down", "left", "right",
    "home", "end", "pageup", "pagedown", *(f"f{number}" for number in range(1, 13)),
}
_KEY_ALIASES = {"return": "enter", "escape": "esc", "del": "delete", "pgup": "pageup", "pgdn": "pagedown", "pgdown": "pagedown"}
_MODIFIERS = {"ctrl": "ctrl", "control": "ctrl", "cmd": "ctrl", "command": "ctrl", "mod": "ctrl", "shift": "shift", "alt": "alt", "option": "alt"}


def parse_keys(text: str) -> tuple[str, ...]:
    """``Ctrl + S`` becomes ("ctrl", "s"). On a Mac the main key is Cmd, so "ctrl" means Cmd there.

    The Windows key is not known here on purpose: it reaches the system, not the app.
    """
    parts = [part.strip().lower() for part in str(text or "").replace(" ", "").split("+") if part.strip()]
    if not parts:
        raise ControlError("Name a key, such as enter or ctrl+s.")
    mods = []
    for part in parts[:-1]:
        if part not in _MODIFIERS:
            raise ControlError(f"unknown key: {part}")
        mods.append(_MODIFIERS[part])
    key = _KEY_ALIASES.get(parts[-1], parts[-1])
    if key not in KEY_NAMES and not re.fullmatch(r"[a-z0-9]", key):
        raise ControlError(f"unknown key: {key}")
    chord = (*sorted(set(mods)), key)
    if "alt" in chord and key in {"tab", "esc", "space"} or chord in {("ctrl", "esc"), ("ctrl", "shift", "esc"), ("ctrl", "alt", "delete"), ("alt", "ctrl", "delete")}:
        raise ControlError("That key belongs to the system, not to the app.")
    return chord


def clean(text: Any, limit: int = 160) -> str:
    out = re.sub(r"\s+", " ", str(text or "").replace("\u200b", "")).strip()
    return out if len(out) <= limit else out[: limit - 1] + "…"


class Backend:
    """What each system provides. ``app`` is a row with ``path`` and ``key``."""

    name = "none"

    def start_thread(self) -> None:
        """Runs once in the thread that makes all calls."""

    def ready(self) -> bool:
        return True

    def ask_permission(self) -> bool:
        return self.ready()

    def running(self) -> list[dict[str, str]]:
        raise ControlError("NARNA cannot control apps on this system yet. It works on Windows and macOS.")

    def open(self, app: dict[str, Any]) -> None:
        raise NotImplementedError

    def screen(self, app: dict[str, Any]) -> Screen:
        raise NotImplementedError

    def press(self, app: dict[str, Any], item: Item) -> None:
        raise NotImplementedError

    def type(self, app: dict[str, Any], item: Item, text: str) -> None:
        raise NotImplementedError

    def keys(self, app: dict[str, Any], chord: tuple[str, ...]) -> None:
        raise NotImplementedError


def path_key(path: str) -> str:
    """The same app after an update. Many apps keep their version in the folder name."""
    text = str(path).replace("\\", "/")
    if sys.platform.startswith("win") or sys.platform == "darwin":
        text = text.casefold()
    return re.sub(r"\d+(?:\.\d+)+", "*", text)


# ---- Windows --------------------------------------------------------------

_WIN_ROLES = {
    50000: "button", 50002: "checkbox", 50003: "combobox", 50004: "field", 50005: "link", 50006: "image",
    50007: "listitem", 50009: "menu", 50010: "menu", 50011: "menuitem", 50013: "radio", 50015: "slider",
    50016: "spinner", 50017: "text", 50019: "tab", 50020: "text", 50024: "treeitem", 50029: "row",
    50030: "document", 50031: "button", 50035: "column",
}
_WIN_KEYS = {
    "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "up": 0x26, "down": 0x28,
    "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12, **{f"f{n}": 0x6F + n for n in range(1, 13)},
}
_WIN_EXTENDED = {"delete", "up", "down", "left", "right", "home", "end", "pageup", "pagedown"}


class WindowsBackend(Backend):
    name = "windows"

    def __init__(self) -> None:
        self._uia: Any = None
        self._mod: Any = None
        self._cache: Any = None

    def start_thread(self) -> None:
        # The first import of comtypes sets up its own thread, in the mode named here.
        if "comtypes" not in sys.modules:
            sys.coinit_flags = 0  # type: ignore[attr-defined]
        import comtypes
        import comtypes.client

        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass  # This thread is set up already.
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as mod

        self._mod = mod
        try:
            self._uia = comtypes.client.CreateObject(mod.CUIAutomation8, interface=mod.IUIAutomation2)
            # A button that opens a dialog may answer only once the dialog is closed.
            self._uia.TransactionTimeout = 8000
            self._uia.ConnectionTimeout = 4000
        except (OSError, comtypes.COMError):
            self._uia = comtypes.client.CreateObject(mod.CUIAutomation, interface=mod.IUIAutomation)
        self._cache = self._uia.CreateCacheRequest()
        for prop in (
            mod.UIA_ControlTypePropertyId, mod.UIA_NamePropertyId, mod.UIA_IsPasswordPropertyId, mod.UIA_IsEnabledPropertyId,
            mod.UIA_IsOffscreenPropertyId, mod.UIA_ValueValuePropertyId, mod.UIA_HelpTextPropertyId,
            mod.UIA_ToggleToggleStatePropertyId, mod.UIA_SelectionItemIsSelectedPropertyId,
        ):
            self._cache.AddProperty(prop)
        self._cache.TreeScope = mod.TreeScope_Element | mod.TreeScope_Children
        self._cache.TreeFilter = self._uia.ControlViewCondition

    # Windows of other apps, through user32.

    def _process_path(self, pid: int) -> str:
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = wintypes.HANDLE
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return ""
        try:
            size = wintypes.DWORD(1024)
            buffer = ctypes.create_unicode_buffer(size.value)
            done = kernel.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, buffer, ctypes.byref(size))
            return buffer.value if done else ""
        finally:
            kernel.CloseHandle(wintypes.HANDLE(handle))

    def _windows(self) -> list[tuple[int, str, str, str]]:
        """(handle, title, window class, program path) of each visible window, front first."""
        import ctypes
        from ctypes import wintypes

        user = ctypes.windll.user32
        dwm = ctypes.windll.dwmapi
        kind = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        found: list[tuple[int, str, str, str]] = []
        paths: dict[int, str] = {}

        def pid_of(hwnd: int) -> int:
            pid = wintypes.DWORD()
            user.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
            return pid.value

        def class_of(hwnd: int) -> str:
            buffer = ctypes.create_unicode_buffer(256)
            user.GetClassNameW(wintypes.HWND(hwnd), buffer, 256)
            return buffer.value

        def each(hwnd: int, _param: int) -> bool:
            if not user.IsWindowVisible(wintypes.HWND(hwnd)):
                return True
            hidden = wintypes.DWORD()
            dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(hidden), 4)
            rect = wintypes.RECT()
            user.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
            if hidden.value or rect.right <= rect.left or rect.bottom <= rect.top:
                return True
            name = class_of(hwnd)
            if name in {"Progman", "WorkerW", "Shell_TrayWnd", "IME", "MSCTFIME UI", "tooltips_class32"}:
                return True
            pid = pid_of(hwnd)
            if name == "ApplicationFrameWindow":
                # Store apps sit in a frame that belongs to another program.
                inner: list[int] = []

                def child(inside: int, _p: int) -> bool:
                    if pid_of(inside) != pid:
                        inner.append(pid_of(inside))
                        return False
                    return True

                user.EnumChildWindows(wintypes.HWND(hwnd), kind(child), 0)
                if not inner:
                    return True
                pid = inner[0]
            if pid not in paths:
                paths[pid] = self._process_path(pid)
            length = user.GetWindowTextLengthW(wintypes.HWND(hwnd))
            title = ctypes.create_unicode_buffer(length + 1)
            user.GetWindowTextW(wintypes.HWND(hwnd), title, length + 1)
            if paths[pid]:
                found.append((hwnd, title.value, name, paths[pid]))
            return True

        user.EnumWindows(kind(each), 0)
        return found

    def _mine(self, app: dict[str, Any]) -> list[tuple[int, str]]:
        rows = [(hwnd, title) for hwnd, title, _name, path in self._windows() if path_key(path) == app["key"]]
        if not rows:
            raise ControlError("The app has no open window. Open it first.")
        return rows

    def running(self) -> list[dict[str, str]]:
        rows: dict[str, dict[str, str]] = {}
        for _hwnd, title, _name, path in self._windows():
            if title.strip():
                rows.setdefault(path_key(path), {"name": self._product(path), "path": path, "title": clean(title, 80)})
        return list(rows.values())

    def _product(self, path: str) -> str:
        """The name in the program file, such as Microsoft Excel instead of EXCEL.EXE."""
        import ctypes

        try:
            version = ctypes.windll.version
            size = version.GetFileVersionInfoSizeW(path, None)
            data = ctypes.create_string_buffer(size)
            if size and version.GetFileVersionInfoW(path, 0, size, data):
                place, length = ctypes.c_void_p(), ctypes.c_uint()
                if version.VerQueryValueW(data, "\\VarFileInfo\\Translation", ctypes.byref(place), ctypes.byref(length)) and length.value >= 4:
                    lang, page = (ctypes.c_ushort * 2).from_address(place.value)
                    wanted = f"\\StringFileInfo\\{lang:04x}{page:04x}\\FileDescription"
                    if version.VerQueryValueW(data, wanted, ctypes.byref(place), ctypes.byref(length)) and length.value > 1:
                        found = clean(ctypes.wstring_at(place.value, length.value - 1).rstrip("\x00"), 60)
                        if found:
                            return found
        except (OSError, ValueError):
            pass
        return Path(path).stem

    def open(self, app: dict[str, Any]) -> None:
        import ctypes
        import os

        try:
            hwnd = self._mine(app)[0][0]
        except ControlError:
            path = str(app["path"])
            if "\\windowsapps\\" in path.lower():
                raise ControlError("Windows lets only the person open this app. Ask them to open it.") from None
            if not Path(path).is_file():
                raise ControlError("The app is no longer at this place. Ask the person to add it again.") from None
            os.startfile(path)  # type: ignore[attr-defined]
            return
        user = ctypes.windll.user32
        if user.IsIconic(hwnd):
            user.ShowWindow(hwnd, 9)
        self._front(hwnd)

    def _front(self, hwnd: int) -> None:
        import ctypes

        user = ctypes.windll.user32
        if user.GetForegroundWindow() == hwnd:
            return
        user.SetForegroundWindow(hwnd)
        if user.GetForegroundWindow() != hwnd:
            # Windows gives the front only to a program with recent input. A lone Alt counts as input.
            user.keybd_event(0x12, 0, 0, 0)
            user.SetForegroundWindow(hwnd)
            user.keybd_event(0x12, 0, 2, 0)
        time.sleep(0.15)

    def screen(self, app: dict[str, Any]) -> Screen:
        from ctypes import wintypes

        import comtypes

        mod = self._mod
        rows = self._mine(app)
        out = Screen(windows=[clean(title, 120) for _hwnd, title in rows], items=[])
        deadline = time.monotonic() + _READ_SECONDS

        def value(node: Any, prop: int) -> Any:
            try:
                return node.GetCachedPropertyValue(prop)
            except comtypes.COMError:
                return None

        def walk(node: Any, window: int, depth: int) -> None:
            if len(out.items) >= MAX_ITEMS or time.monotonic() > deadline or depth > 60:
                out.complete = False
                return
            try:
                node = node.BuildUpdatedCache(self._cache)
                children = node.GetCachedChildren()
            except (comtypes.COMError, ValueError):
                return
            for index in range(children.Length if children else 0):
                child = children.GetElement(index)
                role = _WIN_ROLES.get(int(value(child, mod.UIA_ControlTypePropertyId) or 0), "")
                offscreen = bool(value(child, mod.UIA_IsOffscreenPropertyId))
                if role and not (offscreen and role in {"text", "image"}):
                    secure = bool(value(child, mod.UIA_IsPasswordPropertyId))
                    text = "" if secure else str(value(child, mod.UIA_ValueValuePropertyId) or "")
                    if role in {"checkbox", "button"} and value(child, mod.UIA_ToggleToggleStatePropertyId) == 1:
                        text = text or "on"
                    if role in {"radio", "tab", "listitem"} and value(child, mod.UIA_SelectionItemIsSelectedPropertyId) is True:
                        text = text or "selected"
                    out.items.append(
                        Item(
                            role=role,
                            label=clean(value(child, mod.UIA_NamePropertyId) or value(child, mod.UIA_HelpTextPropertyId)),
                            value=text,
                            window=window,
                            secure=secure,
                            enabled=value(child, mod.UIA_IsEnabledPropertyId) is not False,
                            ref=child,
                        )
                    )
                walk(child, window, depth + 1)

        for number, (hwnd, _title) in enumerate(rows):
            try:
                root = self._uia.ElementFromHandle(wintypes.HWND(hwnd))
            except (comtypes.COMError, ValueError):
                out.complete = False
                continue
            walk(root, number, 0)
        return out

    def _pattern(self, item: Item, number: int, kind: Any) -> Any:
        import comtypes

        try:
            found = item.ref.GetCurrentPattern(number)
            return found.QueryInterface(kind) if found else None
        except (comtypes.COMError, ValueError):
            return None

    def press(self, app: dict[str, Any], item: Item) -> None:
        import comtypes

        mod = self._mod
        ways: list[tuple[int, Any, str]] = [
            (mod.UIA_InvokePatternId, mod.IUIAutomationInvokePattern, "Invoke"),
            (mod.UIA_TogglePatternId, mod.IUIAutomationTogglePattern, "Toggle"),
            (mod.UIA_SelectionItemPatternId, mod.IUIAutomationSelectionItemPattern, "Select"),
            (mod.UIA_ExpandCollapsePatternId, mod.IUIAutomationExpandCollapsePattern, "Expand"),
            (mod.UIA_LegacyIAccessiblePatternId, mod.IUIAutomationLegacyIAccessiblePattern, "DoDefaultAction"),
        ]
        if item.role in {"field", "document"}:
            item.ref.SetFocus()
            return
        if item.role in {"menu", "menuitem"}:
            # A menu that opens is opened. Its first way in some apps is Invoke, in others Expand.
            ways.insert(0, ways.pop(3))
        for number, kind, action in ways:
            pattern = self._pattern(item, number, kind)
            if pattern is None:
                continue
            try:
                getattr(pattern, action)()
                return
            except comtypes.COMError as exc:
                if exc.hresult & 0xFFFFFFFF == 0x80131505:
                    return  # The press arrived. The app is still busy with it, often with a dialog.
        raise ControlError("This item cannot be pressed.")

    def type(self, app: dict[str, Any], item: Item, text: str) -> None:
        import comtypes

        mod = self._mod
        pattern = self._pattern(item, mod.UIA_ValuePatternId, mod.IUIAutomationValuePattern)
        if item.role != "document" and pattern is not None:
            try:
                if not pattern.CurrentIsReadOnly:
                    before = str(pattern.CurrentValue or "")
                    pattern.SetValue(text)
                    after = str(pattern.CurrentValue or "")
                    if after != before or before == text:
                        return
            except comtypes.COMError:
                pass
        try:
            item.ref.SetFocus()
        except comtypes.COMError as exc:
            raise ControlError("This field does not take text.") from exc
        time.sleep(0.1)
        self._need_front(app)
        for start in range(0, len(text), 40):
            self._need_front(app)
            self._send([event for char in text[start : start + 40] for event in self._char(char)])
            time.sleep(0.02)

    def _need_front(self, app: dict[str, Any]) -> None:
        """Keys go to whatever is in front, so the app must be there each time."""
        import ctypes

        rows = [hwnd for hwnd, _title in self._mine(app)]
        user = ctypes.windll.user32
        if user.GetForegroundWindow() not in rows:
            self._front(rows[0])
        if user.GetForegroundWindow() not in rows:
            raise ControlError("Another app is in front, so nothing was typed. Ask the person to bring the app to the front.")

    @staticmethod
    def _char(char: str) -> list[tuple[int, int, int]]:
        if char == "\n":
            return [(0x0D, 0, 0), (0x0D, 0, 2)]
        units = char.encode("utf-16-le")
        codes = [int.from_bytes(units[at : at + 2], "little") for at in range(0, len(units), 2)]
        return [(0, code, flag) for code in codes for flag in (4, 6)]

    @staticmethod
    def _send(events: list[tuple[int, int, int]]) -> None:
        import ctypes
        from ctypes import wintypes

        class Key(ctypes.Structure):
            _fields_ = [
                ("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t),
            ]

        class Mouse(ctypes.Structure):
            _fields_ = [
                ("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t),
            ]

        class Any_(ctypes.Union):
            _fields_ = [("key", Key), ("mouse", Mouse)]

        class Input(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("body", Any_)]

        rows = (Input * len(events))()
        for row, (vk, scan, flags) in zip(rows, events):
            row.type = 1
            row.body.key = Key(vk, scan, flags, 0, 0)
        if ctypes.windll.user32.SendInput(len(rows), rows, ctypes.sizeof(Input)) != len(rows):
            raise ControlError("Windows did not accept the keys.")

    def keys(self, app: dict[str, Any], chord: tuple[str, ...]) -> None:
        self._need_front(app)
        codes = [(_WIN_KEYS.get(name) or ord(name.upper()), 1 if name in _WIN_EXTENDED else 0) for name in chord]
        down = [(vk, 0, extra) for vk, extra in codes]
        self._send([*down, *((vk, 0, extra | 2) for vk, extra in reversed(codes))])


# ---- macOS ----------------------------------------------------------------

_MAC_ROLES = {
    "AXButton": "button", "AXCheckBox": "checkbox", "AXComboBox": "combobox", "AXPopUpButton": "combobox",
    "AXTextField": "field", "AXTextArea": "document", "AXSearchField": "field", "AXLink": "link", "AXImage": "image",
    "AXMenuBarItem": "menu", "AXMenuItem": "menuitem", "AXMenuButton": "menu", "AXRadioButton": "radio", "AXSlider": "slider",
    "AXStaticText": "text", "AXHeading": "text", "AXRow": "row", "AXCell": "cell", "AXDisclosureTriangle": "treeitem",
    "AXIncrementor": "spinner", "AXTab": "tab",
}
_MAC_KEYS = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12, "w": 13, "e": 14, "r": 15,
    "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "9": 25, "7": 26, "8": 28, "0": 29, "o": 31, "u": 32,
    "i": 34, "p": 35, "enter": 36, "l": 37, "j": 38, "k": 40, "n": 45, "m": 46, "tab": 48, "space": 49, "backspace": 51, "esc": 53,
    "f5": 96, "f6": 97, "f7": 98, "f3": 99, "f8": 100, "f9": 101, "f11": 103, "f10": 109, "f12": 111, "home": 115, "pageup": 116,
    "delete": 117, "f4": 118, "end": 119, "f2": 120, "pagedown": 121, "f1": 122, "left": 123, "right": 124, "down": 125, "up": 126,
}
_MAC_FIELDS = (
    "AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXEnabled", "AXChildren", "AXPlaceholderValue", "AXHelp", "AXSelected",
)


class MacBackend(Backend):
    name = "macos"

    def ready(self) -> bool:
        from ApplicationServices import AXIsProcessTrusted

        return bool(AXIsProcessTrusted())

    def ask_permission(self) -> bool:
        from ApplicationServices import AXIsProcessTrustedWithOptions

        return bool(AXIsProcessTrustedWithOptions({"AXTrustedCheckOptionPrompt": True}))

    def _apps(self) -> list[Any]:
        import Quartz
        from AppKit import NSRunningApplication, NSWorkspace

        # The list of the workspace can be old. The owners of the windows are always current.
        found = {int(app.processIdentifier()): app for app in NSWorkspace.sharedWorkspace().runningApplications()}
        for row in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListExcludeDesktopElements, 0) or []:
            pid = int(row.get("kCGWindowOwnerPID") or 0)
            if pid and pid not in found:
                app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
                if app is not None:
                    found[pid] = app
        return [app for app in found.values() if not app.isTerminated() and app.activationPolicy() == 0 and app.bundleURL()]

    def running(self) -> list[dict[str, str]]:
        return [{"name": str(app.localizedName() or ""), "path": str(app.bundleURL().path()), "title": ""} for app in self._apps()]

    def _mine(self, app: dict[str, Any]) -> Any:
        for row in self._apps():
            if path_key(str(row.bundleURL().path())) == app["key"]:
                return row
        raise ControlError("The app is not open. Open it first.")

    def open(self, app: dict[str, Any]) -> None:
        if not Path(app["path"]).exists():
            raise ControlError("The app is no longer at this place. Ask the person to add it again.")
        done = subprocess.run(["/usr/bin/open", "-a", app["path"]], capture_output=True, timeout=20, check=False)
        if done.returncode:
            raise ControlError("macOS could not open this app.")

    def _element(self, app: dict[str, Any]) -> tuple[Any, int]:
        import ApplicationServices as ax

        if not self.ready():
            raise ControlError(
                "macOS has not allowed NARNA to work with other apps. Ask the person to open 'Quyền trên máy' and press 'Mở cài đặt macOS'."
            )
        pid = int(self._mine(app).processIdentifier())
        root = ax.AXUIElementCreateApplication(pid)
        ax.AXUIElementSetMessagingTimeout(root, 4.0)
        # Apps built on Chromium show their content only after this.
        ax.AXUIElementSetAttributeValue(root, "AXManualAccessibility", True)
        return root, pid

    @staticmethod
    def _get(node: Any, name: str) -> Any:
        import ApplicationServices as ax

        error, value = ax.AXUIElementCopyAttributeValue(node, name, None)
        return None if error else value

    def screen(self, app: dict[str, Any]) -> Screen:
        import ApplicationServices as ax

        root, _pid = self._element(app)
        windows = list(self._get(root, "AXWindows") or [])
        out = Screen(windows=[clean(self._get(row, "AXTitle"), 120) for row in windows], items=[])
        deadline = time.monotonic() + _READ_SECONDS

        def text_of(value: Any) -> str:
            return str(value) if isinstance(value, (str, int, float)) and not isinstance(value, bool) else ""

        def walk(node: Any, window: int, depth: int) -> None:
            if len(out.items) >= MAX_ITEMS or time.monotonic() > deadline or depth > 60:
                out.complete = False
                return
            error, values = ax.AXUIElementCopyMultipleAttributeValues(node, _MAC_FIELDS, 0, None)
            if error or not values:
                return
            row = dict(zip(_MAC_FIELDS, values))
            role = _MAC_ROLES.get(str(row["AXRole"]), "")
            sub = str(row["AXSubrole"])
            secure = sub == "AXSecureTextField"
            if sub == "AXTabButton":
                role = "tab"
            names = [text_of(row[name]) for name in ("AXTitle", "AXDescription", "AXPlaceholderValue", "AXHelp")]
            label = next((name for name in names if name.strip()), "")
            value = "" if secure else text_of(row["AXValue"])
            if role == "text":
                label, value = value or label, ""
            if role in {"checkbox", "radio", "tab"}:
                value = "on" if value == "1" else ""
            if role in {"button", "menu"} and not label:
                label = {"AXCloseButton": "Close window", "AXMinimizeButton": "Minimize window", "AXFullScreenButton": "Full screen"}.get(sub, "")
            children = row["AXChildren"]
            children = list(children) if isinstance(children, (list, tuple)) or hasattr(children, "objectAtIndex_") else []
            if role:
                out.items.append(
                    Item(role=role, label=clean(label), value=value, window=window, secure=secure, enabled=row["AXEnabled"] is not False, ref=node)
                )
            # Rows hold their name in a text inside them, which follows in the list.
            for child in children:
                walk(child, window, depth + 1)

        for number, window in enumerate(windows):
            walk(window, number, 0)
        bar = self._get(root, "AXMenuBar")
        if bar is not None:
            for number, child in enumerate(self._get(bar, "AXChildren") or []):
                if number:  # The first menu is the one of the system.
                    walk(child, len(windows), 1)
        return out

    def press(self, app: dict[str, Any], item: Item) -> None:
        import ApplicationServices as ax

        if item.role in {"field", "document"}:
            ax.AXUIElementSetAttributeValue(item.ref, "AXFocused", True)
            return
        if item.role == "row" and not ax.AXUIElementSetAttributeValue(item.ref, "AXSelected", True):
            return
        error = ax.AXUIElementPerformAction(item.ref, "AXPress")
        # -25204: the press arrived, and the app is still busy with it, often with a dialog.
        if error not in (0, -25204):
            raise ControlError("This item cannot be pressed.")

    def type(self, app: dict[str, Any], item: Item, text: str) -> None:
        import ApplicationServices as ax

        # A long text gets the new text where the cursor is. A field gets it instead of the old one.
        name = "AXSelectedText" if item.role == "document" else "AXValue"
        ax.AXUIElementSetAttributeValue(item.ref, "AXFocused", True)
        before = str(self._get(item.ref, "AXValue") or "")
        if not ax.AXUIElementSetAttributeValue(item.ref, name, text):
            time.sleep(0.1)
            if str(self._get(item.ref, "AXValue") or "") != before or before == text:
                return
        self._front(app)
        for start in range(0, len(text), 16):
            self._post(app, 0, text=text[start : start + 16])

    def _front(self, app: dict[str, Any]) -> None:
        self._mine(app).activateWithOptions_(2)
        time.sleep(0.25)

    def _post(self, app: dict[str, Any], code: int, *, flags: int = 0, text: str | None = None) -> None:
        """Keys go to this one app, whatever is in front."""
        import Quartz

        pid = int(self._mine(app).processIdentifier())
        for down in (True, False):
            event = Quartz.CGEventCreateKeyboardEvent(None, code, down)
            Quartz.CGEventSetFlags(event, flags)
            if text is not None:
                Quartz.CGEventKeyboardSetUnicodeString(event, len(text.encode("utf-16-le")) // 2, text)
            Quartz.CGEventPostToPid(pid, event)
            time.sleep(0.02)

    def keys(self, app: dict[str, Any], chord: tuple[str, ...]) -> None:
        self._element(app)
        self._front(app)
        # Switching tabs is Ctrl+Tab on a Mac too. All other shortcuts use Cmd.
        main = 0x40000 if chord[-1] == "tab" else 0x100000
        flags = sum({"ctrl": main, "shift": 0x20000, "alt": 0x80000}[name] for name in chord[:-1])
        self._post(app, _MAC_KEYS[chord[-1]], flags=flags)


# ---- One thread for all calls ---------------------------------------------


def _pick() -> Backend:
    if sys.platform.startswith("win"):
        return WindowsBackend()
    if sys.platform == "darwin":
        return MacBackend()
    return Backend()


backend: Backend = _pick()
_pool: concurrent.futures.ThreadPoolExecutor | None = None
_pool_lock = threading.Lock()


def _start() -> None:
    backend.start_thread()


def call(work: Callable[[], Any], seconds: float = _CALL_SECONDS) -> Any:
    """The accessibility services want one steady thread, and an app that hangs must not hang NARNA."""
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = concurrent.futures.ThreadPoolExecutor(1, thread_name_prefix="narna-apps", initializer=_start)
        pool = _pool
    try:
        return pool.submit(work).result(timeout=seconds)
    except concurrent.futures.TimeoutError as exc:
        _drop(pool)
        raise ControlError("The app does not answer. It may be busy or show a question to the person.") from exc
    except concurrent.futures.BrokenExecutor as exc:
        _drop(pool)
        raise ControlError("This computer does not let NARNA reach other apps.") from exc


def _drop(pool: concurrent.futures.ThreadPoolExecutor) -> None:
    global _pool
    with _pool_lock:
        if _pool is pool:
            _pool = None
    pool.shutdown(wait=False, cancel_futures=True)
