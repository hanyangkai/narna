"""Convert real LLM usage (tokens / tools / images) into internal usage micros.

1 micro = $0.000001 of metered AI cost after margin weights. Weights live here so
margin can be tuned without touching callers.
"""

from __future__ import annotations

from typing import Any

from .plans import TYPICAL_REPLY_MICROS, USD_MICROS

# USD per 1M tokens (list prices before margin). Keys are lowercase model substrings.
MODEL_INPUT_USD_PER_M = {
    "default": 0.25,
    "gemini": 0.10,
    "gpt-4o-mini": 0.15,
    "gpt-4o": 2.50,
    "claude-haiku": 0.80,
    "claude-sonnet": 3.00,
    "claude": 3.00,
}
MODEL_OUTPUT_USD_PER_M = {
    "default": 1.00,
    "gemini": 0.40,
    "gpt-4o-mini": 0.60,
    "gpt-4o": 10.00,
    "claude-haiku": 4.00,
    "claude-sonnet": 15.00,
    "claude": 15.00,
}

# Flat add-ons (USD before margin).
TOOL_CALL_USD = 0.0002
IMAGE_USD = 0.002

# Multiply raw provider cost so NARNA keeps margin; tune here.
MARGIN_MULTIPLIER = 2.5


def _price(table: dict[str, float], model: str) -> float:
    m = (model or "").lower()
    for key, val in table.items():
        if key != "default" and key in m:
            return val
    return table["default"]


def cost_usd(
    *,
    tokens_in: int = 0,
    tokens_out: int = 0,
    model: str = "",
    tool_calls: int = 0,
    images: int = 0,
) -> float:
    inp = tokens_in * _price(MODEL_INPUT_USD_PER_M, model) / 1_000_000
    out = tokens_out * _price(MODEL_OUTPUT_USD_PER_M, model) / 1_000_000
    extras = tool_calls * TOOL_CALL_USD + images * IMAGE_USD
    return (inp + out + extras) * MARGIN_MULTIPLIER


def to_micros(usd: float) -> int:
    return max(0, int(round(float(usd) * USD_MICROS)))


def micros_from_trace(trace: dict[str, Any] | None) -> int:
    """Prefer real token/tool data from a ReplyResult.trace; else one typical reply."""
    if not trace:
        return TYPICAL_REPLY_MICROS
    tokens_in = int(trace.get("tokensIn") or trace.get("tokens_in") or 0)
    tokens_out = int(trace.get("tokensOut") or trace.get("tokens_out") or 0)
    tool_calls = int(trace.get("toolCalls") or trace.get("tool_calls") or 0)
    images = int(trace.get("images") or 0)
    model = str(trace.get("model") or "")
    if tokens_in or tokens_out or tool_calls or images:
        return max(1, to_micros(cost_usd(
            tokens_in=tokens_in, tokens_out=tokens_out, model=model,
            tool_calls=tool_calls, images=images,
        )))
    return TYPICAL_REPLY_MICROS
