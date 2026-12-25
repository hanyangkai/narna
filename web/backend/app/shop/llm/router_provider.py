"""Shop LLM provider that calls the shared NARNA model router."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from .base import LLMProvider, ReplyRequest, ReplyResult, chat_messages
from .http_providers import _parse_json, result_from_json


def _ensure_uap() -> None:
    src = Path(__file__).resolve().parents[5] / "src"
    if src.is_dir() and str(src) not in sys.path:
        sys.path.insert(0, str(src))


class RouterProvider(LLMProvider):
    name = "router"

    def _complete(self, messages: list[dict[str, str]], task: str = "reason") -> tuple[str, dict[str, Any]]:
        _ensure_uap()
        from uap.model_router import ModelRouter

        result = ModelRouter().complete(messages=messages, task=task, temperature=0.3, max_tokens=600)
        usage = result.usage or {}
        return result.content, {
            "provider": result.provider, "model": result.model, "tokensIn": int(usage.get("promptTokens") or 0),
            "tokensOut": int(usage.get("completionTokens") or 0), "cachedTokens": int(usage.get("cachedTokens") or 0),
            "ms": int(result.latency_ms or 0),
        }

    def generate_reply(self, req: ReplyRequest) -> ReplyResult:
        # The small model takes everyday questions only when the operator has chosen one.
        small = not req.hard and bool(os.environ.get("UAP_ROUTER_MODEL_CHEAP", "").strip())
        content, trace = self._complete(chat_messages(req), "cheap" if small else "reason")
        result = result_from_json(_parse_json(content))
        result.trace = trace
        return result

    def complete_json(self, system: str, prompt: str) -> dict[str, Any] | None:
        return _parse_json(self._complete([
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ])[0])
