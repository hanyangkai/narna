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
    return FallbackRouter(routers)
