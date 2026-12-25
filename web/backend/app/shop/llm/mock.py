"""Deterministic rule-based provider.

Used in CI/local dev and as the safe fallback when no LLM key is configured. It can only
say things that are literally in the knowledge base.
"""

from __future__ import annotations

from typing import Any

from ..guardrails import STOCK, TOPICS
from ..knowledge import STOPWORDS, match_products, product_price_line
from ..orders import (
    draft_missing,
    extract_contact,
    extract_items,
    has_order_intent,
    merge_draft,
)
from ..textutil import first_phrase, format_vnd, has_phrase, normalize, tokens
from .base import LLMProvider, ReplyRequest, ReplyResult

GREETINGS = ["xin chao", "chao", "hello", "hi", "alo", "shop oi", "ban oi", "co ai khong"]
PRICE_WORDS = ["gia", "bao nhieu", "nhieu tien", "gia sao", "gia the nao", "price", "bn"]
LIST_WORDS = ["co gi", "san pham", "ban gi", "menu", "bang gia", "danh sach", "khuyen mai", "uu dai", "sale"]
ASK_SELL = ["co ban", "ban khong", "co khong", "shop co"]
GENERIC = {"ban", "phi", "ship", "giao", "hang", "mau", "loai", "cai", "chiec", "ve", "lau", "dau", "vay", "nao"}


def _policy_reply(k: dict[str, Any], text: str) -> str | None:
    nt = normalize(text)
    for _topic, field, phrases in TOPICS:
        if k.get(field) and any(has_phrase(nt, phrase) for phrase in phrases):
            return str(k[field])
    return None


def _stock_note(product: dict[str, Any], text: str) -> str:
    if not first_phrase(text, STOCK):
        return ""
    stock = product.get("stock")
    if stock is None:
        return " shop xác nhận lại tồn kho giúp bạn nhé."
    if stock is False or stock == 0:
        return " Hiện món này hết hàng ạ."
    if isinstance(stock, int):
        return f" Shop còn {stock} ạ."
    return ""


def _asked_item(text: str) -> str:
    kept = []
    for word in (text or "").split():
        token = normalize(word)
        if token and token not in STOPWORDS and token not in GENERIC and token not in {"co", "khong"}:
            kept.append(word.strip(".,!?"))
    return " ".join(kept) or "món này"


def _asks_if_sold(text: str) -> bool:
    nt = normalize(text)
    return any(has_phrase(nt, phrase) for phrase in ASK_SELL) or (
        has_phrase(nt, "co") and has_phrase(nt, "khong") and bool(_asked_item(text))
    )


def _faq_answer(k: dict[str, Any], text: str) -> str | None:
    q = set(tokens(text))
    best, best_score = None, 0.0
    for f in k.get("faq", []):
        ft = set(tokens(f["q"]))
        if not ft:
            continue
        score = len(q & ft) / len(ft)
        if score > best_score:
            best, best_score = f, score
    return best["a"] if best and best_score >= 0.6 else None


