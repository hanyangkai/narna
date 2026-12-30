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
        from .app_control import ControlError

        try:
            note = change(computer_access) if change else None
        except (computer_access.AccessError, ControlError) as exc:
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

    def _sure(self, question: str) -> bool:
        return self._on_local_page() and bool(self._window.create_confirmation_dialog("NARNA", question))

    def computer_open_apps(self) -> dict[str, Any]:
        """Apps that are open now, for the person to pick from."""
        if not self._on_local_page():
            return self._computer()
        from . import app_control, computer_apps

        try:
            return {"ok": True, "apps": computer_apps.candidates(self.workspace)}
        except app_control.ControlError:
            return {"ok": False, "error": "Máy này chưa cho NARNA xem các ứng dụng đang mở."}

    def computer_add_app(self, path: str) -> dict[str, Any]:
        from . import computer_apps

        apps = self.computer_open_apps().get("apps") or []
        name = next((row["name"] for row in apps if row["path"] == path), "")
        if not name:
            return {"ok": False, "error": "Ứng dụng này không còn mở. Hãy mở lại rồi thêm."}
        if not self._sure(
            f"Cho NARNA dùng {name}?\n\nNARNA sẽ đọc được nội dung cửa sổ của ứng dụng này và gửi phần cần thiết cho mô hình AI đã chọn. "
            "Trước mỗi lần bấm hoặc gõ, NARNA đều hỏi. Ô mật khẩu luôn bị chặn."
        ):
            return self._computer()
        return self._computer(lambda _access: computer_apps.add_app(self.workspace, str(path)))

    def computer_remove_app(self, app_id: str) -> dict[str, Any]:
        from . import computer_apps

        return self._computer(lambda _access: computer_apps.remove_app(self.workspace, str(app_id)))

    def computer_set_app_mode(self, app_id: str, mode: str) -> dict[str, Any]:
        from . import computer_apps

        if mode == "smart" and not self._sure(
            "Cho NARNA tự làm các bước nhẹ trong ứng dụng này, như chuyển thẻ, mở danh sách và điền ô trống? "
            "Các bước khác, như gửi, lưu, xóa, thanh toán, vẫn chờ anh/chị duyệt."
        ):
            return self._computer()
        return self._computer(lambda _access: computer_apps.set_app_mode(self.workspace, str(app_id), str(mode)))

    def computer_system_permission(self) -> dict[str, Any]:
        """macOS keeps its own list of apps that may work with other apps."""
        from . import app_control

        def ask(_access: Any) -> str:
            if app_control.backend.ask_permission():
                return "macOS đã cho phép NARNA."
            return "Trong cửa sổ macOS vừa mở, bật NARNA ở mục Accessibility (Trợ năng), rồi mở lại NARNA."

        return self._computer(ask)

    def _add_tool(self, make_plan: Any) -> dict[str, Any]:
        from . import computer_access, local_tools

        if not self._on_local_page():
            return self._computer()
        try:
            plan = make_plan(local_tools)
        except computer_access.AccessError as exc:
            return {"ok": False, "error": str(exc)}
        if not self._sure(
            f"Cài và chạy {plan['name']} trên máy này?\n\nLệnh: {' '.join(plan['command'])}\n\n"
            "Công cụ chạy với quyền của anh/chị trên máy, không bị giới hạn trong các thư mục đã chọn. "
            "Chỉ cài từ nơi anh/chị tin. NARNA vẫn hỏi trước mỗi lần dùng."
        ):
            return self._computer()

        def add(_access: Any) -> str:
            row = local_tools.add(self.workspace, plan)
            return f"Đã cài {row['name']} với {len(row['tools'])} thao tác. Tất cả đang ở mức hỏi từng lần."

        return self._computer(add)

    def computer_add_tool(self, item_id: str, values: dict[str, Any] | None = None) -> dict[str, Any]:
        fields = values if isinstance(values, dict) else {}
        return self._add_tool(lambda tools: tools.plan_catalog(str(item_id), fields))

    def computer_add_custom_tool(self, text: str) -> dict[str, Any]:
        return self._add_tool(lambda tools: tools.plan_custom(str(text)))

    def computer_remove_tool(self, server_id: str) -> dict[str, Any]:
        from . import local_tools

        return self._computer(lambda _access: local_tools.remove(self.workspace, str(server_id)))

    def computer_set_tool_mode(self, server_id: str, tool: str | None, mode: str) -> dict[str, Any]:
        from . import local_tools

        if mode == "auto" and not self._sure(
            f"Cho NARNA dùng thao tác {tool} mà không hỏi trước? NARNA không biết chắc thao tác này có sửa hay xóa gì không, "
            "nên chỉ chọn mức này với thao tác chỉ đọc."
        ):
            return self._computer()
        return self._computer(lambda _access: local_tools.set_mode(self.workspace, str(server_id), tool, str(mode)))

    # Shared apps in windows of their own. The rules are in desktop_apps.

    def _apps(self, change: Any = None) -> dict[str, Any]:
        from . import desktop_apps

        if not self._on_local_page():
            return {"ok": False, "error": "Chỉ đổi được danh sách app trong trang của app NARNA."}
        try:
            note = change(desktop_apps) if change else None
        except desktop_apps.AppError as exc:
            return {"ok": False, "error": str(exc)}
        except OSError:
            return {"ok": False, "error": "Máy không cho NARNA làm bước này. Hãy đóng cửa sổ của app đó rồi thử lại."}
        return {"ok": True, "note": note if isinstance(note, str) else "", "apps": desktop_apps.state(self.workspace)}

    def shared_apps(self) -> dict[str, Any]:
        return self._apps()

    def shared_app_add(self, link: str) -> dict[str, Any]:
        def add(tools: Any) -> str:
            row = tools.add(self.workspace, str(link))
            tools.open_app(self.workspace, row["id"])
            if not row["shortcuts"]:
                return "Đã thêm app, nhưng chưa tạo được biểu tượng. Trên Mac, hãy kéo NARNA vào Applications, mở lại rồi thêm link lần nữa."
            place = "thư mục Applications của anh/chị" if sys.platform == "darwin" else "màn hình và menu Start" if sys.platform.startswith("win") else "danh sách ứng dụng"
            return f"Đã thêm {row['title']}. Biểu tượng nằm ở {place}."

        return self._apps(add)

    def shared_app_open(self, app_id: str) -> dict[str, Any]:
        return self._apps(lambda tools: tools.open_app(self.workspace, str(app_id)))

    def shared_app_remove(self, app_id: str) -> dict[str, Any]:
        if self._on_local_page() and not self._sure(
            "Gỡ app này khỏi máy? Những gì app đã lưu trên máy cũng bị xóa. Link của app vẫn mở được trong trình duyệt."
        ):
            return self._apps()
        return self._apps(lambda tools: tools.remove(self.workspace, str(app_id)))

    def computer_undo(self, change_id: str) -> dict[str, Any]:
        return self._computer(lambda access: access.undo(self.workspace, str(change_id)))
