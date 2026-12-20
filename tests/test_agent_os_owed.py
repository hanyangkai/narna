"""Remaining spec items that needed runtime enforcement, not only labels."""

from __future__ import annotations

import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from uap.action_policy import ActionPolicy, evaluate_tool_action
from uap.agent_builder import AgentSpecStore, draft_agent_spec
from uap.agent_control import AgentControlStore
from uap.agent_session import AgentSessionStore
from uap.agent_skills import SkillStore
from uap.artifact_export import export_artifact
from uap.ask_audit import ask_completed_payload
from uap.connector_sync import ConnectorSyncStore, campaign_alerts
from uap.knowledge_docs import KnowledgeDocStore
from uap.model_router import ModelRouter
from uap.narna_agent import NarnaAgent
from uap.workforce import WorkforceStore
from uap.workspace_ops import recommend_model
from uap.workspace_pins import PinStore


class OwedSpecTests(unittest.TestCase):
    def test_recommend_uses_tools_and_preference(self):
        short = recommend_model("xin chao")
        self.assertEqual(short["mode"], "cheap")
        tooled = recommend_model("tim gia doi thu", tools_needed=True)
        self.assertEqual(tooled["mode"], "quality")
        preferred = recommend_model(
            "xem lai ke hoach tuan nay cho doi ngu va chuan bi noi dung hop",
            preferred_mode="quality",
        )
        self.assertEqual(preferred["mode"], "quality")

    def test_thinking_request_is_recorded_without_claiming_provider_reasoning(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            agent = NarnaAgent(workspace=td, router=ModelRouter(provider="mock"))
            out = agent.ask("phan tich", capture_skill=False, thinking=True)
            self.assertTrue(out["thinkingRequested"])
            self.assertFalse(out["thinkingApplied"])
            self.assertEqual(out["modelCapabilities"]["provider"], "mock")
            self.assertFalse(ModelRouter(provider="openai").capabilities()["thinking"])
            self.assertTrue(ModelRouter(provider="anthropic").capabilities()["thinking"])

    def test_permission_scope_and_execution_limit_block_tools(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            skill = SkillStore(td).save(name="Reader", body="read only")
            skill_id = skill["skillId"]
            AgentSpecStore(td).save(skill_id, {**draft_agent_spec("doc tai lieu"), "tools": ["workspace_write", "web_search"]})
            AgentControlStore(td).update(skill_id, permission_scope=["workspace.read"])
            agent = NarnaAgent(workspace=td, router=ModelRouter(provider="mock"))
            from uap.narna_agent import _scope_allows

            self.assertFalse(_scope_allows(["workspace.read"], "workspace_write", 1))
            self.assertTrue(_scope_allows(["workspace.read"], "workspace_list", 0))
            agent.max_tool_rounds = 5
            AgentSpecStore(td).save(
                skill_id,
                {
                    **(AgentSpecStore(td).get(skill_id) or {}),
                    "executionLimits": {"maxToolRounds": 0, "requireApprovalFrom": 1, "maxDelegationDepth": 1},
                },
            )
            out = agent.ask("ghi file", skill_id=skill_id, capture_skill=False)
            self.assertEqual(out["skillId"], skill_id)

    def test_limited_autonomy_allows_listed_tool_under_budget(self):
        with tempfile.TemporaryDirectory() as td:
            ActionPolicy(td).save(
                {
                    "limitedAutonomy": {
                        "enabled": True,
                        "allowedTools": ["http_request"],
                        "budgetUsd": 5,
                        "maxLevel": 3,
                        "dataSensitivityMax": "internal",
                    }
                }
            )
            allowed = evaluate_tool_action(td, tool="http_request", args={"url": "https://example.com"})
            self.assertEqual(allowed["decision"], "allow")
            held = evaluate_tool_action(td, tool="shell_exec", args={"cmd": "ls"})
            self.assertEqual(held["decision"], "hold")

    def test_workforce_checkpoint_resumes_after_plan(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            store = WorkforceStore(td)
            row = store.create("mo rong thi truong")
            calls = {"n": 0}

            def ask_fn(prompt: str) -> dict[str, str]:
                calls["n"] += 1
                if calls["n"] >= 2:
                    raise RuntimeError("stopped after plan")
                return {"answer": f"ket qua {calls['n']}", "sessionId": "s", "dqs": 70}

            with self.assertRaises(RuntimeError):
                store.run(row["runId"], ask_fn=ask_fn)
            saved = store.get(row["runId"])
            self.assertTrue(saved and saved.get("plan"))
            checkpoint = store.checkpoint(row["runId"])
            self.assertEqual(checkpoint["stage"], "planned")
            resumed = store.resume(row["runId"], ask_fn=lambda prompt: {"answer": "tiep", "sessionId": "s2", "dqs": 71})
            self.assertEqual(resumed["status"], "done")
            self.assertEqual(store.checkpoint(row["runId"])["stage"], "done")

    def test_session_archive_folder_and_pins(self):
        with tempfile.TemporaryDirectory() as td:
            sessions = AgentSessionStore(td)
            row = sessions.get_or_create(None)
            sessions.organize(row["sessionId"], folder="Q1", archived=True)
            self.assertEqual(sessions.list_sessions(), [])
            archived = sessions.list_sessions(include_archived=True, folder="Q1")
            self.assertEqual(archived[0]["folder"], "Q1")
            pins = PinStore(td).save(agents=["skill_a"], projects=["proj_a"])
            self.assertEqual(pins["agents"], ["skill_a"])
            self.assertEqual(PinStore(td).get()["projects"], ["proj_a"])

    def test_rerank_connector_knowledge_and_campaign_alert(self):
        with tempfile.TemporaryDirectory() as td:
            KnowledgeDocStore(td).ingest(title="Bao cao", text="doanh thu thang ba tang")
            hits = KnowledgeDocStore(td).search("doanh thu thang ba", principal="owner")
            self.assertTrue(hits)
            self.assertIn("rerankScore", hits[0])
            ConnectorSyncStore(td).save(
                {
                    "connectorId": "ads",
                    "status": "synced",
                    "summary": "chien dich thang ba",
                    "metrics": {"roas": 0.4, "conversionRate": 0.01},
                }
            )
            alerts = campaign_alerts(td)
            self.assertGreaterEqual(len(alerts), 2)
            with tempfile.TemporaryDirectory() as empty:
                self.assertEqual(campaign_alerts(empty), [])

    def test_audit_payload_and_interactive_exports(self):
        payload = ask_completed_payload(
            {
                "sessionId": "s1",
                "dqs": 80,
                "skillId": "agent-1",
                "modelsUsed": ["mock-cheap"],
                "toolsUsed": [{"tool": "web_search"}],
                "sources": [{"type": "url", "name": "https://example.com"}],
                "pendingApprovals": [{"approvalId": "appr_1"}],
                "answer": "xong",
                "latencyMs": 12,
                "mode": "cheap",
                "guardian": "ACT",
            },
            principal="device-1",
        )
        self.assertEqual(payload["tools"], ["web_search"])
        self.assertTrue(payload["success"])
        diagram, media, name = export_artifact({"title": "Luong", "text": "Doc brief -> Viet bao cao"}, "diagram")
        self.assertEqual(media, "image/svg+xml")
        self.assertIn(b"Doc brief", diagram)
        self.assertTrue(name.endswith(".svg"))
        dashboard, dash_media, _ = export_artifact({"title": "Bang", "text": "Q1 | 10\nQ2 | 20"}, "dashboard")
        self.assertIn("text/html", dash_media)
        self.assertIn(b"<table", dashboard)
        zipped, zip_media, _ = export_artifact(
            {"title": "Code", "text": "```python\nprint(1)\n```"},
            "zip",
        )
        self.assertEqual(zip_media, "application/zip")
        with zipfile.ZipFile(io.BytesIO(zipped)) as archive:
            self.assertIn("README.md", archive.namelist())
            self.assertTrue(any(item.startswith("snippet.") for item in archive.namelist()))


if __name__ == "__main__":
    unittest.main()
