"""Hosted LLM providers (Gemini, OpenAI-compatible). Network only when NANA_SHOP_MODE=live."""

from __future__ import annotations

import json
import re
from typing import Any

from .. import config
from ..http import Transport, urllib_transport
from .base import LLMProvider, ReplyRequest, ReplyResult


def _parse_json(text: str) -> dict[str, Any] | None:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            return None
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
    return data if isinstance(data, dict) else None


def result_from_json(data: dict[str, Any] | None) -> ReplyResult:
    """Malformed model output is treated as a handoff, never as a guess."""
    if not data:
        return ReplyResult(intent="handoff", handoff=True, handoff_reason="llm_unparseable")
    order = data.get("order")
    if isinstance(order, dict):
        items = []
        for it in order.get("items") or []:
            if isinstance(it, dict) and it.get("name"):
                try:
                    qty = max(1, int(it.get("qty") or 1))
                except (TypeError, ValueError):
                    qty = 1
                items.append({"name": str(it["name"]), "qty": qty})
        order = {**{k: str(order.get(k) or "") for k in ("customer_name", "phone", "address", "notes")}, "items": items}
    else:
        order = None
    handoff = bool(data.get("handoff"))
    return ReplyResult(
        reply_text=str(data.get("reply_text") or ""),
        intent=str(data.get("intent") or "other"),
        handoff=handoff or not data.get("reply_text"),
        handoff_reason=str(data.get("handoff_reason") or ("llm_empty" if not data.get("reply_text") else "")),
        order=order,
    )


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash-lite", transport: Transport | None = None):
        self.api_key, self.model = api_key, model
        self._t = transport or urllib_transport

    def _generate(self, system: str, contents: list[dict[str, Any]]) -> str:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        out = self._t("POST", url, {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3, "maxOutputTokens": 600},
        }, {"x-goog-api-key": self.api_key})
        try:
            return out["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError):
            return ""

    def generate_reply(self, req: ReplyRequest) -> ReplyResult:
        contents = [
            {"role": "user" if m["role"] == "customer" else "model", "parts": [{"text": m["text"]}]}
            for m in req.history
        ]
        contents.append({"role": "user", "parts": [{"text": req.user_text}]})
        return result_from_json(_parse_json(self._generate(req.system_prompt, contents)))

    def complete_json(self, system: str, prompt: str) -> dict[str, Any] | None:
        return _parse_json(self._generate(system, [{"role": "user", "parts": [{"text": prompt}]}]))


class OpenAICompatProvider(LLMProvider):
    """OpenAI, DeepSeek or any /chat/completions-compatible endpoint."""

    name = "openai"

    def __init__(self, api_key: str, model: str, base_url: str = "https://api.openai.com/v1",
                 transport: Transport | None = None):
        self.api_key, self.model, self.base_url = api_key, model, base_url.rstrip("/")
        self._t = transport or urllib_transport

    def _chat(self, messages: list[dict[str, str]]) -> str:
        out = self._t("POST", f"{self.base_url}/chat/completions", {
            "model": self.model, "messages": messages, "temperature": 0.3,
            "response_format": {"type": "json_object"}, "max_tokens": 600,
        }, {"Authorization": f"Bearer {self.api_key}"})
        try:
            return out["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            return ""

    def generate_reply(self, req: ReplyRequest) -> ReplyResult:
        msgs = [{"role": "system", "content": req.system_prompt}]
        msgs += [{"role": "user" if m["role"] == "customer" else "assistant", "content": m["text"]} for m in req.history]
        msgs.append({"role": "user", "content": req.user_text})
        return result_from_json(_parse_json(self._chat(msgs)))

    def complete_json(self, system: str, prompt: str) -> dict[str, Any] | None:
        return _parse_json(self._chat([{"role": "system", "content": system}, {"role": "user", "content": prompt}]))


_provider: LLMProvider | None = None


def build_provider() -> LLMProvider:
    from .mock import MockProvider

    if not config.is_live():
        return MockProvider()
    kind = config.env("NANA_SHOP_LLM_PROVIDER", "gemini").lower()
    if kind == "gemini" and config.env("NANA_GEMINI_API_KEY"):
        return GeminiProvider(config.env("NANA_GEMINI_API_KEY"), config.env("NANA_SHOP_LLM_MODEL", "gemini-2.5-flash-lite"))
    if kind in ("openai", "deepseek") and config.env("NANA_OPENAI_API_KEY"):
        return OpenAICompatProvider(
            config.env("NANA_OPENAI_API_KEY"),
            config.env("NANA_SHOP_LLM_MODEL", "gpt-4o-mini"),
            config.env("NANA_OPENAI_BASE_URL", "https://api.openai.com/v1"),
        )
    return MockProvider()


def get_provider() -> LLMProvider:
    global _provider
    if _provider is None:
        _provider = build_provider()
    return _provider


def set_provider(p: LLMProvider | None) -> None:
    global _provider
    _provider = p
