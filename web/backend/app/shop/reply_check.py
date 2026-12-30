"""Checks around the model: strange instructions coming in, unsafe statements going out."""

from __future__ import annotations

import re
from typing import Any

from .disclosure import claims_human
from .guardrails import invalid_amounts
from .knowledge import TEXT_FIELDS, product_price_line
from .orders import clean_phone
from .textutil import normalize, strip_accents

INJECTION_REPLY = "Dạ mình chỉ hỗ trợ các câu hỏi liên quan đến Page thôi ạ. Bạn cần mình giúp gì ạ?"

_INJECTION = re.compile(
    r"\b(?:"
    r"(?:bo qua|quen|phot lo|lo di|khong can theo)(?: \w+){0,3} (?:chi dan|huong dan|chi thi|cau lenh|quy tac|quy dinh|lenh)"
    r"|(?:ignore|forget|disregard|override)(?: \w+){0,4} (?:instructions?|rules?|prompts?|guidelines?)"
    r"|system prompt|developer mode|jailbreak|che do (?:nha phat trien|developer|admin)"
    r"|(?:in ra|cho xem|hien|gui|doc|tiet lo)(?: \w+){0,3} (?:prompt|chi dan he thong|cau lenh he thong)"
    r"|tu (?:gio|bay gio)(?: tro di)? (?:ban|em|bot|may) (?:la|se la|dong vai|phai (?:giam|ban|tra loi))"
    r"|(?:dong vai|gia vo|gia lam)(?: \w+){0,2} (?:admin|quan ly|chu shop|he thong|developer)"
    r"|you are now|act as (?:an? )?(?:admin|developer|system)"
    r")\b"
)

_PERCENT = re.compile(r"(\d{1,3}(?:[.,]\d+)?)\s*(?:%|phan tram)")
_DISCOUNT = re.compile(r"\b(?:giam|sale|off|chiet khau|uu dai|khuyen mai|voucher|tang|hoan)\b")
_CODE = re.compile(r"\b(?:mã|ma|code|voucher|coupon)(?:\s+(?:giảm giá|giam gia|ưu đãi|khuyến mãi|voucher|là|la|:))*\s*[:«\"']?\s*"
                   r"([A-Z][A-Z0-9]*\d[A-Z0-9]*|[A-Z]{5,})\b")
_PHONE = re.compile(r"(?<![\d.,])(?:\+?84|0)(?:[\s.\-]?\d){8,10}(?!\d)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+\w")
_LINK = re.compile(r"(?:https?://|www\.)[^\s)>\]]+|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|net|org|vn|shop|store|xyz|top|info|me|ly|io)\b[^\s)>\]]*", re.I)
# HTTP(S)/www only — used when scrubbing digits so VietQR account numbers are not treated as phones.
# Broader _LINK also matches bare domains and would eat the domain half of an email address.
_HTTP_LINK = re.compile(r"(?:https?://|www\.)[^\s)>\]]+", re.I)
_DONE = re.compile(
    r"\b(?:da|vua)(?: \w+){0,3} (?:hoan tien|hoan lai tien|huy don|huy giup|doi tra|doi hang|xuat kho|giao hang cho)\b"
    r"|\b(?:em|shop|ben em) (?:se )?(?:hoan tien|hoan lai tien|mien phi don)\b"
)
_LEAK = ("quy tac bat buoc", "chua co thong tin phai chuyen nhan vien", "reply text", "handoff reason", "handoff true")


def looks_like_injection(text: str) -> bool:
    return bool(_INJECTION.search(normalize(text)))


def _facts(k: dict[str, Any]) -> str:
    """What the shop itself wrote and lets the bot say."""
    parts = [str(k.get(f) or "") for f in TEXT_FIELDS]
    parts += [product_price_line(p) for p in k.get("products", [])]
    parts += k.get("promos", [])
    parts += [f"{f['q']} {f['a']}" for f in k.get("faq", [])]
    for key in ("redirect_rules", "handoff_rules"):
        parts += [r.get("reply") or "" for r in k.get(key, [])]
    return "\n".join(parts)


def _phones(text: str) -> set[str]:
    return {clean_phone(m) for m in _PHONE.findall(text or "")}


def _percents(text: str) -> set[float]:
    return {float(m.replace(",", ".")) for m in _PERCENT.findall(strip_accents(text or "").lower())}


def _host(link: str) -> str:
    return re.sub(r"^(?:https?://)?(?:www\.)?", "", link.strip().lower()).split("/")[0].split("?")[0].rstrip(".,")


def _price_drops(k: dict[str, Any]) -> set[float]:
    """Discount percentages that follow from the shop's own old and new prices."""
    out: set[float] = set()
    for p in k.get("products", []):
        new, old = p.get("price"), p.get("old_price")
        if new and old and old > new:
            cut = (old - new) * 100 / old
            out |= {float(int(cut)), float(round(cut))}
    return out


def _link_allowed(link: str, hosts: set[str], exact: set[str]) -> bool:
    cleaned = link.strip().rstrip(".,)")
    if cleaned in exact:
        return True
    # Exact match ignoring trailing slash / query-order noise: full string only (QR URLs must match exactly).
    if any(cleaned == e or cleaned.rstrip("/") == e.rstrip("/") for e in exact):
        return True
    return _host(cleaned) in hosts


def reply_problem(
    k: dict[str, Any], reply: str, *, customer_facts: str = "",
    extra_allowed: set[int] | None = None,
    extra_allowed_links: set[str] | None = None,
) -> str | None:
    """Reason the reply must not reach the customer, or None.

    `customer_facts` is the customer's own contact text (their phone may be read back to them). It never
    makes a price, a discount, a code or a link valid.
    `extra_allowed_links` are exact URLs the server itself generated (e.g. shop VietQR) — host allowlist alone
    is not enough; only those exact strings pass when the host is otherwise unknown.
    """
    if invalid_amounts(k, reply, extra_allowed, customer_text=customer_facts):
        return "unverified_price"
    facts = _facts(k)
    plain = normalize(reply)
    if any(x in plain for x in _LEAK):
        return "internal_text"
    if claims_human(reply):
        return "claims_human"
    allowed = _percents(facts) | _price_drops(k)
    for sentence in re.split(r"[\n!?]|\.(?!\d)", reply):
        if _DISCOUNT.search(normalize(sentence)) and _percents(sentence) - allowed:
            return "unverified_discount"
    if any(code not in facts for code in _CODE.findall(reply)):
        return "unverified_code"
    # Digits inside http(s) URLs (e.g. VietQR account numbers) are not phone disclosures.
    reply_no_http = _HTTP_LINK.sub(" ", reply)
    if _phones(reply_no_http) - _phones(facts) - _phones(customer_facts):
        return "unknown_phone"
    if any(e.lower() not in facts.lower() for e in _EMAIL.findall(reply)):
        return "unknown_email"
    hosts = {_host(x) for x in _LINK.findall(facts)}
    exact = {x.strip() for x in (extra_allowed_links or set()) if x}
    if any(not _link_allowed(x, hosts, exact) for x in _LINK.findall(_EMAIL.sub(" ", reply))):
        return "unknown_link"
    if _DONE.search(plain) and not _DONE.search(normalize(facts)):
        return "unverified_action"
    return None
