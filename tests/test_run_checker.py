"""A run is done only when every criterion has real evidence."""

from __future__ import annotations

import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace

from uap.agent_tasks import TaskStore
from uap.company_execution import execute_company_objective
from uap.company_store import CompanyStore
from uap.run_checker import check_run, code_check, score_with_model, unsourced_research
from uap.workspace_ops import NotificationStore


class RunCheckerTests(unittest.TestCase):
    def test_missing_criterion_is_not_done(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            run = {
                "answer": "Draft is ready.",
                "toolTrace": [{"tool": "calculator", "args": {}, "result": {"ok": True}}],
            }
            checked = check_run(
                Path(td),
                run,
                criteria=["Draft exists", "Budget is checked"],
                scores=[{"criterion": "Draft exists", "passed": True, "evidence": "step:0", "fix": ""}],
            )
            self.assertFalse(checked["passed"])
            self.assertIn("Budget is checked", checked["reason"])

    def test_evidence_for_missing_step_is_rejected(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            run = {"answer": "Done", "toolTrace": [{"tool": "uuid", "result": {"ok": True}}]}
            checked = check_run(
                Path(td),
                run,
                criteria=["Id created"],
                scores=[{"criterion": "Id created", "passed": True, "evidence": "step:4", "fix": ""}],
            )
            self.assertFalse(checked["passed"])
            self.assertFalse(checked["results"][0]["passed"])

    def test_company_task_missing_a_criterion_is_not_marked_done(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            company = CompanyStore(root).deploy_from_template("ai-growth-company", name="Check Co")
            objective = CompanyStore(root).add_objective(company["companyId"], title="Write the brief")
            tasks = TaskStore(root)
            task_ids = []
            for dept in company.get("departments") or []:
                created = tasks.create(title=f"{dept.get('name')}: brief")
                path = root / ".uap" / "tasks" / f"{created['taskId']}.json"
                row = json.loads(path.read_text(encoding="utf-8"))
                row["doneCriteria"] = ["Draft exists", "Budget is checked"]
                path.write_text(json.dumps(row, indent=2) + "\n", encoding="utf-8")
                task_ids.append(created["taskId"])
            delegation = CompanyStore(root).record_delegation(
                company["companyId"],
                objective_id=objective["objectiveId"],
                task_ids=task_ids,
                workforce_run_id=None,
            )

            def ask_fn(prompt: str, skill_id: str | None = None) -> dict:
                return {
                    "answer": "The brief is drafted.",
                    "modelsUsed": ["test-live"],
                    "toolsUsed": [{"tool": "calculator", "result": {"ok": True}}],
                    "sessionId": "sess-check",
                }

            def scorer(run: dict, criteria: list[str]) -> list[dict]:
                return [{"criterion": "Draft exists", "passed": True, "evidence": "step:0", "fix": ""}]

            execute_company_objective(
                root,
                company["companyId"],
                objective=objective,
                task_ids=task_ids,
                delegation_id=delegation["delegationId"],
                ask_fn=ask_fn,
                scorer=scorer,
            )
            for task_id in task_ids:
                saved = tasks.get(task_id) or {}
                self.assertNotEqual(saved.get("status"), "done")
                self.assertEqual(saved.get("status"), "blocked")

    def _company(self, root: Path, answer: str, grader: str, plan: str = "Plan") -> tuple[dict, list[dict], list[str]]:
        store = CompanyStore(root)
        company = store.deploy_from_template("ai-growth-company", name="Check Co")
        objective = store.add_objective(company["companyId"], title="Viết kế hoạch bán hàng")
        tasks = TaskStore(root)
        task_ids = [tasks.create(title=str(dept.get("name")))["taskId"] for dept in company["departments"]]
        delegation = store.record_delegation(
            company["companyId"], objective_id=objective["objectiveId"], task_ids=task_ids, workforce_run_id=None
        )
        prompts: list[str] = []

        def ask_fn(prompt: str, skill_id: str | None = None) -> dict:
            prompts.append(prompt)
            text = plan if "Create a short plan" in prompt else answer
            return {"answer": text, "modelsUsed": ["test-live"], "toolsUsed": [], "sessionId": "s"}

        class Router:
            def complete(self, **_kwargs):
                return SimpleNamespace(content=grader)

        finished = execute_company_objective(
            root,
            company["companyId"],
            objective=objective,
            task_ids=task_ids,
            delegation_id=delegation["delegationId"],
            ask_fn=ask_fn,
            router=Router(),
        )
        return finished, [tasks.get(item) or {} for item in task_ids], prompts

    def test_company_apology_is_not_finished_work(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            passed = '{"results":[{"n":1,"passed":true,"evidence":"answer:chưa có thông tin"}]}'
            finished, tasks, _prompts = self._company(Path(td), "Xin lỗi, tôi chưa có thông tin.", passed)
            self.assertEqual(finished["status"], "blocked")
            self.assertTrue(all(task["status"] == "blocked" for task in tasks))

    def test_research_without_a_source_is_not_finished_work(self):
        made_up = "Đã khảo sát 3 đối thủ. Đối thủ 1 (Shop A): 130.000đ. Khoảng giá phổ biến 120.000đ đến 180.000đ."
        passed = '{"results":[{"n":1,"passed":true,"evidence":"answer:khoảng giá phổ biến"}]}'
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            finished, tasks, prompts = self._company(Path(td), made_up, passed)
            self.assertEqual(finished["status"], "blocked")
            self.assertIn("no source was read", finished["blockedReason"])
            self.assertTrue(any("Remove made-up competitors" in item for item in prompts))
        self.assertTrue(unsourced_research({"answer": made_up}))
        self.assertTrue(unsourced_research({"answer": made_up, "toolTrace": [{"tool": "web_search", "result": {"ok": False}}]}))
        self.assertFalse(unsourced_research({"answer": made_up, "toolTrace": [{"tool": "web_fetch", "result": {"ok": True}}]}))
        for honest in (
            "Giá ước tính 120.000đ đến 180.000đ. Anh/chị nên khảo sát 3 đối thủ để kiểm tra lại.",
            "Chưa khảo sát đối thủ. Đây là ước tính.",
        ):
            self.assertFalse(unsourced_research({"answer": honest}))

    def test_a_busy_grader_is_asked_again(self):
        good = SimpleNamespace(content='{"results":[{"n":1,"passed":true,"evidence":"answer:tuần 1 đăng 5 bài"}]}')
        run = {"goal": "g", "answer": "Kế hoạch: tuần 1 đăng 5 bài."}
        for first in (RuntimeError("router HTTP 429: busy"), SimpleNamespace(content="Looks good.")):
            router = mock.Mock()
            router.complete.side_effect = [first, good]
            with mock.patch("uap.run_checker.time.sleep") as sleep:
                self.assertEqual(len(score_with_model(router, run, ["c"])), 1)
            self.assertEqual(sleep.call_count, int(isinstance(first, Exception)))
        router = mock.Mock()
        router.complete.side_effect = RuntimeError("router HTTP 401: key")
        self.assertEqual(score_with_model(router, run, ["c"]), [])
        self.assertEqual(router.complete.call_count, 1)

    def test_an_empty_search_does_not_fail_the_run(self):
        run = {"answer": "Không có nguồn, đây là ước tính.", "toolTrace": [{"tool": "web_search", "result": {"ok": False, "code": "no_results"}}]}
        self.assertIsNone(code_check(run))

    def test_company_result_needs_a_readable_grade(self):
        answer = "Kế hoạch: tuần 1 đăng 5 bài, tuần 2 chạy khuyến mãi 10%."
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            finished, tasks, prompts = self._company(Path(td), answer, "looks good to me")
            self.assertEqual(finished["status"], "blocked")
            self.assertEqual(len(prompts), len(tasks) + 2)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            graded = '```json\n{"results":[{"n":1,"passed":true,"evidence":"answer:tuần 1 đăng 5 bài"}]}\n```'
            finished, tasks, _prompts = self._company(Path(td), answer, graded)
            self.assertEqual(finished["status"], "completed")
            self.assertTrue(all(task["status"] == "done" for task in tasks))

    def test_quote_that_is_not_in_the_answer_is_rejected(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            checked = check_run(
                Path(td),
                {"answer": "Đăng 5 bài trong tuần 1."},
                criteria=["Có lịch đăng"],
                scores=[{"criterion": "Có lịch đăng", "passed": True, "evidence": "answer:đăng 9 bài trong tuần 3"}],
            )
            self.assertFalse(checked["passed"])

    def test_ceo_criteria_are_saved_and_hidden_from_the_plan(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            name = CompanyStore(Path(td)).deploy_from_template("ai-growth-company", name="X")["departments"][0]["name"]
            plan = "Làm trong 2 tuần.\n```json\n" + json.dumps({"criteria": {name: ["Có 3 đối thủ"]}}, ensure_ascii=False) + "\n```"
            finished, tasks, prompts = self._company(Path(td), "Nội dung đủ dài", "{}", plan)
            self.assertEqual(tasks[0]["doneCriteria"], ["Có 3 đối thủ"])
            self.assertEqual(finished["outputs"][0]["answer"], "Làm trong 2 tuần.")
            self.assertIn("Có 3 đối thủ", prompts[1])

    def test_notice_keeps_title_and_link_only(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            from uap.run_checker import notify_run

            notify_run(
                Path(td),
                {
                    "runId": "run_notice",
                    "status": "waiting_approval",
                    "goal": "Call the customer at 0900000000",
                    "answer": "private reply",
                },
            )
            rows = NotificationStore(Path(td)).list_notifications()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["text"], "A decision is needed")
            self.assertEqual(rows[0]["ref"], "/runs/run_notice")
            self.assertNotIn("0900000000", json.dumps(rows))
            self.assertNotIn("private reply", json.dumps(rows))


if __name__ == "__main__":
    unittest.main()
