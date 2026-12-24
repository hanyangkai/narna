"""Turn a workspace command into company, team, or network work."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any, Callable

_SKIP_CHANNELS = {"workflow", "delegate", "company", "employee", "network"}

_COMPANY = (
    "cả công ty",
    "ca cong ty",
    "giao cho công ty",
    "giao viec cho cong ty",
    "giao việc cho công ty",
    "nhờ công ty",
    "nho cong ty",
    "công ty hãy",
    "cong ty hay",
    "giao cho đội ngũ",
    "giao cho doi ngu",
    "have the company",
    "ask the company",
    "company team",
    "ceo hãy",
    "ceo hay",
)
_NETWORK = (
    "workspace kết nối",
    "workspace ket noi",
    "không gian kết nối",
    "khong gian ket noi",
    "mạng agent",
    "mang agent",
    "hỏi đối tác",
    "hoi doi tac",
    "ask the connected workspace",
    "connected workspace",
    "network ask",
)
_WORK = (
    "nhờ",
    "nho ",
    "giao",
    "hãy",
    "hay ",
    "làm",
    "lam ",
    "viết",
    "viet ",
    "chuẩn bị",
    "chuan bi",
    "kiểm tra",
    "kiem tra",
    "ask ",
    "have ",
    "prepare",
    "check",
    "write",
)
_ASSIGN = ("nhờ", "nho ", "giao", "@", "ask ", "have ")

AskFn = Callable[..., dict[str, Any]]


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", str(text or "").lower())
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _has(text: str, phrases: tuple[str, ...]) -> bool:
    folded = _fold(text)
    return any(_fold(phrase) in folded for phrase in phrases)


def workspace_network_id(workspace: str | Path, tenant_id: str | None = None) -> str:
    name = Path(workspace).name
    if re.fullmatch(r"org_\d+", name):
        return name
    if tenant_id and re.fullmatch(r"org_\d+", str(tenant_id)):
        return str(tenant_id)
    return name or "local"


def network_root(workspace: str | Path) -> Path:
    path = Path(workspace)
    if re.fullmatch(r"org_\d+", path.name):
        return path.parent
    return path


def _employee_labels(row: dict[str, Any]) -> list[str]:
    profile = row.get("profile") if isinstance(row.get("profile"), dict) else {}
    labels = [
        str(profile.get("name") or ""),
        str(profile.get("role") or ""),
        str(row.get("employeeId") or ""),
        str(row.get("skillId") or ""),
    ]
    return [label for label in labels if len(label.strip()) >= 3]


def mentioned_employees(workspace: str | Path, message: str) -> list[dict[str, Any]]:
    from .employees import EmployeeStore

    folded = f" {_fold(message)} "
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in EmployeeStore(workspace).list_employees():
        employee_id = str(row.get("employeeId") or "")
        if not employee_id or employee_id in seen:
            continue
        if any(f" {_fold(label)} " in folded or _fold(label) in folded for label in _employee_labels(row)):
            # Prefer a real name match over a short role buried in another word.
            labels = _employee_labels(row)
            if not any(re.search(rf"(?<!\w){re.escape(_fold(label))}(?!\w)", folded) for label in labels):
                continue
            seen.add(employee_id)
            found.append(row)
    return found


def _status_words(status: str) -> str:
    return {
        "completed": "Hoàn tất",
        "done": "Hoàn tất",
        "blocked": "Chưa xong",
        "failed": "Thất bại",
        "held": "Đang chờ duyệt",
        "delivered": "Đã gửi",
        "dropped": "Không gửi",
        "delegated": "Đã giao",
        "running": "Đang làm",
    }.get(str(status or "").strip().lower(), str(status or "Chưa rõ"))


_PART_NAMES = {
    "ai ceo": "CEO",
    "ai ceo review": "CEO xem lại",
    "market research": "Nghiên cứu thị trường",
    "marketing": "Tiếp thị",
    "content": "Nội dung",
    "sales": "Bán hàng",
    "analytics": "Phân tích",
}


def _part_name(title: str) -> str:
    return _PART_NAMES.get(str(title or "").strip().lower(), str(title or "Phần việc"))


def _reason(text: str) -> str:
    raw = str(text or "").strip()
    lowered = raw.lower()
    if "no live model" in lowered or "trial reply" in lowered or "câu trả lời thử" in lowered:
        return "Chưa có mô hình trực tiếp, nên đây chưa phải kết quả đã xong."
    return raw


def _clip(text: str, limit: int = 420) -> str:
    cleaned = " ".join(str(text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def _company_answer(company: dict[str, Any], objective: dict[str, Any], finished: dict[str, Any]) -> str:
    status = str(finished.get("status") or "blocked")
    lines = [
        f"Đã giao cho {company.get('name') or 'công ty'}: {objective.get('title')}",
        "",
        f"Trạng thái: {_status_words(status)}",
    ]
    blocked = str(finished.get("blockedReason") or finished.get("blocked_reason") or "").strip()
    if blocked:
        lines.append(f"Lý do: {_reason(blocked)}")
    outputs = finished.get("outputs") or []
    if outputs:
        lines.append("")
        lines.append("Kết quả từng phần:")
        for item in outputs:
            title = _part_name(str(item.get("title") or item.get("role") or "Phần việc"))
            reason = str(item.get("blockedReason") or "").strip()
            snippet = _clip(str(item.get("answer") or ""))
            if reason:
                lines.append(f"- {title}: Chưa xong. {_reason(reason)}")
            elif snippet:
                lines.append(f"- {title}: {snippet}")
            else:
                lines.append(f"- {title}: Chưa có kết quả.")
    if status != "completed":
        lines.append("")
        lines.append("Việc đã được giao và chạy. Kết quả chỉ được coi là xong khi có mô hình trực tiếp và không còn phần bị chặn.")
    return "\n".join(lines)


def _run_company(agent: Any, message: str) -> dict[str, Any]:
    from .agent_tasks import TaskStore
    from .company_execution import execute_company_objective
    from .company_store import CompanyStore

    store = CompanyStore(agent.workspace)
    company = store.ensure_default()
    title = " ".join(message.split())[:240]
    objective = store.add_objective(str(company["companyId"]), title=title, detail=message)
    company = store.get(str(company["companyId"])) or company
    tasks = TaskStore(agent.workspace)
    task_ids: list[str] = []
    for dept in company.get("departments") or []:
        created = tasks.create(
            title=f"{dept.get('name')}: {objective['title']}"[:160],
            detail=message[:2000],
            assignee=str((dept.get("agentIds") or [None])[0] or "") or None,
        )
        task_ids.append(str(created["taskId"]))
    delegation = store.record_delegation(
        str(company["companyId"]),
        objective_id=str(objective["objectiveId"]),
        task_ids=task_ids,
        workforce_run_id=None,
    )

    def _ask(prompt: str, skill_id: str | None = None) -> dict[str, Any]:
        return agent.ask(
            prompt,
            skill_id=skill_id,
            channel="company",
            capture_skill=False,
            use_tools=True,
        )

    finished = execute_company_objective(
        agent.workspace,
        str(company["companyId"]),
        objective=objective,
        task_ids=task_ids,
        delegation_id=str(delegation["delegationId"]),
        ask_fn=_ask,
    )
    status = "done" if str(finished.get("status") or "") == "completed" else "failed"
    return {
        "answer": _company_answer(company, objective, finished),
        "status": status,
        "kind": "company",
        "companyId": company.get("companyId"),
        "delegationId": delegation.get("delegationId"),
    }


def _run_team(agent: Any, message: str, employees: list[dict[str, Any]]) -> dict[str, Any]:
    from .execution_integrity import execution_block_reason

    lines = ["Đã giao việc cho nhiều nhân viên:", ""]
    blocked = False
    for row in employees:
        profile = row.get("profile") if isinstance(row.get("profile"), dict) else {}
        name = str(profile.get("name") or row.get("employeeId"))
        skill = str(row.get("skillId") or row.get("employeeId") or "")
        result = agent.ask(
            f"Bạn là {name}. Làm việc này và trả về kết quả cụ thể:\n{message}",
            skill_id=skill or None,
            channel="employee",
            capture_skill=False,
            use_tools=True,
        )
        reason = execution_block_reason(result)
        if reason:
            blocked = True
            lines.append(f"- {name}: Chưa xong. {_reason(reason)}")
        else:
            lines.append(f"- {name}: {_clip(str(result.get('answer') or ''))}")
    if blocked:
        lines.append("")
        lines.append("Một số phần chưa xong vì chưa có mô hình trực tiếp hoặc kết quả còn thiếu.")
    return {
        "answer": "\n".join(lines),
        "status": "failed" if blocked else "done",
        "kind": "team",
        "employeeIds": [row.get("employeeId") for row in employees],
    }


def _pick_connection(connections: list[dict[str, Any]], message: str) -> dict[str, Any] | None:
    if not connections:
        return None
    folded = _fold(message)
    named = [row for row in connections if _fold(str(row.get("peerLabel") or "")) and _fold(str(row.get("peerLabel") or "")) in folded]
    if len(named) == 1:
        return named[0]
    if len(connections) == 1:
        return connections[0]
    return None


def _run_network(agent: Any, message: str) -> dict[str, Any]:
    from .agent_network import AgentNetwork
    from .execution_integrity import execution_block_reason

    root = network_root(agent.workspace)
    workspace_id = workspace_network_id(agent.workspace, getattr(agent, "tenant_id", None))
    network = AgentNetwork(root)
    connections = network.list_connections(workspace_id)
    if not connections:
        return {
            "answer": "Chưa có workspace nào được kết nối. Mở trang Mạng, tạo lời mời, rồi gửi lại yêu cầu.",
            "status": "failed",
            "kind": "network",
        }
    connection = _pick_connection(connections, message)
    if connection is None:
        names = ", ".join(str(row.get("peerLabel") or "Workspace") for row in connections)
        return {
            "answer": f"Có nhiều workspace đã kết nối. Hãy nêu tên một workspace: {names}.",
            "status": "failed",
            "kind": "network",
        }
    outbound = network.propose(
        connection_id=str(connection["connectionId"]),
        workspace_id=workspace_id,
        text=message,
    )
    peer_label = str(connection.get("peerLabel") or "workspace kia")
    lines = [
        f"Đã gửi yêu cầu tới {peer_label}.",
        "",
        f"Trạng thái gửi: {_status_words(str(outbound.get('status') or ''))}",
    ]
    if outbound.get("status") != "delivered":
        lines.append(str(outbound.get("reason") or "Tin nhắn đang chờ chủ workspace duyệt."))
        lines.append("Mở trang Mạng để duyệt hoặc sửa quy tắc chia sẻ.")
        return {"answer": "\n".join(lines), "status": "waiting_approval", "kind": "network", "messageId": outbound.get("messageId")}

    peer_id = ""
    data = network._read()
    raw = next((row for row in data.get("connections") or [] if row.get("connectionId") == connection.get("connectionId")), None)
    if raw:
        peer_id = next((item for item in raw.get("workspaces") or [] if item != workspace_id), "")
    peer_path = root / peer_id if peer_id else None
    if not peer_path or not peer_path.exists():
        lines.append("Workspace kia đã nhận tin. Agent bên đó chưa có trên máy chủ này để trả lời ngay.")
        return {"answer": "\n".join(lines), "status": "done", "kind": "network", "messageId": outbound.get("messageId")}

    from .narna_agent import NarnaAgent

    peer = NarnaAgent(workspace=peer_path, tenant_id=peer_id, router=agent.router)
    peer_result = peer.ask(
        "Một workspace đã kết nối hỏi việc lập kế hoạch sau. Chỉ trả lời phần được phép chia sẻ. Không nêu tệp hay dữ liệu riêng.\n" + message,
        channel="network",
        capture_skill=False,
        use_tools=False,
    )
    reply = network.propose(
        connection_id=str(connection["connectionId"]),
        workspace_id=peer_id,
        text=str(peer_result.get("answer") or "Chưa có câu trả lời."),
    )
    lines.append("")
    lines.append(f"Trả lời từ {peer_label}: {_status_words(str(reply.get('status') or ''))}")
    if reply.get("status") == "delivered":
        lines.append(_clip(str(reply.get("text") or ""), 600))
    else:
        lines.append(str(reply.get("reason") or "Câu trả lời đang chờ chủ workspace kia duyệt."))
    reason = execution_block_reason(peer_result)
    status = "done"
    if reason or reply.get("status") != "delivered":
        status = "failed" if reason else "waiting_approval"
        if reason:
            lines.append("")
            lines.append(_reason(reason))
    return {"answer": "\n".join(lines), "status": status, "kind": "network", "messageId": outbound.get("messageId")}


def handle_workspace_work(
    agent: Any,
    message: str,
    *,
    channel: str = "web",
    skill_id: str | None = None,
) -> dict[str, Any] | None:
    if channel in _SKIP_CHANNELS or skill_id:
        return None
    text = " ".join(str(message or "").split())
    if len(text) < 8:
        return None
    if _has(text, _NETWORK):
        return _run_network(agent, text)
    employees = mentioned_employees(agent.workspace, text)
    if len(employees) >= 2 and _has(text, _WORK):
        return _run_team(agent, text, employees[:4])
    if len(employees) == 1 and _has(text, _ASSIGN):
        return _run_team(agent, text, employees)
    if _has(text, _COMPANY):
        return _run_company(agent, text)
    return None
