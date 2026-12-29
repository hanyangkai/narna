"""Remove credential-shaped values before a tool result reaches the model."""

from __future__ import annotations

import re
from typing import Any

_PATTERNS = (
    re.compile(r"(?i)(bearer\s+)[a-z0-9._\-+/=]{8,}"),
    re.compile(r"\b(sk|rk|pk)_(live|test)_[A-Za-z0-9]{8,}\b"),
    re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password)\b\s*[:=]\s*\S+"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
)

_SECRET_KEYS = {
    "accesstoken",
    "refreshtoken",
    "apikey",
    "api_key",
    "password",
    "secret",
    "token",
    "authorization",
    "clientsecret",
    "client_secret",
}


def scrub_text(value: str) -> str:
    cleaned = str(value or "")
    for pattern in _PATTERNS:
        cleaned = pattern.sub("[secret removed]", cleaned)
    return cleaned


def scrub(value: Any) -> Any:
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            if str(key).replace("-", "").lower() in _SECRET_KEYS and item not in (None, "", False):
                cleaned[key] = "[secret removed]"
            else:
                cleaned[key] = scrub(item)
        return cleaned
    return value
