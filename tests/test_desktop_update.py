"""Desktop update feed, download allowlist, and staged apply."""

from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from uap.desktop_update import apply_update, check_update


class _Resp:
    def __init__(self, payload: bytes):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self._payload


class DesktopUpdateFeedTests(unittest.TestCase):
    def test_feed_from_narna_org(self):
        payload = json.dumps(
            {
                "version": "9.9.9",
                "windows": "https://narna.org/dl/NARNA-Desktop-windows.zip",
                "macos": "https://narna.org/dl/NARNA-Desktop-macos.zip",
                "sha256": {"windows": "abc", "macos": "def"},
            }
        ).encode()
        with mock.patch("urllib.request.urlopen", return_value=_Resp(payload)):
            out = check_update(current="0.3.1")
        self.assertTrue(out["ok"])
        self.assertEqual(out["source"], "narna.org")
        self.assertEqual(out["latest"], "9.9.9")
        self.assertTrue(out["updateAvailable"])
        self.assertIn("narna.org", out["downloadUrl"] or out["url"] or "")

    def test_same_version_is_not_an_update(self):
        payload = json.dumps({"version": "0.3.2"}).encode()
        with mock.patch("urllib.request.urlopen", return_value=_Resp(payload)):
            out = check_update(current="0.3.2")
        self.assertTrue(out["ok"])
        self.assertFalse(out["updateAvailable"])


class DesktopUpdateApplyTests(unittest.TestCase):
    def test_source_install_does_not_replace_files(self):
        check = {
            "ok": True,
            "updateAvailable": True,
            "latest": "9.9.9",
            "downloadUrl": "https://narna.org/dl/NARNA-Desktop-windows.zip",
        }
        with mock.patch("uap.desktop_update.install_target", return_value=None):
            out = apply_update(check=check, quit_after=False)
        self.assertTrue(out["ok"])
        self.assertFalse(out["updated"])
        self.assertIn("narna.org/download", out["message"])

    def test_apply_stages_windows_zip(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            payload_dir = root / "payload" / "NARNA-Desktop"
            payload_dir.mkdir(parents=True)
            (payload_dir / "NARNA.exe").write_bytes(b"new-exe")
            zip_path = root / "app.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.write(payload_dir / "NARNA.exe", "NARNA-Desktop/NARNA.exe")

            install = root / "install"
            install.mkdir()
            (install / "NARNA.exe").write_bytes(b"old-exe")

            def fake_download(url, dest, timeout=120):
                dest.write_bytes(zip_path.read_bytes())

            spawned = {}

            def fake_spawn(helper: Path):
                spawned["helper"] = helper
                spawned["text"] = helper.read_text(encoding="utf-8")

            check = {
                "ok": True,
                "updateAvailable": True,
                "latest": "9.9.9",
                "downloadUrl": "https://narna.org/dl/NARNA-Desktop-windows.zip",
                "sha256": "",
            }
            with mock.patch("uap.desktop_update.install_target", return_value={
                "kind": "windows",
                "dir": str(install),
                "exe": str(install / "NARNA.exe"),
            }), mock.patch("uap.desktop_update._download", side_effect=fake_download), mock.patch(
                "uap.desktop_update._spawn_helper", side_effect=fake_spawn
            ), mock.patch("uap.desktop_update.platform_key", return_value="windows"):
                out = apply_update(workspace=root / "home", check=check, quit_after=False)

            self.assertTrue(out["ok"], out)
            self.assertTrue(out["updated"])
            self.assertTrue(spawned["helper"].is_file())
            self.assertIn("NARNA.exe", spawned["text"])
            staged = root / "home" / "updates" / "9.9.9" / "extract" / "NARNA-Desktop" / "NARNA.exe"
            self.assertEqual(staged.read_bytes(), b"new-exe")
            self.assertEqual((install / "NARNA.exe").read_bytes(), b"old-exe")


if __name__ == "__main__":
    unittest.main()
