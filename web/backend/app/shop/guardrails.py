"""Deterministic safety rules applied around (never inside) the LLM.

Policy is enforced in code, not by trusting the model: handoff/redirect checks run
before any model call and the price guard runs on every generated reply.
"""

from __future__ import annotations

import re
from typing import Any

from .knowledge import allowed_amounts, product_amounts
from .textutil import first_phrase, has_phrase, normalize, extract_amounts, strip_accents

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
    # Missing stock is not a handoff. Small shops often leave stock blank; the reply
    # uses the size or variant already entered and asks the shop to confirm stock.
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


_PHONE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.\-]?\d){8,10}(?!\d)")
_CURRENCY = re.compile(r"^\s*(?:đ|d|vnd|dong|k|nghin|ngan|tr|trieu)\b")


def _non_price_numbers(k: dict[str, Any], customer_text: str) -> set[str]:
    """Digit groups that belong to a phone, an address, or FAQ text rather than a price.

    The customer's text only contributes phone numbers: an amount they typed never becomes a valid price.
    """
    blobs = [k.get("address", ""), k.get("hotline", "")]
    for item in k.get("faq", []):
        blobs.append(f"{item.get('q', '')} {item.get('a', '')}")
    found = {re.sub(r"\D", "", phone) for phone in _PHONE.findall(strip_accents(customer_text or "").lower())}
    for blob in blobs:
        folded = strip_accents(blob or "").lower()
        found.update(re.findall(r"\d+", folded))
        for phone in _PHONE.findall(folded):
            found.add(re.sub(r"\D", "", phone))
    return found


def _scrub_non_prices(k: dict[str, Any], reply: str, customer_text: str) -> str:
    folded = strip_accents(reply or "").lower()
    folded = _PHONE.sub(" ", folded)
    known = _non_price_numbers(k, customer_text)

    def drop(match: re.Match[str]) -> str:
        raw = match.group(0)
        digits = re.sub(r"\D", "", raw)
        tail = folded[match.end():]
        if digits in known and not _CURRENCY.search(tail):
            return " "
        return raw

    return re.sub(r"\d+(?:[.,]\d+)*", drop, folded)


def invalid_amounts(
    k: dict[str, Any],
    reply: str,
    extra_allowed: set[int] | None = None,
    customer_text: str = "",
) -> list[int]:
    """Money amounts in `reply` that are not derivable from the knowledge base.

    Phone numbers, address numbers, and numbers that only appear in the FAQ are
    ignored unless the reply marks them as money.
    """
    allowed = allowed_amounts(k) | (extra_allowed or set())
    cleaned = _scrub_non_prices(k, reply, customer_text)
    return sorted(a for a in extract_amounts(cleaned) if a not in allowed)


def unlisted_amounts(k: dict[str, Any], *texts: str) -> list[int]:
    """Amounts in the owner's own text that no product has. Only a warning: the text is still sent as written."""
    found = {a for t in texts for a in extract_amounts(_scrub_non_prices(k, t, ""))}
    return sorted(found - product_amounts(k))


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
