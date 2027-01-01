"""Ask markdown renderer stays escaped and does not inject raw HTML."""

from __future__ import annotations

import unittest
from pathlib import Path


class AskMarkdownSourceTests(unittest.TestCase):
    def test_renderer_escapes_html_before_markup(self):
        source = (
            Path(__file__).resolve().parents[1]
            / "web"
            / "frontend"
            / "src"
            / "components"
            / "AskMarkdown.tsx"
        ).read_text(encoding="utf-8")
        self.assertIn("https?:\\/\\/", source)
        self.assertNotIn("dangerouslySetInnerHTML", source)
        self.assertIn("rel=\"noreferrer\"", source)


if __name__ == "__main__":
    unittest.main()
