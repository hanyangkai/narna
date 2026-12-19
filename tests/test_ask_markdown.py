"""Ask markdown helper is TypeScript; this checks the shipped renderer source stays escaped."""

from __future__ import annotations

import unittest
from pathlib import Path


class AskMarkdownSourceTests(unittest.TestCase):
    def test_renderer_escapes_html_before_markup(self):
        source = (Path(__file__).resolve().parents[1] / "web" / "frontend" / "src" / "askMarkdown.ts").read_text(
            encoding="utf-8"
        )
        self.assertIn("function escapeHtml", source)
        self.assertIn("replace(/&/g, \"&amp;\")", source)
        self.assertIn("https?:\\/\\/", source)
        self.assertNotIn("dangerouslySetInnerHTML", source)


if __name__ == "__main__":
    unittest.main()
