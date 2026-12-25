"""Desktop update install and tray availability. No signed release is claimed."""

from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from uap.desktop_tray import tray_status
from uap.desktop_update import download_update, install_update


class DesktopUpdateInstallTests(unittest.TestCase):
    def test_tray_reports_unavailable_without_claiming_a_tray(self):
        status = tray_status()
        self.assertIn("available", status)
        if not status["available"]:
            self.assertEqual(status["reason"], "tray_backend_missing")

    def test_source_checkout_keeps_the_downloaded_package(self):
        with tempfile.TemporaryDirectory() as td:
            package = Path(td) / "NARNA-Desktop-linux.zip"
            package.write_bytes(b"PK")
            (Path(td) / "pending-update.json").write_text(
                json.dumps({"path": str(package), "installed": False}),
                encoding="utf-8",
            )
            out = install_update(td)
            self.assertTrue(out["ok"])
            self.assertFalse(out["installed"])
            self.assertEqual(out["reason"], "source_checkout")
            self.assertFalse(out.get("signed"))

    def test_install_replaces_files_in_a_test_install_root(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            package = root / "pkg.zip"
            with zipfile.ZipFile(package, "w") as zf:
                zf.writestr("NARNA/readme.txt", "updated")
            (root / "pending-update.json").write_text(
                json.dumps({"path": str(package)}),
                encoding="utf-8",
            )
            install_to = root / "app"
            install_to.mkdir()
            (install_to / "readme.txt").write_text("old", encoding="utf-8")
            out = install_update(td, install_to=install_to)
            self.assertTrue(out["installed"])
            self.assertFalse(out["signed"])
            self.assertEqual((install_to / "readme.txt").read_text(encoding="utf-8"), "updated")

    def test_install_rejects_zip_slip(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            package = root / "pkg.zip"
            with zipfile.ZipFile(package, "w") as zf:
                zf.writestr("../escape.txt", "nope")
            (root / "pending-update.json").write_text(
                json.dumps({"path": str(package)}),
                encoding="utf-8",
            )
            install_to = root / "app"
            out = install_update(td, install_to=install_to)
            self.assertFalse(out["ok"])
            self.assertFalse(out["installed"])
            self.assertFalse((root / "escape.txt").exists())

    def test_download_helper_is_importable(self):
        self.assertTrue(callable(download_update))


if __name__ == "__main__":
    unittest.main()
