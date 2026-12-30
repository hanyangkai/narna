"""Fourth review: per-call transport timeouts, QR mint identity, QR button preference."""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone

import pytest

from app.shop.care import buttons as care_buttons
from app.shop.care import settings as care_settings
from app.shop.engine import _filter_buttons, _fresh_payment_qr, _merge_qr_button
from app.shop.knowledge import normalize_knowledge, save_knowledge
from app.shop.llm import ReplyRequest
from app.shop.llm.http_providers import ClaudeProvider, GeminiProvider, OpenAICompatProvider
from app.shop.models import Shop, ShopConversation, ShopOrder
from app.shop.orders import compute_total


KNOWLEDGE = normalize_knowledge({
    "shop_name": "Nana Test",
    "business_type": "retail",
    "handoff_message": "Dạ shop đang chuyển nhân viên hỗ trợ mình ạ.",
    "products": [{"name": "Sữa rửa mặt", "price": 150000, "aliases": ["srm"]}],
    "website": "https://nanatest.example",
})

GEMINI_OK = {
    "candidates": [{"content": {"parts": [{"text": json.dumps({
        "reply_text": "Dạ còn ạ", "intent": "other",
    })}]}}],
    "usageMetadata": {},
}
OPENAI_OK = {
    "choices": [{"message": {"content": json.dumps({
        "reply_text": "Dạ còn ạ", "intent": "other",
    })}}],
    "usage": {},
}
CLAUDE_OK = {
    "stop_reason": "end_turn",
    "content": [{"type": "text", "text": json.dumps({
        "reply_text": "Dạ còn ạ", "intent": "other",
    })}],
    "usage": {},
}


@pytest.fixture()
def shop_row(make_shop, db):
    helper = make_shop("bebe")
    shop = db.get(Shop, helper.id)
    save_knowledge(db, shop.id, KNOWLEDGE)
    care_settings.save(db, shop.id, {
        **care_settings.load(db, shop.id),
        "agent_mode": True,
        "payout": {"bank_id": "970422", "account_no": "0123456789", "account_name": "SHOP NANA"},
    })
    return shop


def _conv(db, shop, psid="u1"):
    conv = ShopConversation(shop_id=shop.id, psid=psid, channel="playground")
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def _order(db, shop, conv, *, status="new", price=150000, qty=1):
    items = [{"name": "Sữa rửa mặt", "qty": qty, "unit_price": price}]
    order = ShopOrder(
        shop_id=shop.id, conversation_id=conv.id, customer_name="Lan", phone="0912345678",
        address="12 Lê Lợi", items_json=json.dumps(items), total_amount=compute_total(items),
        status=status, source="playground",
    )
    db.add(order)
    db.flush()
    conv.active_order_id = order.id
    db.commit()
    db.refresh(order)
    return order


def _req() -> ReplyRequest:
    return ReplyRequest(system_prompt="s", history=[], user_text="hi", knowledge={})


def _overlapping_timeouts(provider, ok_payload: dict):
    """Two overlapping generate_reply_within calls with different timeouts; assert self._t unchanged."""
    barrier = threading.Barrier(2)
    sync = {"use_barrier": True}
    errors: list[BaseException] = []
    results: list[str] = []

    def transport(method, url, payload, headers):
        if sync["use_barrier"]:
            barrier.wait(timeout=2)
            time.sleep(0.12)  # keep both calls overlapping
        return dict(ok_payload)

    provider._t = transport
    pinned = provider._t

    def run(timeout_s: float):
        try:
            res = provider.generate_reply_within(_req(), timeout_s=timeout_s)
            results.append(res.reply_text)
        except BaseException as e:  # noqa: BLE001
            errors.append(e)

    t_short = threading.Thread(target=run, args=(0.8,))
    t_long = threading.Thread(target=run, args=(5.0,))
    t_short.start()
    t_long.start()
    t_short.join(timeout=5)
    t_long.join(timeout=5)
    assert not t_short.is_alive() and not t_long.is_alive()
    assert provider._t is pinned, "shared provider transport must not be swapped for timeouts"
    assert not errors, errors
    assert len(results) == 2

    # A follow-up normal call must still use the same default transport object.
    sync["use_barrier"] = False
    assert provider.generate_reply(_req()).reply_text
    assert provider._t is pinned


def test_gemini_overlapping_timeouts_preserve_default_transport():
    _overlapping_timeouts(GeminiProvider("K", model="gemini-3.5-flash-lite"), GEMINI_OK)


def test_openai_overlapping_timeouts_preserve_default_transport():
    _overlapping_timeouts(OpenAICompatProvider("K", "m", "https://api.example/v1"), OPENAI_OK)


def test_claude_overlapping_timeouts_preserve_default_transport():
    _overlapping_timeouts(ClaudeProvider("K", "claude-haiku-5-5"), CLAUDE_OK)


def test_transport_call_does_not_mutate_caller_reference():
    from app.shop.http import transport_call

    calls: list[float | None] = []

    def base(method, url, payload, headers):
        calls.append(None)
        return {"ok": True}

    holder = {"t": base}
    transport_call(holder["t"], "POST", "https://example.com", {}, {}, timeout=0.5)
    assert holder["t"] is base


def test_fresh_qr_ok_when_id_and_amount_match(shop_row, db):
    from app.shop.agent.tools import ToolContext, create_payment_qr

    conv = _conv(db, shop_row)
    order = _order(db, shop_row, conv)
    ctx = ToolContext(
        db=db, shop=shop_row, conv=conv, knowledge=KNOWLEDGE,
        now=datetime.now(timezone.utc), user_text="qr",
    )
    assert create_payment_qr(ctx, {})["ok"]
    url, amount = _fresh_payment_qr(
        db, shop_row, order, ctx.payment_qr_url, ctx.payment_qr_amount, ctx.payment_qr_order_id,
    )
    assert url and amount == order.total_amount
    assert ctx.payment_qr_order_id == order.id


