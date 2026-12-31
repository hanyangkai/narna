"""Model Router — NGS-0028 LLM-agnostic task routing."""

from __future__ import annotations

import json
import logging
import random
import re
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable


TASK_ALIASES: dict[str, str] = {
    "analyze": "reason",
    "plan": "reason",
    "decide": "reason",
    "cheap": "cheap",
    "reason": "reason",
    "challenge": "challenge",
}

DEFAULT_MODELS: dict[str, dict[str, str]] = {
    "openrouter": {
        "cheap": "openai/gpt-4o-mini",
        "reason": "openai/gpt-4o-mini",
        "challenge": "openai/gpt-4o-mini",
    },
    "openai": {
        "cheap": "gpt-4o-mini",
        "reason": "gpt-4o-mini",
        "challenge": "gpt-4o-mini",
    },
    "ollama": {
        "cheap": "llama3.2",
        "reason": "llama3.2",
        "challenge": "llama3.2",
    },
    "gemini": {
        "cheap": "gemini-3.5-flash-lite",
        "reason": "gemini-3.5-flash-lite",
        "challenge": "gemini-3.5-flash-lite",
    },
    "anthropic": {
        "cheap": "claude-3-5-haiku-latest",
        "reason": "claude-3-5-haiku-latest",
        "challenge": "claude-3-5-haiku-latest",
    },
    "deepseek": {
        "cheap": "deepseek-chat",
        "reason": "deepseek-chat",
        "challenge": "deepseek-reasoner",
    },
    "qwen": {
        "cheap": "qwen-plus",
        "reason": "qwen-plus",
        "challenge": "qwen-max",
    },
    "mock": {
        "cheap": "mock-cheap",
        "reason": "mock-reason",
        "challenge": "mock-challenge",
    },
}

GEMINI_OPENAI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"


def infer_provider(api_key: str | None, provider: str | None) -> str:
    """Pick the provider that matches the key when the UI default is wrong.

    OpenRouter keys start with ``sk-or-``. A Gemini key (``AIza…``) or OpenAI key
    (``sk-…``) sent to OpenRouter returns HTTP 401. Anthropic keys start with
    ``sk-ant-`` and must not be treated as OpenAI keys.
    """
    key = (api_key or "").strip()
    prov = (provider or "").strip().lower() or "mock"
    if prov in {"ollama", "mock"}:
        return prov
    if key.startswith("sk-or-"):
        return "openrouter"
    if key.startswith("AIza"):
        return "gemini"
    if key.startswith("sk-ant-"):
        return "anthropic"
    if key.startswith("sk-") and not key.startswith("sk-or-"):
        if prov in {"anthropic", "deepseek", "qwen", "openai"}:
            return prov
        return "openai"
    return prov


def model_fits_provider(provider: str, model: str | None) -> bool:
    """False when a saved model id belongs to a different provider."""
    name = (model or "").strip()
    if not name:
        return True
    prov = (provider or "").strip().lower()
    if prov == "gemini":
        return name.startswith("gemini") or name.startswith("models/gemini")
    if prov == "openai":
        return "/" not in name and not name.startswith("gemini")
    if prov == "openrouter":
        return not name.startswith("gemini")
    return True


_PROVIDER_HOSTS = {
    "openrouter": "openrouter.ai",
    "openai": "api.openai.com",
    "gemini": "generativelanguage.googleapis.com",
    "anthropic": "api.anthropic.com",
    "deepseek": "api.deepseek.com",
    "qwen": "dashscope.aliyuncs.com",
}


PROVIDER_CAPABILITIES: dict[str, dict[str, Any]] = {
    "mock": {"contextChars": 24000, "tools": True, "thinking": False, "json": True},
    "openai": {"contextChars": 48000, "tools": True, "thinking": True, "json": True},
    "openrouter": {"contextChars": 48000, "tools": True, "thinking": True, "json": True},
    "anthropic": {"contextChars": 80000, "tools": True, "thinking": True, "json": False},
    "gemini": {"contextChars": 48000, "tools": True, "thinking": False, "json": True},
    "deepseek": {"contextChars": 32000, "tools": True, "thinking": True, "json": True},
    "qwen": {"contextChars": 32000, "tools": True, "thinking": False, "json": True},
    "ollama": {"contextChars": 16000, "tools": False, "thinking": False, "json": False},
}


def capabilities_for(provider: str, model: str = "") -> dict[str, Any]:
    caps = dict(PROVIDER_CAPABILITIES.get(str(provider or "").lower()) or PROVIDER_CAPABILITIES["mock"])
    name = str(model or "").lower()
    reasoning_model = any(token in name for token in ("o1", "o3", "o4", "reasoner", "gpt-5", "claude"))
    if str(provider or "").lower() == "anthropic":
        caps["thinking"] = True
    else:
        caps["thinking"] = bool(caps.get("thinking") and reasoning_model)
    caps["provider"] = str(provider or "mock")
    caps["model"] = model
    return caps


