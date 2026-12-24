import tempfile
import unittest
from datetime import datetime, timezone

from uap.agent_jobs import AgentJobStore
from uap.agent_session import AgentSessionStore
from uap.agent_workflows import WorkflowStore, draft_workflow
from uap.narna_agent import NarnaAgent
from uap.model_router import ModelRouter
from uap.workflow_chat import handle_workflow_chat
from uap.workspace_ops import next_schedule_run, parse_schedule, schedule_minutes


class WorkflowMuseGapTests(unittest.TestCase):
    def test_clock_weekday_and_once_schedules(self):
        now = datetime(2026, 12, 24, 1, 0, tzinfo=timezone.utc)  # 08:00 in Asia/Saigon
        daily = next_schedule_run("daily 07:30", "Asia/Saigon", now=now)
        self.assertEqual(daily, "2026-12-25T00:30:00Z")
        monday = next_schedule_run("every monday", "Asia/Saigon", now=now)
        self.assertTrue(str(monday).endswith("Z"))
        self.assertEqual(schedule_minutes("every monday"), 10080)
        self.assertEqual(parse_schedule("weekdays 07:30")["kind"], "weekdays")
        friday = datetime(2026, 12, 25, 2, 0, tzinfo=timezone.utc)  # Friday 09:00 Saigon
        nxt = next_schedule_run("weekdays 07:30", "Asia/Saigon", now=friday)
        self.assertEqual(nxt, "2026-12-28T00:30:00Z")
        once = next_schedule_run("once 2026-12-25 07:30", "Asia/Saigon", now=now)
        self.assertEqual(once, "2026-12-25T00:30:00Z")
        self.assertIsNone(next_schedule_run("once 2026-12-24 07:30", "Asia/Saigon", now=now))
        self.assertEqual(parse_schedule("every thursday 08:15")["kind"], "weekly")

    def test_draft_reads_clock_sources_and_limits(self):
        draft = draft_workflow("Mỗi ngày lúc 07:30 viết báo cáo. Nguồn: bảng doanh số. Không được: gửi email")
        self.assertEqual(draft["schedule"], "daily 07:30")
        self.assertIn("bảng doanh số", draft["sources"])
        self.assertIn("gửi email", draft["boundaries"])
        monday = draft_workflow("Mỗi thứ Hai, nghiên cứu đối thủ và gửi CEO duyệt")
        self.assertEqual(monday["schedule"], "every monday")

    def test_company_pause_delete_and_chat_delivery(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            store = WorkflowStore(td)
            session = AgentSessionStore(td).get_or_create(None, channel="web")
            owned = store.create(
                name="Bao cao cong ty",
                company_id="co_1",
                session_id=session["sessionId"],
                sources="bang doanh so",
                boundaries="khong gui email",
                nodes=[
                    {"type": "trigger", "title": "Lich", "prompt": "daily 07:30", "schedule": "daily 07:30", "timezone": "Asia/Saigon"},
                    {"type": "task", "title": "Viec", "prompt": "Viet bao cao"},
                ],
            )
            other = store.create(
                name="Khac",
                company_id="co_2",
                nodes=[{"type": "task", "title": "Viec", "prompt": "Lam viec"}],
            )
            self.assertEqual([row["workflowId"] for row in store.list_workflows("co_1")], [owned["workflowId"]])
            self.assertTrue(owned.get("nextRunAt"))
            self.assertTrue(store.upcoming("co_1"))
            ran = store.run(
                owned["workflowId"],
                ask_fn=lambda prompt: {"answer": prompt, "sessionId": "s", "dqs": 70},
                deliver=True,
            )
            self.assertEqual(ran["status"], "done")
            messages = AgentSessionStore(td).get(session["sessionId"])["messages"]
            self.assertTrue(any("Kết quả quy trình" in str(item.get("content") or "") for item in messages))
            paused = store.set_paused(owned["workflowId"], True)
            self.assertTrue(paused and paused.get("paused"))
            self.assertFalse(paused.get("scheduleJobId"))
            with self.assertRaises(ValueError):
                store.run(owned["workflowId"], ask_fn=lambda prompt: {"answer": "x"})
            resumed = store.set_paused(owned["workflowId"], False)
            self.assertTrue(resumed and resumed.get("scheduleJobId"))
            self.assertTrue(store.delete(other["workflowId"]))
            self.assertIsNone(store.get(other["workflowId"]))

    def test_once_job_stops_after_it_runs(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            job = AgentJobStore(td).create(
                prompt="workflow:wf_once",
                schedule="once 2099-01-01 07:30",
                timezone="Asia/Saigon",
                every_minutes=1,
            )
            self.assertTrue(job.get("nextRunAt"))
            done = AgentJobStore(td).mark_ran(job["jobId"])
            self.assertFalse(done.get("enabled"))
            self.assertIsNone(done.get("nextRunAt"))

    def test_chat_creates_and_lists_a_routine(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            session = AgentSessionStore(td).get_or_create(None, channel="web")
            created = handle_workflow_chat(
                td,
                "Mỗi ngày lúc 07:30 viết báo cáo sáng",
                session_id=session["sessionId"],
            )
            self.assertIsNotNone(created)
            self.assertIn("Đã tạo quy trình", created["answer"])
            rows = WorkflowStore(td).list_workflows()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].get("sessionId"), session["sessionId"])
            trigger = next(node for node in rows[0]["nodes"] if node["type"] == "trigger")
            self.assertEqual(trigger.get("schedule"), "daily 07:30")
            listed = handle_workflow_chat(td, "Danh sách quy trình sắp chạy")
            self.assertIn(rows[0]["name"], listed["answer"])
            agent = NarnaAgent(workspace=td, router=ModelRouter(provider="mock"))
            reply = agent.ask("Tạm dừng quy trình " + rows[0]["name"], session_id=session["sessionId"], capture_skill=False)
            self.assertIn("tạm dừng", reply["answer"])
            self.assertTrue(WorkflowStore(td).get(rows[0]["workflowId"]).get("paused"))

    def test_deny_stops_a_waiting_routine(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            from uap.run_engine import resume_approval

            store = WorkflowStore(td)
            workflow = store.create(
                name="Can duyet",
                nodes=[
                    {"type": "task", "title": "Nhap", "prompt": "Viet nhap"},
                    {"type": "approval", "title": "Duyet", "prompt": "Xem lai"},
                    {"type": "task", "title": "Gui", "prompt": "Gui di"},
                ],
            )
            held = store.run(workflow["workflowId"], ask_fn=lambda prompt: {"answer": "nhap", "sessionId": "s", "dqs": 70})
            self.assertEqual(held["status"], "waiting_approval")
            resume_approval(td, str(held["pendingApprovalId"]), deny=True)
            denied = store.get(workflow["workflowId"])
            self.assertEqual(denied["status"], "denied")


if __name__ == "__main__":
    unittest.main()
