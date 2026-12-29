"""Hosted LLM providers (Gemini, OpenAI-compatible). Network only when NANA_SHOP_MODE=live."""

from __future__ import annotations

import json
import re
import time
from typing import Any

from .. import config
from ..http import Transport, transport_call, urllib_transport
from .base import (
    AgentTurn,
    LLMProvider,
    ReplyRequest,
    ReplyResult,
    ToolCall,
    chat_messages,
    customer_block,
)
from .routing import reply_cache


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


def _traced(provider: str, model: str, started: float, text: str, usage: dict[str, int]) -> ReplyResult:
    result = result_from_json(_parse_json(text))
    result.trace = {"provider": provider, "model": model, **usage, "ms": int((time.monotonic() - started) * 1000)}
    return result


def _usage(tokens_in: Any, tokens_out: Any, cached: Any) -> dict[str, int]:
    return {"tokensIn": int(tokens_in or 0), "tokensOut": int(tokens_out or 0), "cachedTokens": int(cached or 0)}


# gemini-2.5-* is closed to API keys created in late 2026; 3.5-flash-lite works on the free tier.
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_OPENROUTER_MODEL = "openrouter/free"
CLAUDE_MAX_TOKENS = 2000  # thinking counts toward this cap


def _gemini_decls(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    decls = []
    for spec in tools:
        fn = spec.get("function") if isinstance(spec, dict) else None
        if not isinstance(fn, dict) or not fn.get("name"):
            continue
        decls.append({
            "name": fn["name"],
            "description": fn.get("description") or "",
            "parameters": fn.get("parameters") or {"type": "object", "properties": {}},
        })
    return decls


def _openai_msgs_to_gemini(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """Split system text and map OpenAI-style chat (incl. tool turns) to Gemini contents."""
    system = ""
    contents: list[dict[str, Any]] = []
    for m in messages:
        role = m.get("role")
        if role == "system":
            system = str(m.get("content") or "")
            continue
        if role == "tool":
            contents.append({
                "role": "user",
                "parts": [{
                    "functionResponse": {
                        "name": m.get("name") or "",
                        "response": _parse_json(str(m.get("content") or "")) or {"result": m.get("content")},
                    },
                }],
            })
            continue
        if role == "assistant":
            parts: list[dict[str, Any]] = []
            if m.get("content"):
                parts.append({"text": str(m["content"])})
            for tc in m.get("tool_calls") or []:
                fn = tc.get("function") or {}
                args = fn.get("arguments")
                if isinstance(args, str):
                    args = _parse_json(args) or {}
                fc: dict[str, Any] = {
                    "name": fn.get("name") or tc.get("name") or "",
                    "args": args or {},
                }
                # Gemini 2.5/3 thinking: must echo thoughtSignature when sending functionResponse turns.
                sig = tc.get("thoughtSignature") or tc.get("thought_signature")
                part: dict[str, Any] = {"functionCall": fc}
                if sig:
                    part["thoughtSignature"] = sig
                parts.append(part)
            if parts:
                contents.append({"role": "model", "parts": parts})
            continue
        # user
        contents.append({"role": "user", "parts": [{"text": str(m.get("content") or "")}]})
    return system, contents


def _parse_tool_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        return _parse_json(raw) or {}
    return {}


class GeminiProvider(LLMProvider):
    name = "gemini"
    supports_tools = True

    def __init__(self, api_key: str, model: str = DEFAULT_GEMINI_MODEL, transport: Transport | None = None):
        self.api_key, self.model = api_key, model
        self._t = transport or urllib_transport

    def _generate(
        self, system: str, contents: list[dict[str, Any]], *, timeout_s: float | None = None,
    ) -> tuple[str, dict[str, int]]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        out = transport_call(self._t, "POST", url, {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3, "maxOutputTokens": 600},
        }, {"x-goog-api-key": self.api_key}, timeout=timeout_s)
        meta = out.get("usageMetadata") or {}
        usage = _usage(meta.get("promptTokenCount"), meta.get("candidatesTokenCount"), meta.get("cachedContentTokenCount"))
        try:
            return out["candidates"][0]["content"]["parts"][0]["text"], usage
        except (KeyError, IndexError, TypeError):
            return "", usage

    def generate_reply(self, req: ReplyRequest) -> ReplyResult:
        contents = [
            {"role": "user", "parts": [{"text": customer_block(m["text"])}]} if m["role"] == "customer"
            else {"role": "model", "parts": [{"text": m["text"]}]}
            for m in req.history
        ]
        contents.append({"role": "user", "parts": [{"text": customer_block(req.user_text)}]})
        started = time.monotonic()
        return _traced(self.name, self.model, started, *self._generate(req.system_prompt, contents))

    def generate_reply_within(self, req: ReplyRequest, *, timeout_s: float = 20.0) -> ReplyResult:
        """Pass timeout per call — never mutate the shared provider transport."""
        budget = max(0.01, float(timeout_s))
        deadline = time.monotonic() + budget
        contents = [
            {"role": "user", "parts": [{"text": customer_block(m["text"])}]} if m["role"] == "customer"
            else {"role": "model", "parts": [{"text": m["text"]}]}
            for m in req.history
        ]
        contents.append({"role": "user", "parts": [{"text": customer_block(req.user_text)}]})
        started = time.monotonic()
        res = _traced(self.name, self.model, started, *self._generate(req.system_prompt, contents, timeout_s=budget))
        if time.monotonic() > deadline:
            raise TimeoutError("gemini_reply_late")
        return res

    def complete_json(self, system: str, prompt: str) -> dict[str, Any] | None:
        return _parse_json(self._generate(system, [{"role": "user", "parts": [{"text": prompt}]}])[0])

    def generate_agent_turn(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], *, timeout_s: float = 8.0,
    ) -> AgentTurn:
        system, contents = _openai_msgs_to_gemini(messages)
        decls = _gemini_decls(tools)
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 800},
        }
        if decls:
            body["tools"] = [{"functionDeclarations": decls}]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        out = transport_call(self._t, "POST", url, body, {"x-goog-api-key": self.api_key}, timeout=timeout_s)
        meta = out.get("usageMetadata") or {}
        usage = {
            **_usage(meta.get("promptTokenCount"), meta.get("candidatesTokenCount"), meta.get("cachedContentTokenCount")),
            "model": self.model,
        }
        try:
            parts = out["candidates"][0]["content"]["parts"]
        except (KeyError, IndexError, TypeError):
            return AgentTurn(usage=usage)
        text_bits: list[str] = []
        calls: list[ToolCall] = []
        for i, part in enumerate(parts):
            if not isinstance(part, dict):
                continue
            if part.get("text"):
                text_bits.append(str(part["text"]))
            fc = part.get("functionCall")
            if isinstance(fc, dict) and fc.get("name"):
                sig = part.get("thoughtSignature") or fc.get("thoughtSignature")
                calls.append(ToolCall(
                    id=f"gemini-{i}-{fc['name']}",
                    name=str(fc["name"]),
                    arguments=_parse_tool_args(fc.get("args") or fc.get("arguments")),
                    thought_signature=str(sig) if sig else None,
                ))
        return AgentTurn(content="".join(text_bits).strip(), tool_calls=calls, usage=usage)


