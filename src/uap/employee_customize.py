"""Draft, publish, preview, and history for one employee."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from .employees import EmployeeStore, copy_skill, new_employee, resolve_employee
from .ids import new_id

_GROUPS = {
    "person": ("profile", ("name", "avatar", "role", "language", "tone", "instructions")),
    "method": ("profile", ("dos", "donts", "goals", "examples")),
    "equipment": ("equipment", ("skillIds", "knowledge", "connectionIds", "tools")),
    "rules": ("rules", ("requireApprovalFrom", "alwaysAskTools", "blockedTools", "maxStepsPerRun", "monthlyBudgetUsd")),
    "work": ("work", ("doneCriteria", "checkerEmployeeId", "outputFormat", "schedule")),
    "model": ("model", ("mode", "provider", "modelId")),
}
_POLICY_KEYS = {"rules", "connectionIds"}
_SUGGEST_FIELDS = {
    "name",
    "avatar",
    "role",
    "language",
    "tone",
    "instructions",
    "dos",
    "donts",
    "goals",
    "examples",
    "skillIds",
    "knowledge",
    "connectionIds",
    "tools",
    "requireApprovalFrom",
    "alwaysAskTools",
    "blockedTools",
    "maxStepsPerRun",
    "monthlyBudgetUsd",
    "doneCriteria",
    "checkerEmployeeId",
    "outputFormat",
    "schedule",
    "mode",
    "provider",
    "modelId",
}


class DraftConflict(ValueError):
    pass


def load_employee(workspace: str | Path, employee_id: str, *, company_id: str | None = None) -> dict[str, Any] | None:
    store = EmployeeStore(workspace)
    row = store.get(employee_id)
    if row:
        return row
    return resolve_employee(workspace, employee_id, company_id=company_id)


def current_base_version(employee: dict[str, Any]) -> int:
    draft = employee.get("draft") if isinstance(employee.get("draft"), dict) else None
    if draft and draft.get("draftVersion") is not None:
        return int(draft.get("draftVersion") or 0)
    return int(employee.get("publishedVersion") or 1)


def published_snapshot(employee: dict[str, Any]) -> dict[str, Any]:
    return {
        "profile": deepcopy(employee.get("profile") or {}),
        "equipment": deepcopy(employee.get("equipment") or {}),
        "rules": deepcopy(employee.get("rules") or {}),
        "work": deepcopy(employee.get("work") or {}),
        "model": deepcopy(employee.get("model") or {}),
    }


def draft_snapshot(employee: dict[str, Any]) -> dict[str, Any]:
    base = published_snapshot(employee)
    draft = employee.get("draft") if isinstance(employee.get("draft"), dict) else {}
    for key in base:
        if isinstance(draft.get(key), dict):
            base[key] = {**base[key], **draft[key]}
    return base


def touches_policy(patch: dict[str, Any]) -> bool:
    if "rules" in patch or "connectionIds" in patch:
        return True
    equipment = patch.get("equipment") if isinstance(patch.get("equipment"), dict) else {}
    return "connectionIds" in equipment or "rules" in patch


def _clean_patch(patch: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key in ("profile", "equipment", "rules", "work", "model"):
        if isinstance(patch.get(key), dict):
            cleaned[key] = dict(patch[key])
    return cleaned


def save_draft(workspace: str | Path, employee_id: str, patch: dict[str, Any], *, base_version: int) -> dict[str, Any]:
    store = EmployeeStore(workspace)
    employee = load_employee(workspace, employee_id)
    if not employee or employee.get("status") == "archived":
        raise KeyError(employee_id)
    if int(base_version) != current_base_version(employee):
        raise DraftConflict("draft changed")
    current = draft_snapshot(employee)
    cleaned = _clean_patch(patch)
    for key, value in cleaned.items():
        current[key] = {**current[key], **value}
    if "connectionIds" in (cleaned.get("equipment") or {}):
        current["equipment"]["connectionIds"] = [
            str(item) for item in (cleaned["equipment"].get("connectionIds") or []) if str(item).strip()
        ]
    employee["draft"] = {
        **current,
        "baseVersion": int(employee.get("publishedVersion") or 1),
        "draftVersion": current_base_version(employee) + 1,
    }
    return store.save(employee)


def _write_version(store: EmployeeStore, employee: dict[str, Any]) -> None:
    version = int(employee.get("publishedVersion") or 1)
    path = store.versions / str(employee["employeeId"]) / f"{version}.json"
    store._write_json(path, employee)


def publish(workspace: str | Path, employee_id: str) -> dict[str, Any]:
    store = EmployeeStore(workspace)
    employee = load_employee(workspace, employee_id)
    if not employee or employee.get("status") == "archived":
        raise KeyError(employee_id)
    draft = employee.get("draft") if isinstance(employee.get("draft"), dict) else None
    if not draft:
        return employee
    for key in ("profile", "equipment", "rules", "work", "model"):
        if isinstance(draft.get(key), dict):
            employee[key] = deepcopy(draft[key])
    employee["draft"] = None
    employee["publishedVersion"] = int(employee.get("publishedVersion") or 1) + 1
    saved = store.save(employee)
    _write_version(store, saved)
    _sync_skill(workspace, saved)
    return saved


def list_versions(workspace: str | Path, employee_id: str) -> list[dict[str, Any]]:
    store = EmployeeStore(workspace)
    employee = load_employee(workspace, employee_id)
    if not employee:
        raise KeyError(employee_id)
    folder = store.versions / str(employee["employeeId"])
    rows = []
    if folder.exists():
        for path in sorted(folder.glob("*.json"), key=lambda item: int(item.stem) if item.stem.isdigit() else 0):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            rows.append(
                {
                    "version": int(payload.get("publishedVersion") or path.stem),
                    "updatedAt": payload.get("updatedAt"),
                    "name": (payload.get("profile") or {}).get("name"),
                }
            )
    return rows


def restore_version(workspace: str | Path, employee_id: str, version: int) -> dict[str, Any]:
    store = EmployeeStore(workspace)
    employee = load_employee(workspace, employee_id)
    if not employee or employee.get("status") == "archived":
        raise KeyError(employee_id)
    path = store.versions / str(employee["employeeId"]) / f"{int(version)}.json"
    if not path.exists():
        raise FileNotFoundError(version)
    previous = json.loads(path.read_text(encoding="utf-8"))
    for key in ("profile", "equipment", "rules", "work", "model"):
        if isinstance(previous.get(key), dict):
            employee[key] = deepcopy(previous[key])
    employee["draft"] = None
    employee["publishedVersion"] = int(employee.get("publishedVersion") or 1) + 1
    saved = store.save(employee)
    _write_version(store, saved)
    _sync_skill(workspace, saved)
    return saved


def reset_draft(workspace: str | Path, employee_id: str, group: str | None = None) -> dict[str, Any]:
    employee = load_employee(workspace, employee_id)
    if not employee or employee.get("status") == "archived":
        raise KeyError(employee_id)
    defaults = _template_defaults(workspace, employee)
    current = draft_snapshot(employee)
    groups = list(_GROUPS) if not group or group == "all" else [group]
    for name in groups:
        if name not in _GROUPS:
            raise ValueError("unknown group")
        section, fields = _GROUPS[name]
        for field in fields:
            if field in (defaults.get(section) or {}):
                current[section][field] = deepcopy(defaults[section][field])
    return save_draft(
        workspace,
        str(employee["employeeId"]),
        current,
        base_version=current_base_version(employee),
    )


def duplicate_employee(workspace: str | Path, employee_id: str) -> dict[str, Any]:
    store = EmployeeStore(workspace)
    employee = load_employee(workspace, employee_id)
    if not employee:
        raise KeyError(employee_id)
    from .agent_skills import SkillStore

    skill = SkillStore(workspace).get(str(employee.get("skillId") or "")) or {
        "name": (employee.get("profile") or {}).get("name") or "Employee",
        "body": (employee.get("profile") or {}).get("instructions") or "",
        "tags": ["agent", "builder"],
    }
    copied = copy_skill(workspace, skill)
    row = new_employee(
        company_id=employee.get("companyId"),
        department_id=employee.get("departmentId"),
        skill=copied,
        legacy_skill_id=str(copied.get("skillId") or ""),
        source_type="duplicate",
        source_id=str(employee.get("employeeId") or ""),
        role=str((employee.get("profile") or {}).get("role") or ""),
        connection_ids=[],
    )
    for key in ("profile", "equipment", "rules", "work", "model"):
        if isinstance(employee.get(key), dict):
            row[key] = deepcopy(employee[key])
    row["equipment"]["connectionIds"] = []
    row["profile"]["name"] = f"{row['profile'].get('name') or 'Employee'} copy"
    return store.save(row)


def export_employee(workspace: str | Path, employee_id: str) -> dict[str, Any]:
    employee = load_employee(workspace, employee_id)
    if not employee:
        raise KeyError(employee_id)
    payload = published_snapshot(employee)
    payload["equipment"]["connectionIds"] = []
    return {
        "name": (employee.get("profile") or {}).get("name"),
        "profile": payload["profile"],
        "equipment": payload["equipment"],
        "rules": payload["rules"],
        "work": payload["work"],
        "model": payload["model"],
    }


def import_employee(workspace: str | Path, payload: dict[str, Any], *, company_id: str | None = None) -> dict[str, Any]:
    from .agent_skills import SkillStore
    from .company_store import CompanyStore

    profile = payload.get("profile") if isinstance(payload.get("profile"), dict) else {}
    name = str(profile.get("name") or payload.get("name") or "Imported employee")
    skill = SkillStore(workspace).save(name=name, body=str(profile.get("instructions") or ""), tags=["agent", "builder"])
    company = company_id or None
    if company and CompanyStore(workspace).get(company) is None:
        company = None
    row = new_employee(
        company_id=company,
        department_id=None,
        skill=skill,
        legacy_skill_id=str(skill.get("skillId") or ""),
        source_type="import",
        source_id=str(skill.get("skillId") or ""),
        role=str(profile.get("role") or name),
        connection_ids=[],
    )
    draft = published_snapshot(row)
    for key in ("profile", "equipment", "rules", "work", "model"):
        if isinstance(payload.get(key), dict):
            draft[key] = {**draft[key], **payload[key]}
    draft["equipment"]["connectionIds"] = []
    saved = EmployeeStore(workspace).save(row)
    return save_draft(workspace, str(saved["employeeId"]), draft, base_version=int(saved.get("publishedVersion") or 1))


def create_employee(workspace: str | Path, payload: dict[str, Any]) -> dict[str, Any]:
    from .agent_skills import SkillStore

    profile = payload.get("profile") if isinstance(payload.get("profile"), dict) else {}
    name = str(profile.get("name") or payload.get("name") or "").strip()
    if not name:
        raise ValueError("name is required")
    skill = SkillStore(workspace).save(
        name=name,
        body=str(profile.get("instructions") or payload.get("instructions") or ""),
        tags=["agent", "builder"],
    )
    row = new_employee(
        company_id=str(payload.get("companyId") or "") or None,
        department_id=str(payload.get("departmentId") or "") or None,
        skill=skill,
        legacy_skill_id=str(skill.get("skillId") or ""),
        source_type="created",
        source_id=str(skill.get("skillId") or ""),
        role=str(profile.get("role") or name),
        connection_ids=[],
    )
    if profile:
        row["profile"].update({key: profile[key] for key in profile if key in row["profile"]})
    return EmployeeStore(workspace).save(row)


def permission_increased(before: dict[str, Any], after: dict[str, Any]) -> bool:
    before_rules = before.get("rules") or {}
    after_rules = after.get("rules") or {}
    if int(after_rules.get("requireApprovalFrom") or 0) > int(before_rules.get("requireApprovalFrom") or 0):
        return True
    before_budget = before_rules.get("monthlyBudgetUsd")
    after_budget = after_rules.get("monthlyBudgetUsd")
    if after_budget is not None and (before_budget is None or float(after_budget) > float(before_budget)):
        return True
    before_conn = set((before.get("equipment") or {}).get("connectionIds") or [])
    after_conn = set((after.get("equipment") or {}).get("connectionIds") or [])
    if after_conn - before_conn:
        return True
    before_blocked = set(before_rules.get("blockedTools") or [])
    after_blocked = set(after_rules.get("blockedTools") or [])
    return bool(before_blocked - after_blocked)


def suggest_change(workspace: str | Path, employee_id: str, instruction: str, router: Any) -> dict[str, Any]:
    employee = load_employee(workspace, employee_id)
    if not employee or employee.get("status") == "archived":
        raise KeyError(employee_id)
    before = draft_snapshot(employee)
    prompt = (
        "Return only JSON with fields to change. Allowed fields: "
        + ", ".join(sorted(_SUGGEST_FIELDS))
        + f".\nCurrent employee: {json.dumps(before, ensure_ascii=False)}\nRequest: {instruction}"
    )
    result = router.complete(messages=[{"role": "user", "content": prompt}], task="reason", max_tokens=800)
    text = str(getattr(result, "content", "") or "").strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("suggestion is not valid JSON")
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ValueError("suggestion is not valid JSON") from exc
    if not isinstance(parsed, dict):
        raise ValueError("suggestion is not valid JSON")
    unknown = [key for key in parsed if key not in _SUGGEST_FIELDS and key not in {"profile", "equipment", "rules", "work", "model"}]
    if unknown:
        raise ValueError("suggestion has fields that are not allowed")
    patch = _suggestion_patch(parsed)
    after = draft_snapshot({"draft": {**before, **{key: {**before[key], **patch.get(key, {})} for key in before}}})
    for key in before:
        if key in patch:
            after[key] = {**before[key], **patch[key]}
    return {
        "before": before,
        "after": after,
        "patch": patch,
        "permissionIncreased": permission_increased(before, after),
    }


def preview_employee(workspace: str | Path, employee_id: str, message: str, router: Any) -> dict[str, Any]:
    from .employee_config import prompt_lines, resolve_effective_config

    employee = load_employee(workspace, employee_id)
    if not employee or employee.get("status") == "archived":
        raise KeyError(employee_id)
    published = resolve_effective_config(workspace, employee_id=str(employee["employeeId"]))
    draft = resolve_effective_config(workspace, employee_id=str(employee["employeeId"]), use_draft=True)
    return {
        "published": _preview_once(router, message, published),
        "draft": _preview_once(router, message, draft),
        "sideEffects": [],
    }


def _preview_once(router: Any, message: str, resolved: dict[str, Any]) -> dict[str, Any]:
    from .employee_config import prompt_lines

    prompt = "\n".join(prompt_lines(resolved) + ["", "User question:", message, "Preview only. Do not claim an outside action happened."])
    tools = [{"type": "function", "function": {"name": "gmail_send", "parameters": {"type": "object", "properties": {}}}}]
    result = router.complete(messages=[{"role": "user", "content": prompt}], task="reason", tools=tools, max_tokens=700)
    requested = []
    for call in getattr(result, "tool_calls", None) or []:
        requested.append(str(call.get("tool") or call.get("name") or ""))
    return {
        "answer": str(getattr(result, "content", "") or ""),
        "requestedTools": [item for item in requested if item],
        "executedTools": [],
    }


def _suggestion_patch(parsed: dict[str, Any]) -> dict[str, Any]:
    patch: dict[str, Any] = {"profile": {}, "equipment": {}, "rules": {}, "work": {}, "model": {}}
    mapping = {
        "profile": {"name", "avatar", "role", "language", "tone", "instructions", "dos", "donts", "goals", "examples"},
        "equipment": {"skillIds", "knowledge", "connectionIds", "tools"},
        "rules": {"requireApprovalFrom", "alwaysAskTools", "blockedTools", "maxStepsPerRun", "monthlyBudgetUsd"},
        "work": {"doneCriteria", "checkerEmployeeId", "outputFormat", "schedule"},
        "model": {"mode", "provider", "modelId"},
    }
    for section, fields in mapping.items():
        nested = parsed.get(section) if isinstance(parsed.get(section), dict) else {}
        for field in fields:
            if field in nested:
                patch[section][field] = nested[field]
            elif field in parsed:
                patch[section][field] = parsed[field]
    return {key: value for key, value in patch.items() if value}


def _template_defaults(workspace: str | Path, employee: dict[str, Any]) -> dict[str, Any]:
    source = employee.get("source") if isinstance(employee.get("source"), dict) else {}
    template_id = str(source.get("id") or "")
    profile = {
        "name": (employee.get("profile") or {}).get("name") or "Employee",
        "avatar": "",
        "role": (employee.get("profile") or {}).get("role") or "",
        "language": "vi",
        "tone": "",
        "instructions": "",
        "dos": [],
        "donts": [],
        "goals": [],
        "examples": [],
    }
    if template_id:
        from .agent_templates import get_template

        template = get_template(template_id) or {}
        if template:
            profile["name"] = str(template.get("name") or profile["name"])
            profile["role"] = str(template.get("name") or profile["role"])
            profile["instructions"] = str(template.get("instructions") or template.get("body") or "")
    return {
        "profile": profile,
        "equipment": {"skillIds": [], "knowledge": {"mode": "company", "docIds": []}, "connectionIds": list((employee.get("equipment") or {}).get("connectionIds") or []), "tools": []},
        "rules": {"requireApprovalFrom": 3, "alwaysAskTools": [], "blockedTools": [], "maxStepsPerRun": 12, "monthlyBudgetUsd": None},
        "work": {"doneCriteria": [], "checkerEmployeeId": None, "outputFormat": "", "schedule": ""},
        "model": {"mode": "workspace-default", "provider": None, "modelId": None},
    }


def _sync_skill(workspace: str | Path, employee: dict[str, Any]) -> None:
    skill_id = str(employee.get("skillId") or "")
    if not skill_id:
        return
    from .agent_skills import SkillStore

    skill = SkillStore(workspace).get(skill_id)
    if not skill:
        return
    profile = employee.get("profile") or {}
    SkillStore(workspace).save(
        skill_id=skill_id,
        name=str(profile.get("name") or skill.get("name") or skill_id),
        body=str(profile.get("instructions") or skill.get("body") or ""),
        tags=list(skill.get("tags") or []),
        description=str(skill.get("description") or ""),
        when_to_use=str(skill.get("whenToUse") or ""),
    )


def new_employee_id() -> str:
    return new_id("emp")
