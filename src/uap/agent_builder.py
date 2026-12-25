"""Turn a natural-language description into an editable agent spec."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .agent_control import AgentControlStore
from .agent_skills import SkillStore

_TOOL_HINTS = (
    ("web_search", ("research", "nghiên cứu", "competitor", "đối thủ", "web")),
    ("workspace_read", ("document", "tài liệu", "file", "báo cáo")),
    ("memory_search", ("remember", "nhớ", "history", "lịch sử")),
    ("task_create", ("task", "việc", "giao")),
    ("knowledge_search", ("knowledge", "kiến thức", "brief")),
)


def draft_agent_spec(description: str) -> dict[str, Any]:
    text = " ".join(str(description or "").split())
    if len(text) < 8:
        raise ValueError("description is required")
    lowered = text.lower()
    name = text.split(".")[0][:60]
    name = re.sub(r"^(create|tạo|build)\s+(an?\s+|một\s+)?", "", name, flags=re.I).strip() or "Agent mới"
    tools = ["memory_search", "task_list"]
    for tool, hints in _TOOL_HINTS:
        if any(hint in lowered for hint in hints) and tool not in tools:
            tools.append(tool)
    objectives = [part.strip(" .") for part in re.split(r"[.;\n]", text) if len(part.strip()) > 12][:4]
    if not objectives:
        objectives = [text[:160]]
    spec = {
        "name": name[:80],
        "role": name[:80],
        "instructions": (
            f"{text}\n\n"
            "Làm việc thật: tạo việc, đọc tài liệu được phép, và hỏi người trước hành động hệ trọng. "
            "Không tự nhận là chuyên gia được cấp phép."
        ),
        "objectives": objectives,
        "tools": tools,
        "knowledgeSources": ["tenant documents the caller may read"],
        "memory": "conversation+decision",
        "model": "workspace-default",
        "permissionScope": ["workspace.read", "workspace.write", "tools.network"],
        "executionLimits": {"maxDelegationDepth": 2, "requireApprovalFrom": 3, "maxToolRounds": 5},
        "governance": {"preActionAdqa": True, "humanApprovalForConsequential": True},
        "successMetrics": ["Deliverable is saved", "Assumptions are listed", "Approval is requested when required"],
        "evaluation": ["ADQA score", "human helpful feedback", "task completion"],
    }
    return spec


class AgentSpecStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "agent-specs"
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, skill_id: str, spec: dict[str, Any]) -> dict[str, Any]:
        row = dict(spec)
        row["skillId"] = skill_id
        write_text_atomic((self.root / f"{skill_id}.json"),
            json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        return row

    def get(self, skill_id: str) -> dict[str, Any] | None:
        path = self.root / f"{skill_id}.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))


def create_agent_from_description(workspace: str | Path, description: str, spec: dict[str, Any] | None = None) -> dict[str, Any]:
    drafted = dict(spec or draft_agent_spec(description))
    name = str(drafted.get("name") or "Agent mới")
    body = str(drafted.get("instructions") or description)
    skill = SkillStore(workspace).save(name=name, body=body, tags=["agent", "builder"])
    AgentControlStore(workspace).update(
        skill["skillId"],
        permission_scope=list(drafted.get("permissionScope") or []),
    )
    saved = AgentSpecStore(workspace).save(skill["skillId"], drafted)
    from .employees import ensure_employee_for_skill

    employee = ensure_employee_for_skill(workspace, skill, migrated=False)
    return {"skill": skill, "spec": saved, "employee": employee}


def update_agent_spec(workspace: str | Path, skill_id: str, spec: dict[str, Any]) -> dict[str, Any]:
    skill = SkillStore(workspace).get(skill_id)
    if not skill:
        raise KeyError("agent not found")
    current = AgentSpecStore(workspace).get(skill_id) or {}
    merged = dict(current)
    for key in (
        "name",
        "role",
        "instructions",
        "objectives",
        "tools",
        "knowledgeSources",
        "memory",
        "model",
        "permissionScope",
        "executionLimits",
        "governance",
        "successMetrics",
        "evaluation",
        "improvementNotes",
    ):
        if key in spec:
            merged[key] = spec[key]
    name = str(merged.get("name") or skill.get("name") or "Agent")
    body = str(merged.get("instructions") or skill.get("body") or "")
    SkillStore(workspace).save(name=name, body=body, skill_id=skill_id, tags=list(skill.get("tags") or ["agent", "builder"]))
    if isinstance(merged.get("permissionScope"), list):
        AgentControlStore(workspace).update(skill_id, permission_scope=list(merged.get("permissionScope") or []))
    saved = AgentSpecStore(workspace).save(skill_id, merged)
    return {"skill": SkillStore(workspace).get(skill_id), "spec": saved}


def export_agent_spec(workspace: str | Path, skill_id: str) -> dict[str, Any]:
    skill = SkillStore(workspace).get(skill_id)
    if not skill:
        raise KeyError("agent not found")
    spec = AgentSpecStore(workspace).get(skill_id) or {
        "name": skill.get("name"),
        "instructions": skill.get("body"),
    }
    return {
        "format": "narna-agent",
        "version": 1,
        "skillId": skill_id,
        "spec": spec,
    }


def duplicate_agent(workspace: str | Path, skill_id: str) -> dict[str, Any]:
    skill = SkillStore(workspace).get(skill_id)
    if not skill:
        raise KeyError("agent not found")
    spec = AgentSpecStore(workspace).get(skill_id) or {
        "name": f"{skill.get('name')} copy",
        "instructions": skill.get("body") or "",
        "permissionScope": AgentControlStore(workspace).get(skill_id).get("permissionScope") or [],
    }
    spec = dict(spec)
    spec["name"] = f"{spec.get('name') or skill.get('name')} copy"
    return create_agent_from_description(workspace, str(spec.get("instructions") or skill.get("body") or ""), spec)