class OpenAICompatProvider(LLMProvider):
    """OpenAI, DeepSeek or any /chat/completions-compatible endpoint."""

    name = "openai"
    supports_tools = True

    def __init__(self, api_key: str, model: str, base_url: str = "https://api.openai.com/v1",
                 transport: Transport | None = None):
        self.api_key, self.model, self.base_url = api_key, model, base_url.rstrip("/")
        self._t = transport or urllib_transport

    def _chat(self, messages: list[dict[str, str]], *, timeout_s: float | None = None) -> tuple[str, dict[str, int]]:
        out = transport_call(self._t, "POST", f"{self.base_url}/chat/completions", {
            "model": self.model, "messages": messages, "temperature": 0.3,
            "response_format": {"type": "json_object"}, "max_tokens": 600,
        }, {"Authorization": f"Bearer {self.api_key}"}, timeout=timeout_s)
        raw = out.get("usage") or {}
        cached = (raw.get("prompt_tokens_details") or {}).get("cached_tokens") or raw.get("prompt_cache_hit_tokens")
        usage = _usage(raw.get("prompt_tokens"), raw.get("completion_tokens"), cached)
        try:
            return out["choices"][0]["message"]["content"], usage
        except (KeyError, IndexError, TypeError):
            return "", usage

    def generate_reply(self, req: ReplyRequest) -> ReplyResult:
        started = time.monotonic()
        return _traced(self.name, self.model, started, *self._chat(chat_messages(req)))

    def generate_reply_within(self, req: ReplyRequest, *, timeout_s: float = 20.0) -> ReplyResult:
        """Pass timeout per call — never mutate the shared provider transport."""
        budget = max(0.01, float(timeout_s))
        deadline = time.monotonic() + budget
        started = time.monotonic()
        res = _traced(self.name, self.model, started, *self._chat(chat_messages(req), timeout_s=budget))
        if time.monotonic() > deadline:
            raise TimeoutError("openai_reply_late")
        return res

    def complete_json(self, system: str, prompt: str) -> dict[str, Any] | None:
        return _parse_json(self._chat([{"role": "system", "content": system}, {"role": "user", "content": prompt}])[0])

    def generate_agent_turn(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], *, timeout_s: float = 8.0,
    ) -> AgentTurn:
        # Drop response_format so the model may emit tool_calls or plain text.
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.3,
            "max_tokens": 800,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        out = transport_call(
            self._t, "POST", f"{self.base_url}/chat/completions", payload,
            {"Authorization": f"Bearer {self.api_key}"}, timeout=timeout_s,
        )
        raw = out.get("usage") or {}
        cached = (raw.get("prompt_tokens_details") or {}).get("cached_tokens") or raw.get("prompt_cache_hit_tokens")
        usage = {**_usage(raw.get("prompt_tokens"), raw.get("completion_tokens"), cached), "model": self.model}
        try:
            msg = out["choices"][0]["message"]
        except (KeyError, IndexError, TypeError):
            return AgentTurn(usage=usage)
        calls: list[ToolCall] = []
        for i, tc in enumerate(msg.get("tool_calls") or []):
            fn = tc.get("function") or {}
            calls.append(ToolCall(
                id=str(tc.get("id") or f"call-{i}"),
                name=str(fn.get("name") or ""),
                arguments=_parse_tool_args(fn.get("arguments")),
            ))
        return AgentTurn(content=str(msg.get("content") or "").strip(), tool_calls=calls, usage=usage)


