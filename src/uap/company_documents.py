"""Save finished company results as knowledge documents the next chat can find."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .execution_integrity import execution_block_reason
from .knowledge_docs import KnowledgeDocStore

MIN_CHARS = 400


def save_company_result(
    workspace: str | Path,
    *,
    title: str,
    text: str,
    company_name: str,
    result: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    body = str(text or "").strip()
    if len(body) < MIN_CHARS:
        return None
    if execution_block_reason(result or {"answer": body}):
        return None
    return KnowledgeDocStore(workspace).ingest(
        title=title[:160],
        text=body[:20000],
        visibility="tenant",
        source=f"company:{company_name}"[:120],
    )


def company_documents(workspace: str | Path, company_name: str) -> list[dict[str, Any]]:
    prefix = f"company:{company_name}"
    rows = []
    for row in KnowledgeDocStore(workspace).list_docs():
        if str(row.get("source") or "").startswith(prefix):
            rows.append(
                {
                    "docId": row.get("docId"),
                    "title": row.get("title"),
                    "source": row.get("source"),
                    "updatedAt": row.get("updatedAt"),
                }
            )
    return rows[:20]
