"""Compare Vietnamese text without tone marks."""

from __future__ import annotations

import unicodedata


def fold(text: str) -> str:
    """Lowercase, drop tone marks, and collapse spaces."""
    lowered = str(text or "").lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", lowered)
    plain = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(plain.split())
