"""Create, edit, and list routines from a chat sentence."""

from __future__ import annotations

import re
from typing import Any

from .agent_workflows import WorkflowStore, draft_workflow
from .org_profile import OrgProfileStore
from .workspace_ops import parse_clock, parse_schedule

_ROUTINE = ("quy trình", "quy trinh", "routine", "playbook", "nhắc tôi", "nhac toi", "remind me")
_LIST = ("danh sách", "quy trình nào", "routines", "upcoming", "lịch sắp", "đang chờ giờ")
_PAUSE = ("tạm dừng", "tam dung", "pause")
_RESUME = ("bật lại", "chạy lại lịch", "resume", "tiếp tục lịch")
_DELETE = ("xóa quy trình", "xoa quy trinh", "delete routine", "hủy quy trình")
_EDIT = ("đổi", "doi ", "sửa", "sua ", "chuyển", "move ", "change ")
_SCHEDULE = (
    "mỗi ngày",
    "hàng ngày",
    "every day",
    "daily",
    "thứ hai",
    "monday",
    "ngày trong tuần",
    "weekdays",
    "ngày mai",
    "tomorrow",
    "một lần",
    "once",
    "khi đến",
    "arrive at",
)
_ACTION = ("gửi", "viết", "nghiên cứu", "báo cáo", "tạo", "nhắc", "send", "write", "research", "remind", "report")


def _has(text: str, words: tuple[str, ...]) -> bool:
    return any(word in text for word in words)


def looks_like_routine_command(message: str) -> bool:
    text = " ".join(str(message or "").lower().split())
    if len(text) < 6:
        return False
    if _has(text, _LIST) and (_has(text, _ROUTINE) or "upcoming" in text or "lịch sắp" in text):
        return True
    if _has(text, _DELETE) or (_has(text, _PAUSE) and _has(text, _ROUTINE)) or (_has(text, _RESUME) and _has(text, _ROUTINE)):
        return True
    if _has(text, _EDIT) and _has(text, _ROUTINE) and parse_clock(text):
        return True
    if _has(text, _ROUTINE) and (_has(text, _SCHEDULE) or parse_clock(text) or text.startswith(("tạo ", "tao ", "create "))):
        return True
    if _has(text, _SCHEDULE) and parse_clock(text) and _has(text, _ACTION):
        return True
    return False


def _timezone(workspace: Any, message: str) -> str:
    lowered = message.lower()
    if "asia/saigon" in lowered or "giờ việt nam" in lowered or "gio viet nam" in lowered:
        return "Asia/Saigon"
    if " utc" in f" {lowered}":
        return "UTC"
    return str(OrgProfileStore(workspace).get().get("timezone") or "UTC")


def _find(store: WorkflowStore, message: str) -> dict[str, Any] | None:
    lowered = message.lower()
    matches = [row for row in store.list_workflows() if str(row.get("name") or "").lower() in lowered]
    if matches:
        matches.sort(key=lambda row: len(str(row.get("name") or "")), reverse=True)
        return matches[0]
    quoted = re.search(r"[\"“](.+?)[\"”]", message)
    if quoted:
        needle = quoted.group(1).strip().lower()
        for row in store.list_workflows():
            if needle and needle in str(row.get("name") or "").lower():
                return row
    return None


def _schedule_label(row: dict[str, Any]) -> str:
    trigger = next((node for node in (row.get("nodes") or []) if node.get("type") == "trigger"), {})
    return str(trigger.get("schedule") or row.get("eventName") or row.get("locationPlace") or "manual")


