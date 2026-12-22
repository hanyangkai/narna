"""Create projects and tasks from short natural-language commands."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .agent_projects import ProjectStore
from .agent_tasks import TaskStore

_CREATE_TASK = re.compile(
    r"^(?:tạo việc|thêm việc|tạo task|create task|add task)\s*[:\-]?\s*(.+)$",
    re.I,
)
_CREATE_PROJECT = re.compile(
    r"^(?:tạo dự án|create project)\s*[:\-]?\s*(.+)$",
    re.I,
)
_DELEGATE = re.compile(
    r"(have the|ask the|giao|nhờ|nho).{0,80}(marketing|tiếp thị|tiep thi).{0,120}(finance|tài chính|tai chinh|ngân sách|ngan sach)",
    re.I | re.S,
)
_LIST_TASKS = re.compile(
    r"^(?:liệt kê việc|danh sách việc|list tasks|show tasks)\s*$",
    re.I,
)


def apply_workspace_intents(
    workspace: str | Path,
    message: str,
    *,
    session_id: str | None = None,
) -> dict[str, Any] | None:
    text = " ".join(str(message or "").split())
    if not text:
        return None
    if _DELEGATE.search(text):
        store = TaskStore(workspace)
        marketing = store.create(
            title="Chuẩn bị chiến dịch tiếp theo",
            detail=text[:4000],
            session_id=session_id,
            assignee="Marketing Agent",
        )
        finance = store.create(
            title="Kiểm tra ngân sách chiến dịch",
            detail=text[:4000],
            session_id=session_id,
            assignee="Finance Agent",
            depends_on=[marketing["taskId"]],
        )
        return {
            "kind": "linked_tasks",
            "record": [marketing, finance],
            "summary": (
                f"Đã tạo việc liên kết: {marketing['title']} ({marketing['taskId']}) "
                f"và {finance['title']} ({finance['taskId']}) phụ thuộc việc trước."
            ),
        }
    task_match = _CREATE_TASK.match(text)
    if task_match:
        title = task_match.group(1).strip(" .")
        row = TaskStore(workspace).create(title=title, session_id=session_id)
        return {
            "kind": "task",
            "record": row,
            "summary": f"Đã tạo việc: {row['title']} ({row['taskId']}).",
        }
    project_match = _CREATE_PROJECT.match(text)
    if project_match:
        name = project_match.group(1).strip(" .")
        row = ProjectStore(workspace).create(name=name)
        return {
            "kind": "project",
            "record": row,
            "summary": f"Đã tạo dự án: {row['name']} ({row['projectId']}).",
        }
    if _LIST_TASKS.match(text):
        tasks = TaskStore(workspace).list_tasks()
        if not tasks:
            summary = "Chưa có việc nào."
        else:
            lines = [f"- {t.get('title')} [{t.get('status')}]" for t in tasks[:12]]
            summary = "Việc đang lưu:\n" + "\n".join(lines)
        return {"kind": "task_list", "record": tasks, "summary": summary}
    return None
