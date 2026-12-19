"""Model Router — NGS-0028 LLM-agnostic task routing."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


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
    (``sk-…``) sent to OpenRouter returns HTTP 401.
    """
    key = (api_key or "").strip()
    prov = (provider or "").strip().lower() or "mock"
    if prov in {"ollama", "mock"}:
        return prov
    if key.startswith("sk-or-"):
        return "openrouter"
    if key.startswith("AIza"):
        return "gemini"
    if key.startswith("sk-") and not key.startswith("sk-or-"):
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
}


@dataclass
class RouterResult:
    content: str
    model: str
    provider: str
    task: str
    usage: dict[str, int]
    tool_calls: list[dict[str, Any]] | None = None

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


class ModelRouter:
    """Select and invoke a chat model for a cognitive task tag."""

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
        self._align_provider_to_key()

    def _align_provider_to_key(self) -> None:
        key = (self.api_key or "").strip() or self._env_key_for(self.provider)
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

    def _env_key_for(self, provider: str) -> str:
        if provider == "openrouter":
            return os.environ.get("UAP_OPENROUTER_API_KEY") or os.environ.get("OPENROUTER_API_KEY") or ""
        if provider == "openai":
            return os.environ.get("UAP_OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
        if provider == "gemini":
            return (
                os.environ.get("NANA_GEMINI_API_KEY")
                or os.environ.get("GEMINI_API_KEY")
                or os.environ.get("UAP_GEMINI_API_KEY")
                or ""
            )
        return ""

    def _resolve_key(self) -> str:
        if self.api_key:
            return self.api_key
        return self._env_key_for(self.provider)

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

    def complete(
        self,
        *,
        messages: list[dict[str, Any]],
        task: str = "reason",
        temperature: float = 0.2,
        max_tokens: int = 1024,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> RouterResult:
        tag = normalize_task(task)
        model = self.pick_model(tag)
        if self.provider == "mock":
            return self._mock_complete(messages=messages, model=model, task=tag)
        return self._openai_compat_complete(
            messages=messages,
            model=model,
            task=tag,
            temperature=temperature,
            max_tokens=max_tokens,
            tools=tools,
            tool_choice=tool_choice,
        )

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
        max_tokens: int = 1024,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> RouterResult:
        """Cheap (1 model) · quality (2-model merge) · critical (3 + critic)."""
        m = (mode or "cheap").strip().lower()
        if m in {"cheap", "fast", "reason"}:
            return self.complete(
                messages=messages,
                task="reason" if m != "cheap" else "cheap",
                temperature=temperature,
                max_tokens=max_tokens,
                tools=tools,
                tool_choice=tool_choice,
            )

        # Quality: two drafts, then synthesize
        a = self.complete(
            messages=messages,
            task="reason",
            temperature=temperature,
            max_tokens=max_tokens,
            tools=tools if m == "quality" else None,
            tool_choice=tool_choice if m == "quality" else None,
        )
        b = self.complete(
            messages=messages,
            task="challenge" if m == "critical" else "reason",
            temperature=min(0.4, temperature + 0.1),
            max_tokens=max_tokens,
            tools=None,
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

        merge_prompt = (
            "You are a decision synthesizer. Merge the following draft answers into one "
            "careful recommendation. Note agreements, disagreements, and missing evidence.\n\n"
        )
        for i, d in enumerate(drafts, 1):
            merge_prompt += f"--- Draft {i} ({d.model}) ---\n{d.content}\n\n"
        merge_prompt += "Produce the final recommendation now."
        merged = self.complete(
            messages=[{"role": "user", "content": merge_prompt}],
            task="decide" if m == "critical" else "reason",
            temperature=0.2,
            max_tokens=max_tokens,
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
        )

    def _mock_complete(
        self,
        *,
        messages: list[dict[str, str]],
        model: str,
        task: str,
    ) -> RouterResult:
        last = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                last = str(m.get("content") or "")
                break
        snippet = last.strip().replace("\n", " ")[:240]
        if task == "challenge":
            content = (
                f"[mock-challenge] Risks: incomplete evidence. "
                f"Recommendation: gather more context before acting. Re: {snippet}"
            )
        else:
            content = (
                f"[mock-{task}] Based on available context, here is a careful recommendation: "
                f"proceed only with explicit human review. Question summary: {snippet}"
            )
        return RouterResult(
            content=content,
            model=model,
            provider="mock",
            task=task,
            usage={"promptTokens": max(1, len(last) // 4), "completionTokens": max(1, len(content) // 4)},
        )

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
    ) -> RouterResult:
        base = self._resolve_base()
        key = self._resolve_key()
        if self.provider in {"openrouter", "openai", "gemini"} and not key:
            raise RuntimeError(f"{self.provider} API key not configured")
        if not base:
            raise RuntimeError(f"unsupported provider: {self.provider}")

        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = tool_choice or "auto"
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
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:500]
            if e.code == 401 and self.provider == "openrouter" and key and not key.startswith("sk-or-"):
                raise RuntimeError(
                    "OpenRouter rejected this key because it is not an OpenRouter key. "
                    "OpenRouter keys start with sk-or-. Use a Gemini key with provider Gemini, "
                    "or an OpenAI key with provider OpenAI."
                ) from e
            raise RuntimeError(f"router HTTP {e.code}: {detail}") from e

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
                        }
                    )
        usage_raw = data.get("usage") or {}
        usage = {
            "promptTokens": int(usage_raw.get("prompt_tokens") or 0),
            "completionTokens": int(usage_raw.get("completion_tokens") or 0),
        }
        return RouterResult(
            content=content or ("(tool call)" if native_calls else "(empty model response)"),
            model=str(data.get("model") or model),
            provider=self.provider,
            task=task,
            usage=usage,
            tool_calls=native_calls or None,
        )


def default_router_from_env() -> ModelRouter:
    return ModelRouter()
