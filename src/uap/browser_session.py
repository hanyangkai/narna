"""Persistent Playwright browser session — Hermes-like computer-use v0."""

from __future__ import annotations

import queue
import threading
from pathlib import Path
from typing import Any, Callable

from .atomic_file import write_text_atomic


_lock = threading.Lock()
_sessions: dict[str, Any] = {}
_owner_depth = 0
_owner_lock = threading.Lock()
_jobs: queue.Queue = queue.Queue()
_browser_thread: threading.Thread | None = None


def map_click(
    display_x: float,
    display_y: float,
    display_w: float,
    display_h: float,
    view_w: float,
    view_h: float,
) -> tuple[int, int]:
    """Map a click on the displayed screenshot onto the browser viewport."""
    if display_w <= 0 or display_h <= 0 or view_w <= 0 or view_h <= 0:
        raise ValueError("click size is invalid")
    x = int(round(float(display_x) * float(view_w) / float(display_w)))
    y = int(round(float(display_y) * float(view_h) / float(display_h)))
    return max(0, min(int(view_w) - 1, x)), max(0, min(int(view_h) - 1, y))


def takeover_path(workspace: Path | str) -> Path:
    return Path(workspace) / ".uap" / "browser-takeover.json"


def takeover_active(workspace: Path | str) -> bool:
    path = takeover_path(workspace)
    if not path.is_file():
        return False
    try:
        data = json_load(path)
    except Exception:
        return False
    return bool(data.get("active"))


def json_load(path: Path) -> dict[str, Any]:
    import json

    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def set_takeover(workspace: Path | str, active: bool) -> dict[str, Any]:
    import json

    path = takeover_path(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"active": bool(active)}
    write_text_atomic(path, json.dumps(row) + "\n", encoding="utf-8")
    return row


def _browser_loop() -> None:
    while True:
        fn, box = _jobs.get()
        try:
            box["result"] = fn()
        except Exception as exc:
            box["error"] = exc
        box["done"].set()


def call_browser(fn: Callable[[], Any]) -> Any:
    """Run Playwright work on one thread that has no asyncio loop."""
    global _browser_thread
    if _browser_thread is not None and threading.current_thread() is _browser_thread:
        return fn()
    with _lock:
        if _browser_thread is None:
            _browser_thread = threading.Thread(target=_browser_loop, name="narna-browser", daemon=True)
            _browser_thread.start()
    box: dict[str, Any] = {"done": threading.Event()}
    _jobs.put((fn, box))
    if not box["done"].wait(60):
        raise RuntimeError("browser action timed out")
    if "error" in box:
        raise box["error"]
    return box.get("result")


def owner_active() -> bool:
    with _owner_lock:
        return _owner_depth > 0


class owner_control:
    def __enter__(self) -> None:
        global _owner_depth
        with _owner_lock:
            _owner_depth += 1

    def __exit__(self, *_args: object) -> None:
        global _owner_depth
        with _owner_lock:
            _owner_depth = max(0, _owner_depth - 1)


