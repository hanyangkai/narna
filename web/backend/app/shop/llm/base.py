"""LLM provider interface for the shop reply engine."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ReplyRequest:
    system_prompt: str
    history: list[dict[str, str]]  # [{"role": "customer"|"bot"|"owner", "text": ...}] oldest first
    user_text: str
    knowledge: dict[str, Any]
    order_draft: dict[str, Any] = field(default_factory=dict)


@dataclass
class ReplyResult:
    reply_text: str = ""
    intent: str = "other"
    handoff: bool = False
    handoff_reason: str = ""
    order: dict[str, Any] | None = None  # fields extracted from THIS message only


class LLMProvider(ABC):
    name = "base"

    @abstractmethod
    def generate_reply(self, req: ReplyRequest) -> ReplyResult: ...

    def complete_json(self, system: str, prompt: str) -> dict[str, Any] | None:
        """Free-form JSON completion (ad copy, post drafts). None = unsupported, caller uses templates."""
        return None
