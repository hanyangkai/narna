"""Clear Windows Mark of the Web so pythonnet can load bundled .NET DLLs.

When a user downloads ``NARNA-Desktop-windows.zip`` from a browser, Windows
Explorer stamps a ``:Zone.Identifier`` NTFS alternate data stream onto every
extracted file. The .NET CLR that pywebview/pythonnet uses then refuses to
load ``Python.Runtime.dll``, which surfaces as::

    Failed to resolve Python.Runtime.Loader.Initialize from ...Python.Runtime.dll

This module strips those streams from the frozen app tree *before* pywebview
is imported. It is a no-op on non-Windows platforms and never raises.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Extensions that .NET / native loaders may refuse when MotW is present.
_UNBLOCK_SUFFIXES = (".dll", ".exe", ".pyd", ".so")


def is_windows() -> bool:
    return sys.platform.startswith("win")


def zone_identifier_path(path: str | Path) -> str:
    """Return the ADS path Windows uses for Mark of the Web."""
    return f"{os.fspath(path)}:Zone.Identifier"


def clear_zone_identifier(path: str | Path) -> bool:
    """Delete ``path:Zone.Identifier`` if present. Return True when removed."""
    if not is_windows():
        return False
    ads = zone_identifier_path(path)
    try:
        os.remove(ads)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        # Fallback for locked or ACL-restricted streams.
        try:
            import ctypes

            if ctypes.windll.kernel32.DeleteFileW(ads):  # type: ignore[attr-defined]
                return True
        except Exception:
            pass
        return False


def iter_unblock_candidates(root: str | Path) -> list[Path]:
    """List DLL/EXE/etc. under ``root`` (non-recursive for missing dirs → [])."""
    base = Path(root)
    if not base.is_dir():
        return []
    out: list[Path] = []
    for dirpath, _dirnames, filenames in os.walk(base):
        for name in filenames:
            if name.lower().endswith(_UNBLOCK_SUFFIXES):
                out.append(Path(dirpath) / name)
    return out


def frozen_bundle_roots() -> list[Path]:
    """Directories that hold the packaged app's binaries."""
    if not getattr(sys, "frozen", False):
        return []
    roots: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass))
    try:
        roots.append(Path(sys.executable).resolve().parent)
    except OSError:
        pass
    # Deduplicate while preserving order.
    seen: set[str] = set()
    unique: list[Path] = []
    for root in roots:
        key = str(root)
        if key not in seen:
            seen.add(key)
            unique.append(root)
    return unique


def unblock_frozen_bundle() -> int:
    """Strip MotW from the frozen app tree. Return how many streams were removed."""
    if not is_windows() or not getattr(sys, "frozen", False):
        return 0
    removed = 0
    for root in frozen_bundle_roots():
        for path in iter_unblock_candidates(root):
            if clear_zone_identifier(path):
                removed += 1
    return removed


def looks_like_motw_or_dotnet_block(exc: BaseException | str) -> bool:
    """True when the failure is MotW / remote-assembly load, not missing WebView2."""
    text = str(exc).lower()
    needles = (
        "python.runtime.loader.initialize",
        "python.runtime.dll",
        "loadfromremotesources",
        "zone.identifier",
        "mark of the web",
        "network location which would have caused the assembly",
        "clr_loader",
        "failed to resolve python.runtime",
    )
    return any(n in text for n in needles)


def looks_like_webview2_missing(exc: BaseException | str) -> bool:
    """True when the failure is a missing Edge WebView2 Runtime."""
    text = str(exc).lower()
    if looks_like_motw_or_dotnet_block(exc):
        return False
    needles = (
        "webview2",
        "edgechromium",
        "webviewevironment",
        "webview environment",
        "microsoft edge webview",
        "evergreenbootstrapper",
        "could not find webview",
    )
    return any(n in text for n in needles)
