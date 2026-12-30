"""Unified approval inbox for consequential Ask tools."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .audit_chain import AuditChain
from .ids import new_id

_APPROVAL_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_STATUSES = {"pending", "approved", "denied", "executed"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


# Arguments that tell the owner what the step will do, in reading order.
_DETAIL_KEYS = (
    "to", "recipient", "channel", "chat_id", "customer", "subject", "title", "text", "message", "body", "content",
    "caption", "when", "start", "command", "cmd", "code", "url", "selector", "path",
)


_SHOW_ALL = (
    "mcp_", "sheets_", "drive_", "docs_", "notion_", "trello_", "asana_", "clickup_", "hubspot_", "pipedrive_", "airtable_", "whatsapp_", "contacts_",
)
_LABELS = {
    "title": "Tiêu đề", "name": "Tên", "text": "Nội dung", "notes": "Ghi chú", "rows": "Các dòng", "range": "Vùng ô",
    "spreadsheet_id": "Mã bảng tính", "page_id": "Mã trang", "parent_id": "Mã trang cha", "list_id": "Mã danh sách",
    "project_id": "Mã dự án", "due_on": "Hạn", "email": "Email", "phone": "Điện thoại", "company": "Công ty",
    "contact_id": "Mã khách hàng", "person_id": "Mã khách hàng", "value": "Giá trị", "currency": "Tiền tệ",
    "base_id": "Mã cơ sở dữ liệu", "table": "Bảng", "records": "Bản ghi", "arguments": "Dữ liệu",
    "to": "Người nhận", "template": "Mẫu tin", "language": "Ngôn ngữ", "values": "Nội dung điền vào mẫu", "first_name": "Tên", "last_name": "Họ", "google_doc": "Tạo dạng Google Docs", "folder_id": "Mã thư mục", "in_database": "Đặt trong cơ sở dữ liệu",
}


def _every_argument(row: dict[str, Any], args: dict[str, Any]) -> str:
    """All of what is sent, for tools whose fields we do not know by name. A cut is shown, never silent."""
    lines = [str(row.get("intendedOutcome") or "")] if str(row.get("tool") or "").startswith("mcp_") else []
    for key, value in args.items():
        if key in {"approved", "approvalId"} or value in (None, "", [], {}):
            continue
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        lines.append(f"{_LABELS.get(key, key)}: {text}")
    full = "\n".join(line for line in lines if line)
    return full if len(full) <= 3000 else f"{full[:3000]}\n… (còn {len(full) - 3000} ký tự chưa hiện)"


def approval_detail(row: dict[str, Any]) -> str:
    """What exactly will run or be sent, so that the owner can decide. Tool names stay out."""
    from .secret_scrub import scrub_text

    args = row.get("args") if isinstance(row.get("args"), dict) else {}
    if row.get("tool") in {"workflow_save", "workflow_delete", "workflow_approval"}:
        return ""
    if str(row.get("tool") or "").startswith("computer_"):
        return scrub_text(str(args.get("summary") or ""))[:1500]
    if str(row.get("tool") or "").startswith(_SHOW_ALL):
        return scrub_text(_every_argument(row, args))
    parts = [str(args[key]).strip() for key in _DETAIL_KEYS if isinstance(args.get(key), (str, int, float)) and str(args[key]).strip()]
    return scrub_text("\n".join(parts))[:600]


class ApprovalStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "approvals"
        self.root.mkdir(parents=True, exist_ok=True)
        self.audit = AuditChain(self.workspace)

    def _path(self, approval_id: str) -> Path:
        if not _APPROVAL_ID_RE.fullmatch(str(approval_id or "")):
            raise ValueError("invalid approval id")
        return self.root / f"{approval_id}.json"

    def _write(self, row: dict[str, Any]) -> None:
        row["updatedAt"] = _now()
        write_text_atomic(self._path(str(row["approvalId"])),
            json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    def create(
        self,
        *,
        tool: str,
        args: dict[str, Any],
        level: int,
        reason: str,
        session_id: str | None = None,
        adqa: dict[str, Any] | None = None,
        intended_outcome: str = "",
        evidence: list[str] | None = None,
        requesting_agent: str = "narna-agent",
    ) -> dict[str, Any]:
        level_value = int(level)
        row = {
            "approvalId": new_id("apr"),
            "tool": str(tool or ""),
            "args": dict(args or {}),
            "level": level_value,
            "reason": str(reason or "")[:500],
            "sessionId": session_id,
            "status": "pending",
            "adqa": adqa or {},
            "intendedOutcome": str(intended_outcome or f"Chạy {tool}")[:400],
            "evidence": [str(item)[:200] for item in (evidence or [])][:8],
            "riskLevel": "high" if level_value >= 4 else "medium" if level_value >= 3 else "low",
            "expectedImpact": "Hành động có thể đổi dữ liệu hoặc gọi ra ngoài." if level_value >= 3 else "Hành động chỉ đọc hoặc chuẩn bị.",
            "reversibility": "Khó hoàn tác" if level_value >= 4 else "Có thể xem lại sau khi chạy",
            "requestingAgent": str(requesting_agent or "narna-agent")[:80],
            "result": None,
            "createdAt": _now(),
            "updatedAt": _now(),
        }
        self._write(row)
        self.audit.append(
            kind="approval.requested",
            payload={
                "approvalId": row["approvalId"],
                "tool": row["tool"],
                "level": row["level"],
                "sessionId": session_id,
            },
        )
        return row

    def get(self, approval_id: str) -> dict[str, Any] | None:
        try:
            path = self._path(approval_id)
        except ValueError:
            return None
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def list_approvals(self, *, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for path in self.root.glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(row, dict) or not row.get("approvalId"):
                continue
            if status and row.get("status") != status:
                continue
            rows.append(row)
        rows.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
        return rows[: max(1, min(int(limit or 50), 200))]

    def modify(self, approval_id: str, *, args: dict[str, Any] | None = None, reason: str | None = None) -> dict[str, Any] | None:
        row = self.get(approval_id)
        if not row:
            return None
        if row.get("status") != "pending":
            raise ValueError("approval is no longer pending")
        if isinstance(args, dict):
            row["args"] = args
        if reason is not None:
            row["reason"] = str(reason)[:500]
        self._write(row)
        self.audit.append(
            kind="approval.modified",
            payload={"approvalId": approval_id, "tool": row.get("tool")},
        )
        return row

    def decide(self, approval_id: str, *, status: str) -> dict[str, Any] | None:
        if status not in {"approved", "denied"}:
            raise ValueError("status must be approved or denied")
        row = self.get(approval_id)
        if not row:
            return None
        if row.get("status") != "pending":
            raise ValueError("approval is no longer pending")
        row["status"] = status
        self._write(row)
        self.audit.append(
            kind=f"approval.{status}",
            payload={"approvalId": approval_id, "tool": row.get("tool")},
        )
        return row

    def claim(self, approval_id: str, request_id: str) -> bool:
        """Tie an approval to the one request it is spent on. False when another request already used it."""
        path = self._path(approval_id).with_suffix(".used")
        try:
            with path.open("x", encoding="utf-8") as f:
                f.write(str(request_id))
            return True
        except FileExistsError:
            return path.read_text(encoding="utf-8") == str(request_id)

    def mark_executed(self, approval_id: str, result: dict[str, Any]) -> dict[str, Any] | None:
        row = self.get(approval_id)
        if not row:
            return None
        row["status"] = "executed"
        row["result"] = result
        self._write(row)
        self.audit.append(
            kind="approval.executed",
            payload={
                "approvalId": approval_id,
                "tool": row.get("tool"),
                "ok": bool(result.get("ok")),
            },
        )
        return row
