"""Permission-aware knowledge documents. Decision Memory stays the outcome record."""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .atomic_file import write_text_atomic
from .ids import new_id
from .workspace_crypto import open_text, seal_text

_DOC_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_VISIBILITY = {"tenant", "private", "department"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _tokens(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[A-Za-zÀ-ỹ0-9_]{3,}", (text or "").lower())}


def _vector(text: str, dims: int = 64) -> list[float]:
    values = [0.0] * dims
    for token in _tokens(text):
        bucket = int(hashlib.sha256(token.encode("utf-8")).hexdigest(), 16) % dims
        values[bucket] += 1.0
    norm = math.sqrt(sum(value * value for value in values)) or 1.0
    return [value / norm for value in values]


def _cosine(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    return sum(a * b for a, b in zip(left, right))


def _chunks(text: str, size: int = 800) -> list[str]:
    body = " ".join(str(text or "").split())
    if not body:
        return []
    return [body[index : index + size] for index in range(0, len(body), size)]


def _snippet(text: str, needle: set[str], width: int = 280) -> str:
    body = " ".join(str(text or "").split())
    if not body:
        return ""
    lowered = body.lower()
    hit_at = -1
    for token in needle:
        found = lowered.find(token)
        if found >= 0 and (hit_at < 0 or found < hit_at):
            hit_at = found
    if hit_at < 0:
        return body[:width]
    start = max(0, hit_at - 40)
    return body[start : start + width]


def _digest(text: str) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


class KnowledgeDocStore:
    def __init__(self, workspace: str | Path | None = None) -> None:
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.root = self.workspace / ".uap" / "knowledge-docs"
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, doc_id: str) -> Path:
        if not _DOC_ID_RE.fullmatch(str(doc_id or "")):
            raise ValueError("invalid document id")
        return self.root / f"{doc_id}.json"

    def ingest(
        self,
        *,
        title: str,
        text: str,
        visibility: str = "tenant",
        owner: str | None = None,
        department_id: str | None = None,
        source: str | None = None,
        credentials: dict[str, Any] | None = None,
        apart: bool = False,
    ) -> dict[str, Any]:
        """A document with the same title is replaced, unless apart is set: two pasted pictures are both "image.png"."""
        cleaned_title = " ".join(str(title or "").split())[:160]
        body = str(text or "").strip()
        if not cleaned_title or not body:
            raise ValueError("title and text are required")
        vis = str(visibility or "tenant").strip().lower()
        if vis not in _VISIBILITY:
            raise ValueError("visibility must be tenant, private, or department")
        if vis == "department" and not department_id:
            raise ValueError("departmentId is required for department documents")
        digest = _digest(body)
        for existing in self.list_docs():
            if existing.get("contentHash") == digest and existing.get("owner") == (owner or None):
                existing["duplicate"] = True
                existing.pop("providerVector", None)
                return existing
        previous = next(
            (
                item
                for item in self.list_docs()
                if not apart and item.get("title") == cleaned_title and item.get("owner") == (owner or None)
            ),
            None,
        )
        version = int((previous or {}).get("version") or 0) + 1
        doc_id = str((previous or {}).get("docId") or new_id("doc"))
        if previous:
            history = self.workspace / ".uap" / "knowledge-history"
            history.mkdir(parents=True, exist_ok=True)
            with (history / f"{doc_id}.jsonl").open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({k: v for k, v in previous.items() if k != "vector"}, ensure_ascii=False) + "\n")
        stored = body[:50000]
        sealed = seal_text(stored)
        row = {
            "docId": doc_id,
            "title": cleaned_title,
            "text": sealed.get("text") or "",
            "ciphertext": sealed.get("ciphertext"),
            "encrypted": bool(sealed.get("encrypted")),
            "chunks": [] if sealed.get("encrypted") else _chunks(stored),
            "vector": _vector(f"{cleaned_title} {stored}"),
            "embeddingMode": "local-hash",
            "contentHash": digest,
            "version": version,
            "visibility": vis,
            "owner": owner or None,
            "departmentId": department_id or None,
            "source": source or None,
            "createdAt": (previous or {}).get("createdAt") or _now(),
            "updatedAt": _now(),
        }
        from .knowledge_embed import embed_text

        provider_vector = embed_text(
            f"{cleaned_title}\n{stored}",
            workspace=self.workspace,
            credentials=credentials,
        )
        if provider_vector:
            row["providerVector"] = provider_vector
            row["embeddingMode"] = "provider"
        write_text_atomic(self._path(row["docId"]),
            json.dumps(row, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        opened = self._opened(row)
        opened.pop("providerVector", None)
        return opened

    def get(self, doc_id: str) -> dict[str, Any] | None:
        try:
            path = self._path(doc_id)
        except ValueError:
            return None
        if not path.exists():
            return None
        return self._opened(json.loads(path.read_text(encoding="utf-8")))

    def _opened(self, row: dict[str, Any]) -> dict[str, Any]:
        if row.get("encrypted"):
            row = dict(row)
            row["text"] = open_text(row)
            row["chunks"] = _chunks(str(row.get("text") or ""))
        return row

    def list_docs(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for path in self.root.glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(row, dict) and row.get("docId"):
                try:
                    rows.append(self._opened(row))
                except ValueError:
                    continue
        rows.sort(key=lambda item: str(item.get("updatedAt") or ""), reverse=True)
        return rows

    def can_read(
        self,
        row: dict[str, Any],
        *,
        principal: str | None,
        departments: list[str] | None = None,
    ) -> bool:
        vis = str(row.get("visibility") or "tenant")
        if vis == "tenant":
            return True
        if vis == "private":
            return bool(principal) and principal == row.get("owner")
        if vis == "department":
            return str(row.get("departmentId") or "") in set(departments or [])
        return False

    def visible(
        self,
        *,
        principal: str | None,
        departments: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        return [
            row
            for row in self.list_docs()
            if self.can_read(row, principal=principal, departments=departments)
        ]

    def search(
        self,
        query: str,
        *,
        principal: str | None,
        departments: list[str] | None = None,
        limit: int = 6,
        source: str | None = None,
        visibility: str | None = None,
        credentials: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        from .knowledge_embed import embed_text

        needle = _tokens(query)
        query_vector = _vector(query)
        provider_query = embed_text(query, workspace=self.workspace, credentials=credentials)
        hits: list[tuple[float, dict[str, Any]]] = []
        source_filter = str(source or "").strip().lower()
        visibility_filter = str(visibility or "").strip().lower()
        for row in self.visible(principal=principal, departments=departments):
            if source_filter and source_filter not in str(row.get("source") or "").lower():
                continue
            if visibility_filter and str(row.get("visibility") or "") != visibility_filter:
                continue
            hay_text = f"{row.get('title') or ''} {row.get('text') or ''}"
            chunks = row.get("chunks") or _chunks(str(row.get("text") or ""))
            best_chunk = ""
            best_chunk_score = -1.0
            for chunk in chunks or [str(row.get("text") or "")]:
                chunk_tokens = _tokens(chunk)
                chunk_score = float(len(needle & chunk_tokens)) + _cosine(query_vector, _vector(chunk))
                if chunk_score > best_chunk_score:
                    best_chunk_score = chunk_score
                    best_chunk = chunk
            if best_chunk:
                hay_text = f"{row.get('title') or ''} {best_chunk}"
            hay = _tokens(hay_text)
            keyword = len(needle & hay) if needle else 1
            provider_doc = row.get("providerVector") if isinstance(row.get("providerVector"), list) else None
            if provider_query and provider_doc and len(provider_query) == len(provider_doc):
                semantic = _cosine(provider_query, [float(item) for item in provider_doc])
                mode = "provider"
            else:
                semantic = _cosine(query_vector, _vector(hay_text) if best_chunk else (row.get("vector") or _vector(hay_text)))
                mode = "local-hash"
            if needle and keyword == 0 and semantic < 0.18:
                continue
            title_boost = 1.5 if needle and needle & _tokens(str(row.get("title") or "")) else 0.0
            phrase = " ".join(str(query or "").lower().split())
            phrase_boost = 1.2 if phrase and phrase in hay_text.lower() else 0.0
            if best_chunk_score > 0:
                phrase_boost += min(best_chunk_score, 2.0) * 0.15
            freshness = 0.0
            updated = str(row.get("updatedAt") or "")
            if updated:
                try:
                    when = datetime.fromisoformat(updated.replace("Z", "+00:00"))
                    age_days = max(0.0, (datetime.now(timezone.utc) - when).total_seconds() / 86400)
                    freshness = max(0.0, 0.4 - min(age_days, 40) / 100)
                except Exception:
                    freshness = 0.0
            score = keyword + semantic + title_boost + phrase_boost + freshness
            snippet_source = " ".join((best_chunk or str(row.get("text") or "")).split())
            rerank = score
            if phrase and phrase in snippet_source.lower():
                rerank += 1.5
            if needle and needle <= _tokens(best_chunk or hay_text):
                rerank += 0.8
            snippet = _snippet(snippet_source, needle)
            hits.append(
                (
                    rerank,
                    {
                        "docId": row.get("docId"),
                        "title": row.get("title"),
                        "visibility": row.get("visibility"),
                        "snippet": snippet,
                        "score": round(score, 3),
                        "rerankScore": round(rerank, 3),
                        "version": row.get("version") or 1,
                        "updatedAt": row.get("updatedAt"),
                        "source": row.get("source"),
                        "embeddingMode": mode,
                    },
                )
            )
        hits.sort(key=lambda item: item[0], reverse=True)
        return [item[1] for item in hits[: max(1, min(int(limit or 6), 20))]]

    def delete(self, doc_id: str) -> bool:
        row = self.get(doc_id)
        if not row:
            return False
        self._path(doc_id).unlink()
        return True
