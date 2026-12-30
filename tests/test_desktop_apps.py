"""Shared apps in windows of their own on the desktop."""

from __future__ import annotations

import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import types
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from uap import desktop_app, desktop_apps
from uap.desktop_bridge import DesktopBridge

try:
    import PIL  # noqa: F401
except ImportError:
    PIL = None

APP = "abcDEF12_-34567x"
LINK = f"https://narna.org/a/{APP}"


class LinkTests(unittest.TestCase):
    def test_only_app_links_of_narna(self):
        for good in (LINK, f"narna.org/a/{APP}", f"  https://www.narna.org/a/{APP}/?x=1#y "):
            self.assertEqual(desktop_apps.app_id(good), APP)
        for bad in (
            "", APP, "https://narna.org/", f"http://narna.org/a/{APP}", f"https://evil.example/a/{APP}", f"https://narna.org.evil.example/a/{APP}",
            f"https://evil.example/?https://narna.org/a/{APP}", f"https://narna.org@evil.example/a/{APP}", "https://narna.org/a/../../etc", "file:///etc/passwd",
            f"{LINK}/content", f"{LINK}\n--workspace=/",
        ):
            with self.assertRaises(desktop_apps.AppError, msg=bad):
                desktop_apps.app_id(bad)

    def test_title_is_safe_as_a_file_name(self):
        self.assertEqual(desktop_apps.clean_title("Đặt bánh / sinh nhật"), "Đặt bánh sinh nhật")
        self.assertEqual(desktop_apps.clean_title("../..\\x\u202egpj.exe\n"), "x gpj.exe")
        self.assertEqual(desktop_apps.clean_title("..."), "App")
        self.assertEqual(desktop_apps.clean_title(None), "App")

    def test_the_site_changes_only_in_the_window_check(self):
        with mock.patch.dict(os.environ, {"NARNA_APP_SITE": "https://evil.example"}):
            os.environ.pop("NARNA_WINDOW_SMOKE", None)
            self.assertEqual(desktop_apps.site(), "https://narna.org")


