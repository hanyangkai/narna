"""Organization members and role checks for a tenant workspace."""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROLES = ("owner", "admin", "member", "viewer")


def _invite_expired(invite: dict[str, Any]) -> bool:
    raw = str(invite.get("expiresAt") or "").strip()
    if not raw:
        return False
    try:
        expires = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return True
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    return expires <= datetime.now(timezone.utc)

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "owner": {
        "workspace.read",
        "workspace.write",
        "knowledge.write",
        "approval.decide",
        "agent.control",
        "member.manage",
        "policy.write",
        "cost.read",
        "audit.read",
    },
    "admin": {
        "workspace.read",
        "workspace.write",
        "knowledge.write",
        "approval.decide",
        "agent.control",
        "member.manage",
        "policy.write",
        "cost.read",
        "audit.read",
    },
    "member": {
        "workspace.read",
        "workspace.write",
        "knowledge.write",
        "cost.read",
        "audit.read",
    },
    "viewer": {
        "workspace.read",
        "cost.read",
        "audit.read",
    },
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class MemberStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.path = self.workspace / ".uap" / "org-members.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"members": [], "invites": []}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {"members": [], "invites": []}
        if not isinstance(data, dict):
            return {"members": [], "invites": []}
        data.setdefault("members", [])
        data.setdefault("invites", [])
        return data

    def _write(self, data: dict[str, Any]) -> None:
        self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def list_members(self) -> list[dict[str, Any]]:
        rows = [row for row in self._read().get("members") or [] if isinstance(row, dict)]
        rows.sort(key=lambda item: str(item.get("createdAt") or ""))
        return rows

    def get(self, principal: str) -> dict[str, Any] | None:
        needle = str(principal or "").strip()
        for row in self.list_members():
            if str(row.get("principal") or "") == needle:
                return row
        return None

    def add(self, principal: str, *, role: str = "member", name: str = "") -> dict[str, Any]:
        cleaned = str(principal or "").strip()
        if not cleaned:
            raise ValueError("principal is required")
        if role not in ROLES:
            raise ValueError("role must be owner, admin, member, or viewer")
        data = self._read()
        members = [row for row in data.get("members") or [] if isinstance(row, dict)]
        existing = next((row for row in members if row.get("principal") == cleaned), None)
        if existing:
            return existing
        row = {
            "principal": cleaned,
            "name": " ".join(str(name or cleaned).split())[:80],
            "role": role,
            "status": "active",
            "createdAt": _now(),
            "updatedAt": _now(),
        }
        members.append(row)
        data["members"] = members
        self._write(data)
        return row

    def set_role(self, principal: str, role: str) -> dict[str, Any]:
        if role not in ROLES:
            raise ValueError("role must be owner, admin, member, or viewer")
        data = self._read()
        members = [row for row in data.get("members") or [] if isinstance(row, dict)]
        found = None
        owners = [row for row in members if row.get("role") == "owner" and row.get("status") == "active"]
        for row in members:
            if row.get("principal") != principal:
                continue
            if row.get("role") == "owner" and role != "owner" and len(owners) <= 1:
                raise ValueError("the last owner cannot be demoted")
            row["role"] = role
            row["updatedAt"] = _now()
            found = row
        if not found:
            raise KeyError("member not found")
        data["members"] = members
        self._write(data)
        return found

    def remove(self, principal: str) -> bool:
        data = self._read()
        members = [row for row in data.get("members") or [] if isinstance(row, dict)]
        target = next((row for row in members if row.get("principal") == principal), None)
        if not target:
            return False
        owners = [row for row in members if row.get("role") == "owner"]
        if target.get("role") == "owner" and len(owners) <= 1:
            raise ValueError("the last owner cannot be removed")
        data["members"] = [row for row in members if row.get("principal") != principal]
        self._write(data)
        return True

    def ensure_actor(self, principal: str, *, org_credential: bool = False) -> dict[str, Any]:
        cleaned = str(principal or "").strip() or "local"
        existing = self.get(cleaned)
        if existing:
            return existing
        if org_credential or not self.list_members():
            return self.add(cleaned, role="owner", name=cleaned)
        raise PermissionError("principal is not a member of this organization")

    def can(self, principal: str, permission: str, *, org_credential: bool = False) -> bool:
        try:
            actor = self.ensure_actor(principal, org_credential=org_credential)
        except PermissionError:
            return False
        if actor.get("status") != "active":
            return False
        return permission in ROLE_PERMISSIONS.get(str(actor.get("role") or ""), set())

    def create_invite(self, *, role: str, created_by: str) -> dict[str, Any]:
        if role not in {"admin", "member", "viewer"}:
            raise ValueError("invite role must be admin, member, or viewer")
        data = self._read()
        invite = {
            "token": secrets.token_urlsafe(18),
            "role": role,
            "createdBy": created_by,
            "createdAt": _now(),
            "expiresAt": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat().replace("+00:00", "Z"),
            "usedBy": None,
        }
        invites = [row for row in data.get("invites") or [] if isinstance(row, dict)]
        invites.append(invite)
        data["invites"] = invites[-50:]
        self._write(data)
        return invite

    def accept_invite(self, token: str, *, principal: str, name: str = "") -> dict[str, Any]:
        data = self._read()
        invites = [row for row in data.get("invites") or [] if isinstance(row, dict)]
        invite = next((row for row in invites if row.get("token") == token and not row.get("usedBy")), None)
        if not invite or _invite_expired(invite):
            raise ValueError("invite is invalid or already used")
        invite["usedBy"] = principal
        invite["usedAt"] = _now()
        data["invites"] = invites
        self._write(data)
        return self.add(principal, role=str(invite.get("role") or "member"), name=name or principal)

    def find_invite(self, token: str) -> dict[str, Any] | None:
        for row in self._read().get("invites") or []:
            if isinstance(row, dict) and row.get("token") == token and not row.get("usedBy") and not _invite_expired(row):
                return row
        return None
