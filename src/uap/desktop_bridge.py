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
        self._local_url = ""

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

    # Permissions on this computer. Only the app's own page may change them, never a web page
    # shown in the same window, and choosing a folder always goes through the system dialog.

    def _on_local_page(self) -> bool:
        try:
            url = str(self._window.get_current_url() or "")
        except Exception:
            return False
        return bool(self._local_url) and url.startswith(self._local_url)

    def _computer(self, change: Any = None) -> dict[str, Any]:
        from . import computer_access

        if not self._on_local_page():
            return {"ok": False, "error": "Chỉ đổi được quyền trong trang của app NARNA."}
        try:
            note = change(computer_access) if change else None
        except computer_access.AccessError as exc:
            return {"ok": False, "error": str(exc)}
        except OSError:
            return {"ok": False, "error": "Máy không cho NARNA làm bước này. File có thể đang mở ở app khác."}
        return {"ok": True, "note": note if isinstance(note, str) else "", **computer_access.state(self.workspace)}

    def computer_add_folder(self) -> dict[str, Any]:
        if not self._on_local_page():
            return self._computer()
        import webview

        kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None)
        chosen = self._window.create_file_dialog(webview.FOLDER_DIALOG if kind is None else kind)
        if not chosen:
            return self._computer()
        folder = chosen if isinstance(chosen, str) else str(chosen[0])
        return self._computer(lambda access: access.add_folder(self.workspace, folder))

    def computer_remove_folder(self, folder_id: str) -> dict[str, Any]:
        return self._computer(lambda access: access.remove_folder(self.workspace, str(folder_id)))

    def computer_set_mode(self, folder_id: str, mode: str) -> dict[str, Any]:
        return self._computer(lambda access: access.set_mode(self.workspace, str(folder_id), str(mode)))

    def computer_set_option(self, name: str, value: Any) -> dict[str, Any]:
        if name == "askBeforeChange" and value is False and self._on_local_page():
            sure = self._window.create_confirmation_dialog(
                "NARNA",
                "Cho NARNA sửa và chuyển file mà không hỏi trước? NARNA vẫn không xóa file, và anh/chị vẫn hoàn tác được.",
            )
            if not sure:
                return self._computer()
        return self._computer(lambda access: access.set_option(self.workspace, str(name), value))

    def computer_undo(self, change_id: str) -> dict[str, Any]:
        return self._computer(lambda access: access.undo(self.workspace, str(change_id)))
