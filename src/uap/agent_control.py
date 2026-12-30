"""Named-agent control: pause, permission scope, and live status."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .agent_jobs import AgentJobStore
from .agent_session import AgentSessionStore
from .agent_skills import SkillStore


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class AgentControlStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.path = self.workspace / ".uap" / "agent-control.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"agents": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"agents": {}}
        if not isinstance(data, dict):
            return {"agents": {}}
        data.setdefault("agents", {})
        return data

    def _write(self, data: dict[str, Any]) -> None:
        write_text_atomic(self.path, json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def get(self, skill_id: str) -> dict[str, Any]:
        row = (self._read().get("agents") or {}).get(skill_id) or {}
        return {
            "skillId": skill_id,
            "paused": bool(row.get("paused")),
            "disabled": bool(row.get("disabled")),
            "permissionScope": list(row.get("permissionScope") or []),
            "updatedAt": row.get("updatedAt"),
        }

    def update(
        self,
        skill_id: str,
        *,
        paused: bool | None = None,
        disabled: bool | None = None,
        permission_scope: list[str] | None = None,
    ) -> dict[str, Any]:
        data = self._read()
        agents = dict(data.get("agents") or {})
        row = dict(agents.get(skill_id) or {})
        if paused is not None:
            row["paused"] = bool(paused)
        if disabled is not None:
            row["disabled"] = bool(disabled)
        if permission_scope is not None:
            row["permissionScope"] = [str(p).strip() for p in permission_scope if str(p).strip()][:40]
        row["updatedAt"] = _now()
        agents[skill_id] = row
        data["agents"] = agents
        self._write(data)
        return self.get(skill_id)

    def is_paused(self, skill_id: str) -> bool:
        return bool(self.get(skill_id).get("paused"))

    def is_disabled(self, skill_id: str) -> bool:
        return bool(self.get(skill_id).get("disabled"))

    def dashboard(self, access: Any = None) -> dict[str, Any]:
        skills = SkillStore(self.workspace).list_skills()
        jobs = AgentJobStore(self.workspace).list_jobs()
        sessions = AgentSessionStore(self.workspace).list_sessions(limit=20, access=access)
        from .agent_tasks import TaskStore
        from .approval_store import ApprovalStore
        from .cost_ledger import CostLedger
        from .workforce import WorkforceStore

        tasks = TaskStore(self.workspace).list_tasks()
        costs = CostLedger(self.workspace).list_entries(limit=500)
        approvals = ApprovalStore(self.workspace).list_approvals(status="pending")
        runs = WorkforceStore(self.workspace).list_runs()
        active = next((run for run in runs if run.get("status") in {"running", "queued"}), None)
        agents = []
        for skill in skills:
            skill_id = str(skill.get("skillId") or "")
            control = self.get(skill_id)
            name = str(skill.get("name") or "")
            assigned = [task for task in tasks if str(task.get("assignee") or "") in {name, skill_id}]
            completed = [task for task in assigned if task.get("status") == "done"]
            failed = [task for task in assigned if task.get("status") in {"blocked", "error"}]
            agent_costs = [row for row in costs if str(row.get("agentId") or "") == skill_id]
            prompt_tokens = sum(int(row.get("promptTokens") or 0) for row in agent_costs)
            completion_tokens = sum(int(row.get("completionTokens") or 0) for row in agent_costs)
            estimated = round(sum(float(row.get("estimatedUsd") or 0) for row in agent_costs), 6)
            actual_values = [float(row["actualUsd"]) for row in agent_costs if row.get("actualUsd") is not None]
            done_or_failed = len(completed) + len(failed)
            agents.append(
                {
                    "skillId": skill.get("skillId"),
                    "name": skill.get("name"),
                    "paused": control.get("paused"),
                    "disabled": control.get("disabled"),
                    "permissionScope": control.get("permissionScope"),
                    "updatedAt": skill.get("updatedAt") or control.get("updatedAt"),
                    "assignedTasks": len(assigned),
                    "completedTasks": len(completed),
                    "failedTasks": len(failed),
                    "successRate": round(len(completed) / done_or_failed, 3) if done_or_failed else None,
                    "promptTokens": prompt_tokens,
                    "completionTokens": completion_tokens,
                    "estimatedUsd": estimated,
                    "actualUsd": round(sum(actual_values), 6) if actual_values else None,
                    "pendingApprovals": len(approvals),
                    "currentExecution": (active or {}).get("runId"),
                    "recentActivity": [task.get("title") for task in assigned[:3]],
                }
            )
        return {
            "agents": agents,
            "jobs": [
                {
                    "jobId": job.get("jobId"),
                    "prompt": job.get("prompt"),
                    "enabled": job.get("enabled", True),
                    "lastRunAt": job.get("lastRunAt"),
                    "lastStatus": job.get("lastStatus") or job.get("status"),
                }
                for job in jobs
            ],
            "sessions": sessions,
        }