def handle_workflow_chat(workspace: Any, message: str, *, session_id: str | None = None) -> dict[str, Any] | None:
    if not looks_like_routine_command(message):
        return None
    store = WorkflowStore(workspace)
    text = " ".join(str(message or "").split())
    lowered = text.lower()
    zone = _timezone(workspace, text)

    if _has(lowered, _LIST) and not _has(lowered, ("tạo", "create")):
        rows = store.list_workflows()
        upcoming = store.upcoming()
        if not rows:
            return {"answer": "Chưa có quy trình nào."}
        lines = ["Các quy trình:"]
        for row in rows[:20]:
            state = "tạm dừng" if row.get("paused") else str(row.get("status") or "idle")
            nxt = f", lần tới {row.get('nextRunAt')}" if row.get("nextRunAt") else ""
            lines.append(f"- {row.get('name')}: {_schedule_label(row)} ({state}){nxt}")
        if upcoming:
            lines.append("Sắp chạy:")
            for row in upcoming[:12]:
                lines.append(f"- {row.get('name')} lúc {row.get('nextRunAt')}")
        return {"answer": "\n".join(lines)}

    target = _find(store, text)
    if _has(lowered, _DELETE):
        if not target:
            return {"answer": "Không thấy quy trình cần xóa. Hãy nhắc đúng tên quy trình."}
        store.delete(str(target["workflowId"]))
        return {"answer": f"Đã xóa quy trình {target.get('name')}."}

    if _has(lowered, _PAUSE) and _has(lowered, _ROUTINE):
        if not target:
            return {"answer": "Không thấy quy trình cần tạm dừng. Hãy nhắc đúng tên quy trình."}
        store.set_paused(str(target["workflowId"]), True)
        return {"answer": f"Đã tạm dừng quy trình {target.get('name')}."}

    if _has(lowered, _RESUME) and _has(lowered, _ROUTINE):
        if not target:
            return {"answer": "Không thấy quy trình cần bật lại. Hãy nhắc đúng tên quy trình."}
        resumed = store.set_paused(str(target["workflowId"]), False) or target
        return {"answer": f"Đã bật lại quy trình {resumed.get('name')}. Lần chạy tới: {resumed.get('nextRunAt') or 'khi bạn bấm Chạy'}."}

    if target and _has(lowered, _EDIT) and parse_clock(lowered):
        clock = parse_clock(lowered)
        assert clock is not None
        nodes = [dict(node) for node in (target.get("nodes") or [])]
        trigger = next((node for node in nodes if node.get("type") == "trigger"), None)
        if trigger is None:
            return {"answer": "Quy trình này chưa có lúc bắt đầu để đổi giờ."}
        parsed = parse_schedule(str(trigger.get("schedule") or "daily"))
        kind = parsed.get("kind")
        stamp = f"{clock[0]:02d}:{clock[1]:02d}"
        if kind == "weekly":
            trigger["schedule"] = f"every monday {stamp}" if int(parsed.get("weekday") or 0) == 0 else f"every weekday {stamp}"
            if int(parsed.get("weekday") or 0) != 0:
                names = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
                trigger["schedule"] = f"every {names[int(parsed.get('weekday') or 0)]} {stamp}"
        elif kind == "weekdays":
            trigger["schedule"] = f"weekdays {stamp}"
        elif kind == "once":
            trigger["schedule"] = f"once {str(parsed.get('at') or '')[:10]} {stamp}"
        else:
            trigger["schedule"] = f"daily {stamp}"
        trigger["prompt"] = trigger["schedule"]
        trigger["timezone"] = zone
        updated = store.update_graph(str(target["workflowId"]), nodes=nodes, session_id=session_id)
        return {"answer": f"Đã đổi giờ quy trình {target.get('name')} thành {trigger['schedule']} ({zone}). Lần chạy tới: {(updated or {}).get('nextRunAt')}."}

    draft = draft_workflow(text, zone)
    nodes = []
    for node in draft.get("nodes") or []:
        item = dict(node)
        if item.get("type") == "trigger":
            item["timezone"] = zone
        nodes.append(item)
    created = store.create(
        name=str(draft.get("name") or text)[:80],
        nodes=nodes,
        session_id=session_id,
        sources=str(draft.get("sources") or ""),
        boundaries=str(draft.get("boundaries") or ""),
    )
    when = created.get("nextRunAt") or _schedule_label(created)
    return {
        "answer": (
            f"Đã tạo quy trình {created.get('name')}. "
            f"Lịch: {_schedule_label(created)} ({zone}). "
            f"Lần chạy tới: {when}. "
            "Kết quả sẽ quay lại cuộc trò chuyện này."
        ),
        "workflowId": created.get("workflowId"),
    }
