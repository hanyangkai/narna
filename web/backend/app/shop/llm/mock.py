"""Deterministic rule-based provider.

Used in CI/local dev and as the safe fallback when no LLM key is configured. It can only
say things that are literally in the knowledge base.
"""

from __future__ import annotations

from typing import Any

from ..knowledge import match_products, product_price_line
from ..orders import (
    draft_missing,
    extract_contact,
    extract_items,
    has_order_intent,
    merge_draft,
)
from ..textutil import first_phrase, format_vnd, normalize, tokens
from .base import LLMProvider, ReplyRequest, ReplyResult

GREETINGS = ["xin chao", "chao", "hello", "hi", "alo", "shop oi", "ban oi", "co ai khong"]
PRICE_WORDS = ["gia", "bao nhieu", "nhieu tien", "gia sao", "gia the nao", "price", "bn"]
LIST_WORDS = ["co gi", "san pham", "ban gi", "menu", "bang gia", "danh sach", "khuyen mai", "uu dai", "sale"]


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

        products, ambiguous_p = match_products(k, text)
        if first_phrase(text, PRICE_WORDS) or products:
            if products and not ambiguous_p:
                p = products[0]
                if p.get("price") is None:
                    return ReplyResult(intent="handoff", handoff=True, handoff_reason="unknown_price")
                return ReplyResult(reply_text=f"Dạ {product_price_line(p)}. Bạn muốn lấy size/số lượng bao nhiêu ạ?", intent="price")
            if products and ambiguous_p:
                lines = "\n".join(f"• {product_price_line(p)}" for p in products)
                return ReplyResult(reply_text=f"Dạ shop có các loại sau ạ:\n{lines}\nBạn quan tâm loại nào ạ?", intent="price")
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
