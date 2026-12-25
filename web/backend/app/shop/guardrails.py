"""Deterministic safety rules applied around (never inside) the LLM.

Policy is enforced in code, not by trusting the model: handoff/redirect checks run
before any model call and the price guard runs on every generated reply.
"""

from __future__ import annotations

import re
from typing import Any

from .knowledge import allowed_amounts, match_products
from .textutil import first_phrase, has_phrase, normalize, extract_amounts

HUMAN_REQUEST = [
    "nhan vien", "gap nguoi", "gap admin", "gap chu shop", "gap chu", "nguoi that",
    "tu van vien", "noi chuyen voi nguoi", "gap quan ly",
]
COMPLAINT = [
    "khieu nai", "lua dao", "that vong", "te qua", "qua te", "boc phot", "khong hai long",
    "bi lua", "hang loi", "hang hu", "giao sai", "giao thieu", "bao cong an", "phan nan",
    "toi te", "doi tien lai", "tra lai tien", "hoan tien", "refund",
]
CANCEL = ["huy don", "huy giup don", "huy don hang", "khong lay don", "huy dat hang"]
STOCK = ["con hang", "het hang", "ton kho", "con size", "con khong", "con ko", "con k", "co san khong", "con mau"]

# (topic, knowledge field that must be filled to answer it, trigger phrases)
TOPICS: list[tuple[str, str, list[str]]] = [
    ("buyback", "buyback_policy", ["thu mua", "mua lai", "gia ky gui", "ky gui gia", "thu mua lai"]),
    ("consignment", "consignment_policy", ["ky gui", "nhan ky gui"]),
    ("opening_hours", "opening_hours",
     ["gio mo cua", "may gio mo", "may gio dong", "dong cua", "mo cua", "gio lam viec", "gio hoat dong"]),
    ("shipping", "shipping_policy",
     ["ship", "giao hang", "phi van chuyen", "phi ship", "cod", "freeship", "van chuyen", "gui hang", "bao lau nhan", "bao lau toi"]),
    ("returns", "return_policy", ["doi tra", "hoan tra", "tra hang", "doi size", "bao hanh", "hoan hang"]),
    ("payment", "payment_policy", ["thanh toan", "chuyen khoan", "so tai khoan", "stk", "cod"]),
]

_BIRTH_DATE = re.compile(r"\b\d{1,2}\s?[/\-.]\s?\d{1,2}\s?[/\-.]\s?\d{4}\b")


def detect_handoff(k: dict[str, Any], text: str) -> str | None:
    """Reason string if the message must go to a human, else None."""
    nt = normalize(text)
    if first_phrase(text, HUMAN_REQUEST):
        return "human_requested"
    if first_phrase(text, COMPLAINT):
        return "complaint"
    if first_phrase(text, CANCEL):
        return "cancel_request"
    for rule in k.get("handoff_rules", []):
        if first_phrase(text, rule["keywords"]):
            return f"rule:{rule['name']}"
    for topic, field, phrases in TOPICS:
        if not k.get(field) and any(has_phrase(nt, p) for p in phrases):
            return f"unknown_{topic}"
    if first_phrase(text, STOCK):
        matches, _ = match_products(k, text)
        if not matches or any(p.get("stock") is None for p in matches):
            return "unknown_stock"
    return None


def detect_redirect(k: dict[str, Any], text: str) -> str | None:
    """Canned reply for topics the bot must never answer itself (e.g. chart readings)."""
    rules = k.get("redirect_rules") or []
    if not rules:
        return None
    for rule in rules:
        if first_phrase(text, rule["keywords"]):
            return rule["reply"] or default_redirect_reply(k)
    if _BIRTH_DATE.search(text):
        return rules[0]["reply"] or default_redirect_reply(k)
    return None


def exact_faq(k: dict[str, Any], text: str) -> str | None:
    """The shop's own answer when the customer asks one of its FAQ questions word for word."""
    asked = normalize(text)
    return next((f["a"] for f in k.get("faq", []) if asked and normalize(f["q"]) == asked), None)


def default_redirect_reply(k: dict[str, Any]) -> str:
    url = k.get("redirect_url") or k.get("website") or ""
    return f"Bạn vui lòng truy cập {url} để xem thông tin chính xác nhé." if url else ""


def invalid_amounts(k: dict[str, Any], reply: str, extra_allowed: set[int] | None = None) -> list[int]:
    """Money amounts in `reply` that are not derivable from the knowledge base."""
    allowed = allowed_amounts(k) | (extra_allowed or set())
    return sorted(a for a in extract_amounts(reply) if a not in allowed)


SPAM_WORDS = [
    "casino", "ca cuoc", "nha cai", "vay tien", "cho vay", "kiem tien online", "xxx", "sex",
    "bet88", "tai app", "lam giau nhanh", "ket ban", "hack",
]
_URL = re.compile(r"(https?://|www\.|\b[a-z0-9-]+\.(com|net|vn|xyz|top|club|cc)\b)", re.I)
_REPEAT = re.compile(r"(.)\1{7,}")

DEFAULT_COMMENT_KEYWORDS = [
    "gia", "gia sao", "gia bao nhieu", "bao nhieu", "ib", "inbox", "check ib", "tu van", "con hang",
    "size", "ship", "mua", "dat hang", "order", "sdt", "lien he", "price",
]


def spam_reason(text: str) -> str | None:
    if _URL.search(text or ""):
        return "link"
    if _REPEAT.search(text or ""):
        return "repeated_chars"
    if first_phrase(text, SPAM_WORDS):
        return "spam_words"
    return None


def comment_wants_info(k: dict[str, Any], text: str) -> bool:
    return bool(first_phrase(text, DEFAULT_COMMENT_KEYWORDS + list(k.get("comment_keywords", []))))
