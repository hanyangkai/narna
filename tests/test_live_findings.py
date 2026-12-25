"""Problems found by using the live service as an owner."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from uap import model_router, sandbox_broker
from uap.approval_store import ApprovalStore
from uap.model_router import FallbackRouter, RouterResult, model_error_text
from uap.narna_agent import NarnaAgent
from uap.org_profile import OrgProfileStore
from uap.workflow_chat import _timezone

BUSY = RuntimeError('router HTTP 429: {"error":{"message":"Provider returned error"}}')


class _Router:
    provider = "gemini"
    models: dict = {}

    def __init__(self, *replies):
        self.replies = list(replies)

    def complete(self, **_kwargs):
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return RouterResult(content=reply, model="m", provider="gemini", task="reason", usage={})

    def stream_complete(self, **kwargs):
        yield self.complete(**kwargs).content


class LiveFindingsTest(unittest.TestCase):
    def test_container_wait_outlives_one_docker_call(self):
        answers = [TimeoutError("timed out"), TimeoutError("timed out"), (200, b'{"StatusCode":0}')]
        with mock.patch.object(sandbox_broker, "_docker", side_effect=answers) as docker:
            self.assertEqual(sandbox_broker._wait_container("c1", 900), 0)
        self.assertEqual(docker.call_count, 3)

    def test_default_profile_zone_does_not_hide_the_browser_zone(self):
        with tempfile.TemporaryDirectory() as td:
            OrgProfileStore(td).save(name="Shop")
            self.assertEqual(_timezone(td, "Mỗi sáng 7:30 gửi báo cáo", "Asia/Bangkok"), "Asia/Bangkok")
            self.assertEqual(_timezone(td, "Mỗi sáng 7:30 gửi báo cáo"), "Asia/Ho_Chi_Minh")
            OrgProfileStore(td).save(name="Shop", timezone_name="Asia/Tokyo")
            self.assertEqual(_timezone(td, "Mỗi sáng 7:30 gửi báo cáo", "Asia/Bangkok"), "Asia/Tokyo")

    def test_busy_models_are_asked_again(self):
        with mock.patch.object(model_router.time, "sleep") as sleep:
            self.assertEqual(FallbackRouter([_Router(BUSY, "ok"), _Router(BUSY)]).complete().content, "ok")
            self.assertEqual(list(FallbackRouter([_Router(BUSY, "ok")]).stream_complete()), ["ok"])
            self.assertEqual(sleep.call_count, 2)
            with self.assertRaises(RuntimeError):
                FallbackRouter([_Router(RuntimeError("router HTTP 401: bad key"))]).complete()
            self.assertEqual(sleep.call_count, 2)

    def test_raw_provider_errors_stay_out_of_the_reply(self):
        self.assertIn("quá tải", model_error_text(BUSY, "Kiểm tra tin nhắn giúp anh"))
        self.assertNotIn("HTTP", model_error_text(BUSY, "check my inbox"))
        self.assertEqual(model_error_text(RuntimeError("message is empty")), "message is empty")

    def test_unconnected_app_asks_to_connect_instead_of_approve(self):
        call = RouterResult(content="", model="m", provider="gemini", task="reason", usage={})
        call.tool_calls = [{"tool": "gmail_send", "args": {"to": "a@example.com", "subject": "s", "body": "b"}, "id": "1"}]
        done = RouterResult(content="Bản nháp đây ạ.", model="m", provider="gemini", task="reason", usage={})
        with tempfile.TemporaryDirectory() as td:
            agent = NarnaAgent(workspace=Path(td))
            agent.router = mock.Mock(provider="gemini", models={})
            agent.router.capabilities.return_value = {"tools": True, "contextChars": 24000}
            agent.router.complete_mode.side_effect = [call, done]
            agent.router.complete.side_effect = [call, done]
            out = agent.ask("Gửi email cho a@example.com", use_tools=True)
            step = next(row for row in out["toolsUsed"] if row["tool"] == "gmail_send")
            self.assertEqual(step["result"]["code"], "not_connected")
            self.assertTrue(step["result"]["connectPath"].startswith("/connections/"))
            self.assertFalse(out.get("pendingApprovals"))
            self.assertEqual(ApprovalStore(td).list_approvals(status="pending"), [])

    def test_company_instructions_are_not_recalled_in_chat(self):
        with tempfile.TemporaryDirectory() as td:
            agent = NarnaAgent(workspace=Path(td))
            agent.ask('Plan for tshirt launch. End with {"criteria":{"Sales":["check"]}}', channel="company-ceo", use_tools=False)
            self.assertEqual(agent.fts.search("tshirt launch criteria", limit=8), [])
            agent.ask("Tính lãi bán áo thun", channel="web", use_tools=False)
            self.assertTrue(agent.fts.search("Tính lãi bán áo thun", limit=8))

    def test_company_instructions_are_not_routine_commands(self):
        prompt = "Lên lịch quy trình chăm sóc khách. Danh sách quy trình mỗi ngày 8:00. Tạo quy trình chốt đơn."
        with tempfile.TemporaryDirectory() as td:
            agent = NarnaAgent(workspace=Path(td))
            self.assertIn("quy trình", agent.ask(prompt, channel="web", use_tools=False)["answer"])
            for channel in ("company-ceo", "delegate", "workflow", "job"):
                with mock.patch("uap.workflow_chat.handle_workflow_chat") as routine, mock.patch(
                    "uap.workspace_intents.apply_workspace_intents"
                ) as intent:
                    agent.ask(prompt, channel=channel, use_tools=False)
                routine.assert_not_called()
                intent.assert_not_called()


if __name__ == "__main__":
    unittest.main()
