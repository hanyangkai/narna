"""Merge system, workspace, company, department, employee, project, and task settings."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .action_policy import ActionPolicy
from .employees import EmployeeStore, resolve_employee
from .workspace_lifecycle import ModelPolicyStore


def _list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _approval(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return max(0, min(4, int(value)))
    except (TypeError, ValueError):
        return None


def _budget(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _with_draft(employee: dict[str, Any]) -> dict[str, Any]:
    draft = employee.get("draft") if isinstance(employee.get("draft"), dict) else {}
    merged = dict(employee)
    for key in ("profile", "equipment", "rules", "work", "model"):
        if isinstance(draft.get(key), dict):
            merged[key] = {**(employee.get(key) or {}), **draft[key]}
    return merged


def _pick(current: Any, incoming: Any, source: str, sources: dict[str, str], field: str) -> Any:
    if incoming is None or incoming == "" or incoming == []:
        return current
    sources[field] = source
    return incoming


def resolve_effective_config(
    workspace: str | Path,
    *,
    employee_id: str | None = None,
    skill_id: str | None = None,
    company_id: str | None = None,
    project_id: str | None = None,
    task_id: str | None = None,
    use_draft: bool = False,
) -> dict[str, Any]:
    """Return the merged run config and the source of each value."""
    root = Path(workspace)
    employee = None
    if employee_id:
        employee = EmployeeStore(root).get(employee_id)
    if employee is None and skill_id:
        employee = resolve_employee(root, skill_id, company_id=company_id)
    if use_draft and employee and isinstance(employee.get("draft"), dict):
        employee = _with_draft(employee)

    workspace_policy = ActionPolicy(root).load()
    model_policy = ModelPolicyStore(root).get()
    sources: dict[str, str] = {}
    config: dict[str, Any] = {
        "name": "",
        "avatar": "",
        "role": "",
        "language": "",
        "tone": "",
        "instructions": "",
        "dos": [],
        "donts": [],
        "goals": [],
        "examples": [],
        "skillIds": [],
        "knowledge": {"mode": "company", "docIds": []},
        "connectionIds": None,
        "tools": None,
        "requireApprovalFrom": _approval(workspace_policy.get("requireApprovalFrom")) or 3,
        "alwaysAskTools": [],
        "blockedTools": [],
        "maxStepsPerRun": 12,
        "monthlyBudgetUsd": None,
        "doneCriteria": [],
        "checkerEmployeeId": None,
        "outputFormat": "",
        "schedule": "",
        "model": {"mode": "workspace-default", "provider": None, "modelId": None},
    }
    sources["requireApprovalFrom"] = "workspace"
    sources["knowledge"] = "system"
    sources["model"] = "workspace"

    instruction_parts: list[str] = []

    company = None
    department = None
    resolved_company_id = company_id or (employee or {}).get("companyId")
    if resolved_company_id:
        from .company_store import CompanyStore

        company = CompanyStore(root).get(str(resolved_company_id))
    department_id = (employee or {}).get("departmentId")
    if company and department_id:
        department = next(
            (item for item in company.get("departments") or [] if str(item.get("departmentId")) == str(department_id)),
            None,
        )

    def apply_rules(rules: dict[str, Any] | None, source: str) -> None:
        if not isinstance(rules, dict):
            return
        level = _approval(rules.get("requireApprovalFrom"))
        if level is not None:
            config["requireApprovalFrom"] = min(int(config["requireApprovalFrom"]), level)
            sources["requireApprovalFrom"] = source if level <= int(config["requireApprovalFrom"]) else sources["requireApprovalFrom"]
            if level == config["requireApprovalFrom"]:
                sources["requireApprovalFrom"] = source
        for tool in _list(rules.get("alwaysAskTools")):
            if tool not in config["alwaysAskTools"]:
                config["alwaysAskTools"].append(tool)
                sources["alwaysAskTools"] = source
        for tool in _list(rules.get("blockedTools")):
            if tool not in config["blockedTools"]:
                config["blockedTools"].append(tool)
                sources["blockedTools"] = source
        budget = _budget(rules.get("monthlyBudgetUsd"))
        if budget is not None:
            current = config["monthlyBudgetUsd"]
            config["monthlyBudgetUsd"] = budget if current is None else min(float(current), budget)
            sources["monthlyBudgetUsd"] = source

    def apply_voice(block: dict[str, Any] | None, source: str) -> None:
        if not isinstance(block, dict):
            return
        config["language"] = _pick(config["language"], block.get("language"), source, sources, "language")
        config["tone"] = _pick(config["tone"], block.get("tone") or block.get("voice"), source, sources, "tone")
        config["outputFormat"] = _pick(config["outputFormat"], block.get("outputFormat"), source, sources, "outputFormat")

    customization = (company or {}).get("customization") if isinstance((company or {}).get("customization"), dict) else {}
    published = customization.get("published") if isinstance(customization.get("published"), dict) else customization
    brand = published.get("brand") if isinstance(published.get("brand"), dict) else {}
    apply_voice(brand, "company")
    if brand.get("bannedPhrases"):
        instruction_parts.append("Company banned phrases: " + ", ".join(_list(brand.get("bannedPhrases"))))
    company_rules = published.get("rules") if isinstance(published.get("rules"), dict) else {}
    if company and company.get("requireApprovalFrom") is not None and "requireApprovalFrom" not in company_rules:
        company_rules = {**company_rules, "requireApprovalFrom": company.get("requireApprovalFrom")}
    apply_rules(company_rules, "company")
    defaults = published.get("defaults") if isinstance(published.get("defaults"), dict) else {}
    for skill in _list(defaults.get("skillIds")):
        if skill not in config["skillIds"]:
            config["skillIds"].append(skill)
            sources["skillIds"] = "company"
    for criterion in _list(defaults.get("doneCriteria")):
        if criterion not in config["doneCriteria"]:
            config["doneCriteria"].append(criterion)
            sources["doneCriteria"] = "company"

    if department:
        if department.get("instructions"):
            instruction_parts.append(f"Department: {department.get('instructions')}")
            sources["instructions"] = "department"
        apply_rules(department.get("rules") if isinstance(department.get("rules"), dict) else None, "department")
        apply_voice(department, "department")

    spec = {}
    skill = None
    skill_key = str((employee or {}).get("skillId") or skill_id or "")
    if skill_key:
        from .agent_builder import AgentSpecStore
        from .agent_skills import SkillStore

        skill = SkillStore(root).get(skill_key)
        spec = AgentSpecStore(root).get(skill_key) or {}

    if employee:
        profile = employee.get("profile") if isinstance(employee.get("profile"), dict) else {}
        equipment = employee.get("equipment") if isinstance(employee.get("equipment"), dict) else {}
        rules = employee.get("rules") if isinstance(employee.get("rules"), dict) else {}
        work = employee.get("work") if isinstance(employee.get("work"), dict) else {}
        model = employee.get("model") if isinstance(employee.get("model"), dict) else {}
        for field in ("name", "avatar", "role", "language", "tone"):
            config[field] = _pick(config[field], profile.get(field), "employee", sources, field)
        if profile.get("instructions"):
            instruction_parts.append(f"Employee: {profile.get('instructions')}")
            sources["instructions"] = "employee"
        config["dos"] = _list(profile.get("dos")) or config["dos"]
        config["donts"] = _list(profile.get("donts")) or config["donts"]
        if config["dos"]:
            sources["dos"] = "employee"
        if config["donts"]:
            sources["donts"] = "employee"
        config["goals"] = _list(profile.get("goals")) or config["goals"]
        if config["goals"]:
            sources["goals"] = "employee"
        if isinstance(profile.get("examples"), list) and profile.get("examples"):
            config["examples"] = profile.get("examples")
            sources["examples"] = "employee"
        for skill_item in _list(equipment.get("skillIds")):
            if skill_item not in config["skillIds"]:
                config["skillIds"].append(skill_item)
        if equipment.get("skillIds"):
            sources["skillIds"] = "employee"
        knowledge = equipment.get("knowledge") if isinstance(equipment.get("knowledge"), dict) else None
        if knowledge:
            config["knowledge"] = {
                "mode": str(knowledge.get("mode") or "company"),
                "docIds": _list(knowledge.get("docIds")),
            }
            sources["knowledge"] = "employee"
        if "connectionIds" in equipment:
            config["connectionIds"] = _list(equipment.get("connectionIds"))
            sources["connectionIds"] = "employee"
        if _list(equipment.get("tools")):
            config["tools"] = _list(equipment.get("tools"))
            sources["tools"] = "employee"
        apply_rules(rules, "employee")
        if rules.get("maxStepsPerRun") is not None:
            config["maxStepsPerRun"] = max(0, int(rules.get("maxStepsPerRun") or 0))
            sources["maxStepsPerRun"] = "employee"
        for criterion in _list(work.get("doneCriteria")):
            if criterion not in config["doneCriteria"]:
                config["doneCriteria"].append(criterion)
        if work.get("doneCriteria"):
            sources["doneCriteria"] = "employee"
        config["checkerEmployeeId"] = _pick(config["checkerEmployeeId"], work.get("checkerEmployeeId"), "employee", sources, "checkerEmployeeId")
        config["outputFormat"] = _pick(config["outputFormat"], work.get("outputFormat"), "employee", sources, "outputFormat")
        config["schedule"] = _pick(config["schedule"], work.get("schedule"), "employee", sources, "schedule")
        if model:
            config["model"] = {
                "mode": str(model.get("mode") or "workspace-default"),
                "provider": model.get("provider"),
                "modelId": model.get("modelId"),
            }
            sources["model"] = "employee"

    if spec:
        if not config["role"] and spec.get("role"):
            config["role"] = str(spec.get("role"))
            sources["role"] = "employee"
        if not config["goals"] and spec.get("objectives"):
            config["goals"] = _list(spec.get("objectives"))
            sources["goals"] = "employee"
        if spec.get("instructions") and not any(str(spec.get("instructions")) in part for part in instruction_parts):
            instruction_parts.append(f"Employee: {spec.get('instructions')}")
            sources.setdefault("instructions", "employee")
        if spec.get("successMetrics"):
            instruction_parts.append("Success metrics: " + "; ".join(_list(spec.get("successMetrics"))))
        if spec.get("improvementNotes"):
            instruction_parts.append("Improvement notes: " + str(spec.get("improvementNotes")))
        if spec.get("knowledgeSources"):
            instruction_parts.append("Knowledge sources: " + "; ".join(_list(spec.get("knowledgeSources"))))
        limits = spec.get("executionLimits") if isinstance(spec.get("executionLimits"), dict) else {}
        level = _approval(limits.get("requireApprovalFrom"))
        if level is not None:
            config["requireApprovalFrom"] = min(int(config["requireApprovalFrom"]), level)
            sources["requireApprovalFrom"] = "employee"
        if config["tools"] is None and _list(spec.get("tools")):
            config["tools"] = _list(spec.get("tools"))
            sources["tools"] = "employee"

    if skill and not config["name"]:
        config["name"] = str(skill.get("name") or "")
    if skill and not instruction_parts and skill.get("body"):
        instruction_parts.append(f"Employee: {skill.get('body')}")

    project = None
    if project_id:
        from .agent_projects import ProjectStore

        project = ProjectStore(root).get(project_id)
    if project:
        if project.get("goal"):
            instruction_parts.append(f"Project goal: {project.get('goal')}")
        if project.get("instructions"):
            instruction_parts.append(f"Project: {project.get('instructions')}")
            sources["instructions"] = "project"
        for criterion in _list(project.get("doneCriteria")):
            if criterion not in config["doneCriteria"]:
                config["doneCriteria"].append(criterion)
                sources["doneCriteria"] = "project"

    task = None
    if task_id:
        from .agent_tasks import TaskStore

        task = TaskStore(root).get(task_id)
    if task:
        for criterion in _list(task.get("doneCriteria")):
            if criterion not in config["doneCriteria"]:
                config["doneCriteria"].append(criterion)
                sources["doneCriteria"] = "task"

    allowed_providers = _list(model_policy.get("allowedProviders"))
    chosen = config["model"] if isinstance(config["model"], dict) else {}
    provider = str(chosen.get("provider") or "")
    if provider and allowed_providers and provider not in allowed_providers:
        config["model"] = {"mode": "workspace-default", "provider": None, "modelId": None}
        sources["model"] = "workspace"

    config["instructions"] = "\n".join(part for part in instruction_parts if str(part).strip())
    return {
        "employeeId": (employee or {}).get("employeeId"),
        "skillId": skill_key or None,
        "companyId": resolved_company_id,
        "departmentId": department_id,
        "config": config,
        "sources": sources,
    }


def prompt_lines(resolved: dict[str, Any]) -> list[str]:
    config = resolved.get("config") or {}
    lines = [f"Active employee {config.get('name') or resolved.get('employeeId') or 'agent'}"]
    for field in ("role", "language", "tone", "avatar"):
        if config.get(field):
            lines.append(f"{field}: {config.get(field)}")
    if config.get("instructions"):
        lines.append(str(config.get("instructions")))
    if config.get("dos"):
        lines.append("Do: " + "; ".join(config["dos"]))
    if config.get("donts"):
        lines.append("Do not: " + "; ".join(config["donts"]))
    if config.get("goals"):
        lines.append("Goals: " + "; ".join(config["goals"]))
    for example in config.get("examples") or []:
        if isinstance(example, dict):
            lines.append(
                "Example input: {input} Good: {good} Bad: {bad}".format(
                    input=example.get("input") or "",
                    good=example.get("goodOutput") or "",
                    bad=example.get("badOutput") or "",
                )
            )
    if config.get("skillIds"):
        lines.append("Equipped skills: " + ", ".join(config["skillIds"]))
    knowledge = config.get("knowledge") or {}
    lines.append(f"Knowledge mode: {knowledge.get('mode') or 'company'}")
    if knowledge.get("docIds"):
        lines.append("Selected documents: " + ", ".join(knowledge.get("docIds") or []))
    if config.get("connectionIds") is not None:
        lines.append("Allowed connections: " + (", ".join(config["connectionIds"]) or "(none)"))
    if config.get("tools"):
        lines.append("Allowed tools: " + ", ".join(config["tools"]))
    lines.append(f"Require approval from level {config.get('requireApprovalFrom')}")
    if config.get("alwaysAskTools"):
        lines.append("Always ask before: " + ", ".join(config["alwaysAskTools"]))
    if config.get("blockedTools"):
        lines.append("Blocked tools: " + ", ".join(config["blockedTools"]))
    if config.get("monthlyBudgetUsd") is not None:
        lines.append(f"Monthly budget USD: {config.get('monthlyBudgetUsd')}")
    if config.get("doneCriteria"):
        lines.append("Done when: " + "; ".join(config["doneCriteria"]))
    if config.get("checkerEmployeeId"):
        lines.append(f"Checker: {config.get('checkerEmployeeId')}")
    if config.get("outputFormat"):
        lines.append(f"Output format: {config.get('outputFormat')}")
    if config.get("schedule"):
        lines.append(f"Schedule: {config.get('schedule')}")
    if config.get("maxStepsPerRun") is not None:
        lines.append(f"Max steps: {config.get('maxStepsPerRun')}")
    model = config.get("model") or {}
    lines.append(f"Model mode: {model.get('mode') or 'workspace-default'}")
    return lines


def connector_allowed(resolved: dict[str, Any] | None, tool_name: str) -> bool:
    if not resolved or (resolved.get("config") or {}).get("connectionIds") is None:
        return True
    from .universal_connect.manifests import action_index

    connector_id = ""
    for row in action_index().values():
        if row.get("tool") == tool_name:
            connector_id = str(row.get("connectorId") or "")
            break
    if tool_name.startswith("mcp_"):
        connector_id = "mcp"
    if not connector_id:
        return True
    return connector_id in ((resolved.get("config") or {}).get("connectionIds") or [])
