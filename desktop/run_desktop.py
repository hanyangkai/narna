"""PyInstaller entry — frozen NARNA Desktop (windowed app, no console)."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _redirect_missing_streams() -> None:
    """A windowed build has no console: sys.stdout/stderr are None on Windows.

    Any print() or uvicorn log would crash, so send them to ~/.narna/desktop.log.
    """
    if sys.stdout is not None and sys.stderr is not None:
        return
    log_dir = Path(os.environ.get("NARNA_HOME") or Path.home() / ".narna")
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        log = open(log_dir / "desktop.log", "a", encoding="utf-8", buffering=1)
    except OSError:
        log = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = log
    if sys.stderr is None:
        sys.stderr = log


_redirect_missing_streams()

from uap.desktop_app import main  # noqa: E402

if __name__ == "__main__":
    # Finder may pass -psn_* on older macOS; drop it so argparse does not exit.
    argv = [a for a in sys.argv[1:] if not a.startswith("-psn")]
    raise SystemExit(main(argv))
