"""Desktop-only helpers exposed to the shared web workspace through pywebview."""

from __future__ import annotations

import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any


_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")


class DesktopBridge:
    def __init__(self, workspace: Path):
        self.workspace = workspace
        # Private: pywebview exposes public js_api attributes to JavaScript.
        # A public Window reference walks into WinForms AccessibilityObject and
        # recurses until the page never finishes loading.
        self._window: Any = None

    def _secret_path(self, name: str) -> Path:
        safe = _SAFE.sub("", name or "") or "secret"
        folder = self.workspace / "secrets"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / safe

    def save_secret(self, name: str, value: str) -> dict[str, Any]:
        path = self._secret_path(name)
        path.write_text(value or "", encoding="utf-8")
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
        return {"ok": True}

    def load_secret(self, name: str) -> str:
        path = self._secret_path(name)
        if not path.is_file():
            return ""
        return path.read_text(encoding="utf-8")

    def notify(self, title: str, message: str) -> dict[str, Any]:
        title = (title or "NARNA")[:120]
        message = (message or "")[:500]
        try:
            if sys.platform == "darwin":
                safe_title = title.replace("\\", "\\\\").replace('"', '\\"')
                safe_message = message.replace("\\", "\\\\").replace('"', '\\"')
                subprocess.run(
                    ["osascript", "-e", f'display notification "{safe_message}" with title "{safe_title}"'],
                    timeout=10,
                    check=False,
                )
            elif sys.platform.startswith("win"):
                script = (
                    "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null; "
                    "$template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
                    "$text = $template.GetElementsByTagName('text'); "
                    f"$text.Item(0).AppendChild($template.CreateTextNode('{title.replace(chr(39), '')}')) > $null; "
                    f"$text.Item(1).AppendChild($template.CreateTextNode('{message.replace(chr(39), '')}')) > $null; "
                    "$toast = [Windows.UI.Notifications.ToastNotification]::new($template); "
                    "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('NARNA').Show($toast);"
                )
                subprocess.run(["powershell", "-NoProfile", "-Command", script], timeout=15, check=False)
            return {"ok": True}
        except Exception as exc:  # notification support depends on the OS
            return {"ok": False, "error": str(exc)}

    def pick_file(self) -> str:
        if self._window is None:
            return ""
        import webview

        chosen = self._window.create_file_dialog(webview.OPEN_DIALOG)
        if not chosen:
            return ""
        return str(chosen[0])
