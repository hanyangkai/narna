"""Effective employee config changes the prompt and the run gates."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from uap.action_policy import ActionPolicy, evaluate_tool_action
from uap.company_store import CompanyStore
from uap.employee_config import prompt_lines, resolve_effective_config
from uap.employees import EmployeeStore
from uap.harness_lessons import lesson_lines, record_lesson
from uap.model_router import ModelRouter
from uap.narna_agent import NarnaAgent


def _employee(root: Path) -> dict:
    CompanyStore(root).ensure_default()
    return EmployeeStore(root).list_employees()[0]


class _CaptureRouter(ModelRouter):
    def __init__(self) -> None:
        super().__init__(provider="mock")
        self.prompts: list[str] = []
        self.tool_calls: list[dict] | None = None

    def complete(self, **kwargs):  # type: ignore[no-untyped-def]
        messages = kwargs.get("messages") or []
        self.prompts.append("\n".join(str(item.get("content") or "") for item in messages))
        result = super().complete(**kwargs)
        if self.tool_calls and messages and messages[-1].get("role") == "user":
            result.tool_calls = list(self.tool_calls)
            result.content = ""
            self.tool_calls = None
        return result


class EmployeeConfigTests(unittest.TestCase):
    def test_each_customize_field_changes_effective_config(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            employee = _employee(root)
            employee["profile"].update(
                {
                    "name": "Mai",
                    "avatar": "mai.png",
                    "role": "Content",
                    "tone": "short",
                    "language": "en",
                    "instructions": "Write the brief.",
                    "dos": ["cite sources"],
                    "donts": ["publish"],
                    "goals": ["draft only"],
                    "examples": [{"input": "a", "goodOutput": "b", "badOutput": "c"}],
                }
            )
            employee["equipment"]["skillIds"] = ["company-research"]
            employee["equipment"]["knowledge"] = {"mode": "selected", "docIds": ["doc_1"]}
            employee["equipment"]["connectionIds"] = ["gmail"]
            employee["equipment"]["tools"] = ["memory_search"]
            employee["rules"].update(
                {
                    "requireApprovalFrom": 1,
                    "alwaysAskTools": ["gmail_send"],
                    "blockedTools": ["shell_exec"],
                    "maxStepsPerRun": 4,
                    "monthlyBudgetUsd": 2,
                }
            )
            employee["work"].update(
                {
                    "doneCriteria": ["sources listed"],
                    "checkerEmployeeId": "emp_checker",
                    "outputFormat": "bullets",
                    "schedule": "weekly",
                }
            )
            employee["model"] = {"mode": "workspace-default", "provider": None, "modelId": None}
            EmployeeStore(root).save(employee)
            resolved = resolve_effective_config(root, employee_id=employee["employeeId"])
            config = resolved["config"]
            self.assertEqual(config["name"], "Mai")
            self.assertEqual(config["avatar"], "mai.png")
            self.assertEqual(config["role"], "Content")
            self.assertEqual(config["tone"], "short")
            self.assertEqual(config["language"], "en")
            self.assertIn("Write the brief.", config["instructions"])
            self.assertEqual(config["dos"], ["cite sources"])
            self.assertEqual(config["donts"], ["publish"])
            self.assertEqual(config["goals"], ["draft only"])
            self.assertEqual(config["examples"][0]["goodOutput"], "b")
            self.assertIn("company-research", config["skillIds"])
            self.assertEqual(config["knowledge"]["docIds"], ["doc_1"])
            self.assertEqual(config["connectionIds"], ["gmail"])
            self.assertEqual(config["tools"], ["memory_search"])
            self.assertEqual(config["requireApprovalFrom"], 1)
            self.assertEqual(config["alwaysAskTools"], ["gmail_send"])
            self.assertEqual(config["blockedTools"], ["shell_exec"])
            self.assertEqual(config["maxStepsPerRun"], 4)
            self.assertEqual(config["monthlyBudgetUsd"], 2)
            self.assertEqual(config["doneCriteria"], ["sources listed"])
            self.assertEqual(config["checkerEmployeeId"], "emp_checker")
            self.assertEqual(config["outputFormat"], "bullets")
            self.assertEqual(config["schedule"], "weekly")
            text = "\n".join(prompt_lines(resolved))
            for needle in ("Mai", "mai.png", "short", "cite sources", "gmail", "weekly", "bullets"):
                self.assertIn(needle, text)

            router = _CaptureRouter()
            NarnaAgent(workspace=root, router=router).ask(
                "hello",
                skill_id=employee["skillId"],
                capture_skill=False,
                use_tools=False,
            )
            self.assertTrue(any("Mai" in prompt and "cite sources" in prompt for prompt in router.prompts))

    def test_employee_cannot_loosen_company_approval(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            employee = _employee(root)
            company = CompanyStore(root).get(str(employee["companyId"]))
            assert company is not None
            company["requireApprovalFrom"] = 3
            CompanyStore(root)._write(company)
            employee["rules"]["requireApprovalFrom"] = 4
            EmployeeStore(root).save(employee)
            ActionPolicy(root).save({"requireApprovalFrom": 3})
            resolved = resolve_effective_config(root, employee_id=employee["employeeId"])
            self.assertEqual(resolved["config"]["requireApprovalFrom"], 3)
            gate = evaluate_tool_action(
                root,
                tool="shell_exec",
                args={"command": "ls"},
                require_approval_from=resolved["config"]["requireApprovalFrom"],
            )
            self.assertEqual(gate["decision"], "hold")
            loosened = evaluate_tool_action(
                root,
                tool="shell_exec",
                args={"command": "ls"},
                require_approval_from=4,
            )
            self.assertEqual(loosened["decision"], "hold")

    def test_new_employee_cannot_use_ungranted_connection(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            employee = _employee(root)
            self.assertEqual(employee["equipment"]["connectionIds"], [])
            router = _CaptureRouter()
            router.tool_calls = [{"tool": "gmail_search", "args": {"query": "inbox"}, "id": "call_1"}]
            out = NarnaAgent(workspace=root, router=router).ask(
                "search mail",
                skill_id=employee["skillId"],
                capture_skill=False,
            )
            denied = [item for item in out.get("toolsUsed") or [] if item.get("tool") == "gmail_search"]
            self.assertTrue(denied)
            self.assertEqual(denied[0]["result"].get("code"), "grant_denied")

    def test_migrated_employee_keeps_previous_connections(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            employee = _employee(root)
            employee["equipment"]["connectionIds"] = ["gmail"]
            employee["source"] = {"type": "migrated", "id": employee["skillId"], "version": "1"}
            EmployeeStore(root).save(employee)
            router = _CaptureRouter()
            router.tool_calls = [{"tool": "gmail_search", "args": {"query": "inbox"}, "id": "call_1"}]
            out = NarnaAgent(workspace=root, router=router).ask(
                "search mail",
                skill_id=employee["skillId"],
                capture_skill=False,
            )
            used = [item for item in out.get("toolsUsed") or [] if item.get("tool") == "gmail_search"]
            self.assertTrue(used)
            self.assertNotEqual(used[0]["result"].get("code"), "grant_denied")

    def test_disallowed_model_falls_back_to_workspace_default(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            employee = _employee(root)
            from uap.workspace_lifecycle import ModelPolicyStore

            ModelPolicyStore(root).save(default_mode="cheap", allowed_providers=["openai"])
            employee["model"] = {"mode": "custom", "provider": "other-vendor", "modelId": "x"}
            EmployeeStore(root).save(employee)
            resolved = resolve_effective_config(root, employee_id=employee["employeeId"])
            self.assertEqual(resolved["config"]["model"]["mode"], "workspace-default")
            self.assertEqual(resolved["sources"]["model"], "workspace")

    def test_scheduled_job_uses_the_employee_config(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            employee = _employee(root)
            employee["profile"]["name"] = "Mai"
            employee["profile"]["dos"] = ["cite sources"]
            EmployeeStore(root).save(employee)
            router = _CaptureRouter()
            agent = NarnaAgent(workspace=root, router=router)
            agent.jobs.create(prompt="weekly brief", skill_id=employee["skillId"])
            agent.run_due_jobs()
            self.assertTrue(any("Mai" in prompt and "cite sources" in prompt for prompt in router.prompts))

    def test_lesson_stays_with_the_employee_that_learned_it(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            CompanyStore(root).ensure_default()
            employees = EmployeeStore(root).list_employees()
            first, second = employees[0], employees[1]
            record_lesson(
                root,
                "Check the customer inbox reply",
                {"toolsUsed": [{"tool": "gmail_search", "result": {"ok": False, "error": "Gmail is disconnected"}}]},
                employee_id=first["employeeId"],
            )
            mine = lesson_lines(root, "Draft a customer reply", employee_id=first["employeeId"])
            other = lesson_lines(root, "Draft a customer reply", employee_id=second["employeeId"])
            self.assertTrue(any("Gmail is disconnected" in line for line in mine))
            self.assertEqual(other, [])
            record_lesson(
                root,
                "Check the customer inbox reply",
                {"toolsUsed": [{"tool": "gmail_search", "result": {"ok": False, "error": "legacy lesson"}}]},
            )
            shared = lesson_lines(root, "Draft a customer reply", employee_id=second["employeeId"])
            self.assertTrue(any("legacy lesson" in line for line in shared))


if __name__ == "__main__":
    unittest.main()
