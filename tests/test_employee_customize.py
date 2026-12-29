"""Drafts stay off the running employee until publish."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from uap.company_store import CompanyStore
from uap.employee_config import resolve_effective_config
from uap.employee_customize import DraftConflict, preview_employee, publish, restore_version, save_draft
from uap.employees import EmployeeStore
from uap.model_router import ModelRouter, RouterResult


class _ToolRouter(ModelRouter):
    def __init__(self) -> None:
        super().__init__(provider="mock")
        self.calls = 0

    def complete(self, **kwargs):  # type: ignore[no-untyped-def]
        self.calls += 1
        return RouterResult(
            content="preview answer",
            model="mock",
            provider="mock",
            task="reason",
            usage={"promptTokens": 1, "completionTokens": 1},
            tool_calls=[{"tool": "gmail_send", "args": {"to": "a@example.com"}}],
        )


class EmployeeCustomizeTests(unittest.TestCase):
    def test_draft_does_not_change_published_config_and_restore_works(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            CompanyStore(root).ensure_default()
            employee = EmployeeStore(root).list_employees()[0]
            original = employee["profile"]["name"]
            saved = save_draft(
                root,
                employee["employeeId"],
                {"profile": {"name": "Mai", "tone": "short"}},
                base_version=int(employee["publishedVersion"]),
            )
            live = resolve_effective_config(root, employee_id=employee["employeeId"])
            draft = resolve_effective_config(root, employee_id=employee["employeeId"], use_draft=True)
            self.assertEqual(live["config"]["name"], original)
            self.assertEqual(draft["config"]["name"], "Mai")
            published = publish(root, employee["employeeId"])
            self.assertEqual(published["profile"]["name"], "Mai")
            self.assertEqual(published["publishedVersion"], 2)
            restored = restore_version(root, employee["employeeId"], 1)
            self.assertEqual(restored["profile"]["name"], original)
            self.assertEqual(restored["publishedVersion"], 3)
            self.assertEqual(saved["draft"]["draftVersion"], 2)

    def test_stale_base_version_does_not_overwrite(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            CompanyStore(root).ensure_default()
            employee = EmployeeStore(root).list_employees()[0]
            save_draft(root, employee["employeeId"], {"profile": {"name": "First"}}, base_version=1)
            with self.assertRaises(DraftConflict):
                save_draft(root, employee["employeeId"], {"profile": {"name": "Second"}}, base_version=1)
            current = EmployeeStore(root).get(employee["employeeId"])
            self.assertEqual(current["draft"]["profile"]["name"], "First")

    def test_preview_does_not_run_requested_tools(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            CompanyStore(root).ensure_default()
            employee = EmployeeStore(root).list_employees()[0]
            router = _ToolRouter()
            preview = preview_employee(root, employee["employeeId"], "send the mail", router)
            self.assertEqual(preview["published"]["requestedTools"], ["gmail_send"])
            self.assertEqual(preview["published"]["executedTools"], [])
            self.assertEqual(preview["draft"]["executedTools"], [])
            self.assertEqual(preview["sideEffects"], [])
            self.assertFalse((root / ".uap" / "approvals").exists())


if __name__ == "__main__":
    unittest.main()
