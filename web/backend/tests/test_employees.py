"""Employee APIs stay inside one account and restore from Postgres."""

from __future__ import annotations

from pathlib import Path

from app.tenants import tenant_workspace
from app.workspace_records import restore_objects, sync_objects
from uap.employees import EmployeeStore


def _account(client, label: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


def test_new_account_lists_six_employees_and_no_skills(client):
    headers = _account(client, "employee-new")
    listed = client.get("/v1/employees", headers=headers)
    assert listed.status_code == 200, listed.text
    employees = listed.json()["employees"]
    assert len(employees) == 6
    assert all(row.get("employeeId") for row in employees)
    assert all("skillId" not in row or row.get("employeeId") for row in employees)
    names = {str((row.get("profile") or {}).get("name") or "") for row in employees}
    assert "AI CEO" in names
    skills = client.get("/v1/agent/skills", headers=headers)
    assert skills.status_code == 200, skills.text
    skill_ids = {row["skillId"] for row in skills.json()["skills"]}
    employee_ids = {row["employeeId"] for row in employees}
    assert skill_ids.isdisjoint(employee_ids)


def test_other_account_cannot_read_employee(client):
    owner = _account(client, "employee-owner")
    other = _account(client, "employee-other")
    listed = client.get("/v1/employees", headers=owner)
    employee_id = listed.json()["employees"][0]["employeeId"]
    hidden = client.get(f"/v1/employees/{employee_id}", headers=other)
    assert hidden.status_code == 404
    visible = client.get(f"/v1/employees/{employee_id}", headers=owner)
    assert visible.status_code == 200
    assert visible.json()["employee"]["employeeId"] == employee_id


def test_migration_twice_keeps_created_agent(client):
    headers = _account(client, "employee-migrate")
    created = client.post(
        "/v1/agent/skills",
        json={"name": "Desk researcher", "body": "Collect sources and cite them.", "tags": ["agent", "builder"]},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    skill_id = created.json()["skill"]["skillId"]
    first = client.get("/v1/employees", headers=headers).json()["employees"]
    second = client.get("/v1/employees", headers=headers).json()["employees"]
    assert sorted(row["employeeId"] for row in first) == sorted(row["employeeId"] for row in second)
    assert any(row.get("legacySkillId") == skill_id for row in second)
    builder = client.get(f"/v1/agent/builder/{skill_id}", headers=headers)
    assert builder.status_code == 200, builder.text
    assert builder.json()["skill"]["skillId"] == skill_id


def test_deleted_employee_file_restores_and_deleted_employee_stays_gone(client, db, owner):
    headers = owner["headers"]
    listed = client.get("/v1/employees", headers=headers)
    assert listed.status_code == 200, listed.text
    employee = listed.json()["employees"][0]
    org_id = owner["org_id"]
    workspace = tenant_workspace(org_id)
    path = Path(workspace) / ".uap" / "employees" / f"{employee['employeeId']}.json"
    assert path.exists()
    path.unlink()
    restore_objects(db, org_id, workspace)
    assert EmployeeStore(workspace).get(employee["employeeId"]) is not None

    deleted = client.delete(f"/v1/employees/{employee['employeeId']}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["status"] == "archived"
    sync_objects(db, org_id, workspace)
    path = Path(workspace) / ".uap" / "employees" / f"{employee['employeeId']}.json"
    if path.exists():
        path.unlink()
    restore_objects(db, org_id, workspace)
    restored = EmployeeStore(workspace).get(employee["employeeId"])
    assert restored is not None
    assert restored["status"] == "archived"
    again = client.get(f"/v1/employees/{employee['employeeId']}", headers=headers)
    assert again.status_code == 404
    listed = client.get("/v1/employees", headers=headers).json()["employees"]
    assert employee["employeeId"] not in {row["employeeId"] for row in listed}


def test_shared_legacy_skill_edit_stays_in_one_company(client, owner):
    from uap.agent_templates import install_template
    from uap.company_store import CompanyStore
    from uap.employees import migrate_employees

    headers = owner["headers"]
    client.get("/v1/employees", headers=headers)
    workspace = tenant_workspace(owner["org_id"])
    skill = install_template(workspace, "seo-specialist")["skill"]
    skill_id = skill["skillId"]
    companies = CompanyStore(workspace)
    for name, company_id, assignment_id, dept_id in (
        ("Legacy A", "co_legacy_a", "asg_legacy_a", "dept_legacy_a"),
        ("Legacy B", "co_legacy_b", "asg_legacy_b", "dept_legacy_b"),
    ):
        companies._write(
            {
                "companyId": company_id,
                "name": name,
                "createdAt": "2026-01-02T00:00:00Z",
                "ceo": {"name": "AI CEO"},
                "departments": [{"departmentId": dept_id, "name": "Content", "headSkillId": skill_id, "agentIds": [skill_id]}],
                "assignments": [
                    {
                        "assignmentId": assignment_id,
                        "role": "SEO Specialist",
                        "roleTemplateId": "seo-specialist",
                        "skillId": skill_id,
                        "departmentId": dept_id,
                    }
                ],
            }
        )
    migrate_employees(workspace)
    rows = [row for row in EmployeeStore(workspace).list_employees() if row.get("legacySkillId") == skill_id]
    assert len(rows) == 2
    assert rows[0]["employeeId"] != rows[1]["employeeId"]
    first = next(row for row in rows if row["companyId"] == "co_legacy_a")
    second = next(row for row in rows if row["companyId"] == "co_legacy_b")
    updated = client.patch(
        f"/v1/agent/builder/{skill_id}?companyId=co_legacy_a",
        json={"instructions": "Only legacy company A changes."},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    refreshed_first = EmployeeStore(workspace).get(first["employeeId"])
    refreshed_second = EmployeeStore(workspace).get(second["employeeId"])
    assert refreshed_first["profile"]["instructions"] == "Only legacy company A changes."
    assert refreshed_second["profile"]["instructions"] != "Only legacy company A changes."