class ClaudeProvider(LLMProvider):
    """Claude Messages API. The system prompt is marked for caching; sampling settings are not accepted."""

    name = "claude"

    def __init__(self, api_key: str, model: str, transport: Transport | None = None):
        self.api_key, self.model = api_key, model
        self._t = transport or urllib_transport

    def _chat(self, messages: list[dict[str, str]], *, timeout_s: float | None = None) -> tuple[str, dict[str, int]]:
        turns = [m for m in messages[1:] if m["content"].strip()]
        while turns and turns[0]["role"] != "user":  # the conversation has to open with the customer
            turns.pop(0)
        out = transport_call(self._t, "POST", "https://api.anthropic.com/v1/messages", {
            "model": self.model, "max_tokens": CLAUDE_MAX_TOKENS, "output_config": {"effort": "low"},
            "system": [{"type": "text", "text": messages[0]["content"], "cache_control": {"type": "ephemeral"}}],
            "messages": turns,
        }, {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}, timeout=timeout_s)
        raw = out.get("usage") or {}
        cached = int(raw.get("cache_read_input_tokens") or 0)
        tokens_in = int(raw.get("input_tokens") or 0) + int(raw.get("cache_creation_input_tokens") or 0) + cached
        usage = _usage(tokens_in, raw.get("output_tokens"), cached)
        if out.get("stop_reason") != "end_turn":  # refused or cut off: let the backup model answer
            return "", usage
        return "".join(b.get("text") or "" for b in out.get("content") or [] if b.get("type") == "text"), usage

    def generate_reply(self, req: ReplyRequest) -> ReplyResult:
        started = time.monotonic()
        return _traced(self.name, self.model, started, *self._chat(chat_messages(req)))

    def generate_reply_within(self, req: ReplyRequest, *, timeout_s: float = 20.0) -> ReplyResult:
        """Pass timeout per call — never mutate the shared provider transport."""
        budget = max(0.01, float(timeout_s))
        deadline = time.monotonic() + budget
        started = time.monotonic()
        res = _traced(self.name, self.model, started, *self._chat(chat_messages(req), timeout_s=budget))
        if time.monotonic() > deadline:
            raise TimeoutError("claude_reply_late")
        return res

    def complete_json(self, system: str, prompt: str) -> dict[str, Any] | None:
        return _parse_json(self._chat([{"role": "system", "content": system}, {"role": "user", "content": prompt}])[0])


