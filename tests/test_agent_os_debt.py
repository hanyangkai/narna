"""Spec gaps that still needed API, persistence, and tests."""

from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from uap.action_policy import evaluate_tool_action
from uap.agent_tasks import TaskStore
from uap.agent_workflows import WorkflowStore
from uap.approval_store import ApprovalStore
from uap.audit_chain import AuditChain
from uap.connector_sync import sync_connector
from uap.inbound_webhooks import InboundWebhookStore
from uap.knowledge_docs import KnowledgeDocStore
from uap.model_router import ModelRouter
from uap.narna_agent import NarnaAgent
from uap.oauth_connectors import OAuthTokenStore
from uap.workspace_lifecycle import export_workspace_data, task_deadlines


class _RetryHandler(BaseHTTPRequestHandler):
    calls = 0

    def do_GET(self):  # noqa: N802
        type(self).calls += 1
        if type(self).calls == 1:
            body = b"slow down"
            self.send_response(429)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        body = json.dumps({"login": "narna-bot"}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):  # noqa: A003
        return


class SpecDebtTests(unittest.TestCase):
    def test_chunk_search_prefers_the_matching_passage(self):
        with tempfile.TemporaryDirectory() as td:
            filler = "mo ta chung " * 90
            KnowledgeDocStore(td).ingest(
                title="Hop dong",
                text=filler + " dieu khoan bao mat nha cung cap XYZ",
            )
            hits = KnowledgeDocStore(td).search("bao mat XYZ", principal="owner")
            self.assertTrue(hits)
            self.assertIn("bao mat", hits[0]["snippet"])

    def test_auto_mode_json_latency_and_context_trim(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            agent = NarnaAgent(workspace=td, router=ModelRouter(provider="mock"))
            short = agent.ask("xin chao", mode="auto", capture_skill=False)
            self.assertEqual(short["mode"], "cheap")
            self.assertIsInstance(short["latencyMs"], int)
            legal = agent.ask("Hãy xem hợp đồng pháp lý này", mode="auto", capture_skill=False)
            self.assertEqual(legal["mode"], "critical")
            packed = agent.ask("tra ve json", mode="cheap", capture_skill=False, response_format="json")
            self.assertTrue(packed["structuredValid"])
            self.assertEqual(packed["structured"]["mock"], True)
            tokens: list[str] = []
            streamed = agent.ask(
                "tra ve json stream",
                mode="cheap",
                capture_skill=False,
                response_format="json",
                on_token=tokens.append,
            )
            self.assertTrue(streamed["structuredValid"])
            self.assertTrue(tokens)
            session = agent.sessions.get_or_create(None)
            sid = session["sessionId"]
            for index in range(12):
                agent.sessions.append(sid, role="user", content=("ngu canh dai " * 400) + str(index))
                agent.sessions.append(sid, role="assistant", content=("tra loi dai " * 400) + str(index))
            trimmed = agent.ask("tom tat", session_id=sid, capture_skill=False)
            self.assertTrue(trimmed["contextTrimmed"])

    def test_approval_record_and_audit_redaction(self):
        with tempfile.TemporaryDirectory() as td:
            gate = evaluate_tool_action(td, tool="shell_exec", args={"cmd": "ls", "apiKey": "secret-value"}, session_id="s1")
            self.assertEqual(gate["decision"], "hold")
            row = ApprovalStore(td).get(gate["approvalId"])
            self.assertEqual(row["requestingAgent"], "narna-agent")
            self.assertEqual(row["riskLevel"], "high")
            self.assertIn("reversibility", row)
            self.assertTrue(row["intendedOutcome"])
            event = AuditChain(td).append(kind="secret.check", payload={"apiKey": "secret-value", "nested": {"token": "abc"}})
            self.assertEqual(event["payload"]["apiKey"], "[redacted]")
            self.assertEqual(event["payload"]["nested"]["token"], "[redacted]")
            self.assertTrue(AuditChain(td).verify()["ok"])

    def test_export_excludes_oauth_tokens_and_deadlines(self):
        with tempfile.TemporaryDirectory() as td:
            OAuthTokenStore(td).save("github", "tok_live")
            TaskStore(td).create(title="Sap den han")
            due = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat().replace("+00:00", "Z")
            TaskStore(td).update(TaskStore(td).list_tasks()[0]["taskId"], due_at=due)
            blob = export_workspace_data(td)
            with zipfile.ZipFile(io.BytesIO(blob)) as archive:
                names = archive.namelist()
            self.assertNotIn("oauth-tokens.json", names)
            self.assertIn("export-manifest.json", names)
            deadlines = task_deadlines(TaskStore(td).list_tasks())
            self.assertEqual(deadlines["upcomingDeadlines"][0]["title"], "Sap den han")

    def test_webhook_secret_and_connector_retry(self):
        with tempfile.TemporaryDirectory() as td:
            hook = InboundWebhookStore(td).create(name="CRM", event="deal.won")
            listed = InboundWebhookStore(td).list_webhooks()
            self.assertNotIn("secret", listed[0])
            self.assertNotIn("secretHash", listed[0])
            with self.assertRaises(PermissionError):
                InboundWebhookStore(td).accept(hook["webhookId"], "wrong")
            accepted = InboundWebhookStore(td).accept(hook["webhookId"], hook["secret"])
            self.assertEqual(accepted["event"], "deal.won")
            WorkflowStore(td).create(
                name="Deal",
                nodes=[
                    {"nodeId": "step_1", "type": "trigger", "title": "Su kien", "prompt": "event:deal.won", "event": "deal.won"},
                    {"nodeId": "step_2", "type": "task", "title": "Viec", "prompt": "Goi khach"},
                ],
            )
            ran = WorkflowStore(td).fire_event(
                accepted["event"],
                ask_fn=lambda prompt: NarnaAgent(workspace=td, router=ModelRouter(provider="mock")).ask(prompt, capture_skill=False),
            )
            self.assertEqual(ran[0]["status"], "done")

        _RetryHandler.calls = 0
        server = HTTPServer(("127.0.0.1", 0), _RetryHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                OAuthTokenStore(td).save("github", "tok_live")
                os.environ["UAP_CONNECTOR_API_BASE"] = f"http://127.0.0.1:{server.server_address[1]}"
                row = sync_connector(td, "github")
                self.assertEqual(row["status"], "synced")
                self.assertGreaterEqual(_RetryHandler.calls, 2)
        finally:
            os.environ.pop("UAP_CONNECTOR_API_BASE", None)
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
