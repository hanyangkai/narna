"""Pre-action tool policy: action levels 0–4 and approval gates."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .adqa import ADQAEngine
from .approval_store import ApprovalStore
from .audit_chain import AuditChain

# 0 observe · 1 local write · 2 network read · 3 consequential · 4 high risk
TOOL_LEVELS: dict[str, int] = {
    "calculator": 0,
    "datetime_now": 0,
    "uuid": 0,
    "hash": 0,
    "json_query": 0,
    "workspace_list": 0,
    "workspace_read": 0,
    "grep_workspace": 0,
    "memory_query": 0,
    "memory_search": 0,
    "skill_list": 0,
    "skill_get": 0,
    "skill_hub_list": 0,
    "jobs_list": 0,
    "profile_get": 0,
    "task_list": 0,
    "project_list": 0,
    "knowledge_search": 0,
    "artifact_list": 0,
    "workspace_write": 1,
    "memory_put": 1,
    "skill_save": 1,
    "skill_import_md": 1,
    "skill_export_md": 1,
    "profile_set": 1,
    "task_create": 1,
    "task_update": 1,
    "project_create": 1,
    "knowledge_ingest": 1,
    "artifact_save": 1,
    "web_search": 2,
    "web_fetch": 2,
    "read_url_head": 2,
    "browser_navigate": 2,
    "browser_snapshot": 2,
    "browser_wait": 2,
    "browser_screenshot": 2,
    "browser_vision": 2,
    "vision_describe": 2,
    "env_get": 2,
    "delegate_task": 2,
    "parallel_delegate": 2,
    "schedule_job": 2,
    "skill_hub_install": 2,
    "skill_hub_sync": 2,
    "image_gen": 2,
    "text_to_speech": 2,
    "http_request": 3,
    "browser_click": 3,
    "browser_type": 3,
    "skill_hub_publish": 3,
    "shell_exec": 4,
    "code_exec": 4,
    "execute_code": 4,
}

DEFAULT_POLICY = {
    "autoApproveMaxLevel": 2,
    "requireApprovalFrom": 3,
    "preActionAdqaFrom": 3,
    "toolOverrides": {},
}


class ActionPolicy:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.path = self.workspace / ".uap" / "action-policy.json"

    def load(self) -> dict[str, Any]:
        data = dict(DEFAULT_POLICY)
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                raw = {}
            if isinstance(raw, dict):
                data.update({k: raw[k] for k in DEFAULT_POLICY if k in raw})
                if isinstance(raw.get("toolOverrides"), dict):
                    data["toolOverrides"] = {
                        str(k): int(v) for k, v in raw["toolOverrides"].items()
                    }
        return data

    def save(self, patch: dict[str, Any]) -> dict[str, Any]:
        data = self.load()
        if "autoApproveMaxLevel" in patch:
            data["autoApproveMaxLevel"] = max(0, min(4, int(patch["autoApproveMaxLevel"])))
        if "requireApprovalFrom" in patch:
            data["requireApprovalFrom"] = max(0, min(4, int(patch["requireApprovalFrom"])))
        if "preActionAdqaFrom" in patch:
            data["preActionAdqaFrom"] = max(0, min(4, int(patch["preActionAdqaFrom"])))
        if isinstance(patch.get("toolOverrides"), dict):
            data["toolOverrides"] = {
                str(k): max(0, min(4, int(v))) for k, v in patch["toolOverrides"].items()
            }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        return data

    def level_for(self, tool: str) -> int:
        data = self.load()
        overrides = data.get("toolOverrides") or {}
        if tool in overrides:
            return int(overrides[tool])
        return int(TOOL_LEVELS.get(tool, 2))


def evaluate_tool_action(
    workspace: str | Path,
    *,
    tool: str,
    args: dict[str, Any] | None = None,
    session_id: str | None = None,
    approved_id: str | None = None,
) -> dict[str, Any]:
    """Return allow, hold, or deny before a tool runs."""
    args = dict(args or {})
    policy = ActionPolicy(workspace)
    level = policy.level_for(tool)
    cfg = policy.load()
    require_from = int(cfg.get("requireApprovalFrom") or 3)
    adqa_from = int(cfg.get("preActionAdqaFrom") or 3)
    store = ApprovalStore(workspace)
    audit = AuditChain(workspace)

    if approved_id:
        held = store.get(approved_id)
        if held and held.get("status") == "approved" and held.get("tool") == tool:
            return {"decision": "allow", "level": level, "approvalId": approved_id}

    adqa: dict[str, Any] | None = None
    if level >= adqa_from:
        engine = ADQAEngine(workspace)
        adqa = engine.score(
            {
                "decision": "act",
                "recommendation": f"Run tool {tool}",
                "riskScore": 0.75 if level >= 4 else 0.55,
                "riskBand": "high" if level >= 4 else "medium",
                "reasons": [f"pre-action gate for {tool}", f"level={level}"],
                "requiredApprovals": ["human"] if level >= require_from else [],
                "evidence": ["mustProve: tool.review"],
                "context": {"tool": tool, "sessionId": session_id},
            },
            evidence_present=[],
            agent_id="narna-agent",
            capability="tool",
        )
        guardian = str(adqa.get("guardian") or "").lower()
        if guardian in {"reject", "block", "deny"} and level < require_from:
            audit.append(
                kind="tool.denied",
                payload={"tool": tool, "level": level, "guardian": guardian, "sessionId": session_id},
            )
            return {
                "decision": "deny",
                "level": level,
                "adqa": adqa,
                "error": f"pre-action ADQA blocked {tool}",
            }

    needs_approval = level >= require_from or (
        adqa is not None and str(adqa.get("guardian") or "").lower() in {"review", "ask", "escalate"}
    )
    if needs_approval and not args.get("approved"):
        held = store.create(
            tool=tool,
            args=args,
            level=level,
            reason=f"{tool} is action level {level}",
            session_id=session_id,
            adqa=adqa,
            intended_outcome=f"Chạy công cụ {tool}",
            evidence=[f"tool:{tool}", f"level:{level}"],
            requesting_agent="narna-agent",
        )
        return {
            "decision": "hold",
            "level": level,
            "adqa": adqa,
            "approvalId": held["approvalId"],
            "needsApproval": True,
            "error": f"{tool} requires human approval",
        }

    audit.append(
        kind="tool.allowed",
        payload={"tool": tool, "level": level, "sessionId": session_id},
    )
    return {"decision": "allow", "level": level, "adqa": adqa}
