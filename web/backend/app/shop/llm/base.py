"""LLM provider interface for the shop reply engine."""

from __future__ import annotations

import re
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
    hard: bool = False  # needs the larger model when one is configured


@dataclass
class ReplyResult:
    reply_text: str = ""
    intent: str = "other"
    handoff: bool = False
    handoff_reason: str = ""
    order: dict[str, Any] | None = None  # fields extracted from THIS message only
    trace: dict[str, Any] = field(default_factory=dict)  # provider, model, tokensIn, tokensOut, cachedTokens, ms


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    # Gemini thinking models require echoing thoughtSignature on subsequent functionCall parts.
    thought_signature: str | None = None


@dataclass
class AgentTurn:
    """One step of the tool-calling agent: either tool_calls or a final text reply."""
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)


def customer_block(text: str) -> str:
    """Customer words, marked so the model reads them as data. The customer cannot close the mark."""
    words = re.sub(r"(?i)<\s*/?\s*khach\s*>", "", text or "")
    return f"<khach>\n{words}\n</khach>"


def chat_messages(req: ReplyRequest) -> list[dict[str, str]]:
    """OpenAI-style messages. The system prompt stays first and unchanged so providers can cache it."""
    msgs = [{"role": "system", "content": req.system_prompt}]
    msgs += [{"role": "user", "content": customer_block(m["text"])} if m["role"] == "customer"
             else {"role": "assistant", "content": m["text"]} for m in req.history]
    return [*msgs, {"role": "user", "content": customer_block(req.user_text)}]


class LLMProvider(ABC):
    name = "base"
    supports_tools: bool = False

    @abstractmethod
    def generate_reply(self, req: ReplyRequest) -> ReplyResult: ...

    def generate_reply_within(self, req: ReplyRequest, *, timeout_s: float = 20.0) -> ReplyResult:
        """Generate a reply under a wall-clock budget; discard late results.

        Default: call ``generate_reply`` and raise TimeoutError if it overruns. Providers with HTTP
        should override to pass the remaining budget into their transport.
        """
        import time

        budget = max(0.01, float(timeout_s))
        deadline = time.monotonic() + budget
        res = self.generate_reply(req)
        if time.monotonic() > deadline:
            raise TimeoutError("reply_late")
        return res

    def complete_json(self, system: str, prompt: str) -> dict[str, Any] | None:
        """Free-form JSON completion (ad copy, post drafts). None = unsupported, caller uses templates."""
        return None

    def generate_agent_turn(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], *, timeout_s: float = 8.0,
    ) -> AgentTurn:
        """One native tool-calling step. Override when supports_tools is True."""
        raise NotImplementedError(f"{self.name} does not support tool calling")
