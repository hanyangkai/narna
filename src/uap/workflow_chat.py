"""Create, edit, run, and list routines from a chat sentence."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Callable

from .agent_workflows import WorkflowStore, draft_workflow
from .approval_store import ApprovalStore
from .org_profile import OrgProfileStore, valid_timezone, zone_info
from .workspace_ops import next_schedule_run, parse_clock, parse_schedule

_ROUTINE = ("quy trình", "quy trinh", "routine", "playbook", "nhắc tôi", "nhac toi", "remind me")
_LIST = ("danh sách", "quy trình nào", "routines", "upcoming", "lịch sắp", "đang chờ giờ")
_PAUSE = ("tạm dừng", "tam dung", "pause")
_RESUME = ("bật lại", "chạy lại lịch", "resume", "tiếp tục lịch")
_DELETE = ("xóa quy trình", "xoa quy trinh", "delete routine", "hủy quy trình")
_EDIT = ("đổi", "doi ", "sửa", "sua ", "chuyển", "move ", "change ")
_RUN = ("chạy quy trình", "chay quy trinh", "chạy lại quy trình", "run routine", "run the routine", "chạy ngay quy trình")
_SCHEDULE = (
    "mỗi ngày",
    "hàng ngày",
    "every day",
    "daily",
    "mỗi sáng",
    "moi sang",
    "buổi sáng",
    "every morning",
    "mỗi tối",
    "moi toi",
    "buổi tối",
    "every evening",
    "mỗi giờ",
    "hourly",
    "every hour",
    "mỗi tuần",
    "weekly",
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
_ACTION = (
    "gửi",
    "viết",
    "nghiên cứu",
    "báo cáo",
    "tạo",
    "nhắc",
    "tóm tắt",
    "kiểm tra",
    "xem lại",
    "làm",
    "send",
    "write",
    "research",
    "remind",
    "report",
    "summarize",
    "review",
)

Runner = Callable[[str], dict[str, Any]]


def _has(text: str, words: tuple[str, ...]) -> bool:
    return any(word in text for word in words)


_QUESTION_RE = re.compile(
    r"\?\s*$|(?<!\w)(?:thì sao|trả lời sao|thế nào|như nào|có ổn|có nên|là gì|vì sao|tại sao|bao nhiêu|mấy giờ|"
    r"how (?:do|does|can|should|many|much)|what (?:is|are|does)|why|should i)(?!\w)"
)
_LEAD_IN_RE = re.compile(r"^(?:(?:em|anh|chị|bạn|ơi|hãy|nhờ|giúp|cho|tôi|mình|please|narna|chỉ lên lịch|schedule only)[\s,.:]+)+")
_CLOCK = r"(?:[\s,]*(?:lúc|vào|at)?\s*\d{1,2}(?:[:h]\d{0,2}|\s*(?:giờ|am|pm))(?:\s*(?:sáng|chiều|tối))?)?"
_REPEAT = (
    r"(?:mỗi ngày trong tuần|ngày trong tuần|mỗi ngày|hàng ngày|mỗi sáng|mỗi tối|mỗi giờ|mỗi tuần|hàng tuần|buổi sáng|buổi tối|"
    r"(?:mỗi |vào )?(?:thứ (?:hai|ba|tư|năm|sáu|bảy)|chủ nhật)(?: hàng tuần)?|"
    r"every (?:day|morning|evening|hour|week|weekday|monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
    r"daily|hourly|weekly|weekdays|moi sang|moi toi|moi ngay)"
)
_REPEAT_FIRST_RE = re.compile(rf"^{_REPEAT}{_CLOCK}[\s,:]*(?:hãy |giúp (?:tôi|anh|chị|mình) )?(?:{'|'.join(_ACTION)})(?!\w)")
_REPEAT_LAST_RE = re.compile(rf"(?<!\w){_REPEAT}[\s.]*$")
# "Create an office with my approvals" asks for a page. What the page is about may well be a routine.
_PAGE_FIRST_RE = re.compile(
    r"^(?:tạo|tao|làm|lam|create|make|build|set up)(?: cho (?:tôi|toi|mình|minh|anh|chị|chi|em))?(?: (?:một|mot|a|an|my|new))*"
    r" (?:trang|văn phòng|van phong|không gian|khong gian|page|office|workspace)(?!\w)"
)
_ONCE = ("ngày mai", "tomorrow", "một lần", "once", "khi đến", "arrive at")


def is_question(message: str) -> bool:
    return bool(_QUESTION_RE.search(" ".join(str(message or "").lower().split())))


def _asks_for_new_routine(text: str) -> bool:
    """True only for a clear order. Anything less certain goes to the model."""
    body = _LEAD_IN_RE.sub("", text)
    if _has(text, _ROUTINE):
        return bool(_has(text, _SCHEDULE) or parse_clock(text) or body.startswith(("tạo ", "tao ", "create ")))
    if _REPEAT_FIRST_RE.match(body):
        return True
    starts_with_action = any(re.match(rf"{re.escape(word)}(?!\w)", body) for word in _ACTION)
    if starts_with_action and parse_clock(text):
        return bool(_REPEAT_LAST_RE.search(re.sub(_CLOCK + r"[\s.]*$", "", text)) or _REPEAT_LAST_RE.search(text))
    return False


def looks_like_routine_command(message: str) -> bool:
    text = " ".join(str(message or "").lower().split())
    if len(text) < 6 or _PAGE_FIRST_RE.match(_LEAD_IN_RE.sub("", text)):
        return False
    if _has(text, _LIST) and (_has(text, _ROUTINE) or "upcoming" in text or "lịch sắp" in text):
        return True
    if is_question(text):
        return False
    if _has(text, _RUN) or _has(text, _DELETE):
        return True
    if _has(text, _ROUTINE) and (_has(text, _PAUSE) or _has(text, _RESUME)):
        return True
    if _has(text, _EDIT) and _has(text, _ROUTINE) and parse_clock(text):
        return True
    return _asks_for_new_routine(text)


_VIETNAMESE_RE = re.compile(r"[ăâđêôơưàáảãạèéẻẽẹìíỉĩịòóỏõọùúủũụỳýỷỹỵ]", re.I)
_VN_ZONE = "Asia/Ho_Chi_Minh"


def _timezone(workspace: Any, message: str, user_zone: str | None = None) -> str:
    """Zone named in the message, then the saved profile, then the browser, then Vietnam for Vietnamese.

    Every new workspace saves a profile with the default UTC, so a saved UTC is not a choice.
    """
    lowered = message.lower()
    if "asia/saigon" in lowered or "giờ việt nam" in lowered or "gio viet nam" in lowered:
        return _VN_ZONE
    if " utc" in f" {lowered}":
        return "UTC"
    profile = OrgProfileStore(workspace).get()
    saved = str(profile.get("timezone") or "UTC")
    if saved != "UTC":
        return saved
    if user_zone:
        try:
            return valid_timezone(user_zone)
        except ValueError:
            pass
    return _VN_ZONE if _VIETNAMESE_RE.search(message) else "UTC"


def _zone_words(zone: str) -> str:
    return "giờ Việt Nam" if zone in {_VN_ZONE, "Asia/Saigon"} else zone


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
    rows = store.list_workflows()
    if len(rows) == 1 and _has(lowered, _RUN):
        return rows[0]
    return None


_STATUS_WORDS = {
    "failed": "Thất bại",
    "error": "Lỗi",
    "done": "Xong",
    "running": "Đang chạy",
    "waiting_approval": "Chờ duyệt",
    "idle": "Đã lưu",
    "saved": "Đã lưu",
    "denied": "Đã từ chối",
    "paused": "Đã tạm dừng",
}
_WEEKDAYS = {
    "monday": "thứ Hai",
    "tuesday": "thứ Ba",
    "wednesday": "thứ Tư",
    "thursday": "thứ Năm",
    "friday": "thứ Sáu",
    "saturday": "thứ Bảy",
    "sunday": "Chủ nhật",
    "thứ hai": "thứ Hai",
    "thứ ba": "thứ Ba",
    "thứ tư": "thứ Tư",
    "thứ năm": "thứ Năm",
    "thứ sáu": "thứ Sáu",
    "thứ bảy": "thứ Bảy",
    "chủ nhật": "Chủ nhật",
}


def _status_words(status: Any) -> str:
    raw = str(status or "idle")
    return _STATUS_WORDS.get(raw, raw)


def _schedule_words(schedule: str) -> str:
    text = str(schedule or "manual").strip()
    lowered = text.lower()
    clock_match = re.search(r"\b(\d{1,2}:\d{2})\b", lowered)
    clock = clock_match.group(1) if clock_match else ""
    if lowered in {"", "manual"}:
        return "khi bạn bấm Chạy"
    if lowered.startswith("location:"):
        place = text.split(":", 1)[1].strip() or "địa điểm đã chọn"
        return f"khi đến {place}"
    if "hour" in lowered:
        return "mỗi giờ"
    if lowered.startswith("weekdays"):
        return f"các ngày trong tuần lúc {clock or '09:00'}"
    if lowered.startswith("daily"):
        return f"mỗi ngày lúc {clock or '07:30'}"
    if lowered.startswith("once "):
        rest = text[5:].strip()
        return f"một lần lúc {rest}" if rest else "một lần"
    if lowered.startswith("every "):
        day = lowered.split()[1] if len(lowered.split()) > 1 else ""
        label = _WEEKDAYS.get(day, day)
        return f"mỗi {label} lúc {clock}" if clock else f"mỗi {label}"
    return text


def _when_words(value: Any, zone: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(zone_info(zone))
    except ValueError:
        return raw
    return stamp.strftime("%H:%M %d/%m/%Y")


def _format_answer(lines: list[str]) -> str:
    chunks: list[str] = []
    bullets: list[str] = []

    def flush() -> None:
        nonlocal bullets
        if bullets:
            chunks.append("\n".join(bullets))
            bullets = []

    for line in lines:
        if line.startswith("- "):
            bullets.append(line)
            continue
        flush()
        if line:
            chunks.append(line)
    flush()
    return "\n\n".join(chunks)


def _schedule_label(row: dict[str, Any]) -> str:
    trigger = next((node for node in (row.get("nodes") or []) if node.get("type") == "trigger"), {})
    raw = str(trigger.get("schedule") or row.get("eventName") or row.get("locationPlace") or "manual")
    return _schedule_words(raw)


def _row_zone(row: dict[str, Any], fallback: str) -> str:
    trigger = next((node for node in (row.get("nodes") or []) if node.get("type") == "trigger"), {})
    return str(trigger.get("timezone") or row.get("timezone") or fallback or "UTC")


def _step_lines(row: dict[str, Any]) -> list[str]:
    lines = ["Các bước:"]
    for node in row.get("nodes") or []:
        if node.get("type") == "trigger":
            continue
        title = str(node.get("title") or "").strip()
        prompt = str(node.get("prompt") or "").strip()
        if not prompt or prompt == title or prompt.startswith(title):
            lines.append(f"- {prompt or title or 'Làm việc'}")
        else:
            lines.append(f"- {title}: {prompt}")
    return lines


def _result_lines(ran: dict[str, Any]) -> list[str]:
    status = str(ran.get("status") or "")
    lines = [f"Đã chạy lần đầu: {_status_words(status)}."]
    last = (ran.get("runs") or [{}])[-1]
    for item in last.get("outputs") or []:
        if item.get("type") == "trigger":
            continue
        blocked = str(item.get("blockedReason") or "").strip()
        if blocked.startswith("No live model answered"):
            blocked = "Chưa có mô hình trực tiếp. Câu trả lời thử không được tính là kết quả việc."
        answer = blocked or str(item.get("answer") or item.get("error") or "").strip()
        if not answer:
            continue
        title = str(item.get("title") or "Bước").strip()
        if answer.startswith(title):
            lines.append(f"- {answer}")
        else:
            lines.append(f"- {title}: {answer}")
    if status == "waiting_approval":
        lines.append("Quy trình đang chờ anh/chị duyệt. Duyệt ngay bên dưới, hoặc trên thẻ quy trình.")
    return lines


def _run_now(runner: Runner | None, workflow_id: str) -> dict[str, Any] | None:
    if runner is None or not workflow_id:
        return None
    return runner(workflow_id)


def handle_workflow_chat(
    workspace: Any,
    message: str,
    *,
    session_id: str | None = None,
    runner: Runner | None = None,
    user_zone: str | None = None,
    confirmed_intent: bool = False,
) -> dict[str, Any] | None:
    """Handle a routine order. Creating or deleting only prepares a preview for the owner to approve."""
    if not confirmed_intent and not looks_like_routine_command(message):
        return None
    store = WorkflowStore(workspace)
    text = " ".join(str(message or "").split())
    lowered = text.lower()
    zone = _timezone(workspace, text, user_zone)

    if _has(lowered, _LIST) and not _has(lowered, ("tạo", "create")):
        rows = store.list_workflows()
        upcoming = store.upcoming()
        if not rows:
            return {"answer": "Chưa có quy trình nào."}
        lines = ["Các quy trình:"]
        for row in rows[:20]:
            state = "Đã tạm dừng" if row.get("paused") else _status_words(row.get("status") or "idle")
            zone = _row_zone(row, zone)
            nxt = f", lần tới {_when_words(row.get('nextRunAt'), zone)}" if row.get("nextRunAt") else ""
            lines.append(f"- {row.get('name')}: {_schedule_label(row)} ({state}){nxt}")
        if upcoming:
            lines.append("Sắp chạy:")
            for row in upcoming[:12]:
                lines.append(f"- {row.get('name')} lúc {_when_words(row.get('nextRunAt'), _row_zone(row, zone))}")
        return {"answer": _format_answer(lines)}

    target = _find(store, text)
    if _has(lowered, _RUN) and not _has(lowered, ("tạo ", "tao ", "create ")):
        if not target:
            return {"answer": "Không thấy quy trình cần chạy. Hãy nhắc đúng tên quy trình."}
        ran = _run_now(runner, str(target["workflowId"]))
        if ran is None:
            return {
                "answer": f"Quy trình {target.get('name')} sẵn sàng chạy.",
                "workflowId": target.get("workflowId"),
                "runNow": True,
            }
        lines = [f"Đã chạy quy trình {target.get('name')}."]
        lines.extend(_result_lines(ran)[1:])
        if ran.get("nextRunAt"):
            lines.append(f"Lần chạy tới: {_when_words(ran.get('nextRunAt'), _row_zone(ran, zone))}.")
        return {
            "answer": _format_answer(lines),
            "workflowId": target.get("workflowId"),
            "status": ran.get("status"),
            "pendingApprovalId": ran.get("pendingApprovalId"),
        }

    if _has(lowered, _DELETE):
        if not target:
            return {"answer": "Không thấy quy trình cần xóa. Hãy nhắc đúng tên quy trình."}
        return _ask_first(
            workspace,
            tool=DELETE_TOOL,
            args={"workflowId": target.get("workflowId"), "name": target.get("name")},
            outcome=f"Xóa quy trình {target.get('name')}",
            session_id=session_id,
            answer=f"Xóa quy trình **{target.get('name')}**? Lịch chạy của quy trình cũng dừng. Em chỉ xóa khi anh/chị bấm Duyệt.",
        )

    if _has(lowered, _PAUSE) and _has(lowered, _ROUTINE):
        if not target:
            return {"answer": "Không thấy quy trình cần tạm dừng. Hãy nhắc đúng tên quy trình."}
        store.set_paused(str(target["workflowId"]), True)
        return {"answer": f"Đã tạm dừng quy trình {target.get('name')}."}

    if _has(lowered, _RESUME) and _has(lowered, _ROUTINE):
        if not target:
            return {"answer": "Không thấy quy trình cần bật lại. Hãy nhắc đúng tên quy trình."}
        resumed = store.set_paused(str(target["workflowId"]), False) or target
        nxt = _when_words(resumed.get("nextRunAt"), _row_zone(resumed, zone)) or "khi bạn bấm Chạy"
        return {"answer": f"Đã bật lại quy trình {resumed.get('name')}. Lần chạy tới: {nxt}."}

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
        nxt = _when_words((updated or {}).get("nextRunAt"), zone)
        return {"answer": f"Đã đổi giờ quy trình {target.get('name')} thành {_schedule_words(str(trigger['schedule']))} ({_zone_words(zone)}). Lần chạy tới: {nxt or 'khi bạn bấm Chạy'}."}

    try:
        draft = draft_workflow(text, zone)
    except ValueError:
        return {"answer": "Hãy nói rõ việc cần làm và giờ chạy, ví dụ: Mỗi sáng 7:30 gửi báo cáo doanh số."}
    nodes = []
    for node in draft.get("nodes") or []:
        item = dict(node)
        if item.get("type") == "trigger":
            item["timezone"] = zone
        nodes.append(item)
    name = str(draft.get("name") or text)[:80]
    preview = {"name": name, "nodes": nodes}
    trigger = next((node for node in nodes if node.get("type") == "trigger"), {})
    lines = [
        f"Em sẽ lưu quy trình này khi anh/chị đồng ý: **{name}**",
        f"- Lịch: {_schedule_label(preview)} ({_zone_words(zone)})",
    ]
    first = _when_words(next_schedule_run(trigger.get("schedule"), zone), zone)
    if first:
        lines.append(f"- Lần chạy đầu: {first}")
    lines.append("")
    lines.extend(_step_lines(preview))
    lines.append("Chưa lưu và chưa chạy gì. Bấm Duyệt để lưu, hoặc Từ chối rồi nhắn lại cho em sửa.")
    return _ask_first(
        workspace,
        tool=SAVE_TOOL,
        args={
            "name": name,
            "nodes": nodes,
            "sources": str(draft.get("sources") or ""),
            "boundaries": str(draft.get("boundaries") or ""),
            "sessionId": session_id,
            "timezone": zone,
        },
        outcome=f"Lưu quy trình {name}, {_schedule_label(preview)} ({_zone_words(zone)})",
        session_id=session_id,
        answer=_format_answer(lines),
    )


SAVE_TOOL = "workflow_save"
DELETE_TOOL = "workflow_delete"


def _ask_first(
    workspace: Any,
    *,
    tool: str,
    args: dict[str, Any],
    outcome: str,
    session_id: str | None,
    answer: str,
) -> dict[str, Any]:
    row = ApprovalStore(workspace).create(
        tool=tool,
        args=args,
        level=1,
        reason=outcome,
        session_id=session_id,
        intended_outcome=outcome,
    )
    return {"answer": answer, "status": "waiting_approval", "pendingApprovalId": row["approvalId"]}


def apply_routine_decision(workspace: Any, tool: str, args: dict[str, Any], *, deny: bool = False) -> dict[str, Any]:
    """Save or delete the routine the owner just decided on. No model call and no first run."""
    name = str(args.get("name") or "")
    if deny:
        return {"ok": True, "answer": f"Đã bỏ qua. Quy trình {name} không thay đổi."}
    store = WorkflowStore(workspace)
    if tool == DELETE_TOOL:
        deleted = store.delete(str(args.get("workflowId") or ""))
        return {"ok": bool(deleted), "answer": f"Đã xóa quy trình {name}." if deleted else "Quy trình này không còn nữa."}
    created = store.create(
        name=name,
        nodes=list(args.get("nodes") or []),
        session_id=args.get("sessionId"),
        sources=str(args.get("sources") or ""),
        boundaries=str(args.get("boundaries") or ""),
    )
    zone = str(args.get("timezone") or "UTC")
    first = _when_words(created.get("nextRunAt"), zone)
    when = f"Lần chạy đầu: {first} ({_zone_words(zone)})." if first else "Quy trình chạy khi anh/chị bấm Chạy."
    return {
        "ok": True,
        "workflowId": created.get("workflowId"),
        "answer": f"Đã lưu quy trình {name}. {when} Kết quả sẽ quay lại cuộc trò chuyện này.",
    }
