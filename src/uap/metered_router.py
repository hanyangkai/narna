"""Write every model call of a background run to the cost ledger.

A company run asks, grades, and redoes work through one router. Counting there catches all of it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .cost_ledger import CostLedger

_METERED = {"complete", "complete_mode", "challenge", "reason"}
_OWN = {"_inner", "_ledger", "_kind", "_company_id", "_session_id", "department"}


def _guess_tokens(value: Any) -> int:
    """About four characters per token, for a provider that does not report usage."""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return max(1, len(text) // 4)


class MeteredRouter:
    """Behaves like the router it wraps and records what each finished call used."""

    def __init__(
        self,
        router: Any,
        workspace: str | Path,
        *,
        kind: str,
        company_id: str | None = None,
        session_id: str | None = None,
    ) -> None:
        self._inner = router
        self._ledger = CostLedger(workspace)
        self._kind = kind
        self._company_id = company_id
        self._session_id = session_id
        self.department: str | None = None

    def __getattr__(self, name: str) -> Any:
        if name in _OWN:
            raise AttributeError(name)
        value = getattr(self._inner, name)
        if name in _METERED:
            return self._counted(value)
        if name == "stream_complete":
            return self._counted_stream(value)
        return value

    def __setattr__(self, name: str, value: Any) -> None:
        if name in _OWN:
            object.__setattr__(self, name, value)
        else:
            setattr(self._inner, name, value)

    def _record(self, *, provider: str, model: str, usage: dict[str, Any], sent: Any, received: Any) -> None:
        try:
            self._ledger.record(
                provider=provider,
                model=model,
                prompt_tokens=int(usage.get("promptTokens") or 0) or _guess_tokens(sent),
                completion_tokens=int(usage.get("completionTokens") or 0) or _guess_tokens(received),
                actual_usd=float(usage["costUsd"]) if usage.get("costUsd") is not None else None,
                session_id=self._session_id,
                kind=self._kind,
                company_id=self._company_id,
                department=self.department,
            )
        except OSError:
            # A full disk must not throw away an answer that is already paid for.
            return

    def _counted(self, method: Any) -> Any:
        def call(*args: Any, **kwargs: Any) -> Any:
            result = method(*args, **kwargs)
            self._record(
                provider=str(getattr(result, "provider", "") or getattr(self._inner, "provider", "")),
                model=str(getattr(result, "model", "") or ""),
                usage=getattr(result, "usage", None) or {},
                sent=[list(args), kwargs.get("messages") or kwargs.get("prompt") or kwargs.get("draft") or ""],
                received=getattr(result, "content", "") or getattr(result, "tool_calls", None) or "",
            )
            return result

        return call

    def _counted_stream(self, method: Any) -> Any:
        def call(**kwargs: Any) -> Any:
            sink = kwargs.get("sink")
            if sink is None:
                sink = kwargs["sink"] = {}
            parts: list[str] = []
            try:
                for token in method(**kwargs):
                    parts.append(str(token))
                    yield token
            finally:
                if parts or sink.get("toolCalls"):
                    self._record(
                        provider=str(getattr(self._inner, "provider", "") or ""),
                        model=str(sink.get("model") or ""),
                        usage=sink.get("usage") or {},
                        sent=kwargs.get("messages") or "",
                        received="".join(parts) or sink.get("toolCalls"),
                    )

        return call
