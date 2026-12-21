"""Agent skills store — Hermes-like reusable procedures (v0)."""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock_for(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _LOCKS[key] = lock
        return lock

from .ids import new_id


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _slug(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", name.strip().lower()).strip("-")
    return s[:48] or "skill"


_SAFE_SKILL_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


class SkillStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "skills"
        self.root.mkdir(parents=True, exist_ok=True)
        self.index = self.root / "index.json"
        self._lock = _lock_for(self.root)

    def _read_index(self) -> dict[str, Any]:
        if not self.index.exists():
            return {"skills": []}
        try:
            data = json.loads(self.index.read_text(encoding="utf-8"))
        except Exception:
            data = None
        if isinstance(data, dict) and isinstance(data.get("skills"), list):
            return data
        skills = []
        for path in self.root.glob("*.json"):
            if path.name == "index.json":
                continue
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(row, dict) and row.get("skillId"):
                skills.append(
                    {
                        "skillId": row.get("skillId"),
                        "slug": row.get("slug"),
                        "name": row.get("name"),
                        "description": row.get("description") or "",
                        "whenToUse": row.get("whenToUse") or "",
                        "tags": row.get("tags") or [],
                        "updatedAt": row.get("updatedAt"),
                    }
                )
        rebuilt = {"skills": skills}
        self._write_index(rebuilt)
        return rebuilt

    def _write_index(self, data: dict[str, Any]) -> None:
        tmp = self.index.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.index)

    def list_skills(self) -> list[dict[str, Any]]:
        return list(self._read_index().get("skills") or [])

    def get(self, skill_id: str) -> dict[str, Any] | None:
        if not _SAFE_SKILL_ID.fullmatch(skill_id or ""):
            return None
        path = self.root / f"{skill_id}.json"
        if not path.exists():
            # try slug match in index
            for meta in self.list_skills():
                if meta.get("skillId") == skill_id or meta.get("slug") == skill_id:
                    resolved = str(meta.get("skillId") or "")
                    if not _SAFE_SKILL_ID.fullmatch(resolved):
                        return None
                    path = self.root / f"{resolved}.json"
                    break
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def save(
        self,
        *,
        name: str,
        body: str,
        tags: list[str] | None = None,
        skill_id: str | None = None,
        improve_note: str | None = None,
        description: str | None = None,
        when_to_use: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            return self._save_locked(
                name=name,
                body=body,
                tags=tags,
                skill_id=skill_id,
                improve_note=improve_note,
                description=description,
                when_to_use=when_to_use,
            )

    def _save_locked(
        self,
        *,
        name: str,
        body: str,
        tags: list[str] | None,
        skill_id: str | None,
        improve_note: str | None,
        description: str | None,
        when_to_use: str | None,
    ) -> dict[str, Any]:
        sid = skill_id or new_id("skill")
        existing = self.get(sid)
        uses = int((existing or {}).get("uses") or 0)
        summary = " ".join(str(description or (existing or {}).get("description") or "").split())[:240]
        when = " ".join(str(when_to_use or (existing or {}).get("whenToUse") or summary).split())[:240]
        row = {
            "skillId": sid,
            "slug": _slug(name),
            "name": name,
            "description": summary,
            "whenToUse": when,
            "body": body,
            "tags": tags or [],
            "uses": uses,
            "createdAt": (existing or {}).get("createdAt") or _now(),
            "updatedAt": _now(),
            "improveNote": improve_note,
            "standard": "NGS-0029-skills",
        }
        target = self.root / f"{sid}.json"
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(row, indent=2) + "\n", encoding="utf-8")
        tmp.replace(target)
        idx = self._read_index()
        skills = [s for s in (idx.get("skills") or []) if s.get("skillId") != sid]
        skills.append(
            {
                "skillId": sid,
                "slug": row["slug"],
                "name": name,
                "description": summary,
                "whenToUse": when,
                "tags": row["tags"],
                "updatedAt": row["updatedAt"],
            }
        )
        idx["skills"] = skills[-500:]
        self._write_index(idx)
        return row

    def delete(self, skill_id: str) -> bool:
        with self._lock:
            return self._delete_locked(skill_id)

    def _delete_locked(self, skill_id: str) -> bool:
        row = self.get(skill_id)
        if not row:
            return False
        sid = str(row.get("skillId") or "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", sid):
            return False
        path = self.root / f"{sid}.json"
        if path.exists():
            path.unlink()
        idx = self._read_index()
        idx["skills"] = [s for s in (idx.get("skills") or []) if s.get("skillId") != sid]
        self._write_index(idx)
        return True

    def bump_use(self, skill_id: str) -> None:
        row = self.get(skill_id)
        if not row:
            return
        row["uses"] = int(row.get("uses") or 0) + 1
        row["updatedAt"] = _now()
        (self.root / f"{skill_id}.json").write_text(
            json.dumps(row, indent=2) + "\n", encoding="utf-8"
        )

    def maybe_capture_from_answer(
        self,
        *,
        question: str,
        answer: str,
        dqs: int | None,
    ) -> dict[str, Any] | None:
        """Auto-save a skill stub when DQS is strong (Hermes-like learning nudge)."""
        if dqs is None or dqs < 75:
            return None
        name = (question.strip().split("\n")[0] or "Decision skill")[:80]
        body = (
            f"# Skill derived from Ask\n\n## Trigger\n{question[:500]}\n\n"
            f"## Procedure\n{answer[:2500]}\n"
        )
        return self.save(name=f"auto: {name}", body=body, tags=["auto", "ask"])

    def improve_from_outcome(
        self,
        *,
        skill_id: str | None = None,
        lesson: str,
        question: str = "",
    ) -> dict[str, Any] | None:
        """Append outcome lesson into a skill (self-improve v0)."""
        lesson = (lesson or "").strip()
        if not lesson:
            return None
        row = self.get(skill_id) if skill_id else None
        if row is None:
            # create lesson skill
            return self.save(
                name=f"lesson: {(question or lesson)[:60]}",
                body=f"# Lesson\n\n{lesson}\n\n## Context\n{question[:500]}\n",
                tags=["lesson", "outcome"],
                improve_note=lesson[:200],
            )
        body = str(row.get("body") or "") + f"\n\n## Outcome lesson\n{lesson}\n"
        return self.save(
            name=str(row.get("name") or "improved skill"),
            body=body[:12000],
            tags=list(row.get("tags") or []) + ["improved"],
            skill_id=str(row["skillId"]),
            improve_note=lesson[:200],
            description=str(row.get("description") or ""),
            when_to_use=str(row.get("whenToUse") or ""),
        )


def skill_when_to_use(skill: dict[str, Any]) -> str:
    when = " ".join(str(skill.get("whenToUse") or skill.get("description") or "").split())
    if when:
        return when[:240]
    body = str(skill.get("body") or "")
    for line in body.splitlines():
        cleaned = line.strip().lstrip("#").strip()
        if cleaned:
            return cleaned[:180]
    return "Use when the task matches this skill."


def skill_matches(message: str, skill: dict[str, Any]) -> bool:
    text = " ".join(str(message or "").lower().split())
    if not text:
        return False
    name = " ".join(str(skill.get("name") or "").lower().split())
    if name and name in text:
        return True
    when = skill_when_to_use(skill).lower()
    words = [word for word in re.findall(r"[a-z0-9]{5,}", when) if word not in {"about", "their", "there", "which", "would", "should"}]
    return sum(1 for word in words if word in text) >= 2


def skill_catalog(store: "SkillStore", message: str, *, active_skill_id: str | None = None) -> tuple[list[str], list[dict[str, str]]]:
    lines: list[str] = []
    sources: list[dict[str, str]] = []
    loaded = 0
    for meta in store.list_skills():
        skill = store.get(str(meta.get("skillId") or "")) or meta
        when = skill_when_to_use(skill)
        lines.append(f"- {skill.get('skillId')}: {skill.get('name')} — {when}")
        if active_skill_id and skill.get("skillId") == active_skill_id:
            continue
        if loaded >= 3 or not skill_matches(message, skill):
            continue
        body = str(skill.get("body") or "").strip()
        if not body:
            continue
        preview = body[:2000]
        if len(body) > 2000:
            preview += f"\nCall skill_get with skillId {skill.get('skillId')} for the full instructions."
        lines.append(f"Loaded skill {skill.get('name')}:\n{preview}")
        sources.append({"type": "skill", "name": str(skill.get("name") or skill.get("skillId"))})
        loaded += 1
    return lines, sources


def import_skill_markdown(
    store: "SkillStore",
    markdown: str,
    *,
    references: list[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    from .skill_intake import adapt_skill_markdown, skill_slug

    parsed = adapt_skill_markdown(markdown, references=references)
    skill_id = f"imp-{skill_slug(str(parsed.get('name') or 'skill'))}"
    return store.save(
        skill_id=skill_id,
        name=str(parsed.get("name") or "imported")[:80],
        body=str(parsed.get("body") or "")[:20000],
        tags=[str(tag)[:40] for tag in (parsed.get("tags") or [])][:8],
        description=str(parsed.get("description") or ""),
        when_to_use=str(parsed.get("whenToUse") or parsed.get("description") or ""),
    )


def _safe_zip_name(name: str) -> bool:
    return bool(name) and ".." not in name and not name.startswith("/") and not name.startswith("\\")


def import_skill_zip(store: "SkillStore", payload: bytes) -> list[dict[str, Any]]:
    import io
    import zipfile
    from pathlib import PurePosixPath

    if len(payload) > 8_000_000:
        raise ValueError("skill package is too large")
    imported: list[dict[str, Any]] = []
    read_bytes = 0
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = [name for name in archive.namelist() if _safe_zip_name(name) and not name.endswith("/")]
        skill_files = [name for name in names if PurePosixPath(name).name.lower() == "skill.md"]
        if not skill_files:
            skill_files = [
                name
                for name in names
                if name.lower().endswith(".md")
                and not name.lower().endswith("readme.md")
                and "/references/" not in name.lower()
            ]
        for name in skill_files:
            info = archive.getinfo(name)
            if info.file_size > 400_000:
                continue
            read_bytes += info.file_size
            if read_bytes > 8_000_000:
                break
            raw = archive.read(name).decode("utf-8", errors="replace")
            folder = str(PurePosixPath(name).parent)
            references: list[tuple[str, str]] = []
            prefix = "" if folder in {"", "."} else folder.rstrip("/") + "/references/"
            if prefix:
                for ref_name in names:
                    if not ref_name.startswith(prefix):
                        continue
                    if not ref_name.lower().endswith((".md", ".txt")):
                        continue
                    ref_info = archive.getinfo(ref_name)
                    if ref_info.file_size > 200_000:
                        continue
                    read_bytes += ref_info.file_size
                    if read_bytes > 8_000_000:
                        break
                    references.append(
                        (
                            PurePosixPath(ref_name).name,
                            archive.read(ref_name).decode("utf-8", errors="replace"),
                        )
                    )
            try:
                imported.append(import_skill_markdown(store, raw, references=references))
            except ValueError:
                continue
            if len(imported) >= 40:
                break
    if not imported:
        raise ValueError("skill package has no SKILL.md files")
    return imported
