"""Launch NARNA Desktop on the local PC."""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path


def _free_port(preferred: int = 8765) -> int:
    for port in range(preferred, preferred + 40):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return preferred


def run_desktop(
    *,
    host: str = "127.0.0.1",
    port: int | None = None,
    workspace: str | Path | None = None,
    open_browser: bool = True,
    tui: bool = False,
    provider: str | None = None,
    gateway: bool = False,
    daemon: bool = False,
    setup_browser: bool = False,
    window: bool = False,
) -> int:
    if setup_browser:
        from .browser_session import setup_browser as do_setup

        out = do_setup()
        print(json.dumps(out, indent=2) if out.get("ok") else f"Browser setup failed: {out.get('error')}")
        return 0 if out.get("ok") else 1

    if tui:
        from .tui_app import run_tui

        return run_tui(provider=provider, workspace=workspace)

    try:
        import uvicorn
    except ImportError:
        print(
            "Desktop needs FastAPI/uvicorn. Install:\n"
            "  pip install 'narna[desktop]'\n"
            "Or: pip install fastapi 'uvicorn[standard]'",
            file=sys.stderr,
        )
        return 1

    from .desktop_runtime import DesktopRuntime, remove_pid, write_pid
    from .desktop_server import create_app, default_workspace

    ws = Path(workspace) if workspace else default_workspace()
    ws.mkdir(parents=True, exist_ok=True)
    from .desktop_update import apply_pending_on_start

    apply_pending_on_start(ws)
    if window and not daemon and getattr(sys, "frozen", False):
        _stop_legacy_builds()
        time.sleep(0.5)
    listen_port = int(port or os.environ.get("NARNA_DESKTOP_PORT") or _free_port())
    runtime = DesktopRuntime(ws, gateway=gateway)
    app = create_app(workspace=ws, runtime=runtime, host=host)
    url = f"http://{host}:{listen_port}/"
    from .narna_config import load_narna_config
    cfg = load_narna_config(ws)
    mode = (os.environ.get("NARNA_DESKTOP_MODE") or str(cfg.get("desktopMode") or "agent")).strip()
    if mode == "workspace":
        saved = str(cfg.get("workspaceUrl") or os.environ.get("NARNA_WORKSPACE_URL") or "").strip()
        if saved.startswith("https://") or saved.startswith("http://127.0.0.1") or saved.startswith("http://localhost"):
            url = saved
        else:
            url = f"http://{host}:{listen_port}/business"
        if os.environ.get("NARNA_DESKTOP_MODE") == "workspace":
            cfg["desktopMode"] = "workspace"
            from .narna_config import save_narna_config
            save_narna_config(cfg, ws)

    runtime.start()
    if daemon:
        write_pid(ws)

    print(f"NARNA Desktop — local agent")
    print(f"  workspace: {ws}")
    print(f"  open:      {url}")
    print(f"  data:      keys + memory in ~/.narna")
    if gateway:
        print(f"  gateway:   social channels enabled")
    print(f"  jobs:      background ticker (every 60s)")
    print(f"  stop:      Ctrl+C")
    print()

    if window and not daemon:
        try:
            return _run_in_window(uvicorn, app, host, listen_port, url, ws)
        finally:
            runtime.stop()

    if open_browser and not daemon:

        def _open() -> None:
            time.sleep(0.8)
            webbrowser.open(url)

        threading.Thread(target=_open, daemon=True).start()

    try:
        uvicorn.run(app, host=host, port=listen_port, log_level="warning")
    finally:
        runtime.stop()
        if daemon:
            remove_pid(ws)
    return 0


def _wait_for_port(host: str, port: int, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.3)
            if s.connect_ex((host, port)) == 0:
                return True
        time.sleep(0.1)
    return False


LEGACY_PROCESS_NAMES = ("NARNA-Desktop.exe", "NARNA-Desktop")
WEBVIEW2_DOWNLOAD = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"


