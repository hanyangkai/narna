"""Spec gaps closed after the next-gen workspace slice."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from uap.agent_workflows import WorkflowStore
from uap.artifact_export import export_artifact
from uap.ask_cancel import TurnCancelStore
from uap.knowledge_docs import KnowledgeDocStore
from uap.model_router import ModelRouter
from uap.narna_agent import NarnaAgent
from uap.scoped_memory import ScopedMemoryStore
from uap.workforce import WorkforceStore
from uap.workspace_crypto import encryption_enabled
from uap.workspace_ops import GoalStore, backup_workspace, recommend_model, schedule_minutes


class SpecGapTests(unittest.TestCase):
    def test_ask_reads_memory_and_can_cancel(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            ScopedMemoryStore(td).remember(
                category="organization",
                text="gia ban le la 120000",
                principal="owner",
                visibility="tenant",
            )
            agent = NarnaAgent(workspace=td, router=ModelRouter(provider="mock"))
            out = agent.ask("gia ban le", principal="owner", capture_skill=False)
            self.assertTrue(any(item.get("type") == "memory" for item in out.get("sources") or []))
            self.assertIn("promptTokens", out.get("usage") or {})
            self.assertEqual(out.get("recommendedMode"), "cheap")

            TurnCancelStore(td).request("turn_stop")
            stopped = agent.ask("viec can dung", principal="owner", capture_skill=False, turn_id="turn_stop")
            self.assertTrue(stopped.get("cancelled"))
            self.assertIn("dừng", stopped.get("answer") or "")

    def test_workforce_parallel_schedule_goals_and_export(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            run = WorkforceStore(td).create("Lap chien luoc")
            done = WorkforceStore(td).run(
                run["runId"],
                ask_fn=lambda prompt: NarnaAgent(workspace=td, router=ModelRouter(provider="mock")).ask(
                    prompt, capture_skill=False
                ),
            )
            self.assertEqual(done["status"], "done")
            self.assertTrue(done.get("parallel"))
            self.assertEqual(len(done["outputs"]), 6)
            self.assertEqual(done["outputs"][-1]["role"], "reporter")

            self.assertEqual(schedule_minutes("every monday"), 10080)
            workflow = WorkflowStore(td).create(
                name="Thu hai",
                nodes=[
                    {"type": "trigger", "title": "Khi chay", "prompt": "every monday", "schedule": "every monday"},
                    {"type": "action", "title": "Lam", "prompt": "Tom tat viec"},
                ],
            )
            self.assertTrue(workflow.get("scheduleJobId"))
            self.assertTrue(Path(td, ".uap", "notifications.jsonl").exists())

            goal = GoalStore(td).add(title="Tang doanh thu", kpi="don hang")
            self.assertEqual(goal["kpi"], "don hang")
            self.assertEqual(recommend_model("phan tich chien luoc thi truong")["mode"], "quality")

            artifact = {"title": "So lieu", "text": "thang 1, 10\nthang 2, 20"}
            svg, media, name = export_artifact(artifact, "svg")
            self.assertIn(b"<svg", svg)
            self.assertEqual(media, "image/svg+xml")
            self.assertTrue(name.endswith(".svg"))
            backup = backup_workspace(td)
            self.assertTrue(backup.exists())

    def test_optional_encryption_roundtrip(self):
        previous = os.environ.get("UAP_WORKSPACE_KEY")
        os.environ["UAP_WORKSPACE_KEY"] = "test-workspace-key"
        try:
            self.assertTrue(encryption_enabled())
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
                row = KnowledgeDocStore(td).ingest(title="Bi mat", text="noi dung rieng", owner="owner")
                self.assertIn("noi dung rieng", row["text"])
                raw = Path(td, ".uap", "knowledge-docs", f"{row['docId']}.json").read_text(encoding="utf-8")
                self.assertNotIn("noi dung rieng", raw)
                hits = KnowledgeDocStore(td).search("noi dung", principal="owner")
                self.assertTrue(hits)
        finally:
            if previous is None:
                os.environ.pop("UAP_WORKSPACE_KEY", None)
            else:
                os.environ["UAP_WORKSPACE_KEY"] = previous


if __name__ == "__main__":
    unittest.main()
