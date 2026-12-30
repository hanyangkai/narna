"""Pre-action tool policy: action levels 0–4 and approval gates."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .adqa import ADQAEngine
from .approval_store import ApprovalStore
from .audit_chain import AuditChain

# 0 observe · 1 local write · 2 network read · 3 consequential · 4 high risk
TOOL_LEVELS: dict[str, int] = {
    "calculator": 0,
    "find_tools": 0,
    "workflow_manage": 1,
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
    "file_create": 1,
    "computer_folders": 0,
    "computer_list": 0,
    "computer_find": 0,
    "computer_read": 0,
    "computer_write": 3,
    "computer_organize": 3,
    "computer_apps": 0,
    "computer_open_app": 1,
    "computer_screen": 0,
    "computer_act": 2,
    "web_search": 2,
    "service_search": 2,
    "web_fetch": 2,
    "social_channels_list": 2,
    "social_inbox_read": 2,
    "social_draft_create": 2,
    "customer_quote_draft": 2,
    "customer_quote_list": 2,
    "debt_reminder_draft": 2,
    "space_list": 2,
    "space_read": 2,
    "space_write": 2,
    "cash_entry_add": 2,
    "cash_book_read": 2,
    "social_schedule": 3,
    "social_reply": 3,
    "social_voucher": 3,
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
    "gmail_search": 2,
    "gmail_read": 2,
    "drive_search": 2,
    "drive_read": 2,
    "calendar_list": 2,
    "gmail_send": 3,
    "calendar_create": 3,
    "docs_search": 2,
    "docs_read": 2,
    "sheets_search": 2,
    "sheets_read": 2,
    "outlook_search": 2,
    "outlook_read": 2,
    "outlook_send": 3,
    "onedrive_search": 2,
    "onedrive_read": 2,
    "ms_calendar_list": 2,
    "ms_calendar_create": 3,
    "teams_list": 2,
    "excel_search": 2,
    "excel_read": 2,
    "sharepoint_search": 2,
    "slack_channels": 2,
    "slack_history": 2,
    "slack_send": 3,
    "notion_search": 2,
    "notion_read": 2,
    "linear_issues": 2,
    "asana_tasks": 2,
    "hubspot_contacts": 2,
    "hubspot_update": 3,
    "salesforce_contacts": 2,
    "trello_boards": 2,
    "trello_cards": 2,
    "shopify_products": 2,
    "shopify_orders": 2,
    "woocommerce_orders": 2,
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
    "limitedAutonomy": {
        "enabled": False,
        "maxLevel": 3,
        "allowedTools": [],
        "budgetUsd": 0,
        "dataSensitivityMax": "internal",
    },
}


def _clean_autonomy(raw: dict[str, Any] | None) -> dict[str, Any]:
    data = dict(DEFAULT_POLICY["limitedAutonomy"])
    if not isinstance(raw, dict):
        return data
    data["enabled"] = bool(raw.get("enabled"))
    data["maxLevel"] = max(0, min(3, int(raw.get("maxLevel") or 3)))
    tools = raw.get("allowedTools") if isinstance(raw.get("allowedTools"), list) else []
    data["allowedTools"] = [str(item).strip() for item in tools if str(item).strip()][:40]
    try:
        data["budgetUsd"] = max(0.0, float(raw.get("budgetUsd") or 0))
    except (TypeError, ValueError):
        data["budgetUsd"] = 0.0
    sensitivity = str(raw.get("dataSensitivityMax") or "internal").strip().lower()
    data["dataSensitivityMax"] = sensitivity if sensitivity in {"public", "internal", "confidential"} else "internal"
    return data


def _autonomy_allows(
    workspace: str | Path,
    autonomy: dict[str, Any],
    *,
    tool: str,
    level: int,
    args: dict[str, Any],
) -> bool:
    if not autonomy.get("enabled") or level >= 4 or level > int(autonomy.get("maxLevel") or 0):
        return False
    allowed = {str(item) for item in (autonomy.get("allowedTools") or [])}
    if tool not in allowed:
        return False
    sensitivity = str(args.get("sensitivity") or "internal").strip().lower()
    order = {"public": 0, "internal": 1, "confidential": 2}
    if order.get(sensitivity, 1) > order.get(str(autonomy.get("dataSensitivityMax") or "internal"), 1):
        return False
    from .cost_ledger import CostLedger

    spent = CostLedger(workspace).month_spent()
    return spent <= float(autonomy.get("budgetUsd") or 0)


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
                if isinstance(raw.get("limitedAutonomy"), dict):
                    data["limitedAutonomy"] = _clean_autonomy(raw.get("limitedAutonomy"))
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
        if isinstance(patch.get("limitedAutonomy"), dict):
            data["limitedAutonomy"] = _clean_autonomy(patch.get("limitedAutonomy"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(self.path, json.dumps(data, indent=2) + "\n", encoding="utf-8")
        return data

    def level_for(self, tool: str) -> int:
        data = self.load()
        overrides = data.get("toolOverrides") or {}
        if tool in overrides:
            return int(overrides[tool])
        if tool in {"computer_write", "computer_organize"}:
            from .computer_access import change_level

            return change_level(self.workspace)
        if tool.startswith("mcp_"):
            from .universal_connect.mcp_servers import runs_without_asking

            return 2 if runs_without_asking(self.workspace, tool) else 3
        if tool not in TOOL_LEVELS:
            from .universal_connect.runtime import TOOL_ACTIONS, WRITE_ACTIONS

            # An app tool that changes something always asks, also when nobody added it to the table above.
            return 3 if TOOL_ACTIONS.get(tool) in WRITE_ACTIONS else 2
        return int(TOOL_LEVELS[tool])


def evaluate_tool_action(
    workspace: str | Path,
    *,
    tool: str,
    args: dict[str, Any] | None = None,
    session_id: str | None = None,
    approved_id: str | None = None,
    require_approval_from: int | None = None,
    may_skip: bool = True,
) -> dict[str, Any]:
    """Return allow, hold, or deny before a tool runs. ``may_skip`` off means that no setting lets it run unasked."""
    args = dict(args or {})
    policy = ActionPolicy(workspace)
    level = policy.level_for(tool)
    cfg = policy.load()
    raw_require = cfg.get("requireApprovalFrom")
    require_from = 3 if raw_require is None or raw_require == "" else int(raw_require)
    if require_approval_from is not None:
        agent_from = max(0, min(4, int(require_approval_from)))
        require_from = min(require_from, agent_from)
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
    autonomy = cfg.get("limitedAutonomy") if isinstance(cfg.get("limitedAutonomy"), dict) else {}
    if needs_approval and may_skip and _autonomy_allows(workspace, autonomy, tool=tool, level=level, args=args):
        needs_approval = False
    if needs_approval and not args.get("approved"):
        label = tool
        if tool.startswith("mcp_"):
            from .universal_connect.mcp_servers import tool_label

            label = tool_label(workspace, tool)
        held = store.create(
            tool=tool,
            args=args,
            level=level,
            reason=f"{tool} is action level {level}",
            session_id=session_id,
            adqa=adqa,
            intended_outcome=f"Chạy công cụ {label}",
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
