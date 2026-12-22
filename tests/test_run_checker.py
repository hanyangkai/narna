"""A run is done only when every criterion has real evidence."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from uap.agent_tasks import TaskStore
from uap.company_execution import execute_company_objective
from uap.company_store import CompanyStore
from uap.run_checker import check_run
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
