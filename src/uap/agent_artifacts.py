"""Artifact workspace for saved Ask outputs."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .ids import new_id

_ART_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class ArtifactStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "artifacts"
        self.root.mkdir(parents=True, exist_ok=True)

    def _meta_path(self, artifact_id: str) -> Path:
        if not _ART_ID_RE.fullmatch(str(artifact_id or "")):
            raise ValueError("invalid artifact id")
        return self.root / f"{artifact_id}.json"

    def save(
        self,
        *,
        title: str,
        text: str,
        kind: str = "note",
        session_id: str | None = None,
        project_id: str | None = None,
        extra_rows: int = 0,
        owner: str | None = None,
    ) -> dict[str, Any]:
        cleaned = " ".join(str(title or "").split())[:160]
        body = str(text or "")
        if not cleaned or not body.strip():
            raise ValueError("title and text are required")
        artifact_id = new_id("art")
        file_path = self.root / f"{artifact_id}.txt"
        write_text_atomic(file_path, body[:100000], encoding="utf-8")
        row = {
            "artifactId": artifact_id,
            "title": cleaned,
            "kind": str(kind or "note")[:40],
            "path": str(file_path.relative_to(self.workspace)),
            "sessionId": session_id,
            "projectId": project_id,
            **({"owner": owner} if owner else {}),
            "extraRows": max(0, int(extra_rows or 0)),
            "bytes": file_path.stat().st_size,
            "createdAt": _now(),
            "updatedAt": _now(),
        }
        write_text_atomic(self._meta_path(artifact_id),
            json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        return row

    def list_artifacts(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for path in self.root.glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(row, dict) and row.get("artifactId"):
                rows.append(row)
        rows.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
        return rows

    def get(self, artifact_id: str) -> dict[str, Any] | None:
        try:
            path = self._meta_path(artifact_id)
        except ValueError:
            return None
        if not path.exists():
            return None
        row = json.loads(path.read_text(encoding="utf-8"))
        text_path = self.workspace / str(row.get("path") or "")
        if text_path.is_file():
            row["text"] = text_path.read_text(encoding="utf-8")
        return row

    def update(self, artifact_id: str, *, title: str | None = None, text: str | None = None) -> dict[str, Any] | None:
        row = self.get(artifact_id)
        if not row:
            return None
        if title is not None:
            cleaned = " ".join(str(title).split())[:160]
            if not cleaned:
                raise ValueError("title is required")
            row["title"] = cleaned
        if text is not None:
            body = str(text)
            if not body.strip():
                raise ValueError("text is required")
            text_path = self.workspace / str(row.get("path") or "")
            write_text_atomic(text_path, body[:100000], encoding="utf-8")
            row["bytes"] = text_path.stat().st_size
            row["text"] = body[:100000]
        row["updatedAt"] = _now()
        stored = {k: v for k, v in row.items() if k != "text"}
        write_text_atomic(self._meta_path(artifact_id),
            json.dumps(stored, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        return row

    def delete(self, artifact_id: str) -> bool:
        row = self.get(artifact_id)
        if not row:
            return False
        text_path = self.workspace / str(row.get("path") or "")
        if text_path.is_file():
            text_path.unlink()
        self._meta_path(artifact_id).unlink()
        return True
