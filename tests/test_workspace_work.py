"""Workspace commands run company, team, and connected-workspace work."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from uap.agent_network import AgentNetwork
from uap.company_store import CompanyStore
from uap.employees import EmployeeStore
from uap.model_router import ModelRouter
from uap.narna_agent import NarnaAgent
from uap.workspace_work import mentioned_employees


class WorkspaceWorkTests(unittest.TestCase):
    def test_company_command_runs_and_stays_honest_without_live_model(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            agent = NarnaAgent(workspace=td, router=ModelRouter(provider="mock"))
            out = agent.ask("Cả công ty hãy chuẩn bị báo cáo tuần này", capture_skill=False)
            self.assertEqual(out.get("workKind"), "company")
            self.assertIn("Đã giao cho", out["answer"])
            self.assertIn("Chưa xong", out["answer"])
            self.assertIn("Chưa có mô hình trực tiếp", out["answer"])
            self.assertNotIn("failed", out["answer"].lower())
            self.assertNotIn("No live model", out["answer"])
            company = CompanyStore(td).ensure_default()
            latest = (company.get("delegations") or CompanyStore(td).get(company["companyId"]).get("delegations") or [None])[0]
            self.assertIsNotNone(latest)
            self.assertIn(latest.get("status"), {"blocked", "completed"})

    def test_two_employees_both_receive_the_job(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            CompanyStore(td).ensure_default()
            employees = EmployeeStore(td).list_employees()
            names = [str((row.get("profile") or {}).get("name") or "") for row in employees]
            pair = [name for name in names if name][:2]
            self.assertEqual(len(pair), 2, names)
            agent = NarnaAgent(workspace=td, router=ModelRouter(provider="mock"))
            message = f"Nhờ {pair[0]} và {pair[1]} kiểm tra việc tuần này"
            matched = mentioned_employees(td, message)
            self.assertGreaterEqual(len(matched), 2)
            out = agent.ask(message, capture_skill=False)
            self.assertEqual(out.get("workKind"), "team")
            self.assertIn(pair[0], out["answer"])
            self.assertIn(pair[1], out["answer"])
            self.assertIn("Chưa xong", out["answer"])

    def test_connected_workspace_answers_a_planning_question(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            home = root / "org_1"
            peer = root / "org_2"
            home.mkdir()
            peer.mkdir()
            network = AgentNetwork(root)
            invite = network.create_invite(workspace_id="org_1", label="Nhà")
            network.accept(token=invite["token"], workspace_id="org_2", label="Đối tác")
            connection = network.list_connections("org_1")[0]
            network.set_rule(connection_id=connection["connectionId"], workspace_id="org_1", rule="Chia sẻ kế hoạch")
            network.set_rule(connection_id=connection["connectionId"], workspace_id="org_2", rule="Chia sẻ kế hoạch")
            agent = NarnaAgent(workspace=home, tenant_id="org_1", router=ModelRouter(provider="mock"))
            out = agent.ask("Hỏi workspace kết nối: tuần này bên bạn làm việc gì?", capture_skill=False)
            self.assertEqual(out.get("workKind"), "network")
            self.assertIn("Đối tác", out["answer"])
            self.assertIn("Đã gửi", out["answer"])
            messages = network.messages(connection_id=connection["connectionId"], workspace_id="org_1")
            self.assertGreaterEqual(len(messages), 1)

    def test_plain_question_still_reaches_the_agent(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            agent = NarnaAgent(workspace=td, router=ModelRouter(provider="mock"))
            out = agent.ask("Giải thích ngắn việc hôm nay", capture_skill=False)
            self.assertIsNone(out.get("workKind"))
            self.assertTrue(out.get("answer"))


if __name__ == "__main__":
    unittest.main()
