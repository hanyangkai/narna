"""Supervisor run that assigns real Ask turns to specialist roles."""

from __future__ import annotations

import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .atomic_file import write_text_atomic
from .agent_artifacts import ArtifactStore
from .agent_skills import SkillStore
from .agent_tasks import TaskStore
from .audit_chain import AuditChain
from .company_execution import call_ask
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
        self._lock = threading.Lock()

    def _path(self, run_id: str) -> Path:
        if not _RUN_ID_RE.fullmatch(str(run_id or "")):
            raise ValueError("invalid workforce run id")
        return self.root / f"{run_id}.json"

    def _checkpoint_path(self, run_id: str) -> Path:
        return self.root / f"{run_id}.checkpoint.json"

    def _write(self, row: dict[str, Any]) -> None:
        row["updatedAt"] = _now()
        write_text_atomic(self._path(str(row["runId"])),
            json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        self._save_checkpoint(row)

    def _save_checkpoint(self, row: dict[str, Any]) -> dict[str, Any]:
        outputs = list(row.get("outputs") or [])
        checkpoint = {
            "runId": row.get("runId"),
            "status": row.get("status"),
            "stage": "done" if row.get("status") == "done" else ("planned" if row.get("plan") else "started"),
            "completedRoles": [item.get("role") for item in outputs if item.get("role")],
            "turnsUsed": row.get("turnsUsed") or 0,
            "updatedAt": row.get("updatedAt") or _now(),
        }
        if outputs:
            checkpoint["stage"] = "specialists" if row.get("status") != "done" else "done"
        write_text_atomic(self._checkpoint_path(str(row["runId"])),
            json.dumps(checkpoint, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        row["checkpoint"] = checkpoint
        return checkpoint

    def checkpoint(self, run_id: str) -> dict[str, Any] | None:
        row = self.get(run_id)
        if not row:
            return None
        path = self._checkpoint_path(run_id)
        if path.exists():
            try:
                saved = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                saved = None
            if isinstance(saved, dict):
                return saved
        return self._save_checkpoint(row)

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

    def create(
        self,
        objective: str,
        *,
        timeout_sec: int = 180,
        budget_turns: int = 12,
    ) -> dict[str, Any]:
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
            "timeoutSec": max(15, min(int(timeout_sec or 180), 900)),
            "budgetTurns": max(3, min(int(budget_turns or 12), 40)),
            "turnsUsed": 0,
            "loopDetected": False,
            "parallel": True,
            "progress": [],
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
        row["startedAt"] = row.get("startedAt") or _now()
        self._progress(row, "Đang lập kế hoạch")
        skills = SkillStore(self.workspace).list_skills()
        if row.get("plan"):
            return self._continue(row, ask_fn=ask_fn)
        self._guard(row)
        planner = ask_fn(
            f"Plan this objective and list assumptions. Do not claim the work is finished.\n{row['objective']}"
        )
        row["turnsUsed"] = int(row.get("turnsUsed") or 0) + 1
        from .execution_integrity import execution_block_reason

        planner_block = execution_block_reason(planner)
        row["planner"] = {
            "sessionId": planner.get("sessionId"),
            "answer": str(planner.get("answer") or "")[:2000],
            "blockedReason": planner_block,
        }
        if planner_block:
            row["status"] = "failed"
            row["blockedReason"] = planner_block
            self._write(row)
            return row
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
            research = plan[0]
            self._progress(row, "Đang nghiên cứu")
            outputs.append(self._specialist(row, research, "", ask_fn))
            row["outputs"] = list(outputs)
            self._write(row)
            prior = f"{outputs[0]['title']}: {outputs[0]['answer']}"
            rest = plan[1:]
            self._progress(row, "Đang giao việc cho các chuyên gia")
            with ThreadPoolExecutor(max_workers=max(1, len(rest))) as pool:
                futures = [pool.submit(self._specialist, row, step, prior, ask_fn) for step in rest]
                for future in futures:
                    outputs.append(future.result())
            answers = [str(item.get("answer") or "") for item in outputs]
            if len(answers) != len(set(answers)) and any(len(item) > 40 for item in answers):
                row["loopDetected"] = True
            row["outputs"] = outputs
            self._write(row)
            self._guard(row)
            self._progress(row, "Đang kiểm tra bằng chứng")
            review_prompt = (
                "Verify these specialist outputs. List unsupported claims, missing evidence, and the finished report.\n"
                + "\n\n".join(f"## {item['title']}\n{item['answer']}" for item in outputs)
            )
            review = ask_fn(review_prompt)
            row["turnsUsed"] = int(row.get("turnsUsed") or 0) + 1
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
            self._guard(row)
            self._progress(row, "Đang viết báo cáo")
            report_turn = ask_fn(
                "Write the finished report from the verified findings. Keep assumptions separate.\n" + report
            )
            row["turnsUsed"] = int(row.get("turnsUsed") or 0) + 1
            outputs.append(
                {
                    "role": "reporter",
                    "title": "Reporting Agent",
                    "sessionId": report_turn.get("sessionId"),
                    "dqs": report_turn.get("dqs"),
                    "answer": str(report_turn.get("answer") or "")[:4000],
                }
            )
            from .execution_integrity import execution_block_reason

            review_block = execution_block_reason(review)
            report_block = execution_block_reason(report_turn)
            if review_block:
                outputs[-2]["blockedReason"] = review_block
            if report_block:
                outputs[-1]["blockedReason"] = report_block
            row["outputs"] = outputs
            row["reportArtifactId"] = artifact["artifactId"]
            blocked = next((item.get("blockedReason") for item in outputs if item.get("blockedReason")), None) or review_block or report_block
            row["status"] = "failed" if blocked else "done"
            if blocked:
                row["blockedReason"] = blocked
            self._progress(row, "Bị chặn" if blocked else "Đã xong")
            self._write(row)
            AuditChain(self.workspace).append(
                kind="workforce.completed" if row.get("status") == "done" else "workforce.blocked",
                payload={"runId": run_id, "artifactId": artifact["artifactId"], "status": row.get("status")},
            )
            return row
        except Exception as exc:
            current = self.get(run_id) or row
            if current.get("status") == "cancelled" or "cancelled" in str(exc):
                current["status"] = "cancelled"
                current["outputs"] = outputs
                self._write(current)
                return current
            row["status"] = "error"
            row["error"] = str(exc)[:500]
            row["outputs"] = outputs
            self._write(row)
            raise

    def _progress(self, row: dict[str, Any], text: str) -> None:
        events = list(row.get("progress") or [])
        events.append({"at": _now(), "text": text})
        row["progress"] = events[-20:]
        self._write(row)

    def _guard(self, row: dict[str, Any]) -> None:
        current = self.get(str(row.get("runId") or "")) or row
        if current.get("status") == "cancelled":
            raise RuntimeError("workforce run cancelled")
        started = str(row.get("startedAt") or current.get("startedAt") or "")
        if started:
            try:
                when = datetime.fromisoformat(started.replace("Z", "+00:00"))
                elapsed = (datetime.now(timezone.utc) - when).total_seconds()
            except Exception:
                elapsed = 0
            if elapsed > int(row.get("timeoutSec") or 180):
                raise TimeoutError("workforce run timed out")
        if int(row.get("turnsUsed") or 0) >= int(row.get("budgetTurns") or 12):
            raise RuntimeError("workforce budget exhausted")

    def _specialist(
        self,
        row: dict[str, Any],
        step: dict[str, Any],
        prior: str,
        ask_fn: Callable[[str], dict[str, Any]],
    ) -> dict[str, Any]:
        self._guard(row)
        prompt = (
            f"You are the {step['title']}. Objective: {row['objective']}\n"
            f"{step['instruction']}\n"
            f"Shared context:\n{prior or 'No specialist output yet.'}\n"
            "Return a concrete work product, not a plan to start later."
        )
        skill_id = str(step.get("skillId") or "") or None
        try:
            result = call_ask(ask_fn, prompt, skill_id=skill_id)
        except Exception:
            result = call_ask(ask_fn, prompt, skill_id=skill_id)
        from .execution_integrity import execution_block_reason

        blocked = execution_block_reason(result)
        with self._lock:
            row["turnsUsed"] = int(row.get("turnsUsed") or 0) + 1
            if step.get("taskId"):
                TaskStore(self.workspace).update(str(step["taskId"]), status="blocked" if blocked else "done")
        return {
            "role": step["role"],
            "title": step["title"],
            "taskId": step.get("taskId"),
            "sessionId": result.get("sessionId"),
            "dqs": result.get("dqs"),
            "answer": str(result.get("answer") or "")[:4000],
            "blockedReason": blocked,
        }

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
                result = call_ask(
                    ask_fn,
                    (
                        f"You are the {step['title']}. Objective: {row['objective']}\n"
                        f"{step['instruction']}\nShared context:\n{prior}"
                    ),
                    skill_id=str(step.get("skillId") or "") or None,
                )
                from .execution_integrity import execution_block_reason

                blocked = execution_block_reason(result)
                outputs.append(
                    {
                        "role": step["role"],
                        "title": step["title"],
                        "taskId": step.get("taskId"),
                        "sessionId": result.get("sessionId"),
                        "dqs": result.get("dqs"),
                        "answer": str(result.get("answer") or "")[:4000],
                        "blockedReason": blocked,
                    }
                )
                if step.get("taskId"):
                    TaskStore(self.workspace).update(str(step["taskId"]), status="blocked" if blocked else "done")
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
            report_turn = ask_fn(
                "Write the finished report from the verified findings. Keep assumptions separate.\n" + report
            )
            outputs.append(
                {
                    "role": "reporter",
                    "title": "Reporting Agent",
                    "sessionId": report_turn.get("sessionId"),
                    "dqs": report_turn.get("dqs"),
                    "answer": str(report_turn.get("answer") or "")[:4000],
                }
            )
            from .execution_integrity import execution_block_reason

            review_block = execution_block_reason(review)
            report_block = execution_block_reason(report_turn)
            if review_block:
                outputs[-2]["blockedReason"] = review_block
            if report_block:
                outputs[-1]["blockedReason"] = report_block
            row["outputs"] = outputs
            row["reportArtifactId"] = artifact["artifactId"]
            blocked = next((item.get("blockedReason") for item in outputs if item.get("blockedReason")), None)
            row["status"] = "failed" if blocked else "done"
            if blocked:
                row["blockedReason"] = blocked
            self._write(row)
            return row
        except Exception as exc:
            row["status"] = "error"
            row["error"] = str(exc)[:500]
            row["outputs"] = outputs
            self._write(row)
            raise
