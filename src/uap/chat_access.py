"""Who may open a chat, and what a chat produced, in a workspace that several people share.

A chat belongs to the person who started it. Others see it only after that person shares it, and then
they can read it but not write in it. A chat without an owner (made before this rule, or by a bot or an
automation) belongs to the account that owns the workspace. The desktop app has one person and no rule.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .agent_session import AgentSessionStore

# Channels that a program starts. Their chats and runs are the team's work, not one person's chat.
_MACHINE = {"workflow", "workforce", "delegate", "job"}
_CHAT = {"", "web", "app", "background"}


def is_person(principal: str | None) -> bool:
    return str(principal or "").startswith(("owner:", "member:"))


def owner_for(principal: str | None, channel: str) -> str | None:
    """Whose chat, run, or file it is, or None when a program started it for the team."""
    if not is_person(principal) or channel in _MACHINE - {"delegate"} or channel.startswith("company"):
        return None
    return str(principal)


class ChatAccess:
    def __init__(self, workspace: str | Path, principal: str | None, tenant_id: str | None) -> None:
        self.sessions = AgentSessionStore(workspace)
        tenant = str(tenant_id or "")
        self.hosted = tenant.startswith("org_")
        self._home = f"owner:{tenant[4:]}" if self.hosted else ""
        # A bot or an automation works for the workspace, so it sees what the owning account sees.
        self.principal = str(principal) if is_person(principal) else self._home
        self._seen: dict[str, dict[str, Any] | None] = {}

    @property
    def home(self) -> bool:
        return not self.hosted or self.principal == self._home

    def _row(self, session_id: str | None) -> dict[str, Any] | None:
        key = str(session_id or "")
        if key not in self._seen:
            row = self.sessions.get(key)
            parent = str((row or {}).get("parentSessionId") or "")
            self._seen[key] = self._row(parent) or row if parent and parent != key else row
        return self._seen[key]

    def owns(self, row: dict[str, Any]) -> bool:
        owner = str(row.get("owner") or "")
        return not self.hosted or (owner == self.principal if owner else self.home)

    def can_read(self, row: dict[str, Any]) -> bool:
        return self.owns(row) or bool(row.get("shared"))

    def open(self, session_id: str, *, write: bool = False) -> dict[str, Any] | None:
        """The chat, or None when it does not exist or is not this person's to open."""
        row = self._row(session_id)
        if not row or not (self.owns(row) if write else self.can_read(row)):
            return None
        return self.sessions.get(session_id)

    def can_read_id(self, session_id: str | None) -> bool:
        """For things that name a chat. A chat that is gone stays closed to everyone but the owning account."""
        if not self.hosted:
            return True
        row = self._row(session_id)
        return self.can_read(row) if row else self.home

    def can_see_run(self, run: dict[str, Any]) -> bool:
        if not self.hosted or run.get("companyId"):
            return True
        row = self._row(run.get("sessionId"))
        owner = str(run.get("owner") or (row or {}).get("owner") or "")
        if owner:
            return owner == self.principal or bool((row or {}).get("shared"))
        return self.home or str(run.get("channel") or "") not in _CHAT | {"delegate"}

    def can_see_file(self, row: dict[str, Any]) -> bool:
        """A file made in a chat follows that chat. Any other file belongs to the team."""
        owner = str(row.get("owner") or "")
        if not self.hosted or (owner and owner == self.principal):
            return True
        if row.get("sessionId"):
            return self.can_read_id(str(row["sessionId"]))
        return not owner
