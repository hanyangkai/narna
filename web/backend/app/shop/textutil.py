"""Vietnamese-aware text helpers: accent folding, phrase matching, VND amount parsing."""

from __future__ import annotations

import re
import unicodedata


def strip_accents(s: str) -> str:
    s = unicodedata.normalize("NFC", s).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def normalize(s: str) -> str:
    """Lowercase, accent-free, punctuation collapsed to single spaces."""
    t = strip_accents(s or "").lower()
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return t.strip()


def has_phrase(norm_text: str, phrase: str) -> bool:
    p = normalize(phrase)
    return bool(p) and f" {p} " in f" {norm_text} "


def first_phrase(text: str, phrases: list[str] | tuple[str, ...]) -> str | None:
    nt = normalize(text)
    for p in phrases:
        if has_phrase(nt, p):
            return p
    return None


def tokens(s: str) -> list[str]:
    return [t for t in normalize(s).split() if t]


def format_vnd(n: int | float) -> str:
    return f"{int(round(n)):,}".replace(",", ".") + "đ"


_SEP_AMOUNT = re.compile(r"(?<![\d.,])(\d{1,3}(?:[.,]\d{3})+)(?!\d)")
_UNIT_AMOUNT = re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s?(k|nghin|ngan|tr|trieu)\b")
_PLAIN_AMOUNT = re.compile(r"(?<![\d.,])(\d{4,9})\s?(d|vnd|dong)\b")


def extract_amounts(text: str) -> set[int]:
    """All money-like amounts (in VND) mentioned in `text`."""
    t = strip_accents(text or "").lower()
    out: set[int] = set()
    for m in _SEP_AMOUNT.finditer(t):
        out.add(int(re.sub(r"[.,]", "", m.group(1))))
    for m in _UNIT_AMOUNT.finditer(t):
        num = float(m.group(1).replace(",", "."))
        mult = 1_000_000 if m.group(2) in ("tr", "trieu") else 1000
        out.add(int(round(num * mult)))
    for m in _PLAIN_AMOUNT.finditer(t):
        out.add(int(m.group(1)))
    return out


def parse_price(value: object) -> int | None:
    """Parse '149k', '149.000đ', 149000 into an int number of VND."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value) if value >= 0 else None
    s = str(value).strip()
    amounts = extract_amounts(s)
    if amounts:
        return sorted(amounts)[0] if len(amounts) == 1 else max(amounts)
    digits = re.sub(r"\D", "", s)
    return int(digits) if digits and re.fullmatch(r"[\d\s.,]+", s) else None


def local_time(iso: str | None, tz: str | None = None) -> str:
    """An ISO time as a shop owner reads it: "14:30 ngày 30/12"."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    if not iso:
        return ""
    try:
        zone = ZoneInfo(tz or "Asia/Ho_Chi_Minh")
    except Exception:  # noqa: BLE001
        zone = ZoneInfo("Asia/Ho_Chi_Minh")
    return datetime.fromisoformat(iso).astimezone(zone).strftime("%H:%M ngày %d/%m")
