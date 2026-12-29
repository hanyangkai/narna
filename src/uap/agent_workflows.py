"""Step workflows that persist and run through Ask."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .atomic_file import write_text_atomic
from .ids import new_id
from .shop_work import KINDS, NO_DATA, READY_KINDS, read_shop_work

_RESULT_WORDS = {"done": "xong", "failed": "chưa xong", "error": "bị lỗi", "waiting_approval": "chờ anh/chị duyệt"}
_WF_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _coord(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number < -180 or number > 180:
        return None
    return number


def _radius(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        meters = int(value)
    except (TypeError, ValueError):
        return None
    return max(50, min(meters, 5000))


def _clean_text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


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
        write_text_atomic(self._path(str(row["workflowId"])),
            json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    def list_workflows(self, company_id: str | None = None) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        wanted = str(company_id or "").strip()
        for path in self.root.glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(row, dict) and row.get("workflowId"):
                if wanted and str(row.get("companyId") or "") != wanted:
                    continue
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
                    "schedule": str(item.get("schedule") or "")[:160] or None,
                    "contains": str(item.get("contains") or "")[:120] or None,
                    "event": str(item.get("event") or "")[:80] or None,
                    "timezone": str(item.get("timezone") or "")[:64] or None,
                    "place": str(item.get("place") or "")[:80] or None,
                    "latitude": _coord(item.get("latitude")),
                    "longitude": _coord(item.get("longitude")),
                    "radiusMeters": _radius(item.get("radiusMeters")),
                    "next": str(item.get("next") or "")[:80] or None,
                    "otherwise": str(item.get("otherwise") or "")[:80] or None,
                    "shopData": item.get("shopData") if kind == "action" and item.get("shopData") in KINDS else None,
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
        company_id: str | None = None,
        session_id: str | None = None,
        sources: str | None = None,
        boundaries: str | None = None,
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
            "paused": False,
            "companyId": _clean_text(company_id, 80) or None,
            "sessionId": _clean_text(session_id, 80) or None,
            "sources": _clean_text(sources, 1000),
            "boundaries": _clean_text(boundaries, 1000),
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

        if row.get("paused"):
            self._write(row)
            return
        trigger = next((node for node in (row.get("nodes") or []) if node.get("type") == "trigger"), None)
        event_name = str((trigger or {}).get("event") or "")
        prompt = str((trigger or {}).get("prompt") or "")
        schedule = str((trigger or {}).get("schedule") or prompt or "")
        from .workspace_ops import parse_schedule

        parsed = parse_schedule(schedule)
        if parsed.get("kind") == "location" or schedule.lower().startswith("location:"):
            row["locationPlace"] = str((trigger or {}).get("place") or parsed.get("place") or schedule.split(":", 1)[-1]).strip()[:80]
            row["location"] = {
                "place": row["locationPlace"],
                "latitude": (trigger or {}).get("latitude"),
                "longitude": (trigger or {}).get("longitude"),
                "radiusMeters": (trigger or {}).get("radiusMeters") or 200,
            }
            self._write(row)
            return
        if event_name or prompt.startswith("event:"):
            row["eventName"] = event_name or prompt.split(":", 1)[-1].strip()
            self._write(row)
            return
        minutes = schedule_minutes(schedule)
        if not minutes:
            return
        zone = str((trigger or {}).get("timezone") or OrgProfileStore(self.workspace).get().get("timezone") or "UTC")
        nxt = next_schedule_run(str(schedule), zone)
        if parsed.get("kind") == "once" and not nxt:
            raise ValueError("one-time start must be in the future")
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
        row["nextRunAt"] = job.get("nextRunAt") or nxt
        self._write(row)
        NotificationStore(self.workspace).add(
            kind="workflow.scheduled",
            text=f"{row.get('name')} chạy lúc {row['nextRunAt']} ({zone})",
            ref=str(row.get("workflowId")),
        )

    def _clear_schedule(self, row: dict[str, Any]) -> None:
        from .agent_jobs import AgentJobStore

        job_id = str(row.get("scheduleJobId") or "")
        if job_id:
            AgentJobStore(self.workspace).delete(job_id)
        for key in ("scheduleJobId", "scheduleMinutes", "nextRunAt", "eventName", "locationPlace", "location"):
            row.pop(key, None)

    def update_graph(
        self,
        workflow_id: str,
        *,
        name: str | None = None,
        nodes: list[dict[str, Any]] | None = None,
        edges: list[dict[str, Any]] | None = None,
        sources: str | None = None,
        boundaries: str | None = None,
        company_id: str | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any] | None:
        row = self.get(workflow_id)
        if not row:
            return None
        if name is not None:
            cleaned = " ".join(str(name).split())[:80]
            if not cleaned:
                raise ValueError("name is required")
            row["name"] = cleaned
        if sources is not None:
            row["sources"] = _clean_text(sources, 1000)
        if boundaries is not None:
            row["boundaries"] = _clean_text(boundaries, 1000)
        if company_id is not None:
            row["companyId"] = _clean_text(company_id, 80) or None
        if session_id is not None:
            row["sessionId"] = _clean_text(session_id, 80) or None
        if nodes is not None:
            normalized = self._normalize_nodes(nodes=nodes)
            row["nodes"] = normalized
            row["steps"] = normalized
            row["edges"] = self._normalize_edges(normalized, edges if edges is not None else row.get("edges"))
        elif edges is not None:
            row["edges"] = self._normalize_edges(list(row.get("nodes") or []), edges)
        self._write(row)
        if nodes is not None:
            self._clear_schedule(row)
            self._write(row)
            self._schedule(row)
            refreshed = self.get(workflow_id)
            if refreshed:
                return refreshed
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
            if row.get("paused"):
                continue
            if str(row.get("eventName") or "") == event:
                ran.append(self.run(str(row["workflowId"]), ask_fn=ask_fn))
        return ran

    def run(
        self,
        workflow_id: str,
        *,
        ask_fn: Callable[[str], dict[str, Any]],
        deliver: bool = False,
    ) -> dict[str, Any]:
        row = self.get(workflow_id)
        if not row:
            raise KeyError("workflow not found")
        if row.get("paused"):
            raise ValueError("workflow is paused")
        row["status"] = "running"
        row["deliverOnFinish"] = bool(deliver)
        self._write(row)
        nodes = list(row.get("nodes") or row.get("steps") or [])
        current_id = str((nodes[0] or {}).get("nodeId") or "") if nodes else ""
        return self._advance(row, ask_fn=ask_fn, current_id=current_id, outputs=[], previous="")

    def _advance(
        self,
        row: dict[str, Any],
        *,
        ask_fn: Callable[[str], dict[str, Any]],
        current_id: str,
        outputs: list[dict[str, Any]],
        previous: str,
    ) -> dict[str, Any]:
        workflow_id = str(row["workflowId"])
        nodes = list(row.get("nodes") or row.get("steps") or [])
        by_id = {str(node.get("nodeId")): node for node in nodes}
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
                    self._deliver(row)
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
                prompt = str(step.get("prompt") or "")
                shop_kind = step.get("shopData")
                if shop_kind:
                    figures = read_shop_work(self.workspace, str(shop_kind))
                    if not figures or shop_kind in READY_KINDS:
                        # The text is the result. No model call, so no invented figure and no cost.
                        previous = figures or NO_DATA
                        outputs.append(
                            {
                                "stepId": step.get("stepId"),
                                "title": step.get("title"),
                                "type": kind,
                                "answer": previous[:4000],
                                "blockedReason": None if figures else NO_DATA,
                            }
                        )
                        if not figures:
                            row["status"] = "failed"
                            row["blockedReason"] = NO_DATA
                            break
                        current_id = self._follow(row, step, None) or ""
                        continue
                    prompt += "\n\n" + figures
                if row.get("sources"):
                    prompt += "\n\nOnly use these sources: " + str(row.get("sources"))
                if row.get("boundaries"):
                    prompt += "\n\nDo not do these things unless a person is present: " + str(row.get("boundaries"))
                try:
                    result = ask_fn(prompt)
                except Exception:
                    result = ask_fn(prompt)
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
            self._deliver(row)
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
        self._deliver(row)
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
        if row.get("paused"):
            raise ValueError("workflow is paused")
        if row.get("status") != "waiting_approval":
            raise ValueError("workflow is not waiting for approval")
        nodes = list(row.get("nodes") or row.get("steps") or [])
        current_id = str(row.get("resumeNodeId") or "")
        if not current_id:
            start = int(row.get("resumeIndex") or 0)
            if 0 <= start < len(nodes):
                current_id = str(nodes[start].get("nodeId") or "")
        outputs = list(row.get("resumeOutputs") or [])
        previous = str(row.get("resumePrevious") or "")
        row["status"] = "running"
        row["pendingApprovalId"] = None
        row["resumeIndex"] = None
        row["resumeNodeId"] = None
        self._write(row)
        return self._advance(
            row,
            ask_fn=ask_fn,
            current_id=current_id,
            outputs=outputs,
            previous=previous,
        )

    def set_paused(self, workflow_id: str, paused: bool) -> dict[str, Any] | None:
        row = self.get(workflow_id)
        if not row:
            return None
        row["paused"] = bool(paused)
        self._clear_schedule(row)
        self._write(row)
        if not paused:
            self._schedule(row)
            return self.get(workflow_id)
        return row

    def delete(self, workflow_id: str) -> bool:
        row = self.get(workflow_id)
        if not row:
            return False
        if row.get("status") == "running":
            raise ValueError("workflow is running")
        self._clear_schedule(row)
        self._path(workflow_id).unlink(missing_ok=True)
        return True

    def deny_approval(self, workflow_id: str) -> dict[str, Any] | None:
        row = self.get(workflow_id)
        if not row:
            return None
        if row.get("status") != "waiting_approval":
            return row
        outputs = list(row.get("resumeOutputs") or [])
        outputs.append({"type": "approval", "title": "Duyệt", "answer": "denied"})
        row["status"] = "denied"
        row["pendingApprovalId"] = None
        row["resumeIndex"] = None
        row["resumeNodeId"] = None
        row["runs"] = list(row.get("runs") or [])[-19:] + [
            {"runId": new_id("wfr"), "status": "denied", "outputs": outputs, "finishedAt": _now()}
        ]
        self._write(row)
        self._deliver(row)
        return row

    def retarget_timezone(self, old_timezone: str, new_timezone: str) -> int:
        """Move routines that still use the previous workspace clock onto the new clock."""
        from .agent_jobs import AgentJobStore

        changed = 0
        old = str(old_timezone or "UTC")
        new = str(new_timezone or "UTC")
        if old == new:
            return 0
        for row in self.list_workflows():
            if str(row.get("timezone") or "UTC") != old:
                continue
            nodes = [dict(node) for node in (row.get("nodes") or [])]
            for node in nodes:
                if node.get("type") == "trigger":
                    node["timezone"] = new
            row["nodes"] = nodes
            row["timezone"] = new
            self._clear_schedule(row)
            self._write(row)
            self._schedule(row)
            changed += 1
        return changed

    def refresh_schedule(self, workflow_id: str) -> dict[str, Any] | None:
        from .agent_jobs import AgentJobStore

        row = self.get(workflow_id)
        if not row:
            return None
        job_id = str(row.get("scheduleJobId") or "")
        job = AgentJobStore(self.workspace).get(job_id) if job_id else None
        if job and job.get("enabled") and job.get("nextRunAt"):
            row["nextRunAt"] = job.get("nextRunAt")
        else:
            row["nextRunAt"] = None
        self._write(row)
        return row

    def arrive(self, workflow_id: str, *, ask_fn: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
        row = self.get(workflow_id)
        if not row:
            raise KeyError("workflow not found")
        if not row.get("locationPlace"):
            raise ValueError("workflow is not waiting for a location")
        return self.run(workflow_id, ask_fn=ask_fn, deliver=True)

    def upcoming(self, company_id: str | None = None) -> list[dict[str, Any]]:
        rows = [
            row
            for row in self.list_workflows(company_id)
            if row.get("nextRunAt") and not row.get("paused")
        ]
        rows.sort(key=lambda item: str(item.get("nextRunAt") or ""))
        return rows

    def _deliver(self, row: dict[str, Any]) -> None:
        if not row.get("deliverOnFinish"):
            return
        from .agent_session import AgentSessionStore

        sessions = AgentSessionStore(self.workspace)
        session_id = str(row.get("sessionId") or "")
        if not session_id:
            created = sessions.get_or_create(None, channel="workflow")
            session_id = str(created["sessionId"])
            row["sessionId"] = session_id
        last = (row.get("runs") or [{}])[-1]
        status = _RESULT_WORDS.get(str(row.get("status")), str(row.get("status")))
        lines = [f"**{row.get('name')}**: {status}"]
        for item in last.get("outputs") or []:
            if item.get("type") == "trigger":
                continue
            title = str(item.get("title") or item.get("type") or "bước")
            answer = str(item.get("blockedReason") or item.get("answer") or item.get("error") or "").strip()
            if answer.startswith("No live model answered"):
                answer = "Chưa có mô hình trực tiếp. Câu trả lời thử không được tính là kết quả việc."
            if answer:
                lines.append(f"**{title}**\n\n{answer}")
        sessions.append(
            session_id,
            role="assistant",
            content="\n\n".join(lines)[:8000],
            meta={"workflowId": row.get("workflowId"), "status": row.get("status")},
        )
        row["deliverOnFinish"] = False
        self._write(row)


def _clock_suffix(text: str) -> str:
    from .workspace_ops import parse_clock

    clock = parse_clock(text)
    if not clock:
        return ""
    return f" {clock[0]:02d}:{clock[1]:02d}"


def _field_after(text: str, labels: tuple[str, ...]) -> str:
    lowered = text.lower()
    stops = ("nguồn:", "sources:", "source:", "không được:", "không làm:", "do not:", "don't:")
    for label in labels:
        index = lowered.find(label)
        if index < 0:
            continue
        rest = text[index + len(label):]
        cut = len(rest)
        rest_lower = rest.lower()
        for stop in stops:
            found = rest_lower.find(stop)
            if found >= 0:
                cut = min(cut, found)
        return rest[:cut].strip(" :：-.")[:1000]
    return ""


def _work_text(text: str) -> str:
    cleaned = text
    for label in ("nguồn:", "nguồn ", "sources:", "source:", "không được:", "không làm:", "do not:", "don't:"):
        index = cleaned.lower().find(label)
        if index >= 0:
            cleaned = cleaned[:index]
    cleaned = re.sub(
        r"(?i)\b(?:mỗi ngày|hàng ngày|every day|daily|mỗi sáng|buổi sáng|every morning|mỗi tối|buổi tối|every evening|mỗi giờ|hourly|every hour|mỗi tuần|weekly|ngày trong tuần|weekdays?|mỗi thứ\s+\S+|every\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|thứ hai|thứ ba|thứ tư|thứ năm|thứ sáu|thứ bảy|chủ nhật|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
        " ",
        cleaned,
    )
    cleaned = re.sub(r"(?i)\b(?:lúc|at|vào)\s+\d{1,2}(?:[:h]\d{2})?(?:\s*(?:giờ|am|pm))?", " ", cleaned)
    cleaned = re.sub(r"\b\d{1,2}[:h]\d{2}\b", " ", cleaned)
    cleaned = re.sub(r"(?i)\b\d{1,2}\s*giờ(?:\s*\d{1,2})?\b", " ", cleaned)
    cleaned = re.sub(r"(?i)\b(?:tạo quy trình|tao quy trinh|create routine|quy trình|routine|playbook)\b", " ", cleaned)
    cleaned = re.sub(r"(?i)\b(?:chỉ lên lịch|không chạy ngay|schedule only|đừng chạy ngay)\b", " ", cleaned)
    return " ".join(cleaned.split()).strip(" ,.;:") or text


def _step_title(prompt: str) -> str:
    words = prompt.split()
    return " ".join(words[:8])[:80] or "Làm việc"


def draft_workflow(description: str, timezone_name: str | None = None) -> dict[str, Any]:
    from datetime import timedelta

    from .org_profile import zone_info
    from .workspace_ops import parse_clock

    text = " ".join(str(description or "").split())
    if len(text) < 8:
        raise ValueError("description is required")
    lowered = text.lower()
    clock = _clock_suffix(lowered)
    schedule = None
    place = ""
    zone = zone_info(timezone_name or "Asia/Saigon")
    local_now = datetime.now(zone)
    if any(word in lowered for word in ("khi đến", "khi toi", "when i arrive", "arrive at", "địa điểm")):
        place_match = re.search(r"(?:khi đến|arrive at|địa điểm)\s+(.+?)(?:\.|$)", lowered)
        place = (place_match.group(1).strip() if place_match else "vị trí đã chọn")[:80]
        schedule = f"location:{place}"
    elif any(word in lowered for word in ("mỗi giờ", "hourly", "every hour")):
        schedule = "hourly"
    elif "ngày trong tuần" in lowered or "weekdays" in lowered or "weekday" in lowered:
        schedule = f"weekdays{clock or ' 09:00'}"
    elif "thứ hai" in lowered or "monday" in lowered:
        schedule = "every monday" + clock
    elif any(word in lowered for word in ("thứ ba", "tuesday", "thứ tư", "wednesday", "thứ năm", "thursday", "thứ sáu", "friday", "thứ bảy", "saturday", "chủ nhật", "sunday")):
        day = next(
            name
            for name in ("tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "thứ ba", "thứ tư", "thứ năm", "thứ sáu", "thứ bảy", "chủ nhật")
            if name in lowered
        )
        schedule = f"every {day}{clock or ' 09:00'}"
    elif any(word in lowered for word in ("mỗi tuần", "weekly")):
        schedule = "every monday" + (clock or " 09:00")
    elif any(word in lowered for word in ("mỗi sáng", "buổi sáng", "every morning")):
        schedule = "daily" + (clock or " 07:30")
    elif any(word in lowered for word in ("mỗi tối", "buổi tối", "every evening")):
        schedule = "daily" + (clock or " 18:00")
    elif any(word in lowered for word in ("mỗi ngày", "daily", "every day", "hàng ngày")):
        schedule = "daily" + clock
    elif clock and any(word in lowered for word in ("một lần", "once", "ngày mai", "tomorrow", "nhắc tôi", "remind me")):
        day = local_now.date()
        date_match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", lowered)
        if date_match:
            day = datetime.strptime(date_match.group(1), "%Y-%m-%d").date()
        elif "ngày mai" in lowered or "tomorrow" in lowered:
            day = day + timedelta(days=1)
        else:
            hour, minute = parse_clock(lowered) or (9, 0)
            target = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if target <= local_now:
                day = day + timedelta(days=1)
        schedule = f"once {day.isoformat()} {clock.strip()}"
    trigger: dict[str, Any] = {
        "type": "trigger",
        "title": "Khi chạy",
        "prompt": schedule or "manual",
        "schedule": schedule,
    }
    if place:
        trigger["place"] = place
    work = _work_text(text)
    parts = [part.strip(" .,") for part in re.split(r"\s+(?:rồi|sau đó|then)\s+", work, flags=re.I) if part.strip(" .,")]
    if not parts:
        parts = [work]
    nodes: list[dict[str, Any]] = [trigger]
    research = any(word in lowered for word in ("nghiên cứu", "nghien cuu", "research", "đối thủ", "doi thu", "competitor"))
    if research and not any(any(word in part.lower() for word in ("nghiên cứu", "research", "đối thủ", "competitor")) for part in parts):
        nodes.append({"type": "action", "title": "Nghiên cứu", "prompt": work})
    wants_task = any(word in lowered for word in ("tạo việc", "tao viec", "create a task", "create task"))
    wants_approval = any(word in lowered for word in ("duyệt", "duyet", "approval", "ceo"))
    for part in parts:
        part_lower = part.lower()
        if wants_approval and any(word in part_lower for word in ("duyệt", "duyet", "approval")) and len(part.split()) <= 8:
            nodes.append({"type": "approval", "title": "Chờ duyệt", "prompt": part})
            continue
        if wants_task and any(word in part_lower for word in ("tạo việc", "tao viec", "create task")):
            nodes.append({"type": "task", "title": "Tạo việc", "prompt": part[:160]})
            continue
        nodes.append({"type": "action", "title": _step_title(part), "prompt": part})
    if wants_approval and not any(node["type"] == "approval" for node in nodes):
        nodes.append({"type": "approval", "title": "Chờ duyệt", "prompt": "Người phụ trách duyệt kết quả trước khi làm tiếp"})
    if not any(node["type"] in {"action", "task"} for node in nodes):
        nodes.append({"type": "action", "title": _step_title(work), "prompt": work})
    sources = _field_after(text, ("nguồn:", "nguồn ", "sources:", "source:"))
    boundaries = _field_after(text, ("không được:", "không làm:", "do not:", "don't:"))
    return {
        "name": _work_text(text)[:80],
        "nodes": nodes,
        "schedule": schedule,
        "sources": sources,
        "boundaries": boundaries,
        "place": place or None,
    }