class FallbackProvider(LLMProvider):
    """Try providers in order; move on when one raises (quota 429, outage) or returns nothing usable.

    Free tiers (Gemini, OpenRouter :free) hit rate limits often, so a second free provider keeps replies flowing.
    """

    def __init__(self, providers: list[LLMProvider]):
        self.providers = providers
        self.name = "+".join(p.name for p in providers)
        self.supports_tools = any(getattr(p, "supports_tools", False) for p in providers)

    def generate_reply(self, req: ReplyRequest) -> ReplyResult:
        return self.generate_reply_within(req, timeout_s=20.0)

    def generate_reply_within(self, req: ReplyRequest, *, timeout_s: float = 20.0) -> ReplyResult:
        """Try providers sharing one wall-clock budget; pass remaining time into each child."""
        budget = max(0.01, float(timeout_s))
        deadline = time.monotonic() + budget
        last: ReplyResult | None = None
        err: Exception | None = None
        for p in self.providers:
            left = deadline - time.monotonic()
            if left <= 0.01:
                raise TimeoutError("fallback_reply_deadline")
            try:
                res = p.generate_reply_within(req, timeout_s=left)
            except Exception as e:  # noqa: BLE001
                err = e
                continue
            if time.monotonic() > deadline:
                err = TimeoutError("fallback_reply_late")
                continue
            if res.handoff_reason not in ("llm_unparseable", "llm_empty"):
                return res
            last = res
        if last is not None:
            return last
        raise err or RuntimeError("no LLM provider")

    def complete_json(self, system: str, prompt: str) -> dict[str, Any] | None:
        for p in self.providers:
            try:
                out = p.complete_json(system, prompt)
            except Exception:  # noqa: BLE001
                continue
            if out:
                return out
        return None

    def generate_agent_turn(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], *, timeout_s: float = 8.0,
    ) -> AgentTurn:
        """Share the step timeout across fallback providers; do not give each a full fresh budget."""
        budget = max(0.01, float(timeout_s))
        deadline = time.monotonic() + budget
        err: Exception | None = None
        for p in self.providers:
            left = deadline - time.monotonic()
            if left <= 0.01:
                raise TimeoutError("fallback_agent_deadline")
            if not getattr(p, "supports_tools", False):
                continue
            try:
                turn = p.generate_agent_turn(messages, tools, timeout_s=left)
            except Exception as e:  # noqa: BLE001
                err = e
                continue
            if time.monotonic() > deadline:
                err = TimeoutError("fallback_agent_late")
                continue
            return turn
        raise err or NotImplementedError("no tool-capable provider")


class RoutedProvider(LLMProvider):
    """Everyday questions on the small model; hard ones on the larger, with the small one as its backup."""

    def __init__(self, small: LLMProvider, large: LLMProvider):
        self.small, self.large = small, FallbackProvider([large, small])
        self.name = small.name
        self.supports_tools = bool(getattr(small, "supports_tools", False))

    def generate_reply(self, req: ReplyRequest) -> ReplyResult:
        return (self.large if req.hard else self.small).generate_reply(req)

    def generate_reply_within(self, req: ReplyRequest, *, timeout_s: float = 20.0) -> ReplyResult:
        target = self.large if req.hard else self.small
        return target.generate_reply_within(req, timeout_s=timeout_s)

    def complete_json(self, system: str, prompt: str) -> dict[str, Any] | None:
        return self.small.complete_json(system, prompt)

    def generate_agent_turn(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], *, timeout_s: float = 8.0,
    ) -> AgentTurn:
        return self.small.generate_agent_turn(messages, tools, timeout_s=timeout_s)


_provider: LLMProvider | None = None


