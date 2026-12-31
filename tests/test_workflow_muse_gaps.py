import tempfile
import unittest
from datetime import datetime, timezone

from uap.agent_jobs import AgentJobStore
from uap.agent_session import AgentSessionStore
from uap.agent_workflows import WorkflowStore, draft_workflow
from uap.narna_agent import NarnaAgent
from uap.model_router import ModelRouter
from uap.run_engine import resume_approval
from uap.workflow_chat import handle_workflow_chat, looks_like_routine_command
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
        self.assertTrue(any(node["type"] == "action" for node in monday["nodes"]))
        self.assertFalse(any(node.get("title") == "Tạo việc" for node in monday["nodes"]))
        morning = draft_workflow("Mỗi sáng viết báo cáo doanh số")
        self.assertEqual(morning["schedule"], "daily 07:30")
        split = draft_workflow("Mỗi ngày lúc 08:00 đọc đơn rồi viết báo cáo")
        actions = [node for node in split["nodes"] if node["type"] == "action"]
        self.assertGreaterEqual(len(actions), 2)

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
            self.assertTrue(any(": xong" in str(item.get("content") or "") for item in messages))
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
            self.assertIn("Chưa lưu và chưa chạy gì", created["answer"])
            self.assertEqual(WorkflowStore(td).list_workflows(), [])
            saved = resume_approval(td, created["pendingApprovalId"])
            self.assertIn("Đã lưu quy trình", saved["ask"]["answer"])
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

    def test_a_new_routine_waits_for_its_time_and_runs_on_command(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            session = AgentSessionStore(td).get_or_create(None, channel="web")
            ran = {"count": 0}

            def runner(workflow_id: str) -> dict:
                ran["count"] += 1
                return WorkflowStore(td).run(
                    workflow_id,
                    ask_fn=lambda prompt: {"answer": f"xong: {prompt}", "sessionId": "s", "dqs": 70},
                )

            created = handle_workflow_chat(
                td,
                "Mỗi sáng viết báo cáo doanh số",
                session_id=session["sessionId"],
                runner=runner,
            )
            self.assertIsNotNone(created)
            resume_approval(td, created["pendingApprovalId"])
            self.assertEqual(ran["count"], 0)
            morning = next(row for row in WorkflowStore(td).list_workflows() if "doanh số" in str(row.get("name") or ""))
            again = handle_workflow_chat(td, "Chạy quy trình " + str(morning.get("name")), runner=runner)
            self.assertEqual(ran["count"], 1)
            self.assertIn("Đã chạy quy trình", again["answer"])

    def test_agent_previews_a_routine_and_saves_it_after_consent(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            session = AgentSessionStore(td).get_or_create(None, channel="web")
            agent = NarnaAgent(workspace=td, router=ModelRouter(provider="mock"))
            reply = agent.ask("Mỗi sáng 7:30 gửi báo cáo", session_id=session["sessionId"], capture_skill=False)
            self.assertEqual(reply["runStatus"], "waiting_approval")
            self.assertIn("mỗi ngày lúc 07:30 (giờ Việt Nam)", reply["answer"])
            self.assertNotIn("daily 07:30", reply["answer"])
            self.assertEqual(WorkflowStore(td).list_workflows(), [])
            approval_id = reply["pendingApprovals"][0]["approvalId"]
            done = resume_approval(td, approval_id, agent=agent)
            self.assertEqual(done["run"]["status"], "done")
            rows = WorkflowStore(td).list_workflows()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].get("runs") or [], [])
            trigger = next(node for node in rows[0]["nodes"] if node["type"] == "trigger")
            self.assertEqual(trigger["timezone"], "Asia/Ho_Chi_Minh")
            again = resume_approval(td, approval_id, agent=agent)
            self.assertFalse(again["continued"])
            self.assertEqual(len(WorkflowStore(td).list_workflows()), 1)

    def test_denied_preview_saves_nothing_and_delete_asks_first(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            preview = handle_workflow_chat(td, "Mỗi sáng viết báo cáo doanh số")
            resume_approval(td, preview["pendingApprovalId"], deny=True)
            self.assertEqual(WorkflowStore(td).list_workflows(), [])
            preview = handle_workflow_chat(td, "Mỗi sáng viết báo cáo doanh số")
            resume_approval(td, preview["pendingApprovalId"])
            name = WorkflowStore(td).list_workflows()[0]["name"]
            asked = handle_workflow_chat(td, "Xóa quy trình " + name)
            self.assertEqual(len(WorkflowStore(td).list_workflows()), 1)
            resume_approval(td, asked["pendingApprovalId"])
            self.assertEqual(WorkflowStore(td).list_workflows(), [])

    def test_ordinary_sentences_do_not_become_routines(self):
        for text in (
            "Khách hỏi mỗi ngày gửi hàng mấy giờ thì trả lời sao",
            "Báo cáo doanh số hàng ngày của tôi có ổn không?",
            "Viết bài giới thiệu kem chống nắng dùng mỗi sáng",
            "Ngày mai họp với khách, tóm tắt giúp anh file này",
            "Mỗi ngày khách hỏi nhiều, viết giúp anh câu trả lời",
            # A page about routines or upcoming work is still a page.
            "Create an office for me: tasks with due dates, upcoming appointments, what waits for my approval, and notes",
            "Create a page in NARNA to manage: orders, and remind me when stock is low",
            "Tạo trang quản lý trong NARNA: quy trình tuyển dụng",
        ):
            self.assertFalse(looks_like_routine_command(text), text)
        for text in ("Tạo quy trình gửi báo cáo", "Mỗi sáng 7:30 gửi báo cáo", "Gửi báo cáo doanh số lúc 7:30 mỗi sáng", "Every morning at 8:00 send me a report"):
            self.assertTrue(looks_like_routine_command(text), text)

    def test_browser_zone_is_used_until_a_profile_is_saved(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            preview = handle_workflow_chat(td, "Every morning at 8:00 send me a report", user_zone="Europe/Paris")
            self.assertIn("Europe/Paris", preview["answer"])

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