def test_filter_buttons_keeps_qr_when_model_set_invalid(shop_row, db):
    conv = _conv(db, shop_row)
    qr_url = "https://img.vietqr.io/image/970422-0123456789-compact2.png?amount=150000&addInfo=DH1"
    pay = {"title": "Thanh toán QR", "type": "url", "url": qr_url}
    # 4 URL buttons exceed TEMPLATE max (3) → check rejects the whole set.
    buttons = [
        {"title": "A", "type": "url", "url": "https://nanatest.example/a"},
        {"title": "B", "type": "url", "url": "https://nanatest.example/b"},
        {"title": "C", "type": "url", "url": "https://nanatest.example/c"},
        pay,
    ]
    safe, style = _filter_buttons(
        db, shop_row, conv, KNOWLEDGE, buttons=buttons, button_style=care_buttons.TEMPLATE,
        said="giá srm", extra_allowed={150000}, extra_allowed_links={qr_url}, qr_url=qr_url,
    )
    assert style == care_buttons.TEMPLATE
    assert len(safe) == 1
    assert safe[0]["url"] == qr_url
    assert safe[0]["title"] == "Thanh toán QR"


def test_merge_then_filter_prefers_qr_over_title_clash(shop_row, db):
    conv = _conv(db, shop_row)
    qr_url = "https://img.vietqr.io/image/970422-0123456789-compact2.png?amount=150000&addInfo=DH1"
    pay = {"title": "Thanh toán QR", "type": "url", "url": qr_url}
    model = [
        {"title": "Thanh toán QR", "type": "url", "url": "https://nanatest.example/fake"},
        {"title": "Xem giá", "type": "url", "url": "https://nanatest.example/gia"},
    ]
    merged = _merge_qr_button(model, pay)
    assert sum(1 for b in merged if (b.get("title") or "").casefold() == "thanh toán qr") == 1
    assert any(b.get("url") == qr_url for b in merged)
    safe, _style = _filter_buttons(
        db, shop_row, conv, KNOWLEDGE, buttons=merged, button_style=care_buttons.TEMPLATE,
        said="thanh toán", extra_allowed={150000}, extra_allowed_links={qr_url}, qr_url=qr_url,
    )
    assert any(b.get("url") == qr_url for b in safe)


# ---------------------------------------------------------------- plan gating (#197)
def test_loyalty_tools_locked_on_free_plan(shop_row, db):
    from app.shop.agent import run_agent
    from app.shop.agent.tools import LOYALTY_LOCKED, ToolContext, check_voucher, get_points
    from app.shop.llm import AgentTurn, LLMProvider, ReplyResult, ToolCall

    shop_row.plan, shop_row.plan_expires_at, shop_row.is_trial = "free", None, False
    db.commit()
    conv = _conv(db, shop_row, "free-loyalty")
    ctx = ToolContext(
        db=db, shop=shop_row, conv=conv, knowledge=KNOWLEDGE,
        now=datetime.now(timezone.utc), user_text="mã SALE10",
    )
    assert check_voucher(ctx, {"code": "SALE10"})["message"] == LOYALTY_LOCKED
    assert get_points(ctx, {})["message"] == LOYALTY_LOCKED

    class Scripted(LLMProvider):
        name = "scripted"
        supports_tools = True

        def __init__(self):
            self.tools_seen = None

        def generate_reply(self, req):
            return ReplyResult(reply_text="ok")

        def generate_agent_turn(self, messages, tools, *, timeout_s=8.0):
            self.tools_seen = [t["function"]["name"] for t in tools]
            return AgentTurn(tool_calls=[ToolCall("1", "check_voucher", {"code": "SALE10"})])

    provider = Scripted()
    out = run_agent(
        db, shop_row, conv, knowledge=KNOWLEDGE, history=[], user_text="mã SALE10",
        provider=provider, now=datetime.now(timezone.utc),
    )
    assert provider.tools_seen is not None
    assert "check_voucher" not in provider.tools_seen
    assert "apply_voucher" not in provider.tools_seen
    assert "get_points" not in provider.tools_seen
    lead = next(t for t in (out.trace.get("tools") or []) if t["name"] == "check_voucher")
    assert lead["ok"] is False
    assert "Pro" in (lead.get("result") or "")


def test_free_footer_appended_on_agent_reply(shop_row, db, monkeypatch):
    """Free plan branded footer still applies after agent replies (via _deliver)."""
    from app.shop.engine import FREE_FOOTER, handle_customer_message
    from app.shop.llm import AgentTurn, LLMProvider, ReplyResult, set_provider

    monkeypatch.delenv("NANA_AGENT_MODE", raising=False)
    care_settings.save(db, shop_row.id, {**care_settings.load(db, shop_row.id), "agent_mode": True})
    shop_row.plan, shop_row.plan_expires_at, shop_row.is_trial = "free", None, False
    db.commit()

    class Done(LLMProvider):
        name = "done"
        supports_tools = True

        def generate_reply(self, req):
            return ReplyResult(reply_text="legacy")

        def generate_agent_turn(self, messages, tools, *, timeout_s=8.0):
            return AgentTurn(content="Dạ sản phẩm còn hàng ạ")

    sent: list[str] = []
    set_provider(Done())
    handle_customer_message(
        db, shop_row, page=None, psid="footer-1", text="còn hàng không", mid="m-footer",
        send=sent.append, channel="playground", knowledge=KNOWLEDGE,
    )
    assert sent and FREE_FOOTER.strip() in sent[0]
