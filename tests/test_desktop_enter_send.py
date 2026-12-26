"""Desktop chat sends on Enter, and keeps Shift+Enter for a newline."""

from __future__ import annotations

import unittest
from pathlib import Path


class DesktopEnterSendTests(unittest.TestCase):
    def test_desktop_chat_sends_on_enter(self):
        html = (Path(__file__).resolve().parents[1] / "src" / "uap" / "desktop_static" / "index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn("Enter để giao việc", html)
        self.assertNotIn("Ctrl+Enter to send", html)
        self.assertIn('e.key !== "Enter" || e.shiftKey || e.isComposing', html)
        self.assertIn("e.preventDefault();", html)
        self.assertIn("ask();", html)


if __name__ == "__main__":
    unittest.main()
