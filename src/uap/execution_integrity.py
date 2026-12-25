"""Decide whether an agent result is a real business execution."""

from __future__ import annotations

from typing import Any

_TRIAL_MARKERS = (
    "đây là câu trả lời thử",
    "chưa kết nối mô hình trực tiếp",
    "no live model",
)


def execution_block_reason(result: dict[str, Any] | None) -> str | None:
    """Return why this result must not be stored as completed work."""
    payload = result or {}
    answer = str(payload.get("answer") or "").strip()
    models = [str(item).lower() for item in (payload.get("modelsUsed") or []) if str(item).strip()]
    lowered = answer.lower()
    if any(marker in lowered for marker in _TRIAL_MARKERS):
        return "No live model answered. A trial reply is not a completed business result."
    if models and all("mock" in model for model in models):
        return "No live model answered. A trial reply is not a completed business result."
    if not answer and payload.get("blockedReason"):
        return str(payload["blockedReason"])
    if not answer:
        return "The agent returned no result."
    return None
