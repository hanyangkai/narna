"""Supervisor run that assigns real Ask turns to specialist roles."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .agent_artifacts import ArtifactStore
from .agent_skills import SkillStore
from .agent_tasks import TaskStore
from .audit_chain import AuditChain
from .ids import new_id

_RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")

SPECIALISTS = (
    ("research", "Research Agent", "Research the objective. List facts, sources still missing, and assumptions."),
    ("strategy", "Strategy Agent", "Turn the research into options, tradeoffs, and a recommended path."),
    ("finance", "Finance Agent", "Check cost, budget pressure, and what cannot be known yet."),
    ("marketing", "Marketing Agent", "Identify the customer, message, and the next campaign action."),
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class WorkforceStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "workforce"
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, run_id: str) -> Path:
        if not _RUN_ID_RE.fullmatch(str(run_id or "")):
            raise ValueError("invalid workforce run id")
        return self.root / f"{run_id}.json"

    def _write(self, row: dict[str, Any]) -> None:
        row["updatedAt"] = _now()
        self._path(str(row["runId"])).write_text(
            json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    def get(self, run_id: str) -> dict[str, Any] | None:
        try:
            path = self._path(run_id)
        except ValueError:
            return None
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def list_runs(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for path in self.root.glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(row, dict) and row.get("runId"):
                rows.append(row)
        rows.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
        return rows

    def create(self, objective: str) -> dict[str, Any]:
        text = " ".join(str(objective or "").split())
        if not text:
            raise ValueError("objective is required")
        row = {
            "runId": new_id("wfrun"),
            "objective": text[:2000],
            "status": "queued",
            "plan": [],
            "outputs": [],
            "reportArtifactId": None,
            "createdAt": _now(),
            "updatedAt": _now(),
        }
        self._write(row)
        return row

    def cancel(self, run_id: str) -> dict[str, Any] | None:
        row = self.get(run_id)
        if not row:
            return None
        if row.get("status") in {"done", "error", "cancelled"}:
            return row
        row["status"] = "cancelled"
        self._write(row)
        return row

    def run(
        self,
        run_id: str,
        *,
        ask_fn: Callable[[str], dict[str, Any]],
    ) -> dict[str, Any]:
        row = self.get(run_id)
        if not row:
            raise KeyError("workforce run not found")
        if row.get("status") == "cancelled":
            return row
        row["status"] = "running"
        skills = SkillStore(self.workspace).list_skills()
        if row.get("plan") and row.get("outputs"):
            return self._continue(row, ask_fn=ask_fn)
        planner = ask_fn(
            f"Plan this objective and list assumptions. Do not claim the work is finished.\n{row['objective']}"
        )
        row["planner"] = {
            "sessionId": planner.get("sessionId"),
            "answer": str(planner.get("answer") or "")[:2000],
        }
        plan = []
        for key, title, instruction in SPECIALISTS:
            matched = next((skill for skill in skills if key in str(skill.get("name") or "").lower() or key in str(skill.get("skillId") or "")), None)
            task = TaskStore(self.workspace).create(
                title=f"{title}: {row['objective'][:80]}",
                detail=instruction,
                assignee=title,
            )
            plan.append(
                {
                    "role": key,
                    "title": title,
                    "instruction": instruction,
                    "skillId": (matched or {}).get("skillId"),
                    "taskId": task["taskId"],
                }
            )
        row["plan"] = plan
        self._write(row)
        outputs: list[dict[str, Any]] = []
        try:
            for step in plan:
                current = self.get(run_id) or row
                if current.get("status") == "cancelled":
                    return current
                prior = "\n\n".join(f"{item['title']}: {item['answer']}" for item in outputs)
                prompt = (
                    f"You are the {step['title']}. Objective: {row['objective']}\n"
                    f"{step['instruction']}\n"
                    f"Shared context:\n{prior or 'No specialist output yet.'}\n"
                    "Return a concrete work product, not a plan to start later."
                )
                try:
                    result = ask_fn(prompt)
                except Exception:
                    result = ask_fn(prompt)
                answer = str(result.get("answer") or "")
                outputs.append(
                    {
                        "role": step["role"],
                        "title": step["title"],
                        "taskId": step["taskId"],
                        "sessionId": result.get("sessionId"),
                        "dqs": result.get("dqs"),
                        "answer": answer[:4000],
                    }
                )
                TaskStore(self.workspace).update(step["taskId"], status="done")
                row["outputs"] = outputs
                self._write(row)
            review_prompt = (
                "Verify these specialist outputs. List unsupported claims, missing evidence, and the finished report.\n"
                + "\n\n".join(f"## {item['title']}\n{item['answer']}" for item in outputs)
            )
            review = ask_fn(review_prompt)
            report = (
                f"# {row['objective']}\n\n"
                + "\n\n".join(f"## {item['title']}\n{item['answer']}" for item in outputs)
                + f"\n\n## Verification\n{review.get('answer') or ''}"
            )
            artifact = ArtifactStore(self.workspace).save(
                title=f"Báo cáo: {row['objective'][:80]}",
                text=report,
                kind="report",
            )
            outputs.append(
                {
                    "role": "verifier",
                    "title": "Verification Agent",
                    "sessionId": review.get("sessionId"),
                    "dqs": review.get("dqs"),
                    "answer": str(review.get("answer") or "")[:4000],
                }
            )
            row["outputs"] = outputs
            row["reportArtifactId"] = artifact["artifactId"]
            row["status"] = "done"
            self._write(row)
            AuditChain(self.workspace).append(
                kind="workforce.completed",
                payload={"runId": run_id, "artifactId": artifact["artifactId"]},
            )
            return row
        except Exception as exc:
            row["status"] = "error"
            row["error"] = str(exc)[:500]
            row["outputs"] = outputs
            self._write(row)
            raise

    def resume(self, run_id: str, *, ask_fn: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
        row = self.get(run_id)
        if not row:
            raise KeyError("workforce run not found")
        if row.get("status") == "done":
            return row
        if row.get("status") == "cancelled":
            return row
        row["status"] = "running"
        self._write(row)
        return self.run(run_id, ask_fn=ask_fn)

    def _continue(self, row: dict[str, Any], *, ask_fn: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
        outputs = [item for item in (row.get("outputs") or []) if item.get("role") != "verifier"]
        done_roles = {item.get("role") for item in outputs}
        try:
            for step in row.get("plan") or []:
                if step.get("role") in done_roles:
                    continue
                current = self.get(str(row["runId"])) or row
                if current.get("status") == "cancelled":
                    return current
                prior = "\n\n".join(f"{item['title']}: {item['answer']}" for item in outputs)
                result = ask_fn(
                    f"You are the {step['title']}. Objective: {row['objective']}\n"
                    f"{step['instruction']}\nShared context:\n{prior}"
                )
                outputs.append(
                    {
                        "role": step["role"],
                        "title": step["title"],
                        "taskId": step.get("taskId"),
                        "sessionId": result.get("sessionId"),
                        "dqs": result.get("dqs"),
                        "answer": str(result.get("answer") or "")[:4000],
                    }
                )
                if step.get("taskId"):
                    TaskStore(self.workspace).update(str(step["taskId"]), status="done")
                row["outputs"] = outputs
                self._write(row)
            review = ask_fn(
                "Verify these specialist outputs. List unsupported claims, missing evidence, and the finished report.\n"
                + "\n\n".join(f"## {item['title']}\n{item['answer']}" for item in outputs)
            )
            report = (
                f"# {row['objective']}\n\n"
                + "\n\n".join(f"## {item['title']}\n{item['answer']}" for item in outputs)
                + f"\n\n## Verification\n{review.get('answer') or ''}"
            )
            artifact = ArtifactStore(self.workspace).save(
                title=f"Báo cáo: {row['objective'][:80]}",
                text=report,
                kind="report",
            )
            outputs.append(
                {
                    "role": "verifier",
                    "title": "Verification Agent",
                    "sessionId": review.get("sessionId"),
                    "dqs": review.get("dqs"),
                    "answer": str(review.get("answer") or "")[:4000],
                }
            )
            row["outputs"] = outputs
            row["reportArtifactId"] = artifact["artifactId"]
            row["status"] = "done"
            self._write(row)
            return row
        except Exception as exc:
            row["status"] = "error"
            row["error"] = str(exc)[:500]
            row["outputs"] = outputs
            self._write(row)
            raise