@dataclass
class RouterResult:
    content: str
    model: str
    provider: str
    task: str
    usage: dict[str, int]
    tool_calls: list[dict[str, Any]] | None = None
    latency_ms: int | None = None
    thinking_requested: bool = False
    thinking_applied: bool = False

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "content": self.content,
            "model": self.model,
            "provider": self.provider,
            "task": self.task,
            "usage": self.usage,
            "standard": "NGS-0028",
        }
        if self.tool_calls:
            out["toolCalls"] = self.tool_calls
        return out


def normalize_task(task: str | None) -> str:
    t = (task or "reason").strip().lower()
    return TASK_ALIASES.get(t, "reason")


def _cached_system(system: str) -> list[dict[str, Any]]:
    """Mark the tools and system prompt as reusable, so repeated turns read them at the cached price."""
    return [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]


def _anthropic_usage(raw: dict[str, Any]) -> dict[str, int]:
    """Anthropic reports cached input apart from input_tokens; promptTokens is all of it, as elsewhere."""
    cached = int(raw.get("cache_read_input_tokens") or 0)
    return {
        "promptTokens": int(raw.get("input_tokens") or 0) + cached + int(raw.get("cache_creation_input_tokens") or 0),
        "completionTokens": int(raw.get("output_tokens") or 0),
        "cachedTokens": cached,
    }


def _openai_usage(raw: dict[str, Any]) -> dict[str, int]:
    details = raw.get("prompt_tokens_details") if isinstance(raw.get("prompt_tokens_details"), dict) else {}
    return {
        "promptTokens": int(raw.get("prompt_tokens") or 0),
        "completionTokens": int(raw.get("completion_tokens") or 0),
        "cachedTokens": int(details.get("cached_tokens") or raw.get("prompt_cache_hit_tokens") or 0),
    }


def split_for_stream(text: str) -> list[str]:
    """Cut text into small pieces that join back to exactly the same text."""
    return re.findall(r"\s*\S+\s*", text) or ([text] if text else [])


def _add_call_part(partial: dict[int, dict[str, Any]], position: int, call: dict[str, Any]) -> None:
    """Collect one streamed fragment of a tool call."""
    function = call.get("function") if isinstance(call.get("function"), dict) else {}
    index = call.get("index")
    if not isinstance(index, int):
        # Some providers send whole calls without an index, one or more per chunk.
        index = len(partial) if function.get("name") else max(partial, default=position)
    row = partial.setdefault(index, {"id": None, "name": "", "arguments": "", "extra": None})
    row["extra"] = call.get("extra_content") or row["extra"]
    row["id"] = call.get("id") or row["id"]
    row["name"] = str(function.get("name") or "") or row["name"]
    row["arguments"] += str(function.get("arguments") or "")


