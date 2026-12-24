"""Workspace agent network: invite, sharing rules, and a review before delivery.

Each workspace keeps its own agent and memory. A message leaves only after the
reviewer allows it under that connection's sharing rules, or the owner approves
a held message. The NARNA server stores the connection record. It does not give
one workspace direct access to another workspace's files.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .ids import new_id
from .secret_scrub import scrub_text

_LOCK = threading.Lock()
_PRIVATE = (
    "password",
    "api key",
    "token",
    "salary",
    "bank",
    "secret",
    "mật khẩu",
    "lương",
    "cccd",
    "số điện thoại",
    "phone number",
    "số tài khoản",
    "account number",
    "otp",
)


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
        self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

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
                    invite["fromWorkspace"]: "Share plans and availability. Ask before private details.",
                    workspace_id: "Share plans and availability. Ask before private details.",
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
            "status": row.get("status"),
            "createdAt": row.get("createdAt"),
        }

    def _connection(self, data: dict[str, Any], connection_id: str, workspace_id: str) -> dict[str, Any]:
        row = next((item for item in data["connections"] if item.get("connectionId") == connection_id), None)
        if row is None or workspace_id not in (row.get("workspaces") or []) or row.get("status") != "active":
            raise ValueError("connection not found")
        return row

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

    def review(self, text: str, rule: str) -> dict[str, str]:
        body = scrub_text(" ".join(str(text or "").split()))
        if not body:
            return {"decision": "hold", "reason": "The message is empty."}
        lowered = body.lower()
        if any(word in lowered for word in _PRIVATE):
            return {"decision": "hold", "reason": "The message mentions private details and needs the owner."}
        rule_text = (rule or "").lower()
        asks_only = body.endswith("?") or lowered.startswith(("which ", "when ", "can ", "could "))
        plan_rule = "plan" in rule_text or "availability" in rule_text or "kế hoạch" in rule_text
        if asks_only or plan_rule:
            return {"decision": "allow", "reason": "The message stays within shared planning."}
        return {"decision": "hold", "reason": "The sharing rule does not cover this message yet."}

    def propose(self, *, connection_id: str, workspace_id: str, text: str) -> dict[str, Any]:
        body = scrub_text(" ".join(str(text or "").split()))[:2000]
        with _LOCK:
            data = self._read()
            row = self._connection(data, connection_id, workspace_id)
            other = next(item for item in row["workspaces"] if item != workspace_id)
            verdict = self.review(body, str((row.get("rules") or {}).get(workspace_id) or ""))
            message = {
                "messageId": new_id("nmsg"),
                "connectionId": connection_id,
                "fromWorkspace": workspace_id,
                "toWorkspace": other,
                "text": body,
                "status": "delivered" if verdict["decision"] == "allow" else "held",
                "reason": verdict["reason"],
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
        if body.endswith("?"):
            return body
        return f"Can we coordinate on this plan: {body}?"

    def draft_reply(self, *, inbound: str, availability: str, rule: str) -> str:
        question = " ".join(str(inbound or "").split())[:300]
        note = scrub_text(" ".join(str(availability or "").split()))[:240]
        rule_text = (rule or "").lower()
        plan_rule = "plan" in rule_text or "availability" in rule_text or "kế hoạch" in rule_text
        if note and plan_rule:
            return f"Regarding “{question}”: our availability is {note}."
        if note:
            return f"Regarding “{question}”: I can share this planning note: {note}."
        return f"Regarding “{question}”: we can continue planning after the owner adds availability."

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
            rule = str((self._connection(data, connection_id, workspace_id).get("rules") or {}).get(workspace_id) or "")
            availability = str((data.get("availability") or {}).get(workspace_id) or "")
            draft = self.draft_reply(inbound=str(inbound.get("text") or ""), availability=availability, rule=rule)
        message = self.propose(connection_id=connection_id, workspace_id=workspace_id, text=draft)
        with _LOCK:
            data = self._read()
            for row in data["messages"]:
                if row.get("messageId") == message_id:
                    row["repliedBy"] = workspace_id
                    row["replyId"] = message.get("messageId")
            self._write(data)
        return {"draft": draft, "message": message}
