"""PyInstaller runtime hook: clear Mark of the Web before any app imports.

Runs earlier than ``run_desktop.py``, so pythonnet never sees MotW-stamped DLLs.
Uses an inline fallback if ``uap.windows_motw`` is not importable yet.
"""

from __future__ import annotations

import os
import sys


def _inline_unblock() -> None:
    if not sys.platform.startswith("win") or not getattr(sys, "frozen", False):
        return
    roots = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(meipass)
    try:
        roots.append(os.path.dirname(os.path.abspath(sys.executable)))
    except Exception:
        pass
    suffixes = (".dll", ".exe", ".pyd")
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        for dirpath, _dirnames, filenames in os.walk(root):
            for name in filenames:
                if not name.lower().endswith(suffixes):
                    continue
                ads = os.path.join(dirpath, name) + ":Zone.Identifier"
                try:
                    os.remove(ads)
                except FileNotFoundError:
                    pass
                except OSError:
                    try:
                        import ctypes

                        ctypes.windll.kernel32.DeleteFileW(ads)  # type: ignore[attr-defined]
                    except Exception:
                        pass


try:
    from uap.windows_motw import unblock_frozen_bundle

    unblock_frozen_bundle()
except Exception:
    try:
        _inline_unblock()
    except Exception:
        pass