def _openrouter(model: str = "") -> LLMProvider:
    p = OpenAICompatProvider(
        config.env("NANA_OPENROUTER_API_KEY"),
        model or config.env("NANA_OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL),
        "https://openrouter.ai/api/v1",
    )
    p.name = "openrouter"
    return p


def gemini_api_key() -> str:
    """Same env aliases as Ask hosted-free so one Gemini key powers /ask and /shop."""
    return (
        config.env("NANA_GEMINI_API_KEY")
        or config.env("GEMINI_API_KEY")
        or config.env("GOOGLE_API_KEY")
        or config.env("UAP_GEMINI_API_KEY")
    )


def _is_claude(model: str) -> bool:
    return model.startswith("claude-")


def claude_for_hard_questions() -> ClaudeProvider | None:
    """Claude next to any everyday provider. Needs both its key and its model name, so a key alone turns nothing on."""
    key, model = config.env("NANA_ANTHROPIC_API_KEY"), config.env("NANA_SHOP_LLM_MODEL_HARD")
    return ClaudeProvider(key, model) if key and _is_claude(model) else None


def _primary() -> LLMProvider | None:
    small = _single()
    large_model = config.env("NANA_SHOP_LLM_MODEL_HARD")
    if small is None or not large_model or _is_claude(large_model) or large_model == getattr(small, "model", ""):
        return small
    return RoutedProvider(small, _single(large_model))  # type: ignore[arg-type]


def _single(model: str = "") -> LLMProvider | None:
    kind = config.env("NANA_SHOP_LLM_PROVIDER", "gemini").lower()
    gemini_key = gemini_api_key()
    if kind == "gemini" and gemini_key:
        return GeminiProvider(gemini_key, model or config.env("NANA_SHOP_LLM_MODEL", DEFAULT_GEMINI_MODEL))
    if kind in ("openai", "deepseek") and config.env("NANA_OPENAI_API_KEY"):
        return OpenAICompatProvider(
            config.env("NANA_OPENAI_API_KEY"),
            model or config.env("NANA_SHOP_LLM_MODEL", "gpt-4o-mini"),
            config.env("NANA_OPENAI_BASE_URL", "https://api.openai.com/v1"),
        )
    if kind == "openrouter" and config.env("NANA_OPENROUTER_API_KEY"):
        return _openrouter(model or config.env("NANA_SHOP_LLM_MODEL"))
    # Auto-detect Gemini even when NANA_SHOP_LLM_PROVIDER is unset/mis-set but a key exists.
    if gemini_key and kind in {"", "gemini", "auto"}:
        return GeminiProvider(gemini_key, model or config.env("NANA_SHOP_LLM_MODEL", DEFAULT_GEMINI_MODEL))
    return None


def build_provider() -> LLMProvider:
    """Primary provider, plus OpenRouter as fallback when NANA_OPENROUTER_API_KEY is set.

    When the shared Ask router is configured for a live provider, Shop uses that same
    router. Mock mode keeps the shop mock, because shop replies need structured JSON.
    In live mode, a Gemini free key is used when no other shop provider is configured.
    """
    from .mock import MockProvider

    if not config.is_live():
        return MockProvider()
    everyday, large = _everyday(), claude_for_hard_questions()
    return RoutedProvider(everyday, large) if large else everyday


def _everyday() -> LLMProvider:
    import os

    from .mock import MockProvider

    router = (os.environ.get("UAP_ROUTER_PROVIDER") or "mock").lower()
    if router not in ("", "mock"):
        from .router_provider import RouterProvider

        return RouterProvider()
    chain = [p for p in [_primary()] if p]
    if not chain and gemini_api_key():
        chain.append(
            GeminiProvider(gemini_api_key(), config.env("NANA_SHOP_LLM_MODEL", DEFAULT_GEMINI_MODEL))
        )
    if config.env("NANA_OPENROUTER_API_KEY") and not (chain and chain[0].name == "openrouter"):
        chain.append(_openrouter())
    if not chain:
        return MockProvider()
    return chain[0] if len(chain) == 1 else FallbackProvider(chain)


def get_provider() -> LLMProvider:
    global _provider
    if _provider is None:
        _provider = build_provider()
    return _provider


def set_provider(p: LLMProvider | None) -> None:
    global _provider
    _provider = p
    reply_cache.clear()
