"""Multi-turn agent sessions (chat continuity for Ask / mobile / Telegram)."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .ids import new_id

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_HIDDEN_CHANNELS = {"delegate"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def valid_session_id(session_id: str | None) -> bool:
    return bool(session_id) and bool(_SESSION_ID_RE.fullmatch(str(session_id)))


def _title_from_messages(messages: list[dict[str, Any]]) -> str:
    for message in messages:
        if str(message.get("role") or "") == "user":
            text = " ".join(str(message.get("content") or "").split())
            if text:
                return text[:80]
    return "New conversation"


def _preview_from_messages(messages: list[dict[str, Any]]) -> str:
    for message in reversed(messages):
        text = " ".join(str(message.get("content") or "").split())
        if text:
            return text[:140]
    return ""


class AgentSessionStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "agent-sessions"
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, session_id: str) -> Path:
        if not valid_session_id(session_id):
            raise ValueError("invalid session id")
        return self.root / f"{session_id}.json"

    def get_or_create(
        self,
        session_id: str | None = None,
        *,
        channel: str = "web",
        external_id: str | None = None,
        owner: str | None = None,
    ) -> dict[str, Any]:
        if session_id:
            if not valid_session_id(session_id):
                raise ValueError("invalid session id")
            existing = self.get(session_id)
            if existing:
                return existing
        # Find by external channel id (Telegram chat id)
        if external_id:
            for path in self.root.glob("*.json"):
                try:
                    row = json.loads(path.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if row.get("externalId") == external_id and row.get("channel") == channel:
                    return row
        sid = session_id or new_id("sess")
        if not valid_session_id(sid):
            raise ValueError("invalid session id")
        row = {
            "sessionId": sid,
            "channel": channel,
            "externalId": external_id,
            "title": "New conversation",
            "messages": [],
            "createdAt": _now(),
            "updatedAt": _now(),
        }
        if owner:
            row["owner"] = owner
        self._write(row)
        return row

    def get(self, session_id: str) -> dict[str, Any] | None:
        if not valid_session_id(session_id):
            return None
        path = self._path(session_id)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def _write(self, row: dict[str, Any]) -> None:
        row["updatedAt"] = _now()
        write_text_atomic(self._path(str(row["sessionId"])),
            json.dumps(row, indent=2) + "\n", encoding="utf-8"
        )

    def append(
        self,
        session_id: str,
        *,
        role: str,
        content: str,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        row = self.get(session_id) or self.get_or_create(session_id)
        messages = list(row.get("messages") or [])
        messages.append(
            {
                "role": role,
                "content": content[:32000],
                "meta": meta or {},
                "ts": _now(),
            }
        )
        row["messages"] = messages[-80:]
        if not str(row.get("title") or "").strip() or row.get("title") == "New conversation":
            row["title"] = _title_from_messages(row["messages"])
        self._write(row)
        return row

    def note(self, session_id: str, name: str, value: Any) -> None:
        """Add something to the newest answer that became known after it was saved."""
        row = self.get(session_id)
        last = (row or {}).get("messages") or []
        if row and last and last[-1].get("role") == "assistant":
            last[-1]["meta"] = {**(last[-1].get("meta") or {}), name: value}
            self._write(row)

    def history_for_prompt(self, session_id: str, *, limit: int = 12) -> list[dict[str, str]]:
        row = self.get(session_id)
        if not row:
            return []
        out: list[dict[str, str]] = []
        for m in (row.get("messages") or [])[-limit:]:
            role = str(m.get("role") or "user")
            if role not in {"user", "assistant", "system"}:
                role = "user"
            out.append({"role": role, "content": str(m.get("content") or "")})
        # The newest page stays whole, because a change to it needs all of its code.
        pages = [i for i, item in enumerate(out) if "<!doctype html" in item["content"].lower()]
        for i, item in enumerate(out):
            item["content"] = item["content"][: 32000 if pages and i == pages[-1] else 4000]
        return out

    def summarize(self, row: dict[str, Any]) -> dict[str, Any]:
        messages = list(row.get("messages") or [])
        title = str(row.get("title") or "").strip() or _title_from_messages(messages)
        return {
            "sessionId": row.get("sessionId"),
            "title": title,
            "channel": row.get("channel"),
            "createdAt": row.get("createdAt"),
            "updatedAt": row.get("updatedAt"),
            "messageCount": len(messages),
            "preview": _preview_from_messages(messages),
            "archived": bool(row.get("archived")),
            "folder": str(row.get("folder") or ""),
            "shared": bool(row.get("shared")),
        }

    def list_sessions(
        self,
        *,
        query: str | None = None,
        limit: int = 50,
        include_children: bool = False,
        include_archived: bool = False,
        folder: str | None = None,
        access: Any = None,
    ) -> list[dict[str, Any]]:
        needle = (query or "").strip().lower()
        rows: list[dict[str, Any]] = []
        for path in self.root.glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(row, dict) or not valid_session_id(str(row.get("sessionId") or "")):
                continue
            if access is not None and not access.can_read(row):
                continue
            channel = str(row.get("channel") or "")
            if not include_children and (
                channel in _HIDDEN_CHANNELS or row.get("parentSessionId")
            ):
                continue
            if not include_archived and row.get("archived"):
                continue
            if folder and str(row.get("folder") or "") != folder:
                continue
            summary = self.summarize(row)
            if access is not None:
                summary["mine"] = access.owns(row)
            if needle:
                hay = " ".join(
                    [
                        str(summary.get("title") or ""),
                        str(summary.get("preview") or ""),
                        " ".join(
                            str(m.get("content") or "") for m in (row.get("messages") or [])
                        ),
                    ]
                ).lower()
                if needle not in hay:
                    continue
            rows.append(summary)
        rows.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
        return rows[: max(1, min(int(limit or 50), 200))]

    def rename(self, session_id: str, title: str) -> dict[str, Any] | None:
        row = self.get(session_id)
        if not row:
            return None
        cleaned = " ".join(str(title or "").split())[:80]
        if not cleaned:
            raise ValueError("title is required")
        row["title"] = cleaned
        self._write(row)
        return row

    def organize(
        self,
        session_id: str,
        *,
        archived: bool | None = None,
        folder: str | None = None,
        shared: bool | None = None,
    ) -> dict[str, Any] | None:
        row = self.get(session_id)
        if not row:
            return None
        if archived is not None:
            row["archived"] = bool(archived)
        if shared is not None:
            row["shared"] = bool(shared)
        if folder is not None:
            row["folder"] = " ".join(str(folder).split())[:40]
        self._write(row)
        return row

    def edit_message(self, session_id: str, index: int, content: str) -> dict[str, Any] | None:
        row = self.get(session_id)
        if not row:
            return None
        messages = list(row.get("messages") or [])
        if index < 0 or index >= len(messages):
            raise ValueError("message index out of range")
        text = str(content or "").strip()
        if not text:
            raise ValueError("content is required")
        messages[index] = {**messages[index], "content": text[:32000], "editedAt": _now()}
        row["messages"] = messages
        row["title"] = _title_from_messages(messages)
        self._write(row)
        return row

    def truncate_after(self, session_id: str, index: int) -> dict[str, Any] | None:
        row = self.get(session_id)
        if not row:
            return None
        messages = list(row.get("messages") or [])
        if index < 0 or index >= len(messages):
            raise ValueError("message index out of range")
        row["messages"] = messages[: index + 1]
        self._write(row)
        return row

    def branch(self, session_id: str, *, through_index: int | None = None, owner: str | None = None) -> dict[str, Any] | None:
        row = self.get(session_id)
        if not row:
            return None
        messages = list(row.get("messages") or [])
        if through_index is None:
            through_index = len(messages) - 1
        if messages and (through_index < 0 or through_index >= len(messages)):
            raise ValueError("message index out of range")
        child = self.get_or_create(None, channel=str(row.get("channel") or "web"), owner=owner)
        child["title"] = f"{row.get('title') or 'Conversation'} · nhánh"
        child["branchedFrom"] = session_id
        child["messages"] = messages[: through_index + 1] if messages else []
        self._write(child)
        return child

    def delete(self, session_id: str) -> bool:
        if not valid_session_id(session_id):
            return False
        path = self._path(session_id)
        if not path.exists():
            return False
        path.unlink()
        return True

    def list_children(self, parent_session_id: str) -> list[dict[str, Any]]:
        parent = str(parent_session_id or "")
        if not parent:
            return []
        kids: list[dict[str, Any]] = []
        for path in self.root.glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if row.get("parentSessionId") == parent:
                kids.append(
                    {
                        "sessionId": row.get("sessionId"),
                        "channel": row.get("channel"),
                        "createdAt": row.get("createdAt"),
                    }
                )
        return kids
