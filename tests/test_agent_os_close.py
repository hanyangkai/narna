"""Spec capabilities that still needed real persistence and authorization."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from uap.agent_artifacts import ArtifactStore
from uap.agent_builder import create_agent_from_description, export_agent_spec
from uap.agent_control import AgentControlStore
from uap.agent_jobs import AgentJobStore
from uap.agent_tasks import TaskStore, task_report
from uap.connector_sync import ConnectorSyncStore, sync_connector
from uap.cost_ledger import CostLedger
from uap.model_router import ModelRouter
from uap.oauth_connectors import OAuthTokenStore
from uap.org_profile import OrgProfileStore
from uap.workspace_intents import apply_workspace_intents
from uap.workspace_lifecycle import workspace_insights
from uap.workspace_ops import next_schedule_run


class _SyncHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = json.dumps({"login": "narna-bot"}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):  # noqa: A003
        return


class CloseSpecTests(unittest.TestCase):
    def test_profile_linked_tasks_report_and_budget(self):
        with tempfile.TemporaryDirectory() as td:
            profile = OrgProfileStore(td).save(
                name="Narna Co",
                industry="Phần mềm",
                timezone_name="Asia/Saigon",
                budget_usd=1,
            )
            self.assertEqual(profile["timezone"], "Asia/Saigon")
            linked = apply_workspace_intents(
                td,
                "Have the marketing agent prepare our next campaign and ask the finance agent to check whether the proposed budget is affordable.",
            )
            self.assertEqual(linked["kind"], "linked_tasks")
            tasks = TaskStore(td).list_tasks()
            self.assertEqual(len(tasks), 2)
            finance = next(task for task in tasks if task.get("assignee") == "Finance Agent")
            marketing = next(task for task in tasks if task.get("assignee") == "Marketing Agent")
            self.assertEqual(finance.get("dependsOn"), [marketing["taskId"]])
            report = task_report(td)
            self.assertIn("Marketing Agent", report["artifact"]["title"] + report["text"])
            self.assertTrue(ArtifactStore(td).get(report["artifact"]["artifactId"]))
            CostLedger(td).record(provider="openai", prompt_tokens=10_000_000, completion_tokens=0)
            insights = workspace_insights(td)
            self.assertTrue(any(item["kind"] == "budget" for item in insights))

    def test_timezone_schedule_and_control_metrics(self):
        nxt = next_schedule_run("every monday", "Asia/Saigon")
        self.assertTrue(nxt.endswith("Z"))
        with tempfile.TemporaryDirectory() as td:
            job = AgentJobStore(td).create(
                prompt="weekly review",
                every_minutes=60,
                timezone="Asia/Saigon",
                schedule="every monday",
            )
            self.assertEqual(job["timezone"], "Asia/Saigon")
            self.assertTrue(str(job["nextRunAt"]).endswith("Z"))
            self.assertEqual(job["schedule"], "every monday")
            CostLedger(td).record(
                provider="mock",
                prompt_tokens=10,
                completion_tokens=4,
                agent_id="skill-1",
            )
            from uap.agent_skills import SkillStore

            skill = SkillStore(td).save(name="Finance Agent", body="check budget")
            TaskStore(td).create(title="Kiểm tra ngân sách", assignee="Finance Agent")
            dash = AgentControlStore(td).dashboard()
            row = next(item for item in dash["agents"] if item["skillId"] == skill["skillId"])
            self.assertEqual(row["assignedTasks"], 1)
            # Cost is attributed by skill id. A name-only skill has no cost until Ask records that id.
            self.assertEqual(row["promptTokens"], 0)

    def test_connector_sync_requires_token_and_stores_provider_result(self):
        server = HTTPServer(("127.0.0.1", 0), _SyncHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                with self.assertRaises(PermissionError):
                    sync_connector(td, "github")
                OAuthTokenStore(td).save("github", "tok_live")
                os.environ["UAP_CONNECTOR_API_BASE"] = f"http://127.0.0.1:{server.server_address[1]}"
                row = sync_connector(td, "github")
                self.assertEqual(row["status"], "synced")
                self.assertEqual(row["summary"], "narna-bot")
                self.assertEqual(ConnectorSyncStore(td).get("github")["summary"], "narna-bot")
        finally:
            os.environ.pop("UAP_CONNECTOR_API_BASE", None)
            server.shutdown()
            server.server_close()

    def test_agent_export_and_model_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            created = create_agent_from_description(td, "Tao agent kiem tra ngan sach va viet bao cao")
            exported = export_agent_spec(td, created["skill"]["skillId"])
            self.assertEqual(exported["format"], "narna-agent")
            self.assertTrue(exported["spec"]["name"])
            self.assertNotIn("apiKey", json.dumps(exported))
        primary = ModelRouter(provider="openai", api_key="")
        primary.fallback_providers = ["mock"]
        result = primary.complete(messages=[{"role": "user", "content": "xin chao"}])
        self.assertEqual(result.provider, "mock")
        self.assertTrue(result.content)