def _window_error_dialog(exc: BaseException) -> None:
    """Show a native error dialog that matches the real failure (not always WebView2)."""
    from .windows_motw import looks_like_motw_or_dotnet_block, looks_like_webview2_missing

    log_hint = Path.home() / ".narna" / "desktop.log"
    detail = f"Details: {log_hint}\n{exc}"

    if looks_like_motw_or_dotnet_block(exc):
        _show_error(
            "NARNA",
            "NARNA could not load its Windows UI runtime (.NET / pythonnet).\n\n"
            "This usually happens when Windows marks a downloaded zip as unsafe "
            "(Mark of the Web). Try one of:\n"
            "• Install with NARNA-Desktop-Setup.exe instead of the zip\n"
            "• Move the NARNA-Desktop folder out of Downloads, then open NARNA.exe again\n"
            "• Or right-click the zip → Properties → Unblock, then extract again\n\n"
            f"{detail}",
        )
        return

    if sys.platform.startswith("win") and looks_like_webview2_missing(exc):
        _show_error(
            "NARNA",
            "NARNA could not open its window. It needs Microsoft Edge WebView2 Runtime.\n\n"
            "Install WebView2 now (free, from Microsoft)? Then open NARNA again.\n\n"
            f"{detail}",
            offer_url=WEBVIEW2_DOWNLOAD,
        )
        return

    _show_error("NARNA", f"NARNA could not open its window.\n\n{detail}")


