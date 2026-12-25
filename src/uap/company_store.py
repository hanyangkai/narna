"""Company instances, objectives, and delegations. Templates stay immutable."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .agent_departments import DepartmentStore
from .agent_skills import SkillStore
from .agent_tasks import TaskStore
from .agent_templates import get_template
from .company_templates import get_company_template
from .ids import new_id
from .online_sales_roles import role_for_department
from .org_profile import OrgProfileStore
from .workspace_ops import GoalStore

_CO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_SOURCE_RE = re.compile(r"https?://|source:|nguồn", re.I)
_KPI_DEPARTMENT = {
    "research-briefs": "research",
    "approved-drafts": "content",
    "qualified-leads": "sales",
    "weekly-report": "analytics",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class CompanyStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "companies"
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, company_id: str) -> Path:
        if not _CO_ID_RE.fullmatch(str(company_id or "")):
            raise ValueError("invalid company id")
        return self.root / f"{company_id}.json"

    def _write(self, row: dict[str, Any]) -> None:
        row["updatedAt"] = _now()
        write_text_atomic(self._path(str(row["companyId"])),
            json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    def get(self, company_id: str) -> dict[str, Any] | None:
        try:
            path = self._path(company_id)
        except ValueError:
            return None
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def list_companies(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for path in self.root.glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(row, dict) and row.get("companyId"):
                rows.append(row)
        rows.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
        return rows

    def ensure_default(self, *, name: str = "", principal: str | None = None) -> dict[str, Any]:
        existing = self.list_companies()
        marked = next((row for row in existing if row.get("default")), None)
        from .company_skills import ensure_base_skills

        if marked:
            ensure_base_skills(self.workspace)
            return marked
        if existing:
            chosen = min(existing, key=lambda item: str(item.get("createdAt") or item.get("updatedAt") or ""))
            chosen["default"] = True
            self._write(chosen)
            ensure_base_skills(self.workspace)
            return chosen
        label = " ".join(str(name or "").split())[:120]
        row = self.deploy_from_template(
            "ai-growth-company",
            name=label or "AI Company",
            principal=principal,
        )
        row["default"] = True
        self._write(row)
        ensure_base_skills(self.workspace)
        return row

    def deploy_from_template(
        self,
        template_id: str,
        *,
        name: str = "",
        about: str = "",
        industry: str = "",
        principal: str | None = None,
    ) -> dict[str, Any]:
        template = get_company_template(template_id)
        if template is None:
            raise KeyError(template_id)
        if not template.get("deployable"):
            raise ValueError(str(template.get("blockedReason") or "template is not deployable yet"))
        return self._provision(
            template=template,
            name=name or str(template["name"]),
            about=about or str(template.get("purpose") or ""),
            industry=industry or str(template.get("industry") or ""),
            principal=principal,
            custom=False,
        )

    def deploy_custom(
        self,
        *,
        name: str,
        industry: str = "",
        about: str = "",
        department_names: list[str] | None = None,
        principal: str | None = None,
    ) -> dict[str, Any]:
        cleaned = " ".join(str(name or "").split())[:120]
        if not cleaned:
            raise ValueError("name is required")
        names = [str(item).strip() for item in (department_names or []) if str(item).strip()][:8]
        if not names:
            names = ["Operations"]
        template = {
            "templateId": "custom",
            "version": "1.0.0",
            "name": cleaned,
            "industry": industry,
            "purpose": about,
            "ceoRoleTemplateId": "ceo-assistant",
            "departments": [
                {
                    "key": f"dept-{idx}",
                    "name": dept,
                    "headRoleTemplateId": role_for_department(dept),
                    "roleTemplateIds": [role_for_department(dept)],
                    "responsibilities": ["Own this department's assigned work"],
                }
                for idx, dept in enumerate(names, 1)
            ],
            "kpis": [{"kpiId": "open-work", "name": "Open work tracked", "target": "Tasks stay visible"}],
            "requiredConnectors": [],
            "optionalConnectors": [],
            "approvalPolicies": ["Consequential actions require human approval"],
        }
        return self._provision(
            template=template,
            name=cleaned,
            about=about,
            industry=industry,
            principal=principal,
            custom=True,
        )

    def _provision(
        self,
        *,
        template: dict[str, Any],
        name: str,
        about: str,
        industry: str,
        principal: str | None,
        custom: bool,
    ) -> dict[str, Any]:
        from .employees import EmployeeStore, materialize_role_skill, new_employee

        departments = DepartmentStore(self.workspace)
        members = [principal] if principal else []
        employees = EmployeeStore(self.workspace)
        company_id = new_id("co")
        ceo_skill = materialize_role_skill(self.workspace, str(template["ceoRoleTemplateId"]))
        dept_rows: list[dict[str, Any]] = []
        assignments: list[dict[str, Any]] = []
        reporting: list[dict[str, Any]] = []

        ceo_assignment = {
            "assignmentId": new_id("asg"),
            "role": "AI CEO",
            "roleTemplateId": template["ceoRoleTemplateId"],
            "skillId": ceo_skill.get("skillId"),
            "legacySkillId": ceo_skill.get("skillId"),
            "departmentId": None,
            "reportsTo": None,
        }
        ceo_row = new_employee(
            company_id=company_id,
            department_id=None,
            skill=ceo_skill,
            legacy_skill_id=str(ceo_skill.get("skillId") or ""),
            source_type="template",
            source_id=str(template["ceoRoleTemplateId"]),
            role="AI CEO",
            migration_key=f"assignment:{company_id}:{ceo_assignment['assignmentId']}",
            connection_ids=[],
        )
        ceo_row["profile"]["name"] = "AI CEO"
        ceo_row["profile"]["role"] = "AI CEO"
        ceo_employee = employees.save(ceo_row)
        ceo_assignment["employeeId"] = ceo_employee["employeeId"]
        assignments.append(ceo_assignment)

        for spec in template.get("departments") or []:
            dept = departments.create(name=str(spec.get("name") or "Department"), members=members)
            skill_ids: list[str] = []
            employee_ids: list[str] = []
            head_skill_id = None
            head_employee_id = None
            available: list[dict[str, Any]] = []
            role_ids = [str(role_id) for role_id in (spec.get("roleTemplateIds") or [])]
            head_role = str(spec.get("headRoleTemplateId") or "")
            # New companies start with the department head. Other template roles stay available to add.
            staffed = [head_role] if head_role in role_ids else role_ids[:1]
            for role_id in role_ids:
                template_row = get_template(role_id)
                if template_row is None:
                    continue
                if role_id not in staffed:
                    available.append({"roleTemplateId": role_id, "name": template_row.get("name") or role_id})
                    continue
                skill = materialize_role_skill(self.workspace, role_id)
                skill_id = str(skill.get("skillId") or "")
                if skill_id:
                    skill_ids.append(skill_id)
                assignment = {
                    "assignmentId": new_id("asg"),
                    "role": skill.get("name") or role_id,
                    "roleTemplateId": role_id,
                    "skillId": skill_id,
                    "legacySkillId": skill_id,
                    "departmentId": dept["departmentId"],
                    "reportsTo": ceo_assignment["assignmentId"],
                }
                employee = employees.save(
                    new_employee(
                        company_id=company_id,
                        department_id=dept["departmentId"],
                        skill=skill,
                        legacy_skill_id=skill_id,
                        source_type="template",
                        source_id=role_id,
                        role=str(skill.get("name") or role_id),
                        migration_key=f"assignment:{company_id}:{assignment['assignmentId']}",
                        connection_ids=[],
                    )
                )
                assignment["employeeId"] = employee["employeeId"]
                employee_ids.append(employee["employeeId"])
                assignments.append(assignment)
                reporting.append(
                    {
                        "from": assignment["assignmentId"],
                        "to": ceo_assignment["assignmentId"],
                    }
                )
                if role_id == head_role or head_skill_id is None:
                    head_skill_id = skill_id
                    head_employee_id = employee["employeeId"]
            departments.update(dept["departmentId"], agent_ids=skill_ids)
            dept_rows.append(
                {
                    "departmentId": dept["departmentId"],
                    "key": spec.get("key"),
                    "name": dept["name"],
                    "headSkillId": head_skill_id,
                    "headEmployeeId": head_employee_id,
                    "agentIds": skill_ids,
                    "employeeIds": employee_ids,
                    "availableRoles": available,
                    "responsibilities": list(spec.get("responsibilities") or []),
                    "checks": list(spec.get("checks") or []),
                }
            )

        goals = GoalStore(self.workspace)
        kpi_rows = []
        for kpi in template.get("kpis") or []:
            goal = goals.add(
                title=str(kpi.get("name") or "KPI"),
                target=str(kpi.get("target") or ""),
                kpi=str(kpi.get("kpiId") or ""),
                company_id=company_id,
            )
            kpi_rows.append({**kpi, "goalId": goal.get("goalId")})

        profile = OrgProfileStore(self.workspace)
        current = profile.get()
        if not str(current.get("name") or "").strip():
            profile.save(name=name, industry=industry, about=about, timezone_name=str(current.get("timezone") or "UTC"))

        row = {
            "companyId": company_id,
            "name": " ".join(str(name).split())[:120],
            "about": str(about or "").strip()[:800],
            "industry": " ".join(str(industry or "").split())[:80],
            "templateId": template.get("templateId"),
            "templateVersion": template.get("version"),
            "custom": custom,
            "status": "deployed",
            "ceo": {
                "assignmentId": ceo_assignment["assignmentId"],
                "skillId": ceo_skill.get("skillId"),
                "employeeId": ceo_assignment.get("employeeId"),
                "roleTemplateId": template["ceoRoleTemplateId"],
                "name": "AI CEO",
            },
            "departments": dept_rows,
            "assignments": assignments,
            "reportingLines": reporting,
            "kpis": kpi_rows,
            "objectives": [],
            "delegations": [],
            "requiredConnectors": list(template.get("requiredConnectors") or []),
            "optionalConnectors": list(template.get("optionalConnectors") or []),
            "approvalPolicies": list(template.get("approvalPolicies") or []),
            "disclaimer": template.get("disclaimer"),
            "createdAt": _now(),
            "updatedAt": _now(),
        }
        self._write(row)
        from .company_skills import ensure_base_skills

        ensure_base_skills(self.workspace)
        return row

    def update_context(
        self,
        company_id: str,
        *,
        name: str | None = None,
        about: str | None = None,
        industry: str | None = None,
    ) -> dict[str, Any] | None:
        row = self.get(company_id)
        if not row:
            return None
        if name is not None:
            cleaned = " ".join(str(name).split())[:120]
            if not cleaned:
                raise ValueError("name is required")
            row["name"] = cleaned
        if about is not None:
            row["about"] = str(about).strip()[:800]
        if industry is not None:
            row["industry"] = " ".join(str(industry).split())[:80]
        self._write(row)
        return row

    def delete(self, company_id: str) -> bool:
        row = self.get(company_id)
        if not row:
            return False
        if row.get("default"):
            raise ValueError("default company cannot be deleted")
        self._path(company_id).unlink()
        return True

    def add_department(
        self,
        company_id: str,
        *,
        name: str,
        principal: str | None = None,
    ) -> dict[str, Any]:
        row = self.get(company_id)
        if not row:
            raise KeyError(company_id)
        members = [principal] if principal else []
        dept = DepartmentStore(self.workspace).create(name=name, members=members)
        departments = list(row.get("departments") or [])
        if len(departments) >= 12:
            DepartmentStore(self.workspace).delete(str(dept["departmentId"]))
            raise ValueError("a company can have at most 12 departments")
        departments.append(
            {
                "departmentId": dept["departmentId"],
                "name": dept["name"],
                "headSkillId": None,
                "agentIds": [],
                "responsibilities": [],
            }
        )
        row["departments"] = departments
        self._write(row)
        return dept

    def update_department(
        self,
        company_id: str,
        department_id: str,
        *,
        name: str | None = None,
        agent_ids: list[str] | None = None,
        head_skill_id: str | None = None,
    ) -> dict[str, Any]:
        row = self.get(company_id)
        if not row:
            raise KeyError(company_id)
        departments = list(row.get("departments") or [])
        match = next((item for item in departments if str(item.get("departmentId")) == department_id), None)
        if match is None:
            raise KeyError(department_id)
        stored = DepartmentStore(self.workspace).update(
            department_id,
            name=name,
            agent_ids=agent_ids,
        )
        if stored is None:
            raise KeyError(department_id)
        if name is not None:
            match["name"] = stored.get("name")
        if agent_ids is not None:
            match["agentIds"] = list(stored.get("agentIds") or [])
        if head_skill_id is not None:
            cleaned = str(head_skill_id).strip()
            match["headSkillId"] = cleaned or None
        row["departments"] = departments
        self._write(row)
        snapshot = self.snapshot(company_id) or row
        return next(item for item in snapshot.get("departments") or [] if str(item.get("departmentId")) == department_id)

    def remove_department(self, company_id: str, department_id: str) -> None:
        row = self.get(company_id)
        if not row:
            raise KeyError(company_id)
        departments = list(row.get("departments") or [])
        if not any(str(item.get("departmentId")) == department_id for item in departments):
            raise KeyError(department_id)
        row["departments"] = [item for item in departments if str(item.get("departmentId")) != department_id]
        self._write(row)
        DepartmentStore(self.workspace).delete(department_id)

    def add_objective(self, company_id: str, *, title: str, detail: str = "") -> dict[str, Any]:
        row = self.get(company_id)
        if not row:
            raise KeyError(company_id)
        cleaned = " ".join(str(title or "").split())[:240]
        if not cleaned:
            raise ValueError("title is required")
        objective = {
            "objectiveId": new_id("obj"),
            "title": cleaned,
            "detail": str(detail or "").strip()[:2000],
            "status": "open",
            "createdAt": _now(),
        }
        row.setdefault("objectives", []).insert(0, objective)
        self._write(row)
        return objective

    def record_delegation(
        self,
        company_id: str,
        *,
        objective_id: str,
        task_ids: list[str],
        workforce_run_id: str | None,
    ) -> dict[str, Any]:
        row = self.get(company_id)
        if not row:
            raise KeyError(company_id)
        objective = next((item for item in row.get("objectives") or [] if item.get("objectiveId") == objective_id), None)
        if objective is None:
            raise ValueError("objective not found")
        delegation = {
            "delegationId": new_id("dlg"),
            "objectiveId": objective_id,
            "taskIds": task_ids,
            "workforceRunId": workforce_run_id,
            "status": "delegated",
            "createdAt": _now(),
        }
        objective["status"] = "delegated"
        row.setdefault("delegations", []).insert(0, delegation)
        self._write(row)
        return delegation

    def mark_delegation_running(self, company_id: str, delegation_id: str) -> dict[str, Any]:
        row = self.get(company_id)
        if not row:
            raise KeyError(company_id)
        delegation = next((item for item in row.get("delegations") or [] if item.get("delegationId") == delegation_id), None)
        if delegation is None:
            raise ValueError("delegation not found")
        if delegation.get("status") in {"completed", "blocked", "failed"}:
            return delegation
        delegation["status"] = "running"
        objective = next(
            (item for item in row.get("objectives") or [] if item.get("objectiveId") == delegation.get("objectiveId")),
            None,
        )
        if objective is not None:
            objective["status"] = "running"
        self._write(row)
        return delegation

    def finish_delegation(
        self,
        company_id: str,
        delegation_id: str,
        *,
        status: str,
        outputs: list[dict[str, Any]],
        blocked_reason: str | None = None,
    ) -> dict[str, Any]:
        row = self.get(company_id)
        if not row:
            raise KeyError(company_id)
        delegation = next((item for item in row.get("delegations") or [] if item.get("delegationId") == delegation_id), None)
        if delegation is None:
            raise ValueError("delegation not found")
        delegation["status"] = status
        delegation["outputs"] = outputs
        delegation["blockedReason"] = blocked_reason
        objective = next(
            (item for item in row.get("objectives") or [] if item.get("objectiveId") == delegation.get("objectiveId")),
            None,
        )
        if objective is not None:
            objective["status"] = status
        self._write(row)
        return delegation

    def note_queued_drafts(self, company_id: str, delegation_id: str, queued: dict[str, Any]) -> None:
        """Remember how many posts of a run went to the approval lists, so they go there only once."""
        row = self.get(company_id)
        for item in (row or {}).get("delegations") or []:
            if item.get("delegationId") == delegation_id:
                item["queued"] = queued
                self._write(row)
                return

    def snapshot(self, company_id: str) -> dict[str, Any] | None:
        row = self.get(company_id)
        if not row:
            return None
        from .approval_store import ApprovalStore
        from .cost_ledger import CostLedger
        from .workforce import WorkforceStore

        departments = {item["departmentId"]: item for item in DepartmentStore(self.workspace).list_departments()}
        skills = {str(item.get("skillId")): item for item in SkillStore(self.workspace).list_skills()}
        tasks = TaskStore(self.workspace).list_tasks()
        company_task_ids = {
            task_id
            for delegation in row.get("delegations") or []
            for task_id in (delegation.get("taskIds") or [])
        }
        company_tasks = [task for task in tasks if task.get("taskId") in company_task_ids]
        run_ids = {item.get("workforceRunId") for item in row.get("delegations") or [] if item.get("workforceRunId")}
        runs = [run for run in WorkforceStore(self.workspace).list_runs() if run.get("runId") in run_ids]
        live_departments = []
        for dept in row.get("departments") or []:
            stored = departments.get(str(dept.get("departmentId"))) or {}
            live_departments.append(
                {
                    **dept,
                    "name": stored.get("name") or dept.get("name"),
                    "agentIds": stored.get("agentIds") or dept.get("agentIds") or [],
                    "employeeIds": dept.get("employeeIds") or [],
                    "headEmployeeId": dept.get("headEmployeeId"),
                    "availableRoles": dept.get("availableRoles") or [],
                    "agents": [
                        {
                            "skillId": skill_id,
                            "name": (skills.get(skill_id) or {}).get("name") or skill_id,
                        }
                        for skill_id in (stored.get("agentIds") or dept.get("agentIds") or [])
                    ],
                }
            )
        approvals = ApprovalStore(self.workspace).list_approvals(status="pending")
        costs = CostLedger(self.workspace).summary(company_id=company_id)
        snapshot = {
            **row,
            "departments": live_departments,
            "tasks": company_tasks,
            "workforceRuns": runs,
            "pendingApprovals": approvals[:12],
            "costs": costs,
            "openTaskCount": len([task for task in company_tasks if task.get("status") != "done"]),
            "pendingApprovalCount": len(approvals),
        }
        snapshot["kpis"] = measure_company_kpis(snapshot)
        return snapshot


def _department_tasks(company: dict[str, Any], tasks: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    department = next((item for item in company.get("departments") or [] if item.get("key") == key), None)
    if department is None:
        return []
    prefix = f"{department.get('name')}:"
    return [task for task in tasks if str(task.get("title") or "").startswith(prefix)]


def _task_evidence(company: dict[str, Any], task: dict[str, Any], department_name: str) -> str:
    chunks = [str(task.get("detail") or "")]
    task_id = task.get("taskId")
    for delegation in company.get("delegations") or []:
        if task_id not in (delegation.get("taskIds") or []):
            continue
        for output in delegation.get("outputs") or []:
            title = str(output.get("title") or output.get("role") or "")
            if department_name and title and department_name.lower() not in title.lower():
                continue
            chunks.append(str(output.get("answer") or ""))
    return "\n".join(chunks)


def measure_company_kpis(company: dict[str, Any]) -> list[dict[str, Any]]:
    """Count KPI results from stored company tasks and delegation outputs. Do not invent sales figures."""
    tasks = list(company.get("tasks") or [])
    objectives = list(company.get("objectives") or [])
    measured: list[dict[str, Any]] = []
    for kpi in company.get("kpis") or []:
        row = dict(kpi)
        kpi_id = str(row.get("kpiId") or "")
        department_key = _KPI_DEPARTMENT.get(kpi_id)
        if kpi_id == "open-work" or not department_key:
            open_count = len([task for task in tasks if task.get("status") != "done"])
            done = len([task for task in tasks if task.get("status") == "done"])
            row["measuredValue"] = open_count if kpi_id == "open-work" else done
            row["measuredDone"] = done
            row["measuredTotal"] = len(tasks)
            row["measuredCited"] = None
            row["measuredObjectives"] = len(objectives)
            measured.append(row)
            continue
        department = next((item for item in company.get("departments") or [] if item.get("key") == department_key), None)
        dept_tasks = _department_tasks(company, tasks, department_key)
        done_tasks = [task for task in dept_tasks if task.get("status") == "done"]
        cited = None
        if kpi_id == "research-briefs":
            department_name = str((department or {}).get("name") or "")
            cited = len([
                task for task in done_tasks
                if _SOURCE_RE.search(_task_evidence(company, task, department_name))
            ])
        row["measuredValue"] = cited if cited is not None else len(done_tasks)
        row["measuredDone"] = len(done_tasks)
        row["measuredTotal"] = len(dept_tasks)
        row["measuredCited"] = cited
        row["measuredObjectives"] = len(objectives)
        measured.append(row)
    return measured
