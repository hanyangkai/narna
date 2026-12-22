"""Sales tools queue outbox files and never keep channel tokens."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from pathlib import Path

from uap.sandbox_broker import _model_env
from uap.social_outbox import load_request, save_request, set_processor, write_request


class SocialOutboxTests(unittest.TestCase):
    def setUp(self) -> None:
        self._wait = os.environ.pop("NARNA_SOCIAL_OUTBOX_WAIT", None)

    def tearDown(self) -> None:
        set_processor(None)
        if self._wait is None:
            os.environ.pop("NARNA_SOCIAL_OUTBOX_WAIT", None)
        else:
            os.environ["NARNA_SOCIAL_OUTBOX_WAIT"] = self._wait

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

    def test_sandbox_wait_returns_only_the_api_result(self) -> None:
        set_processor(None)
        os.environ["NARNA_SOCIAL_OUTBOX_WAIT"] = "1"
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            box: dict[str, object] = {}

            def _worker() -> None:
                box["result"] = write_request(root, "social_draft_create", {"text": "Áo mới", "shopId": 4})

            thread = threading.Thread(target=_worker)
            thread.start()
            request_id = ""
            for _ in range(100):
                files = list((root / ".uap" / "outbox").glob("out_*.json"))
                if files:
                    request_id = files[0].stem
                    break
                threading.Event().wait(0.02)
            self.assertTrue(request_id)
            row = load_request(root, request_id)
            self.assertIsNotNone(row)
            assert row is not None
            row["status"] = "done"
            row["result"] = {"ok": True, "draftId": 9, "published": False}
            save_request(root, row)
            thread.join(timeout=5)
            self.assertFalse(thread.is_alive())
            result = box.get("result") or {}
            self.assertEqual(result.get("draftId"), 9)
            self.assertFalse(result.get("published"))

    def test_sandbox_container_env_has_no_channel_token(self) -> None:
        env = _model_env({"apiKey": "job-key", "provider": "mock"})
        joined = "\n".join(env)
        self.assertIn("NARNA_SOCIAL_OUTBOX_WAIT=1", env)
        self.assertNotIn("EAAB", joined)
        self.assertNotIn("UAP_DATABASE_URL", joined)
        self.assertNotIn("NANA_SHOP_SECRET_KEY", joined)


if __name__ == "__main__":
    unittest.main()