@unittest.skipIf(PIL is None, "Pillow is not installed")
class ListTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / "home dir"
        self.ws = Path(folder.name) / "ws"
        self.home.mkdir()
        for patch in (
            mock.patch.object(desktop_apps.sys, "platform", "linux"),
            mock.patch.object(Path, "home", return_value=self.home),
            mock.patch.object(desktop_apps, "fetch_title", return_value="Đặt bánh"),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_add_again_and_remove(self):
        row = desktop_apps.add(self.ws, LINK)
        shortcut = Path(row["shortcuts"][0])
        self.assertIn("(NARNA)", shortcut.name)
        self.assertIn(f"--app={APP}", shortcut.read_text(encoding="utf-8"))
        again = desktop_apps.add(self.ws, LINK)
        self.assertEqual(again["shortcuts"], row["shortcuts"])
        self.assertEqual(desktop_apps.state(self.ws), [{"id": APP, "title": "Đặt bánh", "url": LINK, "shortcut": True}])
        desktop_apps.remove(self.ws, APP)
        self.assertFalse(shortcut.exists())
        self.assertFalse((self.ws / "shared-apps" / APP).exists())
        self.assertEqual(desktop_apps.apps(self.ws), [])

    def test_never_replaces_or_removes_a_file_of_the_person(self):
        folder = self.home / ".local" / "share" / "applications"
        folder.mkdir(parents=True)
        own = folder / "Đặt bánh (NARNA).desktop"
        own.write_text("mine", encoding="utf-8")
        row = desktop_apps.add(self.ws, LINK)
        self.assertEqual(own.read_text(encoding="utf-8"), "mine")
        self.assertNotEqual(row["shortcuts"], [str(own)])
        listing = self.ws / "shared-apps" / "apps.json"
        rows = json.loads(listing.read_text(encoding="utf-8"))
        rows[0]["shortcuts"].append(str(own))
        listing.write_text(json.dumps(rows), encoding="utf-8")
        desktop_apps.remove(self.ws, APP)
        self.assertTrue(own.exists())

    def test_ids_never_leave_the_folder(self):
        for bad in ("..", "../../secrets", "", "a/b", "--workspace=/x"):
            for call in (desktop_apps.remove, desktop_apps.open_app, desktop_apps.run_app_window):
                with self.assertRaises(desktop_apps.AppError, msg=bad):
                    call(self.ws, bad)

    def test_offline_or_closed_link_adds_nothing(self):
        for problem in (OSError("no network"), desktop_apps.AppError("closed")):
            with mock.patch.object(desktop_apps, "fetch_title", side_effect=problem), self.assertRaises(desktop_apps.AppError):
                desktop_apps.add(self.ws, LINK)
        self.assertEqual(desktop_apps.apps(self.ws), [])

    def test_mac_bundle_starts_only_this_app(self):
        icon = self.ws / "i.icns"
        self.ws.mkdir()
        icon.write_bytes(b"x")
        told = self.home / "told"
        program = self.home / "NARNA it's"
        program.write_text(f'#!/bin/sh\necho "$@" > {shlex.quote(str(told))}\n', encoding="utf-8")
        program.chmod(0o755)
        bundle = Path(desktop_apps._mac_app([str(program), f"--app={APP}"], icon, APP, "A & <b>"))
        self.assertEqual(bundle.name, "A & <b> (NARNA).app")
        import plistlib

        self.assertEqual(plistlib.loads((bundle / "Contents" / "Info.plist").read_bytes())["CFBundleName"], "A & <b>")
        if os.name == "posix":
            subprocess.run([str(bundle / "Contents" / "MacOS" / "open")], check=True, timeout=20)
            self.assertEqual(told.read_text(encoding="utf-8").strip(), f"--app={APP}")
        desktop_apps._remove_shortcuts(self.ws, {"id": APP, "shortcuts": [str(bundle)]})
        self.assertFalse(bundle.exists())
        with self.assertRaises(OSError):
            desktop_apps._mac_app(["/private/var/folders/x/AppTranslocation/1/d/NARNA.app/Contents/MacOS/NARNA"], icon, APP, "A")

    def test_icons_for_each_system(self):
        for system, name in (("win32", "icon.ico"), ("darwin", "icon.icns"), ("linux", "icon.png")):
            with mock.patch.object(desktop_apps.sys, "platform", system):
                path = desktop_apps.icon_file(self.ws, APP, "Đặt bánh")
            self.assertEqual(path.name, name)
            self.assertGreater(path.stat().st_size, 500)


class TitleRequestTests(unittest.TestCase):
    def ask(self, **how):
        with mock.patch.object(desktop_apps.urllib.request, "urlopen", **how):
            return desktop_apps.fetch_title(APP)

    def test_answers(self):
        self.assertEqual(self.ask(return_value=io.BytesIO(b'{"name": "Cake"}')), "Cake")
        with self.assertRaises(desktop_apps.AppError):
            self.ask(side_effect=urllib.error.HTTPError(LINK, 404, "gone", {}, None))
        for problem in ({"side_effect": urllib.error.HTTPError(LINK, 502, "bad", {}, None)}, {"return_value": io.BytesIO(b"<html>")}):
            with self.assertRaises(OSError):
                self.ask(**problem)


class BridgeTests(unittest.TestCase):
    def bridge(self, page, sure=True):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        bridge = DesktopBridge(Path(folder.name))
        bridge._local_url = "http://127.0.0.1:8765/"
        bridge._window = SimpleNamespace(get_current_url=lambda: page, create_confirmation_dialog=lambda *_a: sure)
        return bridge

    def test_only_the_app_page_may_use_it(self):
        bridge = self.bridge(LINK)
        with mock.patch.object(desktop_apps, "add") as add, mock.patch.object(desktop_apps, "open_app") as opened, mock.patch.object(desktop_apps, "remove") as removed:
            for out in (bridge.shared_apps(), bridge.shared_app_add(LINK), bridge.shared_app_open(APP), bridge.shared_app_remove(APP)):
                self.assertFalse(out["ok"])
        for call in (add, opened, removed):
            call.assert_not_called()

    def test_remove_asks_first(self):
        with mock.patch.object(desktop_apps, "remove") as removed:
            self.bridge("http://127.0.0.1:8765/", sure=False).shared_app_remove(APP)
            removed.assert_not_called()
            self.bridge("http://127.0.0.1:8765/").shared_app_remove(APP)
            removed.assert_called_once()

    def test_a_wrong_link_gets_a_plain_answer(self):
        out = self.bridge("http://127.0.0.1:8765/").shared_app_add("https://evil.example/a/x")
        self.assertFalse(out["ok"])
        self.assertIn("narna.org/a/", out["error"])


@unittest.skipIf(PIL is None, "Pillow is not installed")
class WindowTests(unittest.TestCase):
    def open(self, fetched):
        seen = {}

        class Event(list):
            def __iadd__(self, call):
                self.append(call)
                return self

        window = SimpleNamespace(events=SimpleNamespace(loaded=Event()), get_current_url=lambda: seen["here"], run_js=lambda text: seen.update(js=text),
                                 load_url=lambda url: seen.setdefault("back", []).append(url))
        util = types.ModuleType("webview.util")
        util.js_bridge_call = lambda *_a: "python"
        view = types.ModuleType("webview")
        view.util, view.settings = util, {}
        view.create_window = lambda title, **how: seen.update(title=title, how=how) or window
        view.start = lambda *_a, **how: seen.update(start=how, bridge=util.js_bridge_call)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, mock.patch.dict(sys.modules, {"webview": view, "webview.util": util}), \
                mock.patch.object(desktop_apps, "fetch_title", **fetched), mock.patch.object(desktop_apps.sys, "platform", "linux"), \
                mock.patch("uap.desktop_app.run_desktop") as local:
            self.assertEqual(desktop_app.main([f"--app={APP}", "--workspace", folder]), 0)
            local.assert_not_called()
        return seen, window

    def test_the_page_has_no_way_into_python(self):
        seen, _window = self.open({"return_value": "Cake"})
        self.assertEqual(seen["how"]["url"], LINK)
        self.assertNotIn("js_api", seen["how"])
        self.assertIsNone(seen["bridge"](None, "save_secret", ["a", "b"], "1"))
        self.assertIn(APP, seen["start"]["storage_path"])

    def test_the_window_returns_to_its_app_once(self):
        seen, window = self.open({"return_value": "Cake"})
        seen["here"] = "https://evil.example/"
        for _ in range(3):
            window.events.loaded[0]()
        self.assertEqual(seen["back"], [LINK])
        seen["here"] = LINK
        window.events.loaded[0]()
        self.assertIn("install", seen["js"])

    def test_without_a_connection_it_says_so(self):
        seen, _window = self.open({"side_effect": OSError("offline")})
        self.assertNotIn("url", seen["how"])
        self.assertIn("Kiểm tra mạng", seen["how"]["html"])


if __name__ == "__main__":
    unittest.main()


def test_window_stays_inside_a_small_screen():
    assert desktop_apps.fit_window(0, 0, 1920, 1040) == {"width": 1000, "height": 760, "x": 460, "y": 140}
    assert desktop_apps.fit_window(0, 0, 1024, 720) == {"width": 1000, "height": 720, "x": 12, "y": 0}
