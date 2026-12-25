"""Keep evidence-backed lessons from finished draft work, then reuse them on the next similar task.

This is the NARNA slice of recursive harnessing: one pass after a task, no second live rollout,
and no edit to approval rules.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic

_LOCKS: dict[str, threading.Lock] = {}
_GUARD = threading.Lock()
_LIMIT = 40

DOMAINS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("sales", ("sales", "lead", "customer", "inbox", "reply", "khach")),
    ("catalog", ("catalog", "product", "order", "stock", "price", "shipping")),
    ("content", ("content", "caption", "post", "social", "creative", "image")),
    ("metrics", ("metric", "kpi", "report", "analytics", "revenue")),
    ("research", ("research", "competitor", "market", "brief", "source")),
    ("connections", ("gmail", "drive", "slack", "shopify", "connect", "adobe")),
)


def _lock_for(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _LOCKS[key] = lock
        return lock


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def domain_of(message: str) -> str:
    text = " ".join(str(message or "").lower().split())
    for domain, words in DOMAINS:
        if any(word in text for word in words):
            return domain
    return "operations"


def _store_path(workspace: str | Path) -> Path:
    root = Path(workspace) / ".uap" / "harness"
    root.mkdir(parents=True, exist_ok=True)
    return root / "lessons.json"


def list_lessons(workspace: str | Path) -> list[dict[str, Any]]:
    path = _store_path(workspace)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    rows = data.get("lessons") if isinstance(data, dict) else None
    return [row for row in rows or [] if isinstance(row, dict)]


def lessons_for(
    workspace: str | Path,
    message: str,
    *,
    limit: int = 3,
    employee_id: str | None = None,
) -> list[dict[str, Any]]:
    domain = domain_of(message)
    rows = []
    for row in list_lessons(workspace):
        if row.get("domain") != domain:
            continue
        owner = str(row.get("employeeId") or "")
        if owner and owner != str(employee_id or ""):
            continue
        rows.append(row)
    return rows[-limit:]


def lesson_lines(workspace: str | Path, message: str, *, employee_id: str | None = None) -> list[str]:
    lines = []
    for row in lessons_for(workspace, message, employee_id=employee_id):
        lesson = str(row.get("lesson") or "").strip()
        evidence = str(row.get("evidence") or "").strip()
        if lesson and evidence:
            lines.append(f"- [{row.get('domain')}] {lesson} Evidence: {evidence}")
    return lines


def _tool_bits(result: dict[str, Any]) -> tuple[list[str], list[str]]:
    failed: list[str] = []
    succeeded: list[str] = []
    for item in result.get("toolsUsed") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("tool") or "").strip()
        payload = item.get("result") if isinstance(item.get("result"), dict) else {}
        if not name:
            continue
        if payload.get("ok") is False or payload.get("needsApproval") or payload.get("error"):
            detail = str(payload.get("error") or "tool did not succeed")[:160]
            failed.append(f"{name}: {detail}")
        elif payload.get("ok") is True:
            succeeded.append(name)
    return failed, succeeded


def lesson_from_result(message: str, result: dict[str, Any]) -> dict[str, str] | None:
    """Build one lesson only when the run left tool or approval evidence."""
    failed, succeeded = _tool_bits(result)
    pending = result.get("pendingApprovals") if isinstance(result.get("pendingApprovals"), list) else []
    if pending:
        lesson = "This task stopped for approval. Keep the draft unpublished until a person approves it."
        evidence = f"{len(pending)} approval request(s) were still pending."
    elif failed:
        lesson = "A tool failed on this kind of task. Say what failed and do not invent the missing result."
        evidence = "; ".join(failed[:3])
    elif succeeded:
        lesson = "Use the tool results that were actually returned, and cite those tools."
        evidence = "Tools returned a result: " + ", ".join(succeeded[:6])
    else:
        return None
    cue = " ".join(str(message or "").split())[:180]
    if not cue:
        return None
    return {
        "domain": domain_of(message),
        "cue": cue,
        "lesson": lesson,
        "evidence": evidence[:400],
    }


def record_lesson(
    workspace: str | Path,
    message: str,
    result: dict[str, Any],
    *,
    employee_id: str | None = None,
) -> dict[str, Any] | None:
    built = lesson_from_result(message, result)
    if not built:
        return None
    path = _store_path(workspace)
    with _lock_for(path):
        rows = list_lessons(workspace)
        if rows and rows[-1].get("cue") == built["cue"] and rows[-1].get("evidence") == built["evidence"]:
            return rows[-1]
        row = {**built, "recordedAt": _now()}
        owner = employee_id or result.get("employeeId")
        if owner:
            row["employeeId"] = str(owner)
        rows.append(row)
        write_text_atomic(path, json.dumps({"lessons": rows[-_LIMIT:]}, indent=2) + "\n", encoding="utf-8")
        return row
