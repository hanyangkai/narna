"""Employee store, migration, and company isolation."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from uap.agent_builder import create_agent_from_description
from uap.agent_skills import SkillStore
from uap.agent_templates import install_template
from uap.company_store import CompanyStore
from uap.employees import EmployeeStore, migrate_employees


def _legacy_shared_companies(root: Path) -> tuple[str, str, str]:
    skill = install_template(root, "research-analyst")["skill"]
    skill_id = str(skill["skillId"])
    companies = CompanyStore(root)
    ids = []
    for name in ("Company A", "Company B"):
        company_id = f"co_{name[-1].lower()}"
        assignment_id = f"asg_{name[-1].lower()}"
        row = {
            "companyId": company_id,
            "name": name,
            "default": name == "Company A",
            "createdAt": "2026-01-01T00:00:00Z",
            "ceo": {"skillId": skill_id, "name": "AI CEO"},
            "departments": [
                {
                    "departmentId": f"dept_{name[-1].lower()}",
                    "name": "Research",
                    "headSkillId": skill_id,
                    "agentIds": [skill_id],
                }
            ],
            "assignments": [
                {
                    "assignmentId": assignment_id,
                    "role": "Research Analyst",
                    "roleTemplateId": "research-analyst",
                    "skillId": skill_id,
                    "departmentId": f"dept_{name[-1].lower()}",
                }
            ],
        }
        companies._write(row)
        ids.append(company_id)
    return ids[0], ids[1], skill_id


class EmployeeMigrationTests(unittest.TestCase):
    def test_two_companies_from_one_template_get_separate_employees(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            store = CompanyStore(td)
            first = store.deploy_from_template("ai-growth-company", name="Alpha")
            second = store.deploy_from_template("ai-growth-company", name="Beta")
            employees = EmployeeStore(td).list_employees()
            first_ids = {row["employeeId"] for row in employees if row.get("companyId") == first["companyId"]}
            second_ids = {row["employeeId"] for row in employees if row.get("companyId") == second["companyId"]}
            self.assertTrue(first_ids)
            self.assertTrue(second_ids)
            self.assertFalse(first_ids & second_ids)
            target = next(row for row in employees if row["companyId"] == first["companyId"])
            other = next(row for row in employees if row["companyId"] == second["companyId"] and row["source"]["id"] == target["source"]["id"])
            before = other["profile"]["instructions"]
            EmployeeStore(td).update_profile(target["employeeId"], instructions="Only company A should change.")
            refreshed = EmployeeStore(td).get(other["employeeId"])
            self.assertEqual(refreshed["profile"]["instructions"], before)
            self.assertNotEqual(
                SkillStore(td).get(target["skillId"])["body"],
                SkillStore(td).get(other["skillId"])["body"],
            )

    def test_new_default_company_staffs_six_employees(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            company = CompanyStore(td).ensure_default(name="New account")
            employees = EmployeeStore(td).list_employees()
            self.assertEqual(len(employees), 6)
            roles = {row["profile"]["role"] for row in employees}
            self.assertIn("AI CEO", roles)
            available = [
                role
                for dept in company.get("departments") or []
                for role in (dept.get("availableRoles") or [])
            ]
            self.assertGreaterEqual(len(available), 1)
            self.assertTrue(all(row.get("companyId") == company["companyId"] for row in employees))

    def test_migration_is_idempotent_and_keeps_user_agents(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            _legacy_shared_companies(root)
            created = create_agent_from_description(root, "Write a weekly research note")
            skill_id = created["skill"]["skillId"]
            install_template(root, "customer-support")
            first = migrate_employees(root)
            second = migrate_employees(root)
            self.assertEqual(first["after"]["employees"], second["after"]["employees"])
            ids_first = sorted(row["employeeId"] for row in EmployeeStore(root).list_employees())
            ids_second = sorted(row["employeeId"] for row in EmployeeStore(root).list_employees())
            self.assertEqual(ids_first, ids_second)
            kept = [row for row in EmployeeStore(root).list_employees() if row.get("legacySkillId") == skill_id]
            self.assertEqual(len(kept), 1)
            support = [
                row
                for row in EmployeeStore(root).list_employees()
                if (row.get("source") or {}).get("id") == "customer-support"
            ]
            self.assertEqual(support, [])
            employees = EmployeeStore(root).list_employees()
            research = [row for row in employees if row.get("source", {}).get("id") == "research-analyst"]
            self.assertEqual(len(research), 2)
            self.assertNotEqual(research[0]["employeeId"], research[1]["employeeId"])
            self.assertNotEqual(research[0]["skillId"], research[1]["skillId"])

    def test_dry_run_does_not_write_employees(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            _legacy_shared_companies(root)
            result = migrate_employees(root, dry_run=True)
            self.assertTrue(result["dryRun"])
            self.assertEqual(result["before"]["employees"], 0)
            self.assertGreater(result["after"]["employees"], 0)
            self.assertEqual(EmployeeStore(root).list_employees(), [])
            self.assertFalse(any(root.glob(".uap-backup-*")))

    def test_deleted_employee_file_can_be_removed_without_losing_the_record_source(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            CompanyStore(td).ensure_default()
            employee = EmployeeStore(td).list_employees()[0]
            path = Path(td) / ".uap" / "employees" / f"{employee['employeeId']}.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            path.unlink()
            self.assertIsNone(EmployeeStore(td).get(employee["employeeId"]))
            EmployeeStore(td).save(payload)
            self.assertEqual(EmployeeStore(td).get(employee["employeeId"])["employeeId"], employee["employeeId"])
            EmployeeStore(td).delete(employee["employeeId"])
            archived = EmployeeStore(td).get(employee["employeeId"])
            self.assertEqual(archived["status"], "archived")
            self.assertNotIn(employee["employeeId"], {row["employeeId"] for row in EmployeeStore(td).list_employees()})
            restored = EmployeeStore(td).unarchive(employee["employeeId"])
            self.assertEqual(restored["status"], "active")


if __name__ == "__main__":
    unittest.main()
