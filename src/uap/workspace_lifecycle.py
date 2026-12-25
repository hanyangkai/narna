"""Workspace deletion, export, model policy, and insights from stored records."""

from __future__ import annotations

import io
import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .agent_tasks import TaskStore
from .agent_workflows import WorkflowStore
from .knowledge_docs import KnowledgeDocStore
from .workspace_ops import GoalStore

_DELETE_DIRS = (
    "agent-sessions",
    "knowledge-docs",
    "knowledge-history",
    "artifacts",
)
_DELETE_FILES = ("scoped-memory.json",)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class ModelPolicyStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.path = self.workspace / ".uap" / "model-policy.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def get(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"defaultMode": "cheap", "allowedProviders": [], "updatedAt": None}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"defaultMode": "cheap", "allowedProviders": [], "updatedAt": None}
        return data if isinstance(data, dict) else {"defaultMode": "cheap", "allowedProviders": []}

    def save(self, *, default_mode: str, allowed_providers: list[str]) -> dict[str, Any]:
        mode = str(default_mode or "cheap").strip().lower()
        if mode not in {"cheap", "quality", "critical"}:
            raise ValueError("defaultMode must be cheap, quality, or critical")
        providers = [str(item).strip().lower() for item in allowed_providers if str(item).strip()][:12]
        row = {"defaultMode": mode, "allowedProviders": providers, "updatedAt": _now()}
        write_text_atomic(self.path, json.dumps(row, indent=2) + "\n", encoding="utf-8")
        return row


def workspace_insights(workspace: str | Path) -> list[dict[str, str]]:
    root = Path(workspace)
    tasks = TaskStore(root).list_tasks()
    insights: list[dict[str, str]] = []
    now = datetime.now(timezone.utc)
    overdue = []
    for task in tasks:
        if task.get("status") == "done" or not task.get("dueAt"):
            continue
        try:
            due = datetime.fromisoformat(str(task["dueAt"]).replace("Z", "+00:00"))
            if due.tzinfo is None:
                due = due.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        if due < now:
            overdue.append(task)
    if overdue:
        insights.append({"kind": "deadline", "text": f"{len(overdue)} việc đã quá hạn"})
    blocked = [task for task in tasks if task.get("status") == "blocked"]
    if blocked:
        insights.append({"kind": "task", "text": f"{len(blocked)} việc đang bị chặn"})
    open_old = []
    for task in tasks:
        if task.get("status") == "done":
            continue
        updated = str(task.get("updatedAt") or task.get("createdAt") or "")
        try:
            when = datetime.fromisoformat(updated.replace("Z", "+00:00"))
        except Exception:
            continue
        if (now - when).total_seconds() > 7 * 86400:
            open_old.append(task)
    if open_old:
        insights.append({"kind": "stalled", "text": f"{len(open_old)} việc không đổi quá 7 ngày"})
    goals = GoalStore(root).list_goals()
    missing_kpi = [goal for goal in goals if not str(goal.get("kpi") or "").strip()]
    if missing_kpi:
        insights.append({"kind": "goal", "text": f"{len(missing_kpi)} mục tiêu chưa có KPI"})
    if not KnowledgeDocStore(root).list_docs():
        insights.append({"kind": "knowledge", "text": "Chưa có tài liệu kiến thức trong không gian này"})
    failed = [row for row in WorkflowStore(root).list_workflows() if row.get("status") == "error"]
    if failed:
        insights.append({"kind": "workflow", "text": f"{len(failed)} workflow lỗi"})
    from .cost_ledger import CostLedger
    from .org_profile import OrgProfileStore

    budget = OrgProfileStore(root).get().get("budgetUsd")
    if budget is not None:
        spent = float(CostLedger(root).summary().get("estimatedUsd") or 0)
        if spent > float(budget):
            insights.append(
                {
                    "kind": "budget",
                    "text": f"Chi phí ước tính ${spent} đã vượt ngưỡng ${budget}",
                }
            )
    return insights


def delete_workspace_data(workspace: str | Path, *, confirm: str) -> dict[str, Any]:
    if str(confirm or "") != "DELETE":
        raise ValueError("confirm must be DELETE")
    root = Path(workspace) / ".uap"
    removed = 0
    for name in _DELETE_DIRS:
        path = root / name
        if path.is_dir():
            removed += sum(1 for item in path.rglob("*") if item.is_file())
            shutil.rmtree(path)
        path.mkdir(parents=True, exist_ok=True)
    for name in _DELETE_FILES:
        path = root / name
        if path.is_file():
            path.unlink()
            removed += 1
    return {"ok": True, "removedFiles": removed, "kept": ["audit", "members", "skills"]}


_EXPORT_SKIP_NAMES = {"oauth-tokens.json", "narna-config.json", "config.json"}
_EXPORT_SKIP_DIRS = {"backups"}


def export_workspace_data(workspace: str | Path) -> bytes:
    root = Path(workspace) / ".uap"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        if root.exists():
            for path in root.rglob("*"):
                if not path.is_file():
                    continue
                relative = path.relative_to(root)
                if relative.parts and relative.parts[0] in _EXPORT_SKIP_DIRS:
                    continue
                if path.name in _EXPORT_SKIP_NAMES or "oauth-tokens" in relative.parts:
                    continue
                archive.write(path, relative.as_posix())
        archive.writestr(
            "export-manifest.json",
            json.dumps({"exportedAt": _now(), "excluded": sorted(_EXPORT_SKIP_NAMES)}, ensure_ascii=False) + "\n",
        )
    return buffer.getvalue()


def task_deadlines(tasks: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    now = datetime.now(timezone.utc)
    overdue: list[dict[str, Any]] = []
    upcoming: list[tuple[datetime, dict[str, Any]]] = []
    for task in tasks:
        if task.get("status") == "done" or not task.get("dueAt"):
            continue
        try:
            due = datetime.fromisoformat(str(task["dueAt"]).replace("Z", "+00:00"))
            if due.tzinfo is None:
                due = due.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        item = {
            "taskId": task.get("taskId"),
            "title": task.get("title"),
            "status": task.get("status"),
            "dueAt": task.get("dueAt"),
        }
        if due < now:
            overdue.append(item)
        else:
            upcoming.append((due, item))
    upcoming.sort(key=lambda row: row[0])
    return {"overdueTasks": overdue[:12], "upcomingDeadlines": [item for _, item in upcoming[:12]]}
