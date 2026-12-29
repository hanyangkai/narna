"""Fixed sentences that name the Page and the question, for when the profile holds no answer, and comment replies."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from .guardrails import STOCK, TOPICS, default_redirect_reply, detect_redirect
from .knowledge import match_products, product_price_line
from .textutil import first_phrase, normalize

GREETINGS = ["xin chao", "chao", "hello", "hi", "alo", "bat dau", "get started"]
_PRICE = ["gia", "bao nhieu", "bang gia", "chi phi", "nhieu tien", "price"]
# topic -> (what the question is about, what to ask the customer for)
_ABOUT = {
    "shipping": ("giao hàng", "bạn cho mình biết khu vực nhận hàng"),
    "returns": ("đổi trả, bảo hành", "bạn cho mình biết món cần đổi và lý do"),
    "payment": ("thanh toán", "bạn cho mình biết bạn muốn thanh toán theo cách nào"),
    "opening_hours": ("giờ làm việc", "bạn cho mình biết bạn muốn ghé hay liên hệ lúc nào"),
    "buyback": ("thu mua lại", "bạn mô tả giúp mình món cần bán lại"),
    "consignment": ("ký gửi", "bạn mô tả giúp mình món muốn ký gửi"),
}
# Reasons that already bring a person for something else than a missing answer.
_NOT_A_GAP = {"human_requested", "complaint", "cancel_request", "provider_error", "attachment", "quota_exhausted",
              "order_not_in_chat"}


def is_greeting(text: str) -> bool:
    plain = normalize(text)
    return not plain or (len(plain.split()) <= 4 and first_phrase(text, GREETINGS) is not None
                         and first_phrase(text, _PRICE + STOCK) is None)


def asks_price(text: str) -> bool:
    return first_phrase(text, _PRICE) is not None


def is_gap(reason: str) -> bool:
    return reason not in _NOT_A_GAP


def greeting(k: dict[str, Any]) -> str:
    return k.get("greeting") or f"Dạ chào bạn, mình là trợ lý AI của {k.get('shop_name') or 'Page'}. Mình giúp gì được cho bạn ạ?"


def gap_reply(k: dict[str, Any], text: str) -> str:
    """The profile has no answer: say what was understood, ask for the detail a person needs, promise nothing else."""
    name = k.get("shop_name") or "Page"
    topic = next((t for t, field, phrases in TOPICS if not k.get(field) and first_phrase(text, phrases)), None)
    products, ambiguous = match_products(k, text)
    item = products[0]["name"] if products and not ambiguous else ""
    if topic:
        about, ask = _ABOUT[topic]
    elif asks_price(text):
        about = f"giá {item}" if item else "giá"
        ask = "bạn cho mình biết bạn cần số lượng hay gói nào" if item else "bạn cho mình biết bạn đang quan tâm sản phẩm hay dịch vụ nào"
    else:
        about, ask = item, "bạn cho mình biết rõ hơn bạn cần gì"
    out = (f"Dạ {name} đã nhận câu hỏi{f' về {about}' if about else ''} của bạn ạ. Phần này mình chưa có thông tin chính xác "
           f"nên nhân viên sẽ trả lời bạn trong tin nhắn này. Trong lúc đợi, {ask} nhé.")
    site = k.get("website") or k.get("redirect_url")
    return f"{out} Bạn cũng có thể xem thêm tại {site}." if site else out


# --------------------------------------------------------------------------- comments
_CLAIMS_DM = re.compile(
    r"\b(?:da|vua)\b.{0,40}\b(?:inbox|ib|dm|nhan tin|nhan rieng|gui rieng|tin nhan|messenger)\b"
    r"|\b(?:kiem tra|check|xem|mo|coi)\b.{0,25}\b(?:inbox|ib|dm|tin nhan|hop thu)\b"
)


def claims_dm(text: str) -> bool:
    """The text tells the reader that a private message was sent to them."""
    # «Dạ» (yes) would read as «đã» (already) once the accents are gone.
    plain = re.sub(r"\bdạ\b", " ", unicodedata.normalize("NFC", text), flags=re.IGNORECASE)
    return any(_CLAIMS_DM.search(normalize(sentence)) for sentence in re.split(r"[.!?\n]", plain))


def public_comment_reply(k: dict[str, Any], comment: str, answer: str, dm_sent: bool) -> str:
    """The reply everyone sees. Mentions a private message only when one was delivered."""
    name = k.get("shop_name") or "Page"
    template = k.get("comment_reply_template") or ""
    if not answer:
        products, ambiguous = match_products(k, comment)
        site = k.get("redirect_url") or k.get("website") or ""
        if detect_redirect(k, comment):
            answer = f"Dạ bạn xem tại {site} nhé ạ." if site else default_redirect_reply(k) or f"Dạ {name} chào bạn ạ."
        elif products and not ambiguous:
            answer = f"Dạ {name} gửi bạn thông tin {products[0]['name']} ạ." if dm_sent else f"Dạ {product_price_line(products[0])} ạ."
        elif asks_price(comment):
            answer = f"Dạ {name} cảm ơn bạn đã hỏi giá ạ."
        else:
            answer = f"Dạ {name} cảm ơn bạn đã quan tâm ạ."
    if dm_sent:
        return f"{answer} {template or 'Mình đã inbox bạn rồi, bạn xem tin nhắn (hoặc mục Tin nhắn chờ) giúp mình nhé!'}"
    if template and not claims_dm(template):
        return f"{answer} {template}"
    return f"{answer} Bạn nhắn tin cho {name} để được hỗ trợ thêm nhé!"
