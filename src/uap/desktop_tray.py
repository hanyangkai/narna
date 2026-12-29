"""System tray helper for NARNA Desktop (close-to-tray / reopen-from-tray).

Requires optional deps: ``pystray`` + ``Pillow`` (declared in the ``app`` extra and
bundled by PyInstaller). When unavailable, the desktop app falls back to quit-on-close.
"""

from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger("narna.desktop.tray")


def tray_available() -> bool:
    try:
        import pystray  # noqa: F401
        from PIL import Image  # noqa: F401

        return True
    except Exception:
        return False


def _icon_image():
    from PIL import Image, ImageDraw

    # Prefer packaged store asset when present (dev checkout or frozen bundle).
    candidates: list[Path] = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(Path(sys._MEIPASS) / "store-assets" / "icon-1024.png")  # type: ignore[attr-defined]
    here = Path(__file__).resolve()
    candidates.extend(
        [
            here.parents[2] / "apps" / "store-assets" / "icon-1024.png",
            here.parents[1] / "desktop_static" / "icon.png",
        ]
    )
    for path in candidates:
        try:
            if path.is_file():
                img = Image.open(path).convert("RGBA")
                return img.resize((64, 64), Image.Resampling.LANCZOS)
        except Exception:
            continue
    # Minimal generated mark when no asset is available.
    img = Image.new("RGBA", (64, 64), (17, 24, 39, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse((8, 8, 56, 56), fill=(59, 130, 246, 255))
    draw.text((22, 18), "N", fill=(255, 255, 255, 255))
    return img


class DesktopTray:
    """Runs pystray in a background thread; Open shows the window, Quit exits the app."""

    def __init__(self, *, on_open: Callable[[], None], on_quit: Callable[[], None]) -> None:
        self._on_open = on_open
        self._on_quit = on_quit
        self._icon: Any = None
        self._thread: threading.Thread | None = None
        self._started = False

    @property
    def active(self) -> bool:
        return self._started and self._icon is not None

    def start(self) -> bool:
        if not tray_available():
            return False
        if self._started:
            return True

        import pystray
        from pystray import MenuItem as Item

        def open_item(icon: Any, item: Any) -> None:  # noqa: ARG001
            try:
                self._on_open()
            except Exception as e:
                logger.warning("tray open failed: %s", e)

        def stop_item(icon: Any, item: Any) -> None:  # noqa: ARG001
            from . import computer_access

            computer_access.stop()

        def quit_item(icon: Any, item: Any) -> None:  # noqa: ARG001
            self.stop()
            try:
                self._on_quit()
            except Exception as e:
                logger.warning("tray quit failed: %s", e)

        menu = pystray.Menu(
            Item("Open NARNA", open_item, default=True),
            Item("Dừng điều khiển máy", stop_item),
            Item("Quit", quit_item),
        )
        self._icon = pystray.Icon("NARNA", _icon_image(), "NARNA", menu)
        self._thread = threading.Thread(target=self._icon.run, name="narna-tray", daemon=True)
        self._thread.start()
        self._started = True
        return True

    def stop(self) -> None:
        icon = self._icon
        self._icon = None
        self._started = False
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass

    def notify(self, title: str, message: str) -> None:
        icon = self._icon
        if icon is None:
            return
        try:
            icon.notify(message, title)
        except Exception:
            pass

def tray_status() -> dict[str, Any]:
    if tray_available():
        return {"available": True, "reason": None}
    try:
        import pystray  # noqa: F401
        from PIL import Image  # noqa: F401
    except Exception as exc:
        return {
            "available": False,
            "reason": "tray_backend_missing",
            "detail": str(exc)[:160],
        }
    return {"available": False, "reason": "tray_backend_missing"}


class TrayHandle:
    def __init__(self, tray: DesktopTray) -> None:
        self.tray = tray

    @property
    def active(self) -> bool:
        return self.tray.active

    def stop(self) -> None:
        self.tray.stop()


def start_tray(*, on_show: Callable[[], None], on_quit: Callable[[], None]) -> TrayHandle | None:
    """Start a tray icon. Returns None when pystray or Pillow is not installed."""
    if not tray_available():
        return None
    tray = DesktopTray(on_open=on_show, on_quit=on_quit)
    if not tray.start():
        return None
    return TrayHandle(tray)
