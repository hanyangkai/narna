"""Optional desktop tray. A missing backend is reported and does not stop the app."""

from __future__ import annotations

import threading
from typing import Any, Callable


def tray_status() -> dict[str, Any]:
    try:
        import pystray  # noqa: F401
        from PIL import Image  # noqa: F401
    except Exception as exc:
        return {
            "available": False,
            "reason": "tray_backend_missing",
            "detail": str(exc)[:160],
        }
    return {"available": True, "reason": None}


class TrayHandle:
    def __init__(self, icon: Any) -> None:
        self.icon = icon
        self.active = True
        self._thread: threading.Thread | None = None

    def stop(self) -> None:
        self.active = False
        try:
            self.icon.stop()
        except Exception:
            pass


def start_tray(*, on_show: Callable[[], None], on_quit: Callable[[], None]) -> TrayHandle | None:
    """Start a tray icon. Returns None when pystray or Pillow is not installed."""
    status = tray_status()
    if not status["available"]:
        return None
    import pystray
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (64, 64), "#111827")
    draw = ImageDraw.Draw(image)
    draw.ellipse((12, 12, 52, 52), fill="#f8fafc")

    def _show(icon: Any, item: Any) -> None:
        on_show()

    def _quit(icon: Any, item: Any) -> None:
        on_quit()

    icon = pystray.Icon(
        "narna",
        image,
        "NARNA",
        menu=pystray.Menu(
            pystray.MenuItem("Open NARNA", _show, default=True),
            pystray.MenuItem("Quit", _quit),
        ),
    )
    handle = TrayHandle(icon)

    def _run() -> None:
        try:
            icon.run()
        except Exception:
            handle.active = False

    thread = threading.Thread(target=_run, name="narna-tray", daemon=True)
    handle._thread = thread
    thread.start()
    return handle