class MockProvider(LLMProvider):
    name = "mock"

    def generate_reply(self, req: ReplyRequest) -> ReplyResult:
        k, text = req.knowledge, req.user_text
        nt = normalize(text)

        fields = extract_contact(text)
        items, ambiguous = extract_items(k, text)
        extracted: dict[str, Any] = dict(fields)
        if items:
            extracted["items"] = items
        in_order_flow = bool(req.order_draft) or has_order_intent(text) or bool(fields)

        if in_order_flow and (items or fields or req.order_draft):
            merged = merge_draft(req.order_draft, extracted)
            if ambiguous and not items:
                names = "; ".join(dict.fromkeys(ambiguous))
                return ReplyResult(
                    reply_text=f"Dạ mình muốn lấy loại nào ạ? Hiện có: {names}. Bạn cho shop xin tên sản phẩm/size cụ thể nhé.",
                    intent="order", order=extracted or None,
                )
            missing = draft_missing(merged)
            if not missing:
                total = sum(int(i.get("unit_price") or 0) * int(i.get("qty") or 1) for i in merged["items"])
                lines = ", ".join(f"{i['qty']} x {i['name']}" for i in merged["items"])
                total_txt = f" Tạm tính {format_vnd(total)}." if total else ""
                return ReplyResult(
                    reply_text=f"Dạ shop đã ghi nhận đơn: {lines}.{total_txt} "
                    f"Giao tới {merged['address']} (SĐT {merged['phone']}). Shop sẽ liên hệ xác nhận với bạn ạ.",
                    intent="order", order=extracted or None,
                )
            if items or fields or req.order_draft:
                return ReplyResult(
                    reply_text="Dạ shop đã ghi nhận. Bạn vui lòng cho shop xin thêm: " + ", ".join(missing) + " nhé ạ.",
                    intent="order", order=extracted or None,
                )

        policy = _policy_reply(k, text)
        if policy:
            return ReplyResult(reply_text=policy, intent="faq")

        products, ambiguous_p = match_products(k, text)
        if first_phrase(text, PRICE_WORDS) or products or first_phrase(text, STOCK):
            if products and not ambiguous_p:
                p = products[0]
                if p.get("price") is None:
                    return ReplyResult(intent="handoff", handoff=True, handoff_reason="unknown_price")
                note = _stock_note(p, text)
                return ReplyResult(
                    reply_text=f"Dạ {product_price_line(p)}.{note} Bạn muốn lấy size/số lượng bao nhiêu ạ?",
                    intent="price",
                )
            if products and ambiguous_p:
                lines = "\n".join(f"• {product_price_line(p)}{_stock_note(p, text)}" for p in products)
                return ReplyResult(reply_text=f"Dạ shop có các loại sau ạ:\n{lines}\nBạn quan tâm loại nào ạ?", intent="price")
            if first_phrase(text, STOCK) and not k.get("products"):
                return ReplyResult(
                    reply_text="Dạ shop chưa nhập sản phẩm. shop xác nhận lại tồn kho giúp bạn nhé.",
                    intent="other",
                )
            if first_phrase(text, PRICE_WORDS):
                catalog = [p for p in (k.get("products") or []) if p.get("price") is not None]
                if len(catalog) == 1:
                    return ReplyResult(
                        reply_text=f"Dạ {product_price_line(catalog[0])}. Bạn muốn lấy size/số lượng bao nhiêu ạ?",
                        intent="price",
                    )
                if catalog:
                    lines = "\n".join(f"• {product_price_line(p)}" for p in catalog)
                    return ReplyResult(
                        reply_text=f"Dạ shop có các loại sau ạ:\n{lines}\nBạn quan tâm loại nào ạ?",
                        intent="price",
                    )
                return ReplyResult(intent="handoff", handoff=True, handoff_reason="unknown_price")

        faq = _faq_answer(k, text)
        if faq:
            return ReplyResult(reply_text=faq, intent="faq")

        if k.get("products") and not products and _asks_if_sold(text):
            return ReplyResult(
                reply_text=f"Dạ shop hiện không bán {_asked_item(text)} ạ.",
                intent="other",
            )

        if first_phrase(text, LIST_WORDS) and (k.get("products") or k.get("promos")):
            parts = []
            if k.get("products"):
                parts.append("Sản phẩm shop đang có:\n" + "\n".join(f"• {product_price_line(p)}" for p in k["products"]))
            if k.get("promos"):
                parts.append("Ưu đãi:\n" + "\n".join(f"• {x}" for x in k["promos"]))
            return ReplyResult(reply_text="\n".join(parts), intent="price")

        if first_phrase(text, GREETINGS) or nt in ("", "start", "get started"):
            greet = k.get("greeting") or f"Dạ chào bạn, mình là trợ lý của {k.get('shop_name') or 'shop'}. Bạn cần shop hỗ trợ gì ạ?"
            return ReplyResult(reply_text=greet, intent="greeting")

        return ReplyResult(intent="handoff", handoff=True, handoff_reason="no_knowledge_match")