class BrowserSession:
    """One headless Chromium context per workspace key."""

    def __init__(self, workspace: Path) -> None:
        self.workspace = Path(workspace)
        self._pw = None
        self._browser = None
        self._page = None
        self._engine = "none"

    def _ensure(self) -> None:
        if self._page is not None:
            return
        try:
            from playwright.sync_api import sync_playwright  # type: ignore
        except Exception as e:
            raise RuntimeError(
                "playwright not installed — pip install playwright && playwright install chromium"
            ) from e
        self._pw = sync_playwright().start()
        from .public_proxy import hosted, proxy_args

        self._browser = self._pw.chromium.launch(headless=True, args=proxy_args() if hosted() else [])
        self._page = self._browser.new_page()
        self._engine = "playwright"

    def close(self) -> None:
        try:
            if self._browser:
                self._browser.close()
        except Exception:
            pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        self._page = None
        self._browser = None
        self._pw = None

    def _guard(self) -> None:
        if takeover_active(self.workspace) and not owner_active():
            raise RuntimeError("The owner is controlling the browser.")

    def navigate(self, url: str, *, timeout_ms: int = 20000) -> dict[str, Any]:
        def _run() -> dict[str, Any]:
            self._guard()
            self._ensure()
            assert self._page is not None
            self._page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded")
            return self.snapshot()
        return call_browser(_run)

    def snapshot(self) -> dict[str, Any]:
        if _browser_thread is None or threading.current_thread() is not _browser_thread:
            return call_browser(self.snapshot)
        self._ensure()
        assert self._page is not None
        title = self._page.title()
        url = self._page.url
        text = self._page.inner_text("body")[:6000]
        links = []
        for a in self._page.query_selector_all("a[href]")[:25]:
            links.append(
                {
                    "text": (a.inner_text() or "")[:80],
                    "href": a.get_attribute("href") or "",
                }
            )
        return {
            "ok": True,
            "engine": self._engine,
            "url": url,
            "title": title,
            "text": text,
            "links": links,
        }

    def click(self, selector: str, *, timeout_ms: int = 10000) -> dict[str, Any]:
        def _run() -> dict[str, Any]:
            self._guard()
            self._ensure()
            assert self._page is not None
            sel = (selector or "").strip()
            if not sel:
                return {"ok": False, "error": "selector required"}
            self._page.click(sel, timeout=timeout_ms)
            return {"ok": True, "action": "click", "selector": sel, **self.snapshot()}
        return call_browser(_run)

    def type_text(
        self,
        selector: str,
        text: str,
        *,
        clear: bool = True,
        timeout_ms: int = 10000,
    ) -> dict[str, Any]:
        def _run() -> dict[str, Any]:
            self._guard()
            self._ensure()
            assert self._page is not None
            sel = (selector or "").strip()
            if not sel:
                return {"ok": False, "error": "selector required"}
            if clear:
                self._page.fill(sel, text or "", timeout=timeout_ms)
            else:
                self._page.type(sel, text or "", timeout=timeout_ms)
            return {
                "ok": True,
                "action": "type",
                "selector": sel,
                "chars": len(text or ""),
                **self.snapshot(),
            }
        return call_browser(_run)

    def wait(self, *, selector: str | None = None, ms: int = 1000) -> dict[str, Any]:
        def _run() -> dict[str, Any]:
            self._guard()
            self._ensure()
            assert self._page is not None
            if selector:
                self._page.wait_for_selector(selector, timeout=max(ms, 1000))
            else:
                self._page.wait_for_timeout(min(max(ms, 0), 15000))
            return {"ok": True, "action": "wait", **self.snapshot()}
        return call_browser(_run)

    def viewport(self) -> dict[str, int]:
        def _run() -> dict[str, int]:
            self._ensure()
            assert self._page is not None
            size = self._page.viewport_size or {"width": 1280, "height": 720}
            return {"width": int(size.get("width") or 1280), "height": int(size.get("height") or 720)}
        return call_browser(_run)

    def click_at(self, x: int, y: int) -> dict[str, Any]:
        def _run() -> dict[str, Any]:
            self._guard()
            self._ensure()
            assert self._page is not None
            self._page.mouse.click(int(x), int(y))
            return {"ok": True, "action": "click", "x": int(x), "y": int(y), **self.snapshot()}
        return call_browser(_run)

    def type_keys(self, text: str) -> dict[str, Any]:
        def _run() -> dict[str, Any]:
            self._guard()
            self._ensure()
            assert self._page is not None
            self._page.keyboard.type(str(text or ""))
            return {"ok": True, "action": "type", "chars": len(text or ""), **self.snapshot()}
        return call_browser(_run)

    def screenshot(self, *, name: str = "browser.png") -> dict[str, Any]:
        if _browser_thread is None or threading.current_thread() is not _browser_thread:
            return call_browser(lambda: self.screenshot(name=name))
        self._ensure()
        assert self._page is not None
        out_dir = (self.workspace / ".uap" / "browser").resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        safe = "".join(c for c in name if c.isalnum() or c in "._-")[:64] or "browser.png"
        if not safe.endswith(".png"):
            safe += ".png"
        path = out_dir / safe
        self._page.screenshot(path=str(path), full_page=False)
        return {
            "ok": True,
            "action": "screenshot",
            "path": str(path),
            "url": self._page.url,
            "title": self._page.title(),
        }