def _stop_legacy_builds() -> None:
    """Stop the old console build (v0.2.x, NARNA-Desktop[.exe]) if it is still running.

    It served the UI in the browser on port 8765; leaving it up keeps opening
    127.0.0.1 tabs and takes the port the new app wants.
    """
    import subprocess

    try:
        if sys.platform.startswith("win"):
            subprocess.run(
                ["taskkill", "/F", "/IM", LEGACY_PROCESS_NAMES[0]],
                capture_output=True,
                timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        elif sys.platform == "darwin":
            subprocess.run(["pkill", "-x", LEGACY_PROCESS_NAMES[1]], capture_output=True, timeout=10)
    except Exception:
        pass


def _show_error(title: str, message: str, *, offer_url: str | None = None) -> None:
    """Native message box (no console, no browser tab)."""
    import subprocess

    try:
        if sys.platform.startswith("win"):
            import ctypes

            flags = 0x10 | (0x4 if offer_url else 0x0)  # MB_ICONERROR | MB_YESNO
            answer = ctypes.windll.user32.MessageBoxW(None, message, title, flags)
            if offer_url and answer == 6:  # IDYES
                os.startfile(offer_url)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            safe = message.replace("\\", "\\\\").replace('"', '\\"')
            subprocess.run(
                ["osascript", "-e", f'display alert "{title}" message "{safe}" as critical'],
                timeout=300,
            )
    except Exception:
        pass


def _run_in_window(uvicorn, app, host: str, port: int, url: str, workspace: Path | None = None) -> int:
    """Serve the UI in a background thread and show it in a native app window.

    Closing the window hides it when the tray is running, so the local server
    keeps working. Quit from the tray stops the server. If the tray backend is
    missing, closing the window still quits. The packaged app never falls back
    to the browser: if the native window cannot open, it shows a native error
    dialog that matches the failure (WebView2 install prompt only when WebView2
    is actually missing; MotW / pythonnet errors get MotW guidance) and exits.
    Only a source checkout run with --window falls back to the browser.
    """
    config = uvicorn.Config(app, host=host, port=port, log_level="warning", log_config=None)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    _wait_for_port(host, port)

    smoke = os.environ.get("NARNA_WINDOW_SMOKE") == "1"
    frozen = bool(getattr(sys, "frozen", False))
    tray = None
    quitting = {"value": False}
    try:
        # Belt-and-suspenders: MotW clear also runs from the PyInstaller
        # runtime hook and run_desktop.py, but keep it here so a source
        # checkout of a copied _internal tree still works.
        if frozen and sys.platform.startswith("win"):
            from .windows_motw import unblock_frozen_bundle

            unblock_frozen_bundle()

        import webview  # pywebview
        from .desktop_bridge import DesktopBridge

        bridge = DesktopBridge(workspace or (Path.home() / ".narna"))
        window = webview.create_window(
            "NARNA",
            url,
            width=1280,
            height=840,
            min_size=(900, 600),
            js_api=bridge,
        )
        bridge._window = window
        bridge._local_url = f"http://{host}:{port}/"
        quitting = {"value": False}
        tray = None

        def _show() -> None:
            try:
                window.show()
            except Exception:
                pass

        def _quit_app() -> None:
            quitting["value"] = True
            try:
                window.destroy()
            except Exception:
                pass

        def _on_closing() -> bool:
            # Return False to cancel the close (hide to tray instead).
            if smoke or quitting["value"] or tray is None or not tray.active:
                return True
            try:
                window.hide()
                notify = getattr(tray, "notify", None)
                if callable(notify):
                    notify("NARNA", "Still running in the system tray. Open or Quit from the tray icon.")
            except Exception:
                return True
            return False

        try:
            window.events.closing += _on_closing
        except Exception:
            pass

        if not smoke and os.environ.get("NARNA_NO_TRAY") != "1":
            try:
                from .desktop_tray import DesktopTray, tray_status

                tray = DesktopTray(on_open=_show, on_quit=_quit_app)
                if not tray.start():
                    print(f"NARNA tray unavailable: {tray_status().get('reason')}", file=sys.stderr)
                    tray = None
            except Exception as e:  # pragma: no cover - optional dep / platform
                print(f"System tray unavailable: {e}", file=sys.stderr)
                tray = None

        def _on_start() -> None:
            print(f"NARNA window: gui={getattr(webview, 'guilib', None)!r} url={url} tray={bool(tray)}", file=sys.stderr)
            if smoke:
                # CI check: the native window really opened and loaded the UI.
                window.events.loaded.wait(30)
                print("WINDOW_OK", file=sys.stderr, flush=True)
                import tempfile

                from .computer_access import control_check, self_check

                try:
                    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                        self_check(Path(folder))
                    print("FILES_OK", file=sys.stderr, flush=True)
                except Exception as exc:
                    print(f"FILES_FAILED {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                try:
                    print(f"APPS_OK {control_check()} open", file=sys.stderr, flush=True)
                except Exception as exc:
                    print(f"APPS_FAILED {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                time.sleep(1)
                window.destroy()

        gui = "edgechromium" if sys.platform.startswith("win") else None
        webview.start(_on_start, gui=gui, private_mode=False)
        if tray is not None:
            tray.stop()
    except Exception as exc:  # pragma: no cover - depends on the OS webview
        import traceback

        print("Native window failed:\n" + traceback.format_exc(), file=sys.stderr, flush=True)
        if tray is not None:
            tray.stop()
        if not frozen and not smoke:
            # Source checkout with --window: keep serving in the browser.
            webbrowser.open(url)
            try:
                while thread.is_alive():
                    thread.join(0.5)
            except KeyboardInterrupt:
                pass
            server.should_exit = True
            return 0
        server.should_exit = True
        thread.join(5)
        if smoke:
            return 3
        if frozen:
            _window_error_dialog(exc)
        return 1
    if tray is not None:
        tray.stop()
    server.should_exit = True
    thread.join(5)
    return 0


def _run_shared_app(identifier: str, workspace: str | None) -> int:
    from .desktop_apps import AppError, run_app_window
    from .desktop_server import default_workspace

    try:
        return run_app_window(Path(workspace) if workspace else default_workspace(), identifier)
    except AppError as exc:
        _show_error("NARNA", str(exc))
        return 1
    except Exception as exc:  # pragma: no cover - depends on the OS webview
        import traceback

        print("App window failed:\n" + traceback.format_exc(), file=sys.stderr, flush=True)
        _window_error_dialog(exc)
        return 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="narna desktop", description="Run NARNA on your PC")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=None)
    p.add_argument("--workspace", default=None, help="Default: ~/.narna")
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--tui", action="store_true", help="Fullscreen TUI instead of browser")
    p.add_argument("--provider", default=None)
    p.add_argument("--gateway", action="store_true", help="Start social gateway thread (needs tokens in ~/.narna/gateway.json)")
    p.add_argument("--daemon", action="store_true", help="Run in background (no browser open, writes ~/.narna/desktop.pid)")
    p.add_argument("--setup-browser", action="store_true", help="Install Playwright + Chromium then exit")
    p.add_argument("--business", action="store_true", help="Open the shared business workspace launcher")
    p.add_argument("--app", default=None, help="Open one shared app (its id) in a window of its own, without the local agent")
    p.add_argument(
        "--window",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Show the UI in its own app window (default for the packaged app; needs pywebview)",
    )
    args = p.parse_args(argv)
    if args.app is not None:
        return _run_shared_app(args.app, args.workspace)
    if args.business:
        os.environ["NARNA_DESKTOP_MODE"] = "workspace"
    return run_desktop(
        host=args.host,
        port=args.port,
        workspace=args.workspace,
        open_browser=not args.no_browser,
        tui=args.tui,
        provider=args.provider,
        gateway=args.gateway,
        daemon=args.daemon,
        setup_browser=args.setup_browser,
        window=bool(getattr(sys, "frozen", False)) if args.window is None else args.window,
    )


if __name__ == "__main__":
    raise SystemExit(main())
