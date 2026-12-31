"""Remaining next-gen OS capabilities: roles, canvas, builder, costs, workforce."""

from __future__ import annotations

import base64
import tempfile
import unittest
from pathlib import Path

from uap.agent_builder import create_agent_from_description, draft_agent_spec, duplicate_agent
from uap.agent_workflows import WorkflowStore
from uap.artifact_export import export_artifact
from uap.agent_artifacts import ArtifactStore
from uap.cost_ledger import CostLedger, record_ask_cost
from uap.knowledge_files import decode_upload
from uap.model_router import ModelRouter
from uap.narna_agent import NarnaAgent
from uap.org_members import MemberStore
from uap.workforce import WorkforceStore


class RemainingOsTests(unittest.TestCase):
    def test_roles_and_last_owner(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            store = MemberStore(td)
            owner = store.ensure_actor("owner-device")
            self.assertEqual(owner["role"], "owner")
            invite = store.create_invite(role="viewer", created_by="owner-device")
            self.assertTrue(invite.get("expiresAt"))
            viewer = store.accept_invite(invite["token"], principal="viewer-device")
            self.assertEqual(viewer["role"], "viewer")
            with self.assertRaises(ValueError):
                store.accept_invite(invite["token"], principal="second-device")
            expired = store.create_invite(role="member", created_by="owner-device")
            data = store._read()
            for row in data.get("invites") or []:
                if row.get("token") == expired["token"]:
                    row["expiresAt"] = "2000-01-01T00:00:00Z"
            store._write(data)
            with self.assertRaises(ValueError):
                store.accept_invite(expired["token"], principal="late-device")
            self.assertTrue(store.can("viewer-device", "workspace.read"))
            self.assertFalse(store.can("viewer-device", "workspace.write"))
            self.assertFalse(store.can("stranger", "workspace.read"))
            with self.assertRaises(ValueError):
                store.set_role("owner-device", "member")

    def test_builder_duplicate_and_workflow_canvas(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            spec = draft_agent_spec("Tạo quản lý marketing nghiên cứu đối thủ và viết báo cáo tuần")
            self.assertIn("web_search", spec["tools"])
            created = create_agent_from_description(td, spec["instructions"], spec)
            copied = duplicate_agent(td, created["skill"]["skillId"])
            self.assertNotEqual(copied["skill"]["skillId"], created["skill"]["skillId"])

            workflow = WorkflowStore(td).create(
                name="Canvas",
                nodes=[
                    {"type": "trigger", "title": "Khi chạy", "prompt": "manual"},
                    {"type": "task", "title": "Tạo việc", "prompt": "Gọi nhà cung cấp"},
                    {"type": "condition", "title": "Nếu đã tạo", "prompt": "cung cấp", "contains": "cung cấp"},
                    {"type": "action", "title": "Tóm tắt", "prompt": "Tóm tắt việc vừa tạo"},
                ],
            )
            ran = WorkflowStore(td).run(
                workflow["workflowId"],
                ask_fn=lambda prompt: NarnaAgent(workspace=td, router=ModelRouter(provider="mock")).ask(
                    prompt, capture_skill=False
                ),
            )
            self.assertEqual(ran["status"], "failed")
            self.assertTrue(ran.get("blockedReason"))
            self.assertTrue(any(item.get("taskId") for item in ran["runs"][-1]["outputs"]))

            waiting = WorkflowStore(td).create(
                name="Cần duyệt",
                nodes=[
                    {"type": "action", "title": "Nháp", "prompt": "Viết nháp"},
                    {"type": "approval", "title": "CEO duyệt", "prompt": "CEO xem báo cáo"},
                ],
            )
            held = WorkflowStore(td).run(
                waiting["workflowId"],
                ask_fn=lambda prompt: {"answer": "nháp", "sessionId": "s", "dqs": 70},
            )
            self.assertEqual(held["status"], "waiting_approval")
            self.assertTrue(held.get("pendingApprovalId"))

    def test_costs_files_export_and_workforce(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            record_ask_cost(td, {"answer": "xin chào", "sessionId": "sess_1", "modelsUsed": []}, provider="mock")
            summary = CostLedger(td).summary()
            self.assertEqual(summary["count"], 1)
            self.assertFalse(summary["actualAvailable"])

            parsed = decode_upload(filename="brief.md", text="# Brief\nChiến dịch tháng ba")
            self.assertIn("tháng ba", parsed["text"])
            from uap.artifact_export import text_pdf

            pdf = decode_upload(
                filename="note.pdf",
                content_base64=base64.b64encode(text_pdf("Note", "Hello PDF text")).decode(),
            )
            self.assertIn("Hello PDF", pdf["text"])

            artifact = ArtifactStore(td).save(title="Bao cao", text="Dong mot\nDong hai")
            payload, media, filename = export_artifact(ArtifactStore(td).get(artifact["artifactId"]), "pdf")
            self.assertTrue(payload.startswith(b"%PDF"))
            self.assertEqual(media, "application/pdf")
            self.assertTrue(filename.endswith(".pdf"))

            run = WorkforceStore(td).create("Lap chien luoc vao thi truong")
            done = WorkforceStore(td).run(
                run["runId"],
                ask_fn=lambda prompt: NarnaAgent(workspace=td, router=ModelRouter(provider="mock")).ask(
                    prompt, capture_skill=False
                ),
            )
            self.assertEqual(done["status"], "failed")
            self.assertTrue(done.get("blockedReason"))
            self.assertTrue(done.get("planner"))

    def test_knowledge_memory_export_and_workflow_resume(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            from uap.knowledge_docs import KnowledgeDocStore
            from uap.knowledge_urls import fetch_url_text
            from uap.scoped_memory import ScopedMemoryStore
            from uap.agent_workflows import WorkflowStore, draft_workflow

            store = KnowledgeDocStore(td)
            first = store.ingest(title="Brief", text="chien dich thang ba va ngan sach", owner="owner")
            again = store.ingest(title="Brief", text="chien dich thang ba va ngan sach", owner="owner")
            self.assertTrue(again.get("duplicate"))
            updated = store.ingest(title="Brief", text="chien dich thang tu va ngan sach moi", owner="owner")
            self.assertEqual(updated["docId"], first["docId"])
            self.assertEqual(updated["version"], 2)
            hits = store.search("ngan sach", principal="owner")
            self.assertTrue(hits)
            self.assertEqual(hits[0]["docId"], first["docId"])

            memory = ScopedMemoryStore(td)
            memory.remember(category="organization", text="gia ban le", principal="owner", visibility="tenant")
            memory.remember(category="user", text="bi mat rieng", principal="owner", visibility="private")
            self.assertEqual(len(memory.visible(principal="other")), 1)
            self.assertEqual(memory.visible(principal="owner", query="bi mat")[0]["text"], "bi mat rieng")

            artifact = ArtifactStore(td).save(title="Bao cao", text="Dong mot")
            for fmt in ("docx", "xlsx", "pptx"):
                payload, _media, filename = export_artifact(artifact, fmt)
                self.assertTrue(payload.startswith(b"PK"))
                self.assertTrue(filename.endswith(fmt))

            with self.assertRaises(ValueError):
                fetch_url_text("http://127.0.0.1/secret")

            draft = draft_workflow("Mỗi thứ Hai, nghiên cứu đối thủ và gửi CEO duyệt")
            self.assertEqual(draft["schedule"], "every monday")
            self.assertTrue(any(node["type"] == "approval" for node in draft["nodes"]))

            workflow = WorkflowStore(td).create(
                name="Duyet",
                nodes=[
                    {"type": "action", "title": "Nhap", "prompt": "Viet nhap"},
                    {"type": "approval", "title": "CEO duyet", "prompt": "CEO xem"},
                    {"type": "action", "title": "Gui", "prompt": "Hoan tat bao cao"},
                ],
            )
            held = WorkflowStore(td).run(
                workflow["workflowId"],
                ask_fn=lambda prompt: {"answer": "nhap", "sessionId": "s", "dqs": 70},
            )
            self.assertEqual(held["status"], "waiting_approval")
            resumed = WorkflowStore(td).resume(
                workflow["workflowId"],
                ask_fn=lambda prompt: {"answer": "xong", "sessionId": "s2", "dqs": 80},
            )
            self.assertEqual(resumed["status"], "done")
            self.assertTrue(any(item.get("answer") == "xong" for item in resumed["runs"][-1]["outputs"]))

            scheduled = WorkflowStore(td).create(
                name="Lich",
                nodes=[
                    {"type": "trigger", "title": "Moi ngay", "prompt": "daily", "schedule": "daily", "timezone": "UTC"},
                    {"type": "task", "title": "Viec", "prompt": "Bao cao"},
                ],
            )
            self.assertTrue(scheduled.get("scheduleJobId"))
            updated = WorkflowStore(td).update_graph(
                scheduled["workflowId"],
                nodes=[
                    {"type": "trigger", "title": "Khi chay", "prompt": "manual"},
                    {"type": "task", "title": "Viec", "prompt": "Bao cao"},
                ],
            )
            self.assertIsNotNone(updated)
            self.assertFalse((updated or {}).get("scheduleJobId"))
            self.assertFalse((updated or {}).get("nextRunAt"))

            twice = WorkflowStore(td).create(
                name="Hai lan duyet",
                nodes=[
                    {"type": "action", "title": "Nhap", "prompt": "Viet nhap"},
                    {"type": "approval", "title": "Duyet 1", "prompt": "Lan 1"},
                    {"type": "action", "title": "Sua", "prompt": "Sua nhap"},
                    {"type": "approval", "title": "Duyet 2", "prompt": "Lan 2"},
                    {"type": "action", "title": "Gui", "prompt": "Hoan tat"},
                ],
            )
            first = WorkflowStore(td).run(
                twice["workflowId"],
                ask_fn=lambda prompt: {"answer": prompt, "sessionId": "s", "dqs": 70},
            )
            self.assertEqual(first["status"], "waiting_approval")
            second = WorkflowStore(td).resume(
                twice["workflowId"],
                ask_fn=lambda prompt: {"answer": prompt, "sessionId": "s2", "dqs": 71},
            )
            self.assertEqual(second["status"], "waiting_approval")
            self.assertTrue(any(item.get("title") == "Sua" for item in second["runs"][-1]["outputs"]))
            finished = WorkflowStore(td).resume(
                twice["workflowId"],
                ask_fn=lambda prompt: {"answer": "xong", "sessionId": "s3", "dqs": 72},
            )
            self.assertEqual(finished["status"], "done")
            self.assertEqual(sum(1 for item in finished["runs"][-1]["outputs"] if item.get("title") == "Nhap"), 1)


if __name__ == "__main__":
    unittest.main()
