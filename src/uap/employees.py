"""AI employees. Skills stay procedures; each company position owns one employee."""

from __future__ import annotations

import json
import re
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .ids import new_id

_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_AGENT_TAGS = {"builder", "agent-builder"}


def _lock_for(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _LOCKS[key] = lock
        return lock


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _tags(row: dict[str, Any] | None) -> set[str]:
    return {str(tag) for tag in ((row or {}).get("tags") or [])}


def is_user_agent(skill: dict[str, Any] | None) -> bool:
    tags = _tags(skill)
    return bool(tags & _AGENT_TAGS) or ("agent" in tags and "builder" in tags)


def is_template_skill(skill: dict[str, Any] | None) -> bool:
    return "agent-template" in _tags(skill)


def _connected_ids(workspace: Path) -> list[str]:
    try:
        from .universal_connect.runtime import list_accounts
    except Exception:
        return []
    rows = []
    for row in list_accounts(workspace):
        if row.get("status") == "connected" and row.get("connectorId"):
            rows.append(str(row["connectorId"]))
    return rows


def _granted_ids(workspace: Path, skill_id: str) -> list[str] | None:
    try:
        from .universal_connect.grants import load_grants
    except Exception:
        return None
    grants = load_grants(workspace).get("agents") or {}
    if skill_id not in grants:
        return None
    return [str(item) for item in (grants.get(skill_id) or [])]


class EmployeeStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "employees"
        self.versions = self.workspace / ".uap" / "employee-versions"
        self.tombstones = self.root / ".deleted"
        self._lock = _lock_for(self.workspace / ".uap" / "employees")

    def _path(self, employee_id: str) -> Path:
        if not _SAFE_ID.fullmatch(str(employee_id or "")):
            raise ValueError("invalid employee id")
        return self.root / f"{employee_id}.json"

    def _write_json(self, path: Path, row: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(path)

    def get(self, employee_id: str, *, include_archived: bool = True) -> dict[str, Any] | None:
        try:
            path = self._path(employee_id)
        except ValueError:
            return None
        if not path.exists():
            return None
        row = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(row, dict):
            return None
        if not include_archived and row.get("status") == "archived":
            return None
        return row

    def list_employees(self, *, company_id: str | None = None, include_archived: bool = False) -> list[dict[str, Any]]:
        if not self.root.exists():
            return []
        rows: list[dict[str, Any]] = []
        for path in self.root.glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(row, dict) or not row.get("employeeId"):
                continue
            if not include_archived and row.get("status") == "archived":
                continue
            if company_id and str(row.get("companyId") or "") != company_id:
                continue
            rows.append(row)
        rows.sort(key=lambda item: (str(item.get("companyId") or ""), str((item.get("profile") or {}).get("name") or "")))
        return rows

    def deleted_ids(self) -> set[str]:
        if not self.tombstones.exists():
            return set()
        return {path.stem for path in self.tombstones.glob("*.json")}

    def save(self, row: dict[str, Any]) -> dict[str, Any]:
        employee_id = str(row.get("employeeId") or "")
        if not _SAFE_ID.fullmatch(employee_id):
            raise ValueError("invalid employee id")
        with self._lock:
            row = dict(row)
            row["updatedAt"] = _now()
            self._write_json(self._path(employee_id), row)
            version = int(row.get("publishedVersion") or 1)
            version_path = self.versions / employee_id / f"{version}.json"
            if not version_path.exists():
                self._write_json(version_path, row)
            tomb = self.tombstones / f"{employee_id}.json"
            if tomb.exists():
                tomb.unlink()
            return row

    def delete(self, employee_id: str) -> bool:
        return self.archive(employee_id)

    def archive(self, employee_id: str) -> bool:
        row = self.get(employee_id)
        if not row or row.get("status") == "archived":
            return False
        row["status"] = "archived"
        self.save(row)
        return True

    def unarchive(self, employee_id: str) -> dict[str, Any] | None:
        row = self.get(employee_id)
        if not row or row.get("status") != "archived":
            return None
        row["status"] = "active"
        return self.save(row)

    def update_profile(self, employee_id: str, **fields: Any) -> dict[str, Any]:
        row = self.get(employee_id)
        if not row:
            raise KeyError(employee_id)
        profile = dict(row.get("profile") or {})
        for key in ("name", "role", "instructions", "language", "tone", "avatar"):
            if key in fields and fields[key] is not None:
                profile[key] = fields[key]
        row["profile"] = profile
        skill_id = str(row.get("skillId") or "")
        if skill_id and ("instructions" in fields or "name" in fields):
            from .agent_skills import SkillStore

            skill = SkillStore(self.workspace).get(skill_id)
            if skill:
                SkillStore(self.workspace).save(
                    skill_id=skill_id,
                    name=str(profile.get("name") or skill.get("name") or skill_id),
                    body=str(profile.get("instructions") or skill.get("body") or ""),
                    tags=list(skill.get("tags") or []),
                    description=str(skill.get("description") or ""),
                    when_to_use=str(skill.get("whenToUse") or ""),
                )
        return self.save(row)

    def find_by_migration_key(self, key: str) -> dict[str, Any] | None:
        for row in self.list_employees(include_archived=True):
            if str(row.get("migrationKey") or "") == key:
                return row
        return None

    def matches_skill(self, skill_id: str) -> list[dict[str, Any]]:
        wanted = str(skill_id or "")
        return [
            row
            for row in self.list_employees(include_archived=True)
            if wanted and wanted in {str(row.get("skillId") or ""), str(row.get("legacySkillId") or "")}
        ]


def new_employee(
    *,
    company_id: str | None,
    department_id: str | None,
    skill: dict[str, Any],
    legacy_skill_id: str,
    source_type: str,
    source_id: str,
    source_version: str = "1",
    role: str = "",
    migration_key: str = "",
    connection_ids: list[str] | None = None,
    spec: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spec = spec or {}
    now = _now()
    name = str(spec.get("name") or skill.get("name") or role or "Employee")
    instructions = str(spec.get("instructions") or skill.get("body") or "")
    return {
        "employeeId": new_id("emp"),
        "companyId": company_id,
        "departmentId": department_id,
        "skillId": skill.get("skillId"),
        "legacySkillId": legacy_skill_id,
        "migrationKey": migration_key,
        "source": {"type": source_type, "id": source_id, "version": source_version},
        "status": "active",
        "publishedVersion": 1,
        "draft": None,
        "profile": {
            "name": name,
            "avatar": "",
            "role": str(spec.get("role") or role or name),
            "language": "vi",
            "tone": "",
            "instructions": instructions,
            "dos": [],
            "donts": [],
            "goals": list(spec.get("objectives") or []),
            "examples": [],
        },
        "equipment": {
            "skillIds": [],
            "knowledge": {"mode": "company", "docIds": []},
            "connectionIds": list(connection_ids or []),
            "tools": list(spec.get("tools") or []),
        },
        "rules": {
            "requireApprovalFrom": 3,
            "alwaysAskTools": [],
            "blockedTools": [],
            "maxStepsPerRun": 12,
            "monthlyBudgetUsd": None,
        },
        "model": {"mode": "workspace-default", "provider": None, "modelId": None},
        "work": {"doneCriteria": [], "checkerEmployeeId": None, "outputFormat": ""},
        "createdAt": now,
        "updatedAt": now,
    }


def copy_skill(workspace: str | Path, skill: dict[str, Any]) -> dict[str, Any]:
    from .agent_skills import SkillStore

    return SkillStore(workspace).save(
        name=str(skill.get("name") or "Employee"),
        body=str(skill.get("body") or ""),
        tags=[str(tag) for tag in (skill.get("tags") or [])][:8],
        description=str(skill.get("description") or ""),
        when_to_use=str(skill.get("whenToUse") or ""),
    )


def materialize_role_skill(workspace: str | Path, template_id: str) -> dict[str, Any]:
    from .agent_templates import install_template

    installed = install_template(workspace, template_id)
    return copy_skill(workspace, installed["skill"])


def default_company_id(workspace: str | Path) -> str | None:
    from .company_store import CompanyStore

    companies = CompanyStore(workspace).list_companies()
    marked = next((row for row in companies if row.get("default")), None)
    if marked:
        return str(marked.get("companyId") or "") or None
    if not companies:
        return None
    oldest = min(companies, key=lambda item: str(item.get("createdAt") or item.get("updatedAt") or ""))
    return str(oldest.get("companyId") or "") or None


def resolve_employee(
    workspace: str | Path,
    skill_or_employee_id: str,
    *,
    company_id: str | None = None,
) -> dict[str, Any] | None:
    store = EmployeeStore(workspace)
    direct = store.get(skill_or_employee_id)
    if direct:
        return direct
    matches = store.matches_skill(skill_or_employee_id)
    if company_id:
        matches = [row for row in matches if str(row.get("companyId") or "") == company_id]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        fallback = company_id or default_company_id(workspace)
        chosen = [row for row in matches if str(row.get("companyId") or "") == str(fallback or "")]
        if len(chosen) == 1:
            return chosen[0]
        return None
    return None


def resolve_skill_id(
    workspace: str | Path,
    skill_id: str,
    *,
    company_id: str | None = None,
) -> str:
    employee = resolve_employee(workspace, skill_id, company_id=company_id)
    if employee and employee.get("skillId"):
        return str(employee["skillId"])
    return skill_id


def ensure_employee_for_skill(
    workspace: str | Path,
    skill: dict[str, Any],
    *,
    company_id: str | None = None,
    department_id: str | None = None,
    migrated: bool = True,
) -> dict[str, Any]:
    store = EmployeeStore(workspace)
    skill_id = str(skill.get("skillId") or "")
    key = f"skill:{skill_id}"
    existing = store.find_by_migration_key(key)
    if existing:
        return existing
    matches = [row for row in store.matches_skill(skill_id) if not company_id or row.get("companyId") == company_id]
    if matches:
        return matches[0]
    from .agent_builder import AgentSpecStore

    target_company = company_id or default_company_id(workspace)
    if migrated:
        granted = _granted_ids(Path(workspace), skill_id)
        connections = granted if granted is not None else _connected_ids(Path(workspace))
    else:
        connections = []
    row = new_employee(
        company_id=target_company,
        department_id=department_id,
        skill=skill,
        legacy_skill_id=skill_id,
        source_type="builder" if is_user_agent(skill) else "migrated",
        source_id=skill_id,
        role=str(skill.get("name") or ""),
        migration_key=key,
        connection_ids=connections,
        spec=AgentSpecStore(workspace).get(skill_id),
    )
    return store.save(row)


def _assigned_skill_ids(workspace: Path) -> set[str]:
    from .agent_tasks import TaskStore
    from .company_store import CompanyStore

    found: set[str] = set()
    for company in CompanyStore(workspace).list_companies():
        for assignment in company.get("assignments") or []:
            skill_id = str(assignment.get("skillId") or "")
            if skill_id:
                found.add(skill_id)
    for task in TaskStore(workspace).list_tasks():
        assignee = str(task.get("assignee") or "").strip()
        if assignee:
            found.add(assignee)
    return found


def _counts(workspace: Path) -> dict[str, int]:
    from .agent_skills import SkillStore
    from .company_store import CompanyStore

    skills = SkillStore(workspace).list_skills()
    employees = EmployeeStore(workspace).list_employees(include_archived=True)
    companies = CompanyStore(workspace).list_companies()
    assignments = sum(len(company.get("assignments") or []) for company in companies)
    return {
        "skills": len(skills),
        "employees": len(employees),
        "companies": len(companies),
        "assignments": assignments,
        "userAgents": sum(1 for skill in skills if is_user_agent(skill)),
    }


def _backup_uap(workspace: Path) -> str | None:
    source = workspace / ".uap"
    if not source.exists():
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = workspace / f".uap-backup-{stamp}"
    if target.exists():
        target = workspace / f".uap-backup-{stamp}-{new_id('bak')[-6:]}"
    shutil.copytree(source, target)
    return str(target)


def migrate_employees(workspace: str | Path, *, dry_run: bool = False) -> dict[str, Any]:
    """Create one employee per company assignment and keep user-created agents.

    Safe to run more than once. Unused role templates stay skills.
    """
    from .agent_builder import AgentSpecStore
    from .agent_departments import DepartmentStore
    from .agent_skills import SkillStore
    from .company_store import CompanyStore

    root = Path(workspace)
    before = _counts(root)
    skills = SkillStore(root)
    companies = CompanyStore(root)
    employees = EmployeeStore(root)
    planned: list[dict[str, Any]] = []
    company_updates: list[dict[str, Any]] = []

    skill_rows = []
    for meta in skills.list_skills():
        payload = skills.get(str(meta.get("skillId") or ""))
        if payload:
            skill_rows.append(payload)
    by_skill = {str(row.get("skillId")): row for row in skill_rows}

    usage: dict[str, int] = {}
    for company in companies.list_companies():
        for assignment in company.get("assignments") or []:
            skill_id = str(assignment.get("legacySkillId") or assignment.get("skillId") or "")
            if skill_id:
                usage[skill_id] = usage.get(skill_id, 0) + 1

    assigned = _assigned_skill_ids(root)
    for company in companies.list_companies():
        company_id = str(company.get("companyId") or "")
        changed = False
        for assignment in company.get("assignments") or []:
            assignment_id = str(assignment.get("assignmentId") or "")
            key = f"assignment:{company_id}:{assignment_id}"
            existing = employees.find_by_migration_key(key)
            current_skill_id = str(assignment.get("skillId") or "")
            legacy = str(assignment.get("legacySkillId") or current_skill_id)
            source = by_skill.get(current_skill_id) or by_skill.get(legacy)
            if source is None:
                continue
            if existing:
                if assignment.get("employeeId") != existing.get("employeeId"):
                    assignment["employeeId"] = existing.get("employeeId")
                    changed = True
                if existing.get("skillId") and assignment.get("skillId") != existing.get("skillId"):
                    assignment["legacySkillId"] = assignment.get("legacySkillId") or legacy
                    assignment["skillId"] = existing.get("skillId")
                    changed = True
                continue
            shared = usage.get(legacy, 0) > 1 or usage.get(current_skill_id, 0) > 1
            private = source
            if shared and not dry_run:
                private = copy_skill(root, source)
            elif shared and dry_run:
                private = dict(source)
                private["skillId"] = f"planned-{assignment_id}"
            skill_id = str(private.get("skillId") or current_skill_id)
            granted = _granted_ids(root, legacy) or _granted_ids(root, current_skill_id)
            connections = granted if granted is not None else _connected_ids(root)
            row = new_employee(
                company_id=company_id,
                department_id=assignment.get("departmentId"),
                skill=private,
                legacy_skill_id=legacy or skill_id,
                source_type="template" if is_template_skill(source) else "migrated",
                source_id=str(assignment.get("roleTemplateId") or legacy or skill_id),
                role=str(assignment.get("role") or source.get("name") or ""),
                migration_key=key,
                connection_ids=connections,
                spec=AgentSpecStore(root).get(current_skill_id) or AgentSpecStore(root).get(legacy),
            )
            if assignment.get("role") == "AI CEO":
                row["profile"]["name"] = "AI CEO"
                row["profile"]["role"] = "AI CEO"
            planned.append(row)
            assignment["employeeId"] = row["employeeId"]
            assignment["legacySkillId"] = legacy or skill_id
            assignment["skillId"] = skill_id
            changed = True
        if changed:
            ceo_assignment = next((item for item in company.get("assignments") or [] if item.get("role") == "AI CEO"), None)
            if ceo_assignment and company.get("ceo"):
                company["ceo"]["legacySkillId"] = company["ceo"].get("legacySkillId") or company["ceo"].get("skillId")
                company["ceo"]["skillId"] = ceo_assignment.get("skillId")
                company["ceo"]["employeeId"] = ceo_assignment.get("employeeId")
            for dept in company.get("departments") or []:
                employee_ids = []
                head_employee = None
                for assignment in company.get("assignments") or []:
                    if assignment.get("departmentId") != dept.get("departmentId"):
                        continue
                    if assignment.get("employeeId"):
                        employee_ids.append(assignment["employeeId"])
                    head_ids = {str(dept.get("headSkillId") or ""), str(dept.get("legacyHeadSkillId") or "")}
                    if str(assignment.get("skillId") or "") in head_ids or str(assignment.get("legacySkillId") or "") in head_ids:
                        head_employee = assignment.get("employeeId")
                dept["employeeIds"] = employee_ids
                dept["headEmployeeId"] = head_employee
                dept_assignments = [
                    item for item in company.get("assignments") or []
                    if item.get("departmentId") == dept.get("departmentId")
                ]
                dept["agentIds"] = [str(item.get("skillId")) for item in dept_assignments if item.get("skillId")]
                head = next((item for item in dept_assignments if item.get("employeeId") == head_employee), None)
                if head is None and dept_assignments:
                    head = dept_assignments[0]
                    dept["headEmployeeId"] = head.get("employeeId")
                if head and head.get("skillId"):
                    dept["headSkillId"] = head.get("skillId")
                if not dry_run and dept.get("departmentId"):
                    DepartmentStore(root).update(str(dept["departmentId"]), agent_ids=list(dept.get("agentIds") or []))
            company_updates.append(company)

    kept_skills = {str(row.get("legacySkillId") or "") for row in employees.list_employees(include_archived=True)}
    kept_skills.update(str(row.get("skillId") or "") for row in employees.list_employees(include_archived=True))
    kept_skills.update(str(row.get("legacySkillId") or "") for row in planned)
    kept_skills.update(str(row.get("skillId") or "") for row in planned)
    default_id = default_company_id(root)
    for skill in skill_rows:
        skill_id = str(skill.get("skillId") or "")
        if skill_id in kept_skills:
            continue
        used = skill_id in assigned
        if not (is_user_agent(skill) or used):
            continue
        if is_template_skill(skill) and not used and not is_user_agent(skill):
            continue
        key = f"skill:{skill_id}"
        if employees.find_by_migration_key(key):
            continue
        granted = _granted_ids(root, skill_id)
        connections = granted if granted is not None else _connected_ids(root)
        planned.append(
            new_employee(
                company_id=default_id,
                department_id=None,
                skill=skill,
                legacy_skill_id=skill_id,
                source_type="builder" if is_user_agent(skill) else "migrated",
                source_id=skill_id,
                role=str(skill.get("name") or ""),
                migration_key=key,
                connection_ids=connections,
                spec=AgentSpecStore(root).get(skill_id),
            )
        )

    backup = None
    if not dry_run and (planned or company_updates):
        backup = _backup_uap(root)
        for row in planned:
            employees.save(row)
        for company in company_updates:
            companies._write(company)
        # Attach agents that were migrated before a default company existed.
        if default_id:
            for row in employees.list_employees(include_archived=True):
                if not row.get("companyId") and str(row.get("migrationKey") or "").startswith("skill:"):
                    row["companyId"] = default_id
                    employees.save(row)

    after = before if dry_run else _counts(root)
    if dry_run:
        after = dict(before)
        after["employees"] = before["employees"] + len(planned)
    return {
        "ok": True,
        "dryRun": dry_run,
        "before": before,
        "after": after,
        "created": len(planned),
        "backup": backup,
        "employeeIds": [row["employeeId"] for row in (planned if dry_run else employees.list_employees(include_archived=True))],
    }
