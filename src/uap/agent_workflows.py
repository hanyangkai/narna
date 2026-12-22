"""Step workflows that persist and run through Ask."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .ids import new_id

_WF_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class WorkflowStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "workflows"
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, workflow_id: str) -> Path:
        if not _WF_ID_RE.fullmatch(str(workflow_id or "")):
            raise ValueError("invalid workflow id")
        return self.root / f"{workflow_id}.json"

    def _write(self, row: dict[str, Any]) -> None:
        row["updatedAt"] = _now()
        self._path(str(row["workflowId"])).write_text(
            json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    def list_workflows(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for path in self.root.glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(row, dict) and row.get("workflowId"):
                rows.append(row)
        rows.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
        return rows

    def get(self, workflow_id: str) -> dict[str, Any] | None:
        try:
            path = self._path(workflow_id)
        except ValueError:
            return None
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def _normalize_nodes(
        self,
        steps: list[dict[str, Any]] | None = None,
        nodes: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        source = nodes if nodes else steps
        normalized: list[dict[str, Any]] = []
        for index, step in enumerate(source or []):
            item = step or {}
            kind = str(item.get("type") or "action").strip().lower()
            if kind not in {"trigger", "action", "condition", "approval", "task"}:
                raise ValueError("node type must be trigger, action, condition, approval, or task")
            prompt = str(item.get("prompt") or item.get("title") or "").strip()
            if kind in {"action", "task", "condition"} and not prompt:
                continue
            normalized.append(
                {
                    "nodeId": str(item.get("nodeId") or f"step_{index + 1}"),
                    "stepId": str(item.get("nodeId") or f"step_{index + 1}"),
                    "type": kind,
                    "title": str(item.get("title") or f"Bước {index + 1}")[:80],
                    "prompt": prompt[:4000],
                    "schedule": str(item.get("schedule") or "")[:80] or None,
                    "contains": str(item.get("contains") or "")[:120] or None,
                    "event": str(item.get("event") or "")[:80] or None,
                    "timezone": str(item.get("timezone") or "")[:64] or None,
                    "next": str(item.get("next") or "")[:80] or None,
                    "otherwise": str(item.get("otherwise") or "")[:80] or None,
                }
            )
        if not any(node["type"] in {"action", "task"} for node in normalized):
            raise ValueError("at least one action or task node is required")
        return normalized

    def create(
        self,
        *,
        name: str,
        steps: list[dict[str, Any]] | None = None,
        nodes: list[dict[str, Any]] | None = None,
        edges: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        cleaned = " ".join(str(name or "").split())[:80]
        if not cleaned:
            raise ValueError("name is required")
        normalized = self._normalize_nodes(steps, nodes)
        row = {
            "workflowId": new_id("wf"),
            "name": cleaned,
            "steps": normalized,
            "nodes": normalized,
            "edges": self._normalize_edges(normalized, edges),
            "status": "idle",
            "runs": [],
            "createdAt": _now(),
            "updatedAt": _now(),
        }
        self._write(row)
        self._schedule(row)
        return row

    def _schedule(self, row: dict[str, Any]) -> None:
        from .agent_jobs import AgentJobStore
        from .org_profile import OrgProfileStore
        from .workspace_ops import NotificationStore, next_schedule_run, schedule_minutes

        trigger = next((node for node in (row.get("nodes") or []) if node.get("type") == "trigger"), None)
        event_name = str((trigger or {}).get("event") or "")
        prompt = str((trigger or {}).get("prompt") or "")
        if event_name or prompt.startswith("event:"):
            row["eventName"] = event_name or prompt.split(":", 1)[-1].strip()
            self._write(row)
            return
        schedule = (trigger or {}).get("schedule") or prompt
        minutes = schedule_minutes(schedule)
        if not minutes:
            return
        zone = str((trigger or {}).get("timezone") or OrgProfileStore(self.workspace).get().get("timezone") or "UTC")
        job = AgentJobStore(self.workspace).create(
            prompt=f"workflow:{row['workflowId']}",
            every_minutes=minutes,
            channel="workflow",
            timezone=zone,
            schedule=str(schedule),
        )
        row["scheduleJobId"] = job["jobId"]
        row["scheduleMinutes"] = minutes
        row["timezone"] = zone
        row["nextRunAt"] = job.get("nextRunAt") or next_schedule_run(str(schedule), zone)
        self._write(row)
        NotificationStore(self.workspace).add(
            kind="workflow.scheduled",
            text=f"{row.get('name')} chạy lúc {row['nextRunAt']} ({zone})",
            ref=str(row.get("workflowId")),
        )

    def update_graph(
        self,
        workflow_id: str,
        *,
        name: str | None = None,
        nodes: list[dict[str, Any]] | None = None,
        edges: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        row = self.get(workflow_id)
        if not row:
            return None
        if name is not None:
            cleaned = " ".join(str(name).split())[:80]
            if not cleaned:
                raise ValueError("name is required")
            row["name"] = cleaned
        if nodes is not None:
            normalized = self._normalize_nodes(nodes=nodes)
            row["nodes"] = normalized
            row["steps"] = normalized
            row["edges"] = self._normalize_edges(normalized, edges if edges is not None else row.get("edges"))
        elif edges is not None:
            row["edges"] = self._normalize_edges(list(row.get("nodes") or []), edges)
        self._write(row)
        return row

    def _normalize_edges(
        self,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]] | None,
    ) -> list[dict[str, Any]]:
        ids = {str(node.get("nodeId")) for node in nodes}
        cleaned: list[dict[str, Any]] = []
        for edge in edges or []:
            source = str((edge or {}).get("from") or "")
            target = str((edge or {}).get("to") or "")
            if source not in ids or target not in ids or source == target:
                continue
            cleaned.append(
                {
                    "from": source,
                    "to": target,
                    "when": str((edge or {}).get("when") or "always")[:20],
                }
            )
        if cleaned:
            return cleaned[:40]
        return [
            {"from": nodes[index]["nodeId"], "to": nodes[index + 1]["nodeId"], "when": "always"}
            for index in range(len(nodes) - 1)
        ]

    def _follow(self, row: dict[str, Any], step: dict[str, Any], matched: bool | None) -> str | None:
        edges = [edge for edge in (row.get("edges") or []) if edge.get("from") == step.get("nodeId")]
        if matched is False:
            for edge in edges:
                if str(edge.get("when") or "") in {"false", "otherwise", "unmatched"}:
                    return str(edge.get("to"))
            return str(step.get("otherwise") or "") or None
        if matched is True:
            for edge in edges:
                if str(edge.get("when") or "") in {"true", "matched", "always"}:
                    return str(edge.get("to"))
            return str(step.get("next") or "") or None
        for edge in edges:
            if str(edge.get("when") or "always") in {"always", ""}:
                return str(edge.get("to"))
        return str(step.get("next") or "") or None

    def fire_event(self, name: str, *, ask_fn: Callable[[str], dict[str, Any]]) -> list[dict[str, Any]]:
        event = " ".join(str(name or "").split())[:80]
        if not event:
            raise ValueError("event name is required")
        ran: list[dict[str, Any]] = []
        for row in self.list_workflows():
            if str(row.get("eventName") or "") == event:
                ran.append(self.run(str(row["workflowId"]), ask_fn=ask_fn))
        return ran

    def run(
        self,
        workflow_id: str,
        *,
        ask_fn: Callable[[str], dict[str, Any]],
    ) -> dict[str, Any]:
        row = self.get(workflow_id)
        if not row:
            raise KeyError("workflow not found")
        row["status"] = "running"
        self._write(row)
        outputs: list[dict[str, Any]] = []
        previous = ""
        nodes = list(row.get("nodes") or row.get("steps") or [])
        by_id = {str(node.get("nodeId")): node for node in nodes}
        current_id = str((nodes[0] or {}).get("nodeId") or "") if nodes else ""
        seen: set[str] = set()
        try:
            while current_id and current_id in by_id:
                if current_id in seen:
                    raise RuntimeError("workflow loop detected")
                seen.add(current_id)
                step = by_id[current_id]
                kind = str(step.get("type") or "action")
                matched: bool | None = None
                if kind == "trigger":
                    outputs.append(
                        {
                            "stepId": step.get("stepId"),
                            "title": step.get("title"),
                            "type": kind,
                            "answer": str(step.get("schedule") or step.get("event") or "manual"),
                        }
                    )
                    current_id = self._follow(row, step, None) or ""
                    continue
                if kind == "condition":
                    needle = str(step.get("contains") or step.get("prompt") or "").lower()
                    matched = bool(needle) and needle in previous.lower()
                    outputs.append(
                        {
                            "stepId": step.get("stepId"),
                            "title": step.get("title"),
                            "type": kind,
                            "matched": matched,
                            "answer": "matched" if matched else "skipped",
                        }
                    )
                    current_id = self._follow(row, step, matched) or ""
                    if not current_id and not matched:
                        break
                    continue
                if kind == "approval":
                    from .approval_store import ApprovalStore

                    held = ApprovalStore(self.workspace).create(
                        tool="workflow_approval",
                        args={"workflowId": workflow_id, "prompt": step.get("prompt")},
                        level=3,
                        reason=str(step.get("prompt") or step.get("title") or "workflow approval"),
                    )
                    row["status"] = "waiting_approval"
                    row["pendingApprovalId"] = held["approvalId"]
                    row["resumeIndex"] = (row.get("nodes") or row.get("steps") or []).index(step) + 1
                    row["resumeNodeId"] = self._follow(row, step, None)
                    row["resumeOutputs"] = outputs
                    row["resumePrevious"] = previous
                    outputs.append(
                        {
                            "stepId": step.get("stepId"),
                            "title": step.get("title"),
                            "type": kind,
                            "approvalId": held["approvalId"],
                            "answer": "waiting for approval",
                        }
                    )
                    run = {
                        "runId": new_id("wfr"),
                        "status": row["status"],
                        "outputs": outputs,
                        "finishedAt": _now(),
                    }
                    row["runs"] = list(row.get("runs") or [])[-19:] + [run]
                    self._write(row)
                    return row
                if kind == "task":
                    from .agent_tasks import TaskStore

                    task = TaskStore(self.workspace).create(title=str(step.get("prompt") or step.get("title")))
                    previous = task["title"]
                    outputs.append(
                        {
                            "stepId": step.get("stepId"),
                            "title": step.get("title"),
                            "type": kind,
                            "taskId": task["taskId"],
                            "answer": task["title"],
                        }
                    )
                    current_id = self._follow(row, step, None) or ""
                    continue
                try:
                    result = ask_fn(str(step.get("prompt") or ""))
                except Exception:
                    result = ask_fn(str(step.get("prompt") or ""))
                from .execution_integrity import execution_block_reason

                blocked = execution_block_reason(result)
                previous = str(result.get("answer") or "")
                outputs.append(
                    {
                        "stepId": step.get("stepId"),
                        "title": step.get("title"),
                        "type": kind,
                        "answer": previous[:4000],
                        "sessionId": result.get("sessionId"),
                        "dqs": result.get("dqs"),
                        "blockedReason": blocked,
                    }
                )
                if blocked:
                    row["status"] = "failed"
                    row["blockedReason"] = blocked
                    break
                current_id = self._follow(row, step, None) or ""
            if row.get("status") != "failed":
                row["status"] = "done"
        except Exception as exc:
            row["status"] = "error"
            outputs.append({"error": str(exc)})
            run = {
                "runId": new_id("wfr"),
                "status": row["status"],
                "outputs": outputs,
                "finishedAt": _now(),
            }
            row["runs"] = list(row.get("runs") or [])[-19:] + [run]
            self._write(row)
            raise
        run = {
            "runId": new_id("wfr"),
            "status": row["status"],
            "outputs": outputs,
            "finishedAt": _now(),
        }
        row["runs"] = list(row.get("runs") or [])[-19:] + [run]
        self._write(row)
        from .workspace_ops import NotificationStore

        NotificationStore(self.workspace).add(
            kind="workflow.done" if row.get("status") == "done" else "workflow.error",
            text=f"{row.get('name')} {row.get('status')}",
            ref=str(row.get("workflowId")),
        )
        return row

    def resume(
        self,
        workflow_id: str,
        *,
        ask_fn: Callable[[str], dict[str, Any]],
    ) -> dict[str, Any]:
        row = self.get(workflow_id)
        if not row:
            raise KeyError("workflow not found")
        if row.get("status") != "waiting_approval":
            raise ValueError("workflow is not waiting for approval")
        nodes = list(row.get("nodes") or row.get("steps") or [])
        start = int(row.get("resumeIndex") or 0)
        outputs = list(row.get("resumeOutputs") or [])
        previous = str(row.get("resumePrevious") or "")
        row["status"] = "running"
        row["pendingApprovalId"] = None
        self._write(row)
        try:
            for step in nodes[start:]:
                kind = str(step.get("type") or "action")
                if kind in {"trigger", "approval"}:
                    if kind == "approval":
                        row["status"] = "waiting_approval"
                        row["resumeIndex"] = nodes.index(step) + 1
                        row["resumeOutputs"] = outputs
                        row["resumePrevious"] = previous
                        self._write(row)
                        return self.run(workflow_id, ask_fn=ask_fn)
                    continue
                if kind == "condition":
                    needle = str(step.get("contains") or step.get("prompt") or "").lower()
                    matched = bool(needle) and needle in previous.lower()
                    outputs.append(
                        {
                            "stepId": step.get("stepId"),
                            "title": step.get("title"),
                            "type": kind,
                            "matched": matched,
                            "answer": "matched" if matched else "skipped",
                        }
                    )
                    if not matched:
                        break
                    continue
                if kind == "task":
                    from .agent_tasks import TaskStore

                    task = TaskStore(self.workspace).create(title=str(step.get("prompt") or step.get("title")))
                    previous = task["title"]
                    outputs.append(
                        {
                            "stepId": step.get("stepId"),
                            "title": step.get("title"),
                            "type": kind,
                            "taskId": task["taskId"],
                            "answer": task["title"],
                        }
                    )
                    continue
                try:
                    result = ask_fn(str(step.get("prompt") or ""))
                except Exception:
                    result = ask_fn(str(step.get("prompt") or ""))
                from .execution_integrity import execution_block_reason

                blocked = execution_block_reason(result)
                previous = str(result.get("answer") or "")
                outputs.append(
                    {
                        "stepId": step.get("stepId"),
                        "title": step.get("title"),
                        "type": kind,
                        "answer": previous[:4000],
                        "sessionId": result.get("sessionId"),
                        "dqs": result.get("dqs"),
                        "blockedReason": blocked,
                    }
                )
                if blocked:
                    row = self.get(workflow_id) or row
                    row["status"] = "failed"
                    row["blockedReason"] = blocked
                    row["resumeIndex"] = None
                    row["runs"] = list(row.get("runs") or [])[-19:] + [
                        {"runId": new_id("wfr"), "status": "failed", "outputs": outputs, "finishedAt": _now()}
                    ]
                    self._write(row)
                    return row
            row = self.get(workflow_id) or row
            row["status"] = "done"
            row["resumeIndex"] = None
            row["runs"] = list(row.get("runs") or [])[-19:] + [
                {"runId": new_id("wfr"), "status": "done", "outputs": outputs, "finishedAt": _now()}
            ]
            self._write(row)
            return row
        except Exception as exc:
            row = self.get(workflow_id) or row
            row["status"] = "error"
            row["error"] = str(exc)[:500]
            self._write(row)
            raise


def draft_workflow(description: str) -> dict[str, Any]:
    text = " ".join(str(description or "").split())
    if len(text) < 8:
        raise ValueError("description is required")
    lowered = text.lower()
    schedule = None
    if "thứ hai" in lowered or "monday" in lowered:
        schedule = "every monday"
    elif "mỗi ngày" in lowered or "daily" in lowered:
        schedule = "daily"
    nodes: list[dict[str, Any]] = [
        {"type": "trigger", "title": "Khi chạy", "prompt": schedule or "manual", "schedule": schedule}
    ]
    if any(word in lowered for word in ("nghiên cứu", "research", "đối thủ", "competitor")):
        nodes.append({"type": "action", "title": "Nghiên cứu", "prompt": text})
    nodes.append({"type": "task", "title": "Tạo việc", "prompt": text[:160]})
    if any(word in lowered for word in ("duyệt", "approval", "ceo")):
        nodes.append({"type": "approval", "title": "Chờ duyệt", "prompt": "Người phụ trách duyệt báo cáo"})
    nodes.append({"type": "action", "title": "Báo cáo", "prompt": f"Viết báo cáo ngắn cho: {text}"})
    return {"name": text[:80], "nodes": nodes, "schedule": schedule}
