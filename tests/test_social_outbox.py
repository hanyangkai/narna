"""Sales tools queue outbox files and never keep channel tokens."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from uap.social_outbox import set_processor, write_request


class SocialOutboxTests(unittest.TestCase):
    def tearDown(self) -> None:
        set_processor(None)

    def test_queued_request_drops_tokens_and_blocks_shopee_chat(self) -> None:
        set_processor(None)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            queued = write_request(
                root,
                "social_draft_create",
                {"text": "Áo mới", "access_token": "EAAB-secret-token", "shopId": 4},
            )
            self.assertTrue(queued.get("queued"))
            saved = json.loads(next((root / ".uap" / "outbox").glob("out_*.json")).read_text(encoding="utf-8"))
            blob = json.dumps(saved)
            self.assertNotIn("EAAB-secret-token", blob)
            self.assertNotIn("access_token", blob)
            blocked = write_request(root, "social_reply", {"platform": "shopee", "text": "xin chào"})
            self.assertFalse(blocked.get("ok"))
            self.assertIn("Shopee", blocked.get("error") or "")


if __name__ == "__main__":
    unittest.main()
