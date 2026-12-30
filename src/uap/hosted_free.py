"""Hosted free LLM for Ask/agent when the user has not brought a key.

Uses the same free-tier credentials as Nana Shop:
- NANA_GEMINI_API_KEY / GEMINI_API_KEY / GOOGLE_API_KEY → gemini-3.5-flash-lite
- NANA_OPENROUTER_API_KEY → openrouter/free as fallback

Keys stay on the server. Desktop and CLI keep local BYOK / mock.
"""

from __future__ import annotations

import os
from typing import Any

from uap.model_router import FallbackRouter, ModelRouter

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_OPENROUTER_FREE_MODEL = "openrouter/free"


def _env(*names: str) -> str:
    for name in names:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return ""


def gemini_api_key() -> str:
    return _env("NANA_GEMINI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "UAP_GEMINI_API_KEY")


def openrouter_free_key() -> str:
    # Shop fallback key only. Do not pick up OPENROUTER_API_KEY / UAP_OPENROUTER_API_KEY,
    # which docs reserve for an explicit company-paid demo.
    return _env("NANA_OPENROUTER_API_KEY")


def hosted_free_available() -> bool:
    return bool(gemini_api_key() or openrouter_free_key())


def hosted_model_catalog() -> list[dict[str, str]]:
    """Models the server can call without a user key. Empty when no hosted key is set."""
    rows: list[dict[str, str]] = []
    if gemini_api_key():
        model = _env("NANA_SHOP_LLM_MODEL") or DEFAULT_GEMINI_MODEL
        rows.append({
            "id": f"hosted:gemini:{model}",
            "provider": "gemini",
            "model": model,
            "label": f"Gemini · {model}",
            "source": "hosted",
        })
    if openrouter_free_key():
        model = _env("NANA_OPENROUTER_MODEL") or DEFAULT_OPENROUTER_FREE_MODEL
        rows.append({
            "id": f"hosted:openrouter:{model}",
            "provider": "openrouter",
            "model": model,
            "label": f"OpenRouter · {model}",
            "source": "hosted",
        })
    return rows


def hosted_router_for(provider: str | None, model: str | None) -> Any | None:
    """Return the hosted router for a configured provider and its configured model."""
    wanted_provider = (provider or "").strip().lower()
    wanted_model = (model or "").strip()
    matches = []
    for row in hosted_model_catalog():
        if wanted_provider and row["provider"] != wanted_provider:
            continue
        if wanted_model and row["model"] != wanted_model:
            continue
        matches.append(row)
    if len(matches) != 1:
        return None
    # The chosen model goes first. The other hosted one still answers when it is busy.
    everything = hosted_free_router()
    if isinstance(everything, FallbackRouter):
        first = [row for row in everything.routers if row.provider == matches[0]["provider"]]
        return FallbackRouter(first + [row for row in everything.routers if row not in first])
    chosen = matches[0]
    if chosen["provider"] == "gemini":
        router = ModelRouter(
            provider="gemini",
            api_key=gemini_api_key(),
            models={"cheap": chosen["model"], "reason": chosen["model"], "challenge": chosen["model"]},
        )
    else:
        router = ModelRouter(
            provider="openrouter",
            api_key=openrouter_free_key(),
            models={"cheap": chosen["model"], "reason": chosen["model"], "challenge": chosen["model"]},
        )
    router.hosted_free = True
    return router


def hosted_free_router() -> Any | None:
    """Return a Gemini and/or OpenRouter-free router, or None if no free key is configured."""
    routers: list[Any] = []
    gemini_key = gemini_api_key()
    if gemini_key:
        model = _env("NANA_SHOP_LLM_MODEL") or DEFAULT_GEMINI_MODEL
        router = ModelRouter(
            provider="gemini",
            api_key=gemini_key,
            models={"cheap": model, "reason": model, "challenge": model},
        )
        router.hosted_free = True
        routers.append(router)
    or_key = openrouter_free_key()
    if or_key:
        model = _env("NANA_OPENROUTER_MODEL") or DEFAULT_OPENROUTER_FREE_MODEL
        router = ModelRouter(
            provider="openrouter",
            api_key=or_key,
            models={"cheap": model, "reason": model, "challenge": model},
        )
        router.hosted_free = True
        routers.append(router)
    if not routers:
        return None
    if len(routers) == 1:
        return routers[0]
    # A page takes the first one 5 to 10 seconds and the free fallback 30 to 40.
    routers[0].answer_within, routers[1].answer_within = 45.0, 60.0
    return FallbackRouter(routers)
