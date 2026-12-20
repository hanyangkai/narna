"""Optional provider embeddings for knowledge search.

Without a configured embedding endpoint or provider key, callers keep the local
hashed vector. A successful provider call is recorded as embeddingMode=provider.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def _workspace_key(workspace: Path) -> tuple[str, str]:
    for path in (workspace / "config.json", workspace / ".uap" / "narna-config.json"):
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        provider = str(data.get("provider") or "").strip().lower()
        key = str(data.get("apiKey") or "").strip()
        if provider and key:
            return provider, key
    return "", ""


def embedding_target(workspace: str | Path | None = None, credentials: dict[str, Any] | None = None) -> dict[str, str] | None:
    override = (os.environ.get("UAP_EMBEDDING_URL") or "").strip()
    override_key = (os.environ.get("UAP_EMBEDDING_KEY") or "").strip()
    if override:
        return {"kind": "override", "url": override, "key": override_key}
    creds = credentials or {}
    provider = str(creds.get("provider") or "").strip().lower()
    key = str(creds.get("apiKey") or "").strip()
    if not key and workspace is not None:
        provider, key = _workspace_key(Path(workspace))
    if not key:
        if (os.environ.get("UAP_OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip():
            provider, key = "openai", (os.environ.get("UAP_OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()
        elif (os.environ.get("NANA_GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY") or os.environ.get("UAP_GEMINI_API_KEY") or "").strip():
            provider = "gemini"
            key = (
                os.environ.get("NANA_GEMINI_API_KEY")
                or os.environ.get("GEMINI_API_KEY")
                or os.environ.get("UAP_GEMINI_API_KEY")
                or ""
            ).strip()
    if provider == "openai" and key:
        return {"kind": "openai", "url": "https://api.openai.com/v1/embeddings", "key": key}
    if provider == "gemini" and key:
        return {
            "kind": "gemini",
            "url": "https://generativelanguage.googleapis.com/v1beta/models/text-embedding-004:embedContent",
            "key": key,
        }
    return None


def embed_text(
    text: str,
    *,
    workspace: str | Path | None = None,
    credentials: dict[str, Any] | None = None,
) -> list[float] | None:
    target = embedding_target(workspace, credentials)
    if not target:
        return None
    body: dict[str, Any]
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    url = target["url"]
    if target["kind"] == "gemini":
        url = f"{url}?key={target['key']}"
        body = {"content": {"parts": [{"text": str(text or "")[:8000]}]}}
    elif target["kind"] == "openai":
        headers["Authorization"] = f"Bearer {target['key']}"
        body = {"model": "text-embedding-3-small", "input": str(text or "")[:8000]}
    else:
        if target.get("key"):
            headers["Authorization"] = f"Bearer {target['key']}"
        body = {"input": str(text or "")[:8000]}
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError):
        return None
    vector = _vector_from_payload(payload)
    return vector


def _vector_from_payload(payload: Any) -> list[float] | None:
    if not isinstance(payload, dict):
        return None
    raw = payload.get("embedding")
    if raw is None and isinstance(payload.get("data"), list) and payload["data"]:
        first = payload["data"][0]
        if isinstance(first, dict):
            raw = first.get("embedding")
    if raw is None and isinstance(payload.get("embedding"), dict):
        raw = payload["embedding"].get("values")
    embedding = payload.get("embedding")
    if raw is None and isinstance(embedding, dict):
        raw = embedding.get("values")
    if not isinstance(raw, list) or not raw:
        return None
    try:
        return [float(item) for item in raw]
    except (TypeError, ValueError):
        return None