def _finished_calls(partial: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for index in sorted(partial):
        row = partial[index]
        if not row["name"]:
            continue
        try:
            args = json.loads(row["arguments"] or "{}")
        except ValueError:
            args = {"_raw": row["arguments"]}
        calls.append({"tool": row["name"], "args": args if isinstance(args, dict) else {}, "id": row["id"], **({"extra": row["extra"]} if row["extra"] else {})})
    return calls


def tool_call_message(content: str | None, calls: list[dict[str, Any]]) -> dict[str, Any]:
    """The model's own turn, given back to it before the tool results.

    Gemini signs its calls and refuses the next request when the signature is gone.
    """
    return {
        "role": "assistant",
        "content": content,
        "tool_calls": [
            {
                "id": call.get("id") or f"call_{index}",
                "type": "function",
                "function": {"name": call.get("tool"), "arguments": json.dumps(call.get("args") or {})},
                **({"extra_content": call["extra"]} if call.get("extra") else {}),
            }
            for index, call in enumerate(calls)
        ],
    }


def _messages_for(provider: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Signatures go only to the provider that made them. A call that another model made has none, and Gemini accepts this word in its place."""
    out = []
    for message in messages:
        if message.get("tool_calls"):
            calls = [{key: value for key, value in call.items() if key != "extra_content"} for call in message["tool_calls"]]
            if provider == "gemini":
                signed = [call.get("extra_content") for call in message["tool_calls"]]
                calls[0]["extra_content"] = signed[0] or {"google": {"thought_signature": "skip_thought_signature_validator"}}
                for call, extra in zip(calls[1:], signed[1:], strict=True):
                    if extra:
                        call["extra_content"] = extra
            message = {**message, "tool_calls": calls}
        out.append(message)
    return out


def _anthropic_parts(parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Text and data: pictures, as Anthropic wants them."""
    out: list[dict[str, Any]] = []
    for part in parts:
        if part.get("type") == "image_url":
            head, _comma, data = str(part["image_url"]["url"]).partition(",")
            kind = head.removeprefix("data:").partition(";")[0]
            out.append({"type": "image", "source": {"type": "base64", "media_type": kind, "data": data}})
        else:
            out.append({"type": "text", "text": str(part.get("text") or "")})
    return out


class ModelHTTPError(RuntimeError):
    """A refusal from a provider. retry_after is in seconds, when the same provider says it answers again soon."""

    retry_after: float | None = None


def _http_error(error: urllib.error.HTTPError) -> ModelHTTPError:
    body = error.read().decode("utf-8", errors="replace")
    out = ModelHTTPError(f"router HTTP {error.code}: {body[:500]}")
    # A quota for the whole day also comes with a short wait, which is of no use.
    if error.code == 429 and "PerDay" not in body:
        told = re.search(r"retry in ([\d.]+)s", body, re.I) or re.search(r'"retryDelay":\s*"([\d.]+)s"', body)
        value = told[1] if told else str((error.headers or {}).get("Retry-After") or "")
        if re.fullmatch(r"\d+(\.\d+)?", value):
            out.retry_after = float(value)
    return out


def _read_within(resp: Any, seconds: float) -> bytes:
    """The whole answer, or a timeout. A provider that sends blanks while it works never trips the socket's own one."""
    read = getattr(resp, "read1", None)
    if read is None:
        return resp.read()
    started, parts = time.monotonic(), []
    while part := read(65536):
        parts.append(part)
        if time.monotonic() - started > seconds:
            raise TimeoutError("the model timed out")
    return b"".join(parts)


class ModelRouter:
    """Select and invoke a chat model for a cognitive task tag."""

    WRITE_WITHIN = 240.0  # Seconds for a streamed answer that has started.

    def __init__(
        self,
        *,
        provider: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        models: dict[str, str] | None = None,
    ) -> None:
        self.provider = (provider or os.environ.get("UAP_ROUTER_PROVIDER") or "mock").lower()
        self.api_key = api_key
        self.base_url = base_url
        self.models = models or {}
        self.fallback_providers: list[str] = []
        self.answer_within = 90.0  # Seconds until the first word, or until the whole answer when it is not streamed.
        self._align_provider_to_key()

    def _align_provider_to_key(self) -> None:
        key = (self.api_key or "").strip() or self._resolve_key()
        inferred = infer_provider(key, self.provider)
        if inferred != self.provider:
            self.provider = inferred
            # A mismatched base URL would keep sending the key to the wrong host.
            self.base_url = None
        elif self._base_url_conflicts():
            self.base_url = None

    def _base_url_conflicts(self) -> bool:
        base = (self.base_url or "").lower()
        if not base:
            return False
        for prov, host in _PROVIDER_HOSTS.items():
            if prov != self.provider and host in base:
                return True
        return False

    def _resolve_key(self) -> str:
        if self.api_key:
            return self.api_key
        if self.provider == "openrouter":
            return os.environ.get("UAP_OPENROUTER_API_KEY") or os.environ.get("OPENROUTER_API_KEY") or ""
        if self.provider == "openai":
            return os.environ.get("UAP_OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
        if self.provider == "gemini":
            return (
                os.environ.get("NANA_GEMINI_API_KEY")
                or os.environ.get("GEMINI_API_KEY")
                or os.environ.get("GOOGLE_API_KEY")
                or os.environ.get("UAP_GEMINI_API_KEY")
                or ""
            )
        if self.provider == "anthropic":
            return (
                os.environ.get("UAP_ANTHROPIC_API_KEY")
                or os.environ.get("ANTHROPIC_API_KEY")
                or ""
            )
        if self.provider == "deepseek":
            return os.environ.get("UAP_DEEPSEEK_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""
        if self.provider == "qwen":
            return os.environ.get("UAP_QWEN_API_KEY") or os.environ.get("DASHSCOPE_API_KEY") or ""
        return ""

    def _resolve_base(self) -> str:
        if self.base_url:
            return self.base_url.rstrip("/")
        if self.provider == "openrouter":
            return "https://openrouter.ai/api/v1"
        if self.provider == "openai":
            return "https://api.openai.com/v1"
        if self.provider == "ollama":
            return (
                os.environ.get("UAP_OLLAMA_BASE_URL") or "http://127.0.0.1:11434/v1"
            ).rstrip("/")
        if self.provider == "gemini":
            return GEMINI_OPENAI_BASE
        if self.provider == "anthropic":
            return "https://api.anthropic.com"
        if self.provider == "deepseek":
            return "https://api.deepseek.com/v1"
        if self.provider == "qwen":
            return "https://dashscope.aliyuncs.com/compatible-mode/v1"
        return ""

    def pick_model(self, task: str) -> str:
        tag = normalize_task(task)
        env_map = {
            "cheap": "UAP_ROUTER_MODEL_CHEAP",
            "reason": "UAP_ROUTER_MODEL_REASON",
            "challenge": "UAP_ROUTER_MODEL_CHALLENGE",
        }
        env_key = env_map.get(tag)
        if env_key and os.environ.get(env_key):
            return os.environ[env_key].strip()
        if tag in self.models and model_fits_provider(self.provider, self.models[tag]):
            return self.models[tag]
        defaults = DEFAULT_MODELS.get(self.provider) or DEFAULT_MODELS["mock"]
        return defaults.get(tag) or defaults["reason"]

    def capabilities(self, task: str = "reason") -> dict[str, Any]:
        return capabilities_for(self.provider, self.pick_model(task))

    def complete(
        self,
        *,
        messages: list[dict[str, Any]],
        task: str = "reason",
        temperature: float = 0.2,
        max_tokens: int = 2048,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        response_format: str | None = None,
        thinking: bool = False,
    ) -> RouterResult:
        tag = normalize_task(task)
        model = self.pick_model(tag)
        started = time.monotonic()
        if self.provider == "mock":
            result = self._mock_complete(messages=messages, model=model, task=tag, response_format=response_format)
            result.latency_ms = int((time.monotonic() - started) * 1000)
            result.thinking_requested = bool(thinking)
            result.thinking_applied = False
            return result
        from .reliability import provider_breaker

        breaker = provider_breaker()
        breaker.guard(self.provider)

        def _call() -> RouterResult:
            if self.provider == "anthropic":
                return self._anthropic_complete(
                    messages=messages,
                    model=model,
                    task=tag,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    tools=tools,
                    thinking=thinking,
                )
            return self._openai_compat_complete(
                messages=messages,
                model=model,
                task=tag,
                temperature=temperature,
                max_tokens=max_tokens,
                tools=tools,
                tool_choice=tool_choice,
                response_format=response_format,
                thinking=thinking,
            )

        try:
            try:
                result = _call()
            except RuntimeError as exc:
                text = str(exc).lower()
                if "http 5" not in text and "timed out" not in text and "timeout" not in text:
                    raise
                result = _call()
        except Exception as exc:
            # A full minute quota is not an outage: it must not close the provider for everyone.
            if getattr(exc, "retry_after", None) is None:
                breaker.failure(self.provider)
            fallback = self._fallback_complete(
                messages=messages,
                task=tag,
                temperature=temperature,
                max_tokens=max_tokens,
                tools=tools,
                tool_choice=tool_choice,
                response_format=response_format,
                thinking=thinking,
            )
            if fallback is None:
                raise
            fallback.latency_ms = int((time.monotonic() - started) * 1000)
            fallback.thinking_requested = bool(thinking)
            return fallback
        breaker.success(self.provider)
        result.latency_ms = int((time.monotonic() - started) * 1000)
        result.thinking_requested = bool(thinking)
        return result

    def _fallback_complete(self, **kwargs: Any) -> RouterResult | None:
        names = list(self.fallback_providers)
        names.extend(
            item.strip().lower()
            for item in (os.environ.get("UAP_FALLBACK_PROVIDERS") or "").split(",")
            if item.strip()
        )
        seen = {self.provider}
        for name in names:
            if name in seen:
                continue
            seen.add(name)
            candidate = ModelRouter(provider=name)
            if name != "mock" and name != "ollama" and not candidate._resolve_key():
                continue
            try:
                return candidate.complete(**kwargs)
            except Exception:
                continue
        return None

    def reason(self, prompt: str, **kwargs: Any) -> RouterResult:
        return self.complete(
            messages=[{"role": "user", "content": prompt}],
            task="reason",
            **kwargs,
        )

    def challenge(self, draft: str, question: str, **kwargs: Any) -> RouterResult:
        prompt = (
            "You are an adversarial challenger. Critique the draft answer. "
            "List risks, missing evidence, and a revised recommendation if needed.\n\n"
            f"Question:\n{question}\n\nDraft:\n{draft}"
        )
        return self.complete(
            messages=[{"role": "user", "content": prompt}],
            task="challenge",
            **kwargs,
        )

    def complete_mode(
        self,
        *,
        messages: list[dict[str, Any]],
        mode: str = "cheap",
        temperature: float = 0.2,
        max_tokens: int = 2048,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        response_format: str | None = None,
        thinking: bool = False,
    ) -> RouterResult:
        """Cheap (1 model) · quality (2-model merge) · critical (3 + critic)."""
        m = (mode or "cheap").strip().lower()
        started = time.monotonic()
        if m in {"cheap", "fast", "reason"}:
            return self.complete(
                messages=messages,
                task="reason" if m != "cheap" else "cheap",
                temperature=temperature,
                max_tokens=max_tokens,
                tools=tools,
                tool_choice=tool_choice,
                response_format=response_format,
                thinking=thinking,
            )

        # Quality: two drafts, then synthesize
        a = self.complete(
            messages=messages,
            task="reason",
            temperature=temperature,
            max_tokens=max_tokens,
            tools=tools if m == "quality" else None,
            tool_choice=tool_choice if m == "quality" else None,
            response_format=response_format,
            thinking=thinking,
        )
        if a.tool_calls:
            # A tool has to run first. A second draft without its result would be guesswork.
            return a
        b = self.complete(
            messages=messages,
            task="challenge" if m == "critical" else "reason",
            temperature=min(0.4, temperature + 0.1),
            max_tokens=max_tokens,
            tools=None,
            thinking=thinking,
        )
        drafts = [a, b]
        if m == "critical":
            c = self.complete(
                messages=messages,
                task="cheap",
                temperature=0.3,
                max_tokens=max_tokens,
            )
            drafts.append(c)

        user_question = ""
        for item in reversed(messages):
            if str(item.get("role") or "") == "user":
                user_question = str(item.get("content") or "")
                break
        marker = "User question:\n"
        if marker in user_question:
            user_question = user_question.split(marker, 1)[1]
        merge_prompt = (
            "Write the one best answer to the person's question, using the drafts below as material. "
            "Keep the language, form of address, and formatting of the drafts. Correct a mistake when another draft shows it. "
            "The person never sees the drafts: do not mention them, compare them, or describe your process.\n\n"
        )
        for i, d in enumerate(drafts, 1):
            merge_prompt += f"--- Draft {i} ({d.model}) ---\n{d.content}\n\n"
        merge_prompt += "Write the final answer now.\n\nUser question:\n" + user_question.strip()
        merged = self.complete(
            messages=[{"role": "user", "content": merge_prompt}],
            task="decide" if m == "critical" else "reason",
            temperature=0.2,
            max_tokens=max_tokens,
            response_format=response_format,
            thinking=thinking,
        )
        # Preserve first-pass tool_calls if any (quality path with tools)
        if a.tool_calls and not merged.tool_calls:
            merged.tool_calls = a.tool_calls
            if not (merged.content or "").strip() or merged.content.startswith("(tool"):
                merged.content = a.content
        models = "→".join(d.model for d in drafts) + f"→{merged.model}"
        return RouterResult(
            content=merged.content,
            model=models,
            provider=self.provider,
            task=m,
            usage={
                "promptTokens": sum(int((d.usage or {}).get("promptTokens") or 0) for d in drafts)
                + int((merged.usage or {}).get("promptTokens") or 0),
                "completionTokens": sum(
                    int((d.usage or {}).get("completionTokens") or 0) for d in drafts
                )
                + int((merged.usage or {}).get("completionTokens") or 0),
            },
            tool_calls=merged.tool_calls,
            latency_ms=int((time.monotonic() - started) * 1000),
            thinking_requested=bool(thinking),
            thinking_applied=bool(merged.thinking_applied or a.thinking_applied),
        )

    def _mock_complete(
        self,
        *,
        messages: list[dict[str, str]],
        model: str,
        task: str,
        response_format: str | None = None,
    ) -> RouterResult:
        last = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                last = str(m.get("content") or "")
                break
        question = last
        marker = "User question:\n"
        if marker in question:
            question = question.split(marker, 1)[1]
        elif question.lstrip().startswith("Prior Decision Memory:"):
            question = "the requested task"
        snippet = " ".join(question.strip().split())[:240]
        if str(response_format or "").strip().lower() == "json":
            content = json.dumps(
                {"answer": snippet or "ok", "mock": True, "valid": True},
                ensure_ascii=False,
            )
        elif task == "challenge":
            content = (
                "Chưa có mô hình trực tiếp. Cần thêm bằng chứng trước khi kết luận. "
                f"Việc đã nhận: {snippet}"
            )
        else:
            content = (
                "Chưa kết nối mô hình trực tiếp, nên đây là câu trả lời thử. "
                f"Việc đã nhận: {snippet}"
            )
        return RouterResult(
            content=content,
            model=model,
            provider="mock",
            task=task,
            usage={"promptTokens": max(1, len(last) // 4), "completionTokens": max(1, len(content) // 4)},
        )

    def stream_complete(
        self,
        *,
        messages: list[dict[str, Any]],
        task: str = "reason",
        temperature: float = 0.2,
        max_tokens: int = 2048,
        response_format: str | None = None,
        thinking: bool = False,
        tools: list[dict[str, Any]] | None = None,
        sink: dict[str, Any] | None = None,
    ):
        """Yield answer tokens. Tool calls, usage, and the model name go into sink, never into the text."""
        if self.provider == "mock" or (tools and self.provider == "anthropic"):
            result = self.complete(
                messages=messages,
                task=task,
                temperature=temperature,
                max_tokens=max_tokens,
                response_format=response_format,
                thinking=thinking,
                tools=tools,
            )
            if sink is not None:
                sink.update({"toolCalls": result.tool_calls or [], "usage": result.usage, "model": result.model})
            if not result.tool_calls:
                yield from split_for_stream(result.content or "")
            return
        if self.provider == "anthropic":
            yield from self._anthropic_stream(
                messages=messages,
                task=task,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return
        yield from self._openai_compat_stream(
            messages=messages,
            task=task,
            temperature=temperature,
            max_tokens=max_tokens,
            tools=tools,
            sink=sink,
        )

    def _anthropic_messages(self, messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
        system_parts: list[str] = []
        converted: list[dict[str, Any]] = []
        for message in messages:
            role = str(message.get("role") or "user")
            content = message.get("content")
            if role == "system":
                system_parts.append(str(content or ""))
                continue
            if role == "tool":
                converted.append(
                    {
                        "role": "user",
                        "content": f"Tool result:\n{content}",
                    }
                )
                continue
            if role not in {"user", "assistant"}:
                role = "user"
            converted.append({"role": role, "content": _anthropic_parts(content) if isinstance(content, list) else str(content or "")})
        if not converted:
            converted = [{"role": "user", "content": ""}]
        return "\n".join(part for part in system_parts if part), converted

    def _anthropic_complete(
        self,
        *,
        messages: list[dict[str, Any]],
        model: str,
        task: str,
        temperature: float,
        max_tokens: int,
        tools: list[dict[str, Any]] | None = None,
        thinking: bool = False,
    ) -> RouterResult:
        key = self._resolve_key()
        if not key:
            raise RuntimeError("anthropic API key not configured")
        system, converted = self._anthropic_messages(messages)
        applied = bool(thinking and capabilities_for("anthropic", model).get("thinking"))
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": max(max_tokens, 2048) if applied else max_tokens,
            "temperature": 1 if applied else temperature,
            "messages": converted,
        }
        if applied:
            body["thinking"] = {"type": "enabled", "budget_tokens": 1024}
        if system:
            body["system"] = _cached_system(system)
        if tools:
            body["tools"] = [
                {
                    "name": ((tool.get("function") or {}).get("name") if isinstance(tool, dict) else None)
                    or tool.get("name"),
                    "description": ((tool.get("function") or {}).get("description") if isinstance(tool, dict) else None)
                    or tool.get("description")
                    or "",
                    "input_schema": ((tool.get("function") or {}).get("parameters") if isinstance(tool, dict) else None)
                    or tool.get("parameters")
                    or {"type": "object", "properties": {}},
                }
                for tool in tools
            ]
        req = urllib.request.Request(
            f"{self._resolve_base()}/v1/messages",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "User-Agent": "narna-model-router/0.1",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.answer_within) as resp:
                data = json.loads(_read_within(resp, self.answer_within).decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise _http_error(e) from e
        content_parts: list[str] = []
        native_calls: list[dict[str, Any]] = []
        for block in data.get("content") or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                content_parts.append(str(block.get("text") or ""))
            if block.get("type") == "tool_use":
                native_calls.append(
                    {
                        "tool": str(block.get("name") or ""),
                        "args": block.get("input") if isinstance(block.get("input"), dict) else {},
                        "id": block.get("id"),
                    }
                )
        usage_raw = data.get("usage") or {}
        content = "".join(content_parts)
        return RouterResult(
            content=content or ("(tool call)" if native_calls else "(empty model response)"),
            model=str(data.get("model") or model),
            provider="anthropic",
            task=task,
            usage=_anthropic_usage(usage_raw),
            tool_calls=native_calls or None,
            thinking_requested=bool(thinking),
            thinking_applied=applied,
        )

    def _openai_compat_stream(
        self,
        *,
        messages: list[dict[str, Any]],
        task: str,
        temperature: float,
        max_tokens: int,
        tools: list[dict[str, Any]] | None = None,
        sink: dict[str, Any] | None = None,
    ):
        tag = normalize_task(task)
        model = self.pick_model(tag)
        base = self._resolve_base()
        key = self._resolve_key()
        if self.provider in {"openrouter", "openai", "gemini"} and not key:
            raise RuntimeError(f"{self.provider} API key not configured")
        body = {
            "model": model,
            "messages": _messages_for(self.provider, messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        if self.provider in {"openai", "gemini", "openrouter"}:
            body["stream_options"] = {"include_usage": True}
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "narna-model-router/0.1",
        }
        if key:
            headers["Authorization"] = f"Bearer {key}"
        if self.provider == "openrouter":
            headers["HTTP-Referer"] = os.environ.get("NARNA_PUBLIC_URL", "https://narna.org")
            headers["X-Title"] = "NARNA Agent"
        req = urllib.request.Request(
            f"{base}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        chunks: list[str] = []
        partial: dict[int, dict[str, Any]] = {}
        opened = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=self.answer_within) as resp:
                for raw in resp:
                    # Some providers send a sign of life for minutes and never an answer, so the socket never times out.
                    if time.monotonic() - opened > (self.WRITE_WITHIN if chunks else self.answer_within):
                        raise TimeoutError("the model timed out")
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        data = json.loads(payload)
                    except Exception:
                        continue
                    if sink is not None and data.get("usage"):
                        sink["usage"] = _openai_usage(data["usage"])
                    if sink is not None and data.get("model"):
                        sink["model"] = str(data["model"])
                    choices = data.get("choices") or []
                    if not choices:
                        continue
                    change = choices[0].get("delta") or {}
                    for position, call in enumerate(change.get("tool_calls") or []):
                        _add_call_part(partial, position, call)
                    delta = change.get("content") or ""
                    if delta:
                        chunks.append(str(delta))
                        yield str(delta)
        except urllib.error.HTTPError as e:
            raise _http_error(e) from e
        calls = _finished_calls(partial)
        if sink is not None:
            sink["toolCalls"] = calls

    def _anthropic_stream(
        self,
        *,
        messages: list[dict[str, Any]],
        task: str,
        temperature: float,
        max_tokens: int,
    ):
        tag = normalize_task(task)
        model = self.pick_model(tag)
        key = self._resolve_key()
        if not key:
            raise RuntimeError("anthropic API key not configured")
        system, converted = self._anthropic_messages(messages)
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": converted,
            "stream": True,
        }
        if system:
            body["system"] = _cached_system(system)
        req = urllib.request.Request(
            f"{self._resolve_base()}/v1/messages",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "User-Agent": "narna-model-router/0.1",
            },
            method="POST",
        )
        chunks: list[str] = []
        opened = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=self.answer_within) as resp:
                for raw in resp:
                    # Some providers send a sign of life for minutes and never an answer, so the socket never times out.
                    if time.monotonic() - opened > (self.WRITE_WITHIN if chunks else self.answer_within):
                        raise TimeoutError("the model timed out")
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    try:
                        data = json.loads(line[5:].strip())
                    except Exception:
                        continue
                    if data.get("type") == "content_block_delta":
                        delta = ((data.get("delta") or {}).get("text")) or ""
                        if delta:
                            chunks.append(str(delta))
                            yield str(delta)
        except urllib.error.HTTPError as e:
            raise _http_error(e) from e

    def _openai_compat_complete(
        self,
        *,
        messages: list[dict[str, Any]],
        model: str,
        task: str,
        temperature: float,
        max_tokens: int,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        response_format: str | None = None,
        thinking: bool = False,
    ) -> RouterResult:
        base = self._resolve_base()
        key = self._resolve_key()
        if self.provider in {"openrouter", "openai", "gemini"} and not key:
            raise RuntimeError(f"{self.provider} API key not configured")
        if not base:
            raise RuntimeError(f"unsupported provider: {self.provider}")

        body: dict[str, Any] = {
            "model": model,
            "messages": _messages_for(self.provider, messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = tool_choice or "auto"
        if str(response_format or "").strip().lower() == "json" and not tools:
            body["response_format"] = {"type": "json_object"}
        thinking_applied = bool(thinking and capabilities_for(self.provider, model).get("thinking"))
        if thinking_applied and self.provider in {"openai", "openrouter", "deepseek"}:
            body["reasoning_effort"] = "medium"
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "narna-model-router/0.1",
        }
        if key:
            headers["Authorization"] = f"Bearer {key}"
        if self.provider == "openrouter":
            headers["HTTP-Referer"] = os.environ.get("NARNA_PUBLIC_URL", "https://narna.org")
            headers["X-Title"] = "NARNA Agent"

        req = urllib.request.Request(
            f"{base}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.answer_within) as resp:
                data = json.loads(_read_within(resp, self.answer_within).decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise _http_error(e) from e

        choices = data.get("choices") or []
        content = ""
        native_calls: list[dict[str, Any]] = []
        if choices:
            msg = choices[0].get("message") or {}
            content = str(msg.get("content") or "")
            for tc in msg.get("tool_calls") or []:
                if not isinstance(tc, dict):
                    continue
                fn = tc.get("function") if isinstance(tc.get("function"), dict) else {}
                name = str(fn.get("name") or "")
                raw_args = fn.get("arguments") or "{}"
                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                except Exception:
                    args = {"_raw": str(raw_args)}
                if name:
                    native_calls.append(
                        {
                            "tool": name,
                            "args": args if isinstance(args, dict) else {},
                            "id": tc.get("id"),
                            **({"extra": tc["extra_content"]} if tc.get("extra_content") else {}),
                        }
                    )
        usage_raw = data.get("usage") or {}
        usage = _openai_usage(usage_raw)
        return RouterResult(
            content=content or ("(tool call)" if native_calls else "(empty model response)"),
            model=str(data.get("model") or model),
            provider=self.provider,
            task=task,
            usage=usage,
            tool_calls=native_calls or None,
            thinking_requested=bool(thinking),
            thinking_applied=thinking_applied,
        )


_BUSY = re.compile(r"router http (408|429|5\d\d)|timed out|timeout|urlopen error|connection reset|remote end closed", re.I)


def is_busy_error(exc: BaseException) -> bool:
    """True when the model may answer the same request a little later."""
    return isinstance(exc, (TimeoutError, ConnectionError)) or bool(_BUSY.search(str(exc)))


def model_error_text(exc: BaseException, message: str = "") -> str:
    """What a person sees when no model answered. The provider's raw reply stays in the log."""
    text = str(exc)
    if not is_busy_error(exc) and "router HTTP" not in text and "hosted free LLM" not in text:
        return text
    logging.getLogger("narna.model").warning("model call failed: %s", text[:500])
    vietnamese = bool(re.search(r"[ăâđêôơưàáảãạèéẻẽẹìíỉĩịòóỏõọùúủũụỳýỷỹỵấầẩẫậắằẳẵặếềểễệốồổỗộớờởỡợứừửữự]", message, re.I))
    if vietnamese:
        return "AI đang quá tải nên chưa trả lời được. Anh/chị thử lại sau ít phút."
    return "The AI model is busy and could not answer. Try again in a few minutes."


class FallbackRouter:
    """Try routers in order. Used for hosted free Ask: Gemini, then OpenRouter free.

    Free tiers limit requests per minute. When the first one says that it answers again in a few seconds, waiting is
    faster than the free fallback, which takes 30 seconds or more for a page. When every router is busy the round runs again.
    """

    RETRY_WAITS = (3.0, 9.0)
    WAIT_FOR_FIRST = 25.0
    GIVE_UP_AFTER = 75.0  # No new round after this many seconds: the person is better served by "try again".

    def __init__(self, routers: list[Any]) -> None:
        if not routers:
            raise ValueError("FallbackRouter needs at least one router")
        self.routers = routers
        self.provider = routers[0].provider
        self.hosted_free = True
        self.models = getattr(routers[0], "models", {}) or {}

    def complete(self, **kwargs: Any) -> RouterResult:
        return self._call("complete", **kwargs)

    def stream_complete(self, **kwargs: Any):
        last_error: Exception | None = None
        for router in self._rounds(lambda: last_error):
            stream = getattr(router, "stream_complete", None)
            yielded = False
            try:
                if stream is None:
                    result = router.complete(**kwargs)
                    if result.content:
                        yield result.content
                    self.provider = result.provider
                    return
                for token in stream(**kwargs):
                    yielded = True
                    yield token
                if yielded or (kwargs.get("sink") or {}).get("toolCalls"):
                    self.provider = getattr(router, "provider", self.provider)
                    return
            except Exception as exc:  # noqa: BLE001
                if yielded:
                    # Another model would start over and its text would pile onto this one.
                    raise
                last_error = exc
                continue
        if last_error:
            raise last_error

    def complete_mode(self, **kwargs: Any) -> RouterResult:
        return self._call("complete_mode", **kwargs)

    def challenge(self, draft: str, question: str, **kwargs: Any) -> RouterResult:
        return self._call("challenge", draft=draft, question=question, **kwargs)

    def reason(self, prompt: str, **kwargs: Any) -> RouterResult:
        return self._call("reason", prompt=prompt, **kwargs)

    def pick_model(self, task: str) -> str:
        return self.routers[0].pick_model(task)

    def capabilities(self, task: str = "reason") -> dict[str, Any]:
        router = self.routers[0]
        if hasattr(router, "capabilities"):
            return router.capabilities(task)
        return capabilities_for(getattr(router, "provider", "mock"), "")

    def _rounds(self, error: Callable[[], Exception | None]):
        """Yield each router, then the whole list again after a wait while the last error is a busy one."""
        started, waited = time.monotonic(), False
        for wait in (0.0, *self.RETRY_WAITS):
            if wait:
                last = error()
                if last is None or not is_busy_error(last) or time.monotonic() - started > self.GIVE_UP_AFTER:
                    return
                time.sleep(wait)
            for router in self.routers:
                before = error()
                yield router
                now = error()
                soon = getattr(now, "retry_after", None) if now is not before else None
                if router is self.routers[0] and not waited and soon is not None and soon <= self.WAIT_FOR_FIRST:
                    waited = True
                    time.sleep(soon + random.uniform(0.2, 1.5))  # Not everyone who waits comes back at the same moment.
                    yield router

    def _call(self, method: str, **kwargs: Any) -> RouterResult:
        last_error: Exception | None = None
        last_result: RouterResult | None = None
        # An empty answer with a busy router before it is worth another round. On its own it is not.
        for router in self._rounds(lambda: last_error):
            try:
                result = getattr(router, method)(**kwargs)
            except Exception as exc:  # noqa: BLE001 — free tiers fail over on quota/outage
                last_error = exc
                continue
            content = (result.content or "").strip()
            if content and content != "(empty model response)":
                self.provider = result.provider
                return result
            last_result = result
        if last_result is not None:
            self.provider = last_result.provider
            return last_result
        raise last_error or RuntimeError("hosted free LLM failed")


def default_router_from_env() -> ModelRouter:
    return ModelRouter()
