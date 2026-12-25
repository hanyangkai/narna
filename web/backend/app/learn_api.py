"""Learn AI lessons. Draft lessons stay hidden until an admin publishes them."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .agent_os_api import _require
from .auth import get_org_optional
from .database import get_db
from .models import Organization

router = APIRouter()

_LESSON_DIR = Path(__file__).resolve().parent / "learn" / "lessons"
_REQUIRED = (
    "id",
    "version",
    "title",
    "minutes",
    "level",
    "steps",
    "practice",
    "check",
    "sources",
    "reviewedAt",
    "status",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _override_path() -> Path:
    root = os.environ.get("UAP_TENANT_ROOT") or os.environ.get("NARNA_TENANT_ROOT") or ""
    base = Path(root) if root else Path.cwd() / ".uap" / "tenants"
    base.mkdir(parents=True, exist_ok=True)
    return base / ".learn-lesson-status.json"


def _overrides() -> dict[str, str]:
    path = _override_path()
    if not path.is_file():
        return {}
    try:
        row = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {str(key): str(value) for key, value in row.items()} if isinstance(row, dict) else {}


def _save_override(lesson_id: str, status: str) -> None:
    rows = _overrides()
    rows[lesson_id] = status
    _override_path().write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_lessons() -> list[dict[str, Any]]:
    overrides = _overrides()
    rows: list[dict[str, Any]] = []
    for path in sorted(_LESSON_DIR.glob("*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(row, dict) or any(key not in row for key in _REQUIRED):
            continue
        lesson_id = str(row["id"])
        if lesson_id in overrides:
            row = {**row, "status": overrides[lesson_id]}
        rows.append(row)
    rows.sort(key=lambda item: (int(item.get("order") or 99), str(item.get("id"))))
    return rows


def _progress_path(workspace: Path) -> Path:
    path = workspace / ".uap" / "learn-progress.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def load_progress(workspace: Path) -> dict[str, Any]:
    path = _progress_path(workspace)
    if not path.is_file():
        return {"lessons": {}, "kept": {}}
    try:
        row = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"lessons": {}, "kept": {}}
    if not isinstance(row, dict):
        return {"lessons": {}, "kept": {}}
    row.setdefault("lessons", {})
    row.setdefault("kept", {})
    return row


def save_progress(workspace: Path, row: dict[str, Any]) -> None:
    _progress_path(workspace).write_text(json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _lesson(lesson_id: str, *, learner: bool) -> dict[str, Any]:
    for row in load_lessons():
        if str(row.get("id")) != lesson_id:
            continue
        if learner and row.get("status") != "published":
            raise HTTPException(status_code=404, detail="lesson not found")
        return row
    raise HTTPException(status_code=404, detail="lesson not found")


def _employees(workspace: Path) -> list[dict[str, Any]]:
    from uap.employees import EmployeeStore

    return EmployeeStore(workspace).list_employees()


def _customized(workspace: Path) -> dict[str, Any] | None:
    for row in _employees(workspace):
        if int(row.get("publishedVersion") or 1) > 1:
            return row
    return None


def _resolve_screen(workspace: Path, screen: str) -> str:
    employees = _employees(workspace)
    employee_id = str((employees[0] or {}).get("employeeId") or "") if employees else ""
    return screen.replace("{employeeId}", employee_id)


def check_lesson(workspace: Path, lesson: dict[str, Any]) -> dict[str, Any]:
    kind = str((lesson.get("check") or {}).get("kind") or "")
    employees = _employees(workspace)
    if kind == "employees":
        if employees:
            return {"passed": True, "kept": {"employeeId": employees[0].get("employeeId")}}
        return {"passed": False, "fix": "Chưa có nhân viên trong tài khoản."}
    customized = _customized(workspace)
    if kind == "voice":
        tone = str(((customized or {}).get("profile") or {}).get("tone") or "").strip()
        if customized and tone:
            return {"passed": True, "kept": {"employeeId": customized.get("employeeId"), "tone": tone}}
        return {"passed": False, "fix": "Xuất bản giọng mới trên trang Tùy chỉnh."}
    if kind == "instructions":
        text = str(((customized or {}).get("profile") or {}).get("instructions") or "").strip()
        if customized and len(text) >= 20:
            return {"passed": True, "kept": {"employeeId": customized.get("employeeId")}}
        return {"passed": False, "fix": "Xuất bản hướng dẫn đã sửa."}
    if kind == "skill":
        from uap.agent_skills import SkillStore

        for skill in SkillStore(workspace).list_skills():
            tags = {str(tag) for tag in (skill.get("tags") or [])}
            name = str(skill.get("name") or "")
            if "learn" in tags or name.startswith("Học"):
                return {"passed": True, "kept": {"skillId": skill.get("skillId"), "name": name}}
        return {"passed": False, "fix": "Lưu một skill có tên bắt đầu bằng Học."}
    if kind == "schedule":
        for row in employees:
            schedule = str((row.get("work") or {}).get("schedule") or "").strip()
            if schedule and int(row.get("publishedVersion") or 1) > 1:
                return {"passed": True, "kept": {"employeeId": row.get("employeeId"), "schedule": schedule}}
        return {"passed": False, "fix": "Xuất bản lịch làm việc của nhân viên."}
    if kind == "task":
        from uap.run_store import RunStore

        target = customized
        if target is None:
            return {"passed": False, "fix": "Cần một nhân viên đã Tùy chỉnh."}
        skill_id = str(target.get("skillId") or target.get("legacySkillId") or "")
        for run in RunStore(workspace).list_runs():
            if str(run.get("skillId") or "") == skill_id and str(run.get("answer") or "").strip():
                return {
                    "passed": True,
                    "kept": {"employeeId": target.get("employeeId"), "runId": run.get("runId")},
                }
        return {"passed": False, "fix": "Giao một việc cho nhân viên đã Tùy chỉnh."}
    if kind == "path":
        progress = load_progress(workspace)
        needed = [str(row["id"]) for row in load_lessons() if row.get("status") == "published" and row.get("id") != lesson.get("id")]
        missing = [item for item in needed if not (progress.get("lessons") or {}).get(item, {}).get("completed")]
        task = check_lesson(workspace, {"check": {"kind": "task"}})
        if not missing and task.get("passed"):
            return {"passed": True, "kept": {"employeeId": (task.get("kept") or {}).get("employeeId"), "runId": (task.get("kept") or {}).get("runId")}}
        return {"passed": False, "fix": "Hoàn thành các bài trước và giữ kết quả việc đã chạy."}
    return {"passed": False, "fix": "Bài này chưa có bước kiểm."}


def _public(workspace: Path, row: dict[str, Any]) -> dict[str, Any]:
    practice = dict(row.get("practice") or {})
    practice["screen"] = _resolve_screen(workspace, str(practice.get("screen") or ""))
    return {
        "id": row.get("id"),
        "version": row.get("version"),
        "title": row.get("title"),
        "titleEn": row.get("titleEn") or row.get("title"),
        "minutes": row.get("minutes"),
        "level": row.get("level"),
        "steps": row.get("steps"),
        "practice": practice,
        "check": row.get("check"),
        "sources": row.get("sources"),
        "reviewedAt": row.get("reviewedAt"),
        "status": row.get("status"),
        "order": row.get("order"),
    }


@router.get("/v1/learn/lessons")
def learn_lessons(
    request: Request,
    includeDrafts: bool = False,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from .company_ready import prepare_workspace

    permission = "policy.write" if includeDrafts else "workspace.read"
    resolved, ws, _principal = _require(request, org, db, permission)
    prepare_workspace(db, resolved.id, account_name=str(resolved.name or ""))
    rows = load_lessons()
    if not includeDrafts:
        rows = [row for row in rows if row.get("status") == "published"]
    return {"ok": True, "lessons": [_public(ws, row) for row in rows], "count": len(rows)}


@router.get("/v1/learn/progress")
def learn_progress(
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _resolved, ws, _principal = _require(request, org, db, "workspace.read")
    progress = load_progress(ws)
    return {"ok": True, "progress": progress}


@router.post("/v1/learn/lessons/{lesson_id}/check")
def learn_check(
    lesson_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from .company_ready import prepare_workspace

    resolved, ws, _principal = _require(request, org, db, "workspace.write")
    prepare_workspace(db, resolved.id, account_name=str(resolved.name or ""))
    lesson = _lesson(lesson_id, learner=True)
    result = check_lesson(ws, lesson)
    progress = load_progress(ws)
    progress["lessons"].setdefault(lesson_id, {})
    progress["lessons"][lesson_id]["checkedAt"] = _now()
    progress["lessons"][lesson_id]["passed"] = bool(result.get("passed"))
    if result.get("passed"):
        progress["kept"][lesson_id] = result.get("kept") or {}
    save_progress(ws, progress)
    return {"ok": True, "lessonId": lesson_id, **result}


@router.post("/v1/learn/lessons/{lesson_id}/complete")
def learn_complete(
    lesson_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _resolved, ws, _principal = _require(request, org, db, "workspace.write")
    lesson = _lesson(lesson_id, learner=True)
    result = check_lesson(ws, lesson)
    if not result.get("passed"):
        raise HTTPException(status_code=409, detail=result.get("fix") or "lesson check failed")
    progress = load_progress(ws)
    progress["lessons"][lesson_id] = {
        "passed": True,
        "completed": True,
        "completedAt": _now(),
    }
    progress["kept"][lesson_id] = result.get("kept") or {}
    save_progress(ws, progress)
    return {"ok": True, "lessonId": lesson_id, "kept": result.get("kept") or {}, "progress": progress}


@router.post("/v1/learn/lessons/{lesson_id}/publish")
def learn_publish(
    lesson_id: str,
    request: Request,
    org: Organization | None = Depends(get_org_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _resolved, ws, _principal = _require(request, org, db, "policy.write")
    lesson = _lesson(lesson_id, learner=False)
    _save_override(lesson_id, "published")
    return {"ok": True, "lesson": _public(ws, {**lesson, "status": "published"})}
