"""Workspace agent network: invite, sharing rules, and a review before delivery.

Each workspace keeps its own agent and memory. A message waits for the owner
unless the owner turned on its kind for that connection. Phone numbers,
addresses, customers, and money always wait. The NARNA server stores the
connection record. It does not give one workspace direct access to another workspace's files.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .ids import new_id
from .secret_scrub import scrub_text
from .text_fold import fold

_LOCK = threading.Lock()
# Compared after tone marks are removed, on whole words.
_PRIVATE = (
    "password", "api key", "token", "salary", "bank", "secret", "otp",
    "phone number", "account number", "address", "customer", "customers",
    "revenue", "profit", "cost price", "order", "orders",
    "mat khau", "luong", "cccd", "cmnd", "so dien thoai", "sdt", "so tai khoan",
    "dia chi", "so nha", "khach", "khach hang", "don hang", "doanh thu", "doanh so",
    "loi nhuan", "gia nhap", "gia von", "cong no", "ngan hang", "ma don",
)
# These words mean something else without tone marks, so the marked spelling counts.
_PRIVATE_MARKED = ("đường", "phường", "quận", "ngõ", "hẻm", "lãi", "lỗ")
_PRIVATE_RE = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(word) for word in _PRIVATE) + r")(?!\w)")
_PRIVATE_MARKED_RE = re.compile(r"(?<!\w)(?:" + "|".join(_PRIVATE_MARKED) + r")(?!\w)")
_CLOCK_OR_DATE_RE = re.compile(
    r"(?<!\d)(?:20\d{2}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}(?:/20\d{2})?|\d{1,2}(?::|h)[0-5]\d|\d{1,2}h|\d{1,2} ?(?:giờ|am|pm))(?!\w)"
)
_SCHEDULE_RE = re.compile(
    r"(?<!\w)(?:lịch|hẹn|rảnh|họp|giờ|sáng|chiều|tối|trưa|thứ hai|thứ ba|thứ tư|thứ năm|thứ sáu|thứ bảy|chủ nhật|"
    r"plan|schedule|meeting|available|availability|evening|morning|afternoon|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday)(?!\w)"
)
AUTO_SHARE_KINDS = ("schedule", "question")
_DEFAULT_RULE = "Ask the owner before anything is sent."


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime | None = None) -> str:
    return (moment or _now()).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AgentNetwork:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.path = self.root / "agent-network.json"
        self.root.mkdir(parents=True, exist_ok=True)

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"invites": [], "connections": [], "messages": [], "availability": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"invites": [], "connections": [], "messages": [], "availability": {}}
        if not isinstance(data, dict):
            return {"invites": [], "connections": [], "messages": [], "availability": {}}
        data.setdefault("invites", [])
        data.setdefault("connections", [])
        data.setdefault("messages", [])
        data.setdefault("availability", {})
        return data

    def _write(self, data: dict[str, Any]) -> None:
        # Replace in one step so a crash cannot leave a half-written network file.
        write_text_atomic(self.path, json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def create_invite(self, *, workspace_id: str, label: str) -> dict[str, Any]:
        token = secrets.token_urlsafe(24)
        row = {
            "inviteId": new_id("ninv"),
            "tokenHash": _hash(token),
            "fromWorkspace": workspace_id,
            "fromLabel": " ".join(str(label or "Workspace").split())[:80],
            "expiresAt": _iso(_now() + timedelta(days=7)),
            "used": False,
            "createdAt": _iso(),
        }
        with _LOCK:
            data = self._read()
            data["invites"].append(row)
            self._write(data)
        return {"inviteId": row["inviteId"], "token": token, "expiresAt": row["expiresAt"], "fromLabel": row["fromLabel"]}

    def accept(self, *, token: str, workspace_id: str, label: str) -> dict[str, Any]:
        digest = _hash(str(token or "").strip())
        with _LOCK:
            data = self._read()
            invite = next((row for row in data["invites"] if row.get("tokenHash") == digest and not row.get("used")), None)
            if invite is None:
                raise ValueError("invite not found")
            if str(invite.get("expiresAt") or "") < _iso():
                raise ValueError("invite expired")
            if invite.get("fromWorkspace") == workspace_id:
                raise ValueError("a workspace cannot connect to itself")
            invite["used"] = True
            connection = {
                "connectionId": new_id("ncon"),
                "workspaces": [invite["fromWorkspace"], workspace_id],
                "labels": {
                    invite["fromWorkspace"]: invite.get("fromLabel") or "Workspace",
                    workspace_id: " ".join(str(label or "Workspace").split())[:80],
                },
                "rules": {
                    invite["fromWorkspace"]: _DEFAULT_RULE,
                    workspace_id: _DEFAULT_RULE,
                },
                "status": "active",
                "createdAt": _iso(),
            }
            data["connections"].append(connection)
            self._write(data)
        return self.public_connection(connection, workspace_id)

    def list_connections(self, workspace_id: str) -> list[dict[str, Any]]:
        data = self._read()
        return [
            self.public_connection(row, workspace_id)
            for row in data["connections"]
            if workspace_id in (row.get("workspaces") or []) and row.get("status") == "active"
        ]

    def public_connection(self, row: dict[str, Any], workspace_id: str) -> dict[str, Any]:
        other = next(item for item in row.get("workspaces") or [] if item != workspace_id)
        labels = row.get("labels") or {}
        rules = row.get("rules") or {}
        return {
            "connectionId": row.get("connectionId"),
            "peerLabel": labels.get(other) or "Workspace",
            "rule": rules.get(workspace_id) or "",
            "autoShare": self._auto_share(row, workspace_id),
            "status": row.get("status"),
            "createdAt": row.get("createdAt"),
        }

    def peer(self, *, connection_id: str, workspace_id: str) -> str:
        """The workspace on the other side of an active connection."""
        row = self._connection(self._read(), connection_id, workspace_id)
        return next(item for item in row["workspaces"] if item != workspace_id)

    def _connection(self, data: dict[str, Any], connection_id: str, workspace_id: str) -> dict[str, Any]:
        row = next((item for item in data["connections"] if item.get("connectionId") == connection_id), None)
        if row is None or workspace_id not in (row.get("workspaces") or []) or row.get("status") != "active":
            raise ValueError("connection not found")
        return row

    @staticmethod
    def _auto_share(row: dict[str, Any], workspace_id: str) -> list[str]:
        saved = (row.get("autoShare") or {}).get(workspace_id) or []
        return [kind for kind in AUTO_SHARE_KINDS if kind in saved]

    def set_auto_share(self, *, connection_id: str, workspace_id: str, kinds: list[str]) -> dict[str, Any]:
        """Choose which harmless message kinds may leave without a click. Empty means ask every time."""
        unknown = [str(kind) for kind in kinds if str(kind) not in AUTO_SHARE_KINDS]
        if unknown:
            raise ValueError("unknown auto share kind")
        with _LOCK:
            data = self._read()
            row = self._connection(data, connection_id, workspace_id)
            row.setdefault("autoShare", {})[workspace_id] = [kind for kind in AUTO_SHARE_KINDS if kind in kinds]
            self._write(data)
        return self.public_connection(row, workspace_id)

    def set_rule(self, *, connection_id: str, workspace_id: str, rule: str) -> dict[str, Any]:
        cleaned = " ".join(str(rule or "").split())[:400]
        if not cleaned:
            raise ValueError("rule is required")
        with _LOCK:
            data = self._read()
            row = self._connection(data, connection_id, workspace_id)
            row.setdefault("rules", {})[workspace_id] = cleaned
            self._write(data)
        return self.public_connection(row, workspace_id)

    def end(self, *, connection_id: str, workspace_id: str) -> dict[str, Any]:
        with _LOCK:
            data = self._read()
            row = self._connection(data, connection_id, workspace_id)
            row["status"] = "ended"
            self._write(data)
        return {"connectionId": connection_id, "status": "ended"}

    def review(self, text: str, auto_share: list[str] | None = None) -> dict[str, str]:
        """Hold a message unless the owner turned on its kind and it carries nothing private."""
        body = scrub_text(" ".join(str(text or "").split()))
        if not body:
            return {"decision": "hold", "code": "empty", "reason": "The message is empty."}
        lowered = body.lower()
        # Any number that is not a clock or a date may be a phone, a price, or a house number.
        numbers = _CLOCK_OR_DATE_RE.sub(" ", lowered)
        if (
            _PRIVATE_RE.search(fold(body))
            or _PRIVATE_MARKED_RE.search(lowered)
            or "@" in lowered
            or re.search(r"\d", numbers)
        ):
            return {
                "decision": "hold",
                "code": "private",
                "reason": "The message mentions private details or a number and needs the owner.",
            }
        allowed = set(auto_share or [])
        if "question" in allowed and body.endswith("?"):
            return {"decision": "allow", "code": "question", "reason": "The owner allows general questions."}
        if "schedule" in allowed and _SCHEDULE_RE.search(lowered):
            return {"decision": "allow", "code": "schedule", "reason": "The owner allows schedule messages."}
        return {"decision": "hold", "code": "owner", "reason": "The owner approves each message before it is sent."}

    def propose(self, *, connection_id: str, workspace_id: str, text: str) -> dict[str, Any]:
        body = scrub_text(" ".join(str(text or "").split()))[:2000]
        with _LOCK:
            data = self._read()
            row = self._connection(data, connection_id, workspace_id)
            other = next(item for item in row["workspaces"] if item != workspace_id)
            verdict = self.review(body, self._auto_share(row, workspace_id))
            message = {
                "messageId": new_id("nmsg"),
                "connectionId": connection_id,
                "fromWorkspace": workspace_id,
                "toWorkspace": other,
                "text": body,
                "status": "delivered" if verdict["decision"] == "allow" else "held",
                "reason": verdict["reason"],
                "reasonCode": verdict["code"],
                "createdAt": _iso(),
            }
            data["messages"].append(message)
            self._write(data)
        return message

    def decide(self, *, message_id: str, workspace_id: str, approve: bool) -> dict[str, Any]:
        with _LOCK:
            data = self._read()
            message = next((row for row in data["messages"] if row.get("messageId") == message_id), None)
            if message is None or message.get("fromWorkspace") != workspace_id or message.get("status") != "held":
                raise ValueError("held message not found")
            message["status"] = "delivered" if approve else "dropped"
            message["decidedAt"] = _iso()
            self._write(data)
        return message

    def messages(self, *, connection_id: str, workspace_id: str) -> list[dict[str, Any]]:
        data = self._read()
        self._connection(data, connection_id, workspace_id)
        rows = []
        for row in data["messages"]:
            if row.get("connectionId") != connection_id:
                continue
            if row.get("status") == "held" and row.get("fromWorkspace") != workspace_id:
                continue
            if row.get("status") == "dropped" and row.get("fromWorkspace") != workspace_id:
                continue
            rows.append({**row, "mine": row.get("fromWorkspace") == workspace_id})
        return rows

    def set_availability(self, *, workspace_id: str, text: str) -> dict[str, str]:
        cleaned = scrub_text(" ".join(str(text or "").split()))[:240]
        with _LOCK:
            data = self._read()
            data.setdefault("availability", {})[workspace_id] = cleaned
            self._write(data)
        return {"availability": cleaned}

    def availability(self, workspace_id: str) -> str:
        data = self._read()
        return str((data.get("availability") or {}).get(workspace_id) or "")

    def draft_coordination(self, request: str) -> str:
        body = scrub_text(" ".join(str(request or "").split()))[:500]
        if not body:
            raise ValueError("request is required")
        return body

    def draft_reply(self, *, inbound: str, availability: str) -> str:
        question = " ".join(str(inbound or "").split())[:300]
        note = scrub_text(" ".join(str(availability or "").split()))[:240]
        if note:
            return f"“{question}”: {note}"
        raise ValueError("add what the agent may share before it replies")

    def coordinate(self, *, connection_id: str, workspace_id: str, request: str) -> dict[str, Any]:
        draft = self.draft_coordination(request)
        message = self.propose(connection_id=connection_id, workspace_id=workspace_id, text=draft)
        return {"draft": draft, "message": message}

    def reply(self, *, connection_id: str, workspace_id: str, message_id: str) -> dict[str, Any]:
        with _LOCK:
            data = self._read()
            self._connection(data, connection_id, workspace_id)
            inbound = next((row for row in data["messages"] if row.get("messageId") == message_id), None)
            if inbound is None or inbound.get("connectionId") != connection_id:
                raise ValueError("message not found")
            if inbound.get("toWorkspace") != workspace_id or inbound.get("status") != "delivered":
                raise ValueError("only a delivered message to this workspace can be answered")
            if inbound.get("repliedBy") == workspace_id:
                raise ValueError("this message already has a reply")
            availability = str((data.get("availability") or {}).get(workspace_id) or "")
            draft = self.draft_reply(inbound=str(inbound.get("text") or ""), availability=availability)
        message = self.propose(connection_id=connection_id, workspace_id=workspace_id, text=draft)
        with _LOCK:
            data = self._read()
            for row in data["messages"]:
                if row.get("messageId") == message_id:
                    row["repliedBy"] = workspace_id
                    row["replyId"] = message.get("messageId")
            self._write(data)
        return {"draft": draft, "message": message}
