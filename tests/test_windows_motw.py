"""Unit tests for Windows Mark of the Web helpers and window-error classification."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from uap.windows_motw import (
    clear_zone_identifier,
    iter_unblock_candidates,
    looks_like_motw_or_dotnet_block,
    looks_like_webview2_missing,
    zone_identifier_path,
)


class MotwClassificationTests(unittest.TestCase):
    def test_python_runtime_loader_is_motw_not_webview2(self):
        exc = RuntimeError(
            "Failed to resolve Python.Runtime.Loader.Initialize from "
            r"C:\Users\avaca\Downloads\NARNA-Desktop\_internal\pythonnet\runtime\Python.Runtime.dll"
        )
        self.assertTrue(looks_like_motw_or_dotnet_block(exc))
        self.assertFalse(looks_like_webview2_missing(exc))

    def test_load_from_remote_sources_is_motw(self):
        msg = (
            "System.NotSupportedException: An attempt was made to load an assembly "
            "from a network location which would have caused the assembly to be sandboxed. "
            "enable the loadFromRemoteSources switch."
        )
        self.assertTrue(looks_like_motw_or_dotnet_block(msg))
        self.assertFalse(looks_like_webview2_missing(msg))

    def test_webview2_missing_detected(self):
        exc = OSError("Failed to create WebView2 environment — runtime is not installed")
        self.assertTrue(looks_like_webview2_missing(exc))
        self.assertFalse(looks_like_motw_or_dotnet_block(exc))

    def test_generic_error_is_neither(self):
        exc = RuntimeError("display server unavailable")
        self.assertFalse(looks_like_motw_or_dotnet_block(exc))
        self.assertFalse(looks_like_webview2_missing(exc))


class MotwPathHelpersTests(unittest.TestCase):
    def test_zone_identifier_path(self):
        self.assertEqual(
            zone_identifier_path(r"C:\app\Python.Runtime.dll"),
            r"C:\app\Python.Runtime.dll:Zone.Identifier",
        )

    def test_iter_unblock_candidates_filters_extensions(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            (root / "keep.dll").write_bytes(b"x")
            (root / "keep.exe").write_bytes(b"x")
            (root / "skip.txt").write_text("nope", encoding="utf-8")
            nested = root / "pythonnet" / "runtime"
            nested.mkdir(parents=True)
            (nested / "Python.Runtime.dll").write_bytes(b"x")
            names = sorted(p.name for p in iter_unblock_candidates(root))
            self.assertEqual(names, ["Python.Runtime.dll", "keep.dll", "keep.exe"])

    def test_clear_zone_identifier_noop_off_windows(self):
        with mock.patch("uap.windows_motw.is_windows", return_value=False):
            self.assertFalse(clear_zone_identifier("/tmp/fake.dll"))

    def test_clear_zone_identifier_removes_ads_file_when_windows(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            target = Path(td) / "Python.Runtime.dll"
            target.write_bytes(b"dll")
            ads = Path(zone_identifier_path(target))
            # On Linux we can still create a file whose name contains a colon.
            ads.write_text("[ZoneTransfer]\nZoneId=3\n", encoding="utf-8")
            self.assertTrue(ads.exists())
            with mock.patch("uap.windows_motw.is_windows", return_value=True):
                removed = clear_zone_identifier(target)
            self.assertTrue(removed)
            self.assertFalse(ads.exists())
            self.assertTrue(target.exists())


class WindowErrorDialogTests(unittest.TestCase):
    def test_dialog_offers_webview2_only_for_webview2_errors(self):
        from uap import desktop_app

        shown: list[tuple] = []

        def fake_show(title, message, *, offer_url=None):
            shown.append((title, message, offer_url))

        with (
            mock.patch.object(desktop_app, "_show_error", side_effect=fake_show),
            mock.patch.object(desktop_app.sys, "platform", "win32"),
        ):
            desktop_app._window_error_dialog(
                RuntimeError("Failed to resolve Python.Runtime.Loader.Initialize from x.dll")
            )
            desktop_app._window_error_dialog(OSError("WebView2 runtime is not installed"))

        self.assertEqual(len(shown), 2)
        self.assertIsNone(shown[0][2])
        self.assertIn("Mark of the Web", shown[0][1])
        self.assertNotIn("WebView2 Runtime", shown[0][1].split("Details:")[0])
        self.assertEqual(shown[1][2], desktop_app.WEBVIEW2_DOWNLOAD)
        self.assertIn("WebView2", shown[1][1])


if __name__ == "__main__":
    unittest.main()