def peek_browser_session(workspace: Path | str) -> BrowserSession | None:
    """Return the open session for this workspace. Do not launch a browser."""
    key = str(Path(workspace).resolve())
    with _lock:
        sess = _sessions.get(key)
        if sess is None or sess._page is None:
            return None
        return sess


def watch_browser(workspace: Path | str) -> dict[str, Any]:
    """Snapshot the open browser so the owner can see what the agent is doing."""
    import base64

    sess = peek_browser_session(workspace)
    if sess is None:
        return {"ok": True, "open": False, "url": "", "title": "", "image": "", "takeover": takeover_active(workspace)}
    snap = sess.snapshot()
    shot = sess.screenshot(name="watch.png")
    image = ""
    path = Path(str(shot.get("path") or ""))
    if path.is_file():
        image = base64.b64encode(path.read_bytes()).decode("ascii")
    size = sess.viewport()
    return {
        "ok": True,
        "open": True,
        "url": snap.get("url") or "",
        "title": snap.get("title") or "",
        "text": str(snap.get("text") or "")[:1200],
        "image": image,
        "width": size["width"],
        "height": size["height"],
        "takeover": takeover_active(workspace),
    }


def close_all_browser_sessions() -> None:
    """Close every open browser. Tests reuse tenant paths after the database resets."""
    with _lock:
        sessions = list(_sessions.values())
        _sessions.clear()

    def _close() -> None:
        for sess in sessions:
            try:
                sess.close()
            except Exception:
                pass

    if sessions:
        call_browser(_close)


def get_browser_session(workspace: Path | str) -> BrowserSession:
    key = str(Path(workspace).resolve())
    with _lock:
        sess = _sessions.get(key)
        if sess is None:
            sess = BrowserSession(Path(key))
            _sessions[key] = sess
        return sess


def browser_ready() -> dict[str, Any]:
    """Probe Playwright + Chromium availability without launching a long session."""
    import os

    enabled = str(os.environ.get("UAP_BROWSER_ENABLED") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except Exception as e:
        return {
            "ready": False,
            "enabled": enabled,
            "engine": None,
            "error": f"playwright import failed: {e}",
        }
    try:
        with sync_playwright() as p:
            # executable_path raises if browser not installed
            path = p.chromium.executable_path
            return {
                "ready": True,
                "enabled": enabled,
                "engine": "playwright",
                "chromium": str(path),
            }
    except Exception as e:
        return {
            "ready": False,
            "enabled": enabled,
            "engine": "playwright",
            "error": str(e)[:300],
        }


def setup_browser(*, with_deps: bool = False) -> dict[str, Any]:
    """Install playwright + chromium (Hermes computer-use one-click setup)."""
    import subprocess
    import sys

    steps: list[str] = []
    try:
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "-q", "playwright"],
            timeout=300,
        )
        steps.append("pip playwright")
    except Exception as e:
        return {"ok": False, "error": f"pip install playwright failed: {e}", "steps": steps}
    cmd = [sys.executable, "-m", "playwright", "install", "chromium"]
    if with_deps:
        cmd.append("--with-deps")
    try:
        subprocess.check_call(cmd, timeout=600)
        steps.append("playwright install chromium")
    except Exception as e:
        return {"ok": False, "error": f"playwright install failed: {e}", "steps": steps}
    probe = browser_ready()
    return {"ok": bool(probe.get("ready")), "steps": steps, **probe}
