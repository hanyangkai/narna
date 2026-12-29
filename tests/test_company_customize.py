"""Company voice and blocked tools change employee runs."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from uap.company_customize import publish, save_as_template, save_draft
from uap.company_store import CompanyStore
from uap.employee_config import resolve_effective_config
from uap.employees import EmployeeStore
from uap.model_router import ModelRouter
from uap.narna_agent import NarnaAgent


class _CaptureRouter(ModelRouter):
    def __init__(self) -> None:
        super().__init__(provider="mock")
        self.tool_calls: list[dict] | None = None

    def complete(self, **kwargs):  # type: ignore[no-untyped-def]
        messages = kwargs.get("messages") or []
        result = super().complete(**kwargs)
        if self.tool_calls and messages and messages[-1].get("role") == "user":
            result.tool_calls = list(self.tool_calls)
            result.content = ""
            self.tool_calls = None
        return result


class CompanyCustomizeTests(unittest.TestCase):
    def test_company_voice_skips_employees_with_their_own_voice(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            company = CompanyStore(root).ensure_default()
            employees = EmployeeStore(root).list_employees()
            plain, custom = employees[0], employees[1]
            custom["profile"]["tone"] = "formal"
            EmployeeStore(root).save(custom)
            save_draft(root, company["companyId"], {"brand": {"voice": "warm"}}, base_version=1)
            publish(root, company["companyId"])
            plain_cfg = resolve_effective_config(root, employee_id=plain["employeeId"])
            custom_cfg = resolve_effective_config(root, employee_id=custom["employeeId"])
            self.assertEqual(plain_cfg["config"]["tone"], "warm")
            self.assertEqual(plain_cfg["sources"]["tone"], "company")
            self.assertEqual(custom_cfg["config"]["tone"], "formal")
            self.assertEqual(custom_cfg["sources"]["tone"], "employee")

    def test_company_blocked_tool_is_denied_in_chat_company_and_schedule(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            company = CompanyStore(root).ensure_default()
            employee = EmployeeStore(root).list_employees()[0]
            save_draft(root, company["companyId"], {"rules": {"blockedTools": ["memory_search"]}}, base_version=1)
            publish(root, company["companyId"])
            router = _CaptureRouter()
            agent = NarnaAgent(workspace=root, router=router)
            for channel in ("web", "company", "job"):
                router.tool_calls = [{"tool": "memory_search", "args": {"query": "notes"}, "id": "call_1"}]
                out = agent.ask("find notes", skill_id=employee["skillId"], channel=channel, capture_skill=False)
                used = [item for item in out.get("toolsUsed") or [] if item.get("tool") == "memory_search"]
                self.assertTrue(used, channel)
                self.assertIn("blocked", str(used[0]["result"].get("error") or ""))
            agent.jobs.create(prompt="find notes", skill_id=employee["skillId"])
            router.tool_calls = [{"tool": "memory_search", "args": {"query": "notes"}, "id": "call_2"}]
            scheduled = agent.run_due_jobs()
            used = [item for item in ((scheduled[0].get("ask") or {}).get("toolsUsed") or []) if item.get("tool") == "memory_search"]
            self.assertTrue(used)
            self.assertIn("blocked", str(used[0]["result"].get("error") or ""))

    def test_saved_company_template_omits_private_fields(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            company = CompanyStore(root).ensure_default()
            company["documents"] = [{"title": "secret doc"}]
            company["members"] = ["owner"]
            company["connections"] = ["gmail"]
            CompanyStore(root)._write(company)
            template = save_as_template(root, company["companyId"])
            blob = str(template)
            for banned in ("secret doc", "gmail", "members", "documents", "connections"):
                self.assertNotIn(banned, blob)


if __name__ == "__main__":
    unittest.main()
