"""Remaining next-gen spec capabilities that can run without live credentials."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from uap.agent_artifacts import ArtifactStore
from uap.agent_builder import create_agent_from_description, update_agent_spec
from uap.agent_workflows import WorkflowStore
from uap.artifact_export import export_artifact
from uap.knowledge_docs import KnowledgeDocStore
from uap.model_router import ModelRouter
from uap.narna_agent import NarnaAgent
from uap.oauth_connectors import OAuthTokenStore, begin_oauth, finish_oauth
from uap.reliability import CircuitBreaker, IdempotencyStore
from uap.workspace_lifecycle import ModelPolicyStore, delete_workspace_data, workspace_insights
from uap.agent_tasks import TaskStore


class _TokenHandler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        body = json.dumps({"access_token": "tok_live", "refresh_token": "ref_live"}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):  # noqa: A003
        return


class FinishSpecTests(unittest.TestCase):
    def test_builder_update_keeps_scope_and_ask_uses_agent(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            created = create_agent_from_description(td, "Tao agent nghien cuu doi thu va viet bao cao")
            skill_id = created["skill"]["skillId"]
            updated = update_agent_spec(
                td,
                skill_id,
                {"objectives": ["Tim doi thu"], "knowledgeSources": ["brief"], "memory": "organization", "tools": ["memory_search"]},
            )
            self.assertEqual(updated["spec"]["objectives"], ["Tim doi thu"])
            agent = NarnaAgent(workspace=td, router=ModelRouter(provider="mock"))
            out = agent.ask("tom tat", principal="owner", capture_skill=False, skill_id=skill_id)
            self.assertTrue(any(item.get("type") == "agent" for item in out.get("sources") or []))

    def test_workflow_branch_event_and_artifact_edit(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            workflow = WorkflowStore(td).create(
                name="Nhanh",
                nodes=[
                    {"nodeId": "step_1", "type": "trigger", "title": "Su kien", "prompt": "event:task.done", "event": "task.done"},
                    {"nodeId": "step_2", "type": "action", "title": "Lam", "prompt": "Tom tat viec"},
                    {"nodeId": "step_3", "type": "condition", "title": "Kiem", "prompt": "mock", "contains": "mock"},
                    {"nodeId": "step_4", "type": "task", "title": "Viec", "prompt": "Viec dung"},
                    {"nodeId": "step_5", "type": "task", "title": "Sai", "prompt": "Viec sai"},
                ],
                edges=[
                    {"from": "step_1", "to": "step_2", "when": "always"},
                    {"from": "step_2", "to": "step_3", "when": "always"},
                    {"from": "step_3", "to": "step_4", "when": "true"},
                    {"from": "step_3", "to": "step_5", "when": "false"},
                ],
            )
            self.assertEqual(workflow.get("eventName"), "task.done")
            ran = WorkflowStore(td).fire_event(
                "task.done",
                ask_fn=lambda prompt: NarnaAgent(workspace=td, router=ModelRouter(provider="mock")).ask(prompt, capture_skill=False),
            )
            self.assertEqual(ran[0]["status"], "done")
            titles = [task["title"] for task in TaskStore(td).list_tasks()]
            self.assertTrue(any(title == "Viec dung" for title in titles) or any(title == "Viec sai" for title in titles))

            artifact = ArtifactStore(td).save(title="Bang", text="thang,doanh thu\n1,10")
            edited = ArtifactStore(td).update(artifact["artifactId"], text="thang,doanh thu\n1,12")
            self.assertIn("12", edited["text"])
            payload, _media, _name = export_artifact({"title": "Bang", "text": "thang,doanh thu\n1,12"}, "xlsx")
            self.assertTrue(payload.startswith(b"PK"))

    def test_insights_policy_idempotency_circuit_and_delete(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            TaskStore(td).create(title="Viec tre")
            TaskStore(td).update(TaskStore(td).list_tasks()[0]["taskId"], due_at="2020-01-01")
            insights = workspace_insights(td)
            self.assertTrue(any(item["kind"] == "deadline" for item in insights))
            policy = ModelPolicyStore(td).save(default_mode="cheap", allowed_providers=["mock"])
            self.assertEqual(policy["allowedProviders"], ["mock"])
            store = IdempotencyStore(td)
            first = store.remember("run-1", {"ok": True, "runId": "a"})
            second = store.remember("run-1", {"ok": True, "runId": "b"})
            self.assertEqual(first["runId"], second["runId"])
            breaker = CircuitBreaker(threshold=2, cooldown_sec=30)
            breaker.failure("demo")
            breaker.failure("demo")
            with self.assertRaises(RuntimeError):
                breaker.guard("demo")
            KnowledgeDocStore(td).ingest(title="Brief", text="noi dung", owner="owner")
            deleted = delete_workspace_data(td, confirm="DELETE")
            self.assertGreaterEqual(deleted["removedFiles"], 1)
            self.assertEqual(KnowledgeDocStore(td).list_docs(), [])

    def test_oauth_callback_stores_token_only_after_exchange(self):
        server = HTTPServer(("127.0.0.1", 0), _TokenHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        previous = {
            key: __import__("os").environ.get(key)
            for key in ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "UAP_OAUTH_REDIRECT", "UAP_OAUTH_TOKEN_URL", "UAP_TENANT_ROOT")
        }
        try:
            import os

            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
                os.environ["UAP_TENANT_ROOT"] = td
                os.environ["GITHUB_CLIENT_ID"] = "client"
                os.environ["GITHUB_CLIENT_SECRET"] = "secret"
                os.environ["UAP_OAUTH_REDIRECT"] = "http://127.0.0.1/callback"
                os.environ["UAP_OAUTH_TOKEN_URL"] = f"http://127.0.0.1:{server.server_address[1]}/token"
                workspace = Path(td) / "org"
                workspace.mkdir()
                started = begin_oauth(workspace, "github", principal="owner")
                self.assertIn("authorizeUrl", started)
                self.assertFalse(OAuthTokenStore(workspace).ready("github"))
                from urllib.parse import parse_qs, urlparse

                state = parse_qs(urlparse(started["authorizeUrl"]).query)["state"][0]
                finish_oauth(code="abc", state=state)
                self.assertTrue(OAuthTokenStore(workspace).ready("github"))
                raw = (workspace / ".uap" / "oauth-tokens.json").read_text(encoding="utf-8")
                self.assertIn("ref_live", raw)
        finally:
            server.shutdown()
            import os

            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


if __name__ == "__main__":
    unittest.main()
