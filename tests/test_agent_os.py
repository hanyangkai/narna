"""Next-gen workspace objects: policy, tasks, knowledge, audit, streaming."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from uap.action_policy import evaluate_tool_action
from uap.agent_artifacts import ArtifactStore
from uap.agent_control import AgentControlStore
from uap.agent_departments import DepartmentStore
from uap.agent_session import AgentSessionStore
from uap.agent_skills import SkillStore
from uap.agent_tasks import TaskStore
from uap.agent_workflows import WorkflowStore
from uap.approval_store import ApprovalStore
from uap.ask_jobs import AskJobStore
from uap.audit_chain import AuditChain
from uap.integration_marketplace import marketplace_status
from uap.knowledge_docs import KnowledgeDocStore
from uap.model_router import ModelRouter
from uap.narna_agent import NarnaAgent
from uap.workspace_intents import apply_workspace_intents


class AgentOsTests(unittest.TestCase):
    def test_shell_is_held_before_execution(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            gate = evaluate_tool_action(
                td,
                tool="shell_exec",
                args={"command": "ls"},
                session_id="sess_test",
            )
            self.assertEqual(gate["decision"], "hold")
            self.assertTrue(gate["approvalId"])
            pending = ApprovalStore(td).list_approvals(status="pending")
            self.assertEqual(len(pending), 1)
            verify = AuditChain(td).verify()
            self.assertTrue(verify["ok"])
            self.assertGreaterEqual(verify["count"], 1)

    def test_calculator_runs_without_approval(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            gate = evaluate_tool_action(td, tool="calculator", args={"expression": "1+1"})
            self.assertEqual(gate["decision"], "allow")

    def test_ask_holds_shell_tool(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            class ToolRouter(ModelRouter):
                def complete(self, **kwargs):  # type: ignore[no-untyped-def]
                    result = super().complete(**kwargs)
                    if not kwargs.get("messages"):
                        return result
                    last = kwargs["messages"][-1]
                    if last.get("role") == "user" and "RUN_SHELL" in str(last.get("content") or ""):
                        result.tool_calls = [
                            {"tool": "shell_exec", "args": {"command": "ls"}, "id": "call_1"}
                        ]
                        result.content = ""
                    return result

            agent = NarnaAgent(workspace=td, router=ToolRouter(provider="mock"))
            out = agent.ask("RUN_SHELL please", use_tools=True, capture_skill=False)
            self.assertTrue(out["pendingApprovals"])
            self.assertIn("duyệt", out["answer"].lower())
            held = ApprovalStore(td).list_approvals(status="pending")
            self.assertEqual(held[0]["tool"], "shell_exec")

    def test_tasks_projects_and_natural_language(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            created = apply_workspace_intents(td, "tạo việc Gửi báo cáo tuần")
            self.assertEqual(created["kind"], "task")
            tasks = TaskStore(td).list_tasks()
            self.assertEqual(tasks[0]["title"], "Gửi báo cáo tuần")
            project = apply_workspace_intents(td, "tạo dự án Ra mắt")
            self.assertEqual(project["record"]["name"], "Ra mắt")
            agent = NarnaAgent(workspace=td, router=ModelRouter(provider="mock"))
            answer = agent.ask("tạo việc Họp khách", capture_skill=False)
            self.assertIn("Họp khách", answer["answer"])
            self.assertEqual(len(TaskStore(td).list_tasks()), 2)

    def test_knowledge_permissions(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            store = KnowledgeDocStore(td)
            store.ingest(title="Công khai", text="doanh thu tháng một", visibility="tenant", owner="a")
            store.ingest(title="Riêng", text="mật khẩu nội bộ", visibility="private", owner="a")
            dept = DepartmentStore(td).create(name="Sales", members=["b"])
            store.ingest(
                title="Phòng",
                text="pipeline sales quý một",
                visibility="department",
                owner="a",
                department_id=dept["departmentId"],
            )
            a_hits = store.search("tháng", principal="a", departments=[])
            self.assertTrue(any(hit["title"] == "Công khai" for hit in a_hits))
            b_private = store.search("mật khẩu", principal="b", departments=[])
            self.assertFalse(any(hit["title"] == "Riêng" for hit in b_private))
            a_private = store.search("mật khẩu", principal="a", departments=[])
            self.assertTrue(any(hit["title"] == "Riêng" for hit in a_private))
            b_dept = store.search("pipeline", principal="b", departments=[dept["departmentId"]])
            self.assertTrue(any(hit["title"] == "Phòng" for hit in b_dept))
            outsider = store.search("pipeline", principal="c", departments=[])
            self.assertFalse(any(hit["title"] == "Phòng" for hit in outsider))

    def test_session_edit_branch_and_stream(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            store = AgentSessionStore(td)
            row = store.get_or_create(None)
            sid = row["sessionId"]
            store.append(sid, role="user", content="Câu hỏi gốc")
            store.append(sid, role="assistant", content="Trả lời")
            edited = store.edit_message(sid, 0, "Câu hỏi đã sửa")
            self.assertEqual(edited["messages"][0]["content"], "Câu hỏi đã sửa")
            branch = store.branch(sid, through_index=0)
            self.assertEqual(len(branch["messages"]), 1)
            self.assertEqual(branch["branchedFrom"], sid)
            tokens: list[str] = []
            list(ModelRouter(provider="mock").stream_complete(messages=[{"role": "user", "content": "hello stream"}]))
            agent = NarnaAgent(workspace=td, router=ModelRouter(provider="mock"))
            out = agent.ask("hello stream", capture_skill=False, on_token=tokens.append)
            self.assertTrue(tokens)
            self.assertTrue(out["answer"])

    def test_background_job_workflow_artifact_marketplace(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            jobs = AskJobStore(td)
            row = jobs.create(message="Tóm tắt việc")
            jobs.start(
                row["jobId"],
                lambda job: NarnaAgent(workspace=td, router=ModelRouter(provider="mock")).ask(
                    job["message"], capture_skill=False
                ),
            )
            deadline = time.time() + 8
            done = None
            while time.time() < deadline:
                done = jobs.get(row["jobId"])
                if done and done.get("status") in {"done", "error"}:
                    break
                time.sleep(0.05)
            self.assertEqual(done["status"], "done")
            self.assertTrue(done["result"]["answer"])

            workflow = WorkflowStore(td).create(
                name="Hai bước",
                steps=[{"prompt": "Bước một"}, {"prompt": "Bước hai"}],
            )
            ran = WorkflowStore(td).run(
                workflow["workflowId"],
                ask_fn=lambda prompt: NarnaAgent(
                    workspace=td, router=ModelRouter(provider="mock")
                ).ask(prompt, capture_skill=False),
            )
            self.assertEqual(ran["status"], "failed")
            self.assertTrue(ran.get("blockedReason"))
            self.assertEqual(len(ran["runs"][-1]["outputs"]), 1)

            artifact = ArtifactStore(td).save(title="Ghi chú", text="Nội dung artifact")
            self.assertEqual(ArtifactStore(td).get(artifact["artifactId"])["text"], "Nội dung artifact")

            market = marketplace_status(td)
            ready_ids = {item["id"] for item in market["ready"]}
            self.assertIn("mcp", ready_ids)
            self.assertNotIn("erp", ready_ids)
            anthropic = next(item for item in market["connectors"] if item["id"] == "anthropic")
            self.assertFalse(anthropic["ready"])

    def test_paused_agent_and_recovery(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            skill = SkillStore(td).save(name="Sales", body="Bán hàng", tags=["agent"])
            AgentControlStore(td).update(skill["skillId"], paused=True)
            agent = NarnaAgent(workspace=td, router=ModelRouter(provider="mock"))
            blocked = agent.tools.call("skill_get", {"skillId": skill["skillId"]})
            self.assertFalse(blocked["ok"])
            self.assertTrue(blocked.get("paused"))
            # Recovery: reopening the same workspace still sees the task.
            TaskStore(td).create(title="Việc còn lại")
            self.assertEqual(TaskStore(Path(td)).list_tasks()[0]["title"], "Việc còn lại")
            chain = AuditChain(td)
            chain.append(kind="recovery.check", payload={"ok": True})
            self.assertTrue(AuditChain(td).verify()["ok"])


if __name__ == "__main__":
    unittest.main()
