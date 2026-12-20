"""Shop LLM provider that calls the shared NARNA model router."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from .base import LLMProvider, ReplyRequest, ReplyResult
from .http_providers import _parse_json, result_from_json


def _ensure_uap() -> None:
    src = Path(__file__).resolve().parents[5] / "src"
    if src.is_dir() and str(src) not in sys.path:
        sys.path.insert(0, str(src))


class RouterProvider(LLMProvider):
    name = "router"

    def _complete(self, messages: list[dict[str, str]]) -> str:
        _ensure_uap()
        from uap.model_router import ModelRouter

        result = ModelRouter().complete(messages=messages, task="reason", temperature=0.3, max_tokens=600)
        return result.content

    def generate_reply(self, req: ReplyRequest) -> ReplyResult:
        messages = [{"role": "system", "content": req.system_prompt}]
        messages += [{"role": "user" if m["role"] == "customer" else "assistant", "content": m["text"]}
                     for m in req.history]
        messages.append({"role": "user", "content": req.user_text})
        return result_from_json(_parse_json(self._complete(messages)))

    def complete_json(self, system: str, prompt: str) -> dict[str, Any] | None:
        return _parse_json(self._complete([
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]))
