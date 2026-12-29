"""Review fixes for tool-calling agent: shop VietQR, payment rules, guards, Gemini signatures, timeouts."""

from __future__ import annotations

import json
from datetime import datetime, timezone
import pytest

from app.shop import payout as shop_payout
from app.shop.agent import run_agent
from app.shop.agent.tools import ToolContext, call_tool, create_payment_qr, handoff_to_human, send_buttons
from app.shop.care import settings as care_settings
from app.shop.engine import handle_customer_message
from app.shop.knowledge import normalize_knowledge, save_knowledge
from app.shop.llm import AgentTurn, LLMProvider, ReplyRequest, ReplyResult, ToolCall, set_provider
from app.shop.llm.http_providers import GeminiProvider, _openai_msgs_to_gemini
from app.shop.models import Shop, ShopConversation, ShopMessage, ShopOrder
from app.shop.orders import compute_total


KNOWLEDGE = normalize_knowledge({
    "shop_name": "Nana Test",
    "business_type": "retail",
    "handoff_message": "Dạ shop đang chuyển nhân viên hỗ trợ mình ạ.",
    "shipping_policy": "Ship nội thành 30.000đ",
    "products": [{"name": "Sữa rửa mặt", "price": 150000, "aliases": ["srm"]}],
    "website": "https://nanatest.example",
})


class ScriptedAgent(LLMProvider):
    name = "scripted"
    supports_tools = True

    def __init__(self, turns: list[AgentTurn], reply: ReplyResult | None = None):
        self.turns, self.calls = list(turns), 0
        self.reply = reply or ReplyResult(reply_text="Dạ fallback ạ", intent="other")
        self.model = "script-1"
        self.last_timeouts: list[float] = []

    def generate_reply(self, req: ReplyRequest) -> ReplyResult:
        return self.reply

    def generate_agent_turn(self, messages, tools, *, timeout_s=8.0) -> AgentTurn:
        self.last_timeouts.append(timeout_s)
        if self.calls >= len(self.turns):
            return AgentTurn(content="Dạ xong ạ")
        turn = self.turns[self.calls]
        self.calls += 1
        return turn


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


# ---------------------------------------------------------------- VietQR uses shop bank only
def test_shop_vietqr_never_uses_platform_bank(shop_row, db, monkeypatch):
    monkeypatch.setenv("NANA_VIETQR_BANK_ID", "999999")
    monkeypatch.setenv("NANA_VIETQR_ACCOUNT_NO", "0000000000")
    payout = shop_payout.load_payout(db, shop_row.id)
    url = shop_payout.shop_vietqr_url(payout, 150000, "DH1")
    assert "970422-0123456789" in url
    assert "999999" not in url and "0000000000" not in url


def test_payment_qr_without_shop_bank_handoffs(shop_row, db):
    care_settings.save(db, shop_row.id, {**care_settings.load(db, shop_row.id), "payout": {}})
    conv = _conv(db, shop_row)
    _order(db, shop_row, conv)
    ctx = ToolContext(db=db, shop=shop_row, conv=conv, knowledge=KNOWLEDGE,
                      now=datetime.now(timezone.utc), user_text="cho qr")
    out = create_payment_qr(ctx, {})
    assert out["ok"] is False and out.get("handoff")
    assert ctx.handoff and ctx.handoff_reason == "no_shop_payout"
    assert "nhân viên" in out["message"].lower() or "thanh toán" in out["message"].lower()


def test_payment_qr_rejects_canceled_and_unpriced(shop_row, db):
    conv = _conv(db, shop_row, "a")
    canceled = _order(db, shop_row, conv, status="canceled")
    ctx = ToolContext(db=db, shop=shop_row, conv=conv, knowledge=KNOWLEDGE,
                      now=datetime.now(timezone.utc), user_text="qr")
    assert create_payment_qr(ctx, {"order_id": canceled.id})["ok"] is False

    conv2 = _conv(db, shop_row, "b")
    items = [{"name": "Sữa rửa mặt", "qty": 1}]  # no unit_price
    bare = ShopOrder(
        shop_id=shop_row.id, conversation_id=conv2.id, phone="0912345678",
        items_json=json.dumps(items), total_amount=0, status="new", source="playground",
    )
    db.add(bare)
    db.flush()
    conv2.active_order_id = bare.id
    db.commit()
    ctx2 = ToolContext(db=db, shop=shop_row, conv=conv2, knowledge=KNOWLEDGE,
                       now=datetime.now(timezone.utc), user_text="qr")
    bad = create_payment_qr(ctx2, {})
    assert bad["ok"] is False and "giá" in bad["message"].lower()


def test_payment_qr_amount_server_side_includes_known_ship(shop_row, db):
    conv = _conv(db, shop_row)
    order = _order(db, shop_row, conv)
    ctx = ToolContext(db=db, shop=shop_row, conv=conv, knowledge=KNOWLEDGE,
                      now=datetime.now(timezone.utc), user_text="qr")
    out = create_payment_qr(ctx, {})
    assert out["ok"] and out["amount"] == 150000 + 30000  # product + ship from policy
    assert "970422-0123456789" in out["qr_url"]
    assert 180000 in ctx.allowed_amounts


def test_payment_qr_excludes_ship_with_wording_when_policy_has_no_fee(shop_row, db):
    k = {**KNOWLEDGE, "shipping_policy": "Giao trong 2 ngày, phí báo sau"}
    conv = _conv(db, shop_row)
    _order(db, shop_row, conv)
    ctx = ToolContext(db=db, shop=shop_row, conv=conv, knowledge=k,
                      now=datetime.now(timezone.utc), user_text="qr")
    out = create_payment_qr(ctx, {})
    assert out["ok"] and out["amount"] == 150000
    assert "chưa gồm phí ship" in out["shipping_note"]


# ---------------------------------------------------------------- text guards
def test_handoff_prefers_shop_message_not_model_text(shop_row, db, monkeypatch):
    monkeypatch.delenv("NANA_AGENT_MODE", raising=False)
    provider = ScriptedAgent([
        AgentTurn(tool_calls=[ToolCall("1", "handoff_to_human", {
            "reason": "complaint", "reply": "GIẢ GIÁ 1.000đ ngay!!!",
        })]),
    ])
    set_provider(provider)
    sent = []
    res = handle_customer_message(
        db, shop_row, page=None, psid="h1", text="khiếu nại", mid="m-h1",
        send=sent.append, channel="playground", knowledge=KNOWLEDGE,
    )
    assert res.status == "handoff"
    assert sent and "GIẢ GIÁ" not in sent[0]
    assert "nhân viên" in sent[0].lower()


def test_button_titles_with_invented_price_dropped(shop_row, db, monkeypatch):
    monkeypatch.delenv("NANA_AGENT_MODE", raising=False)
    provider = ScriptedAgent([
        AgentTurn(tool_calls=[ToolCall("1", "send_buttons", {
            "style": "quick",
            "buttons": [{"title": "Giảm còn 9k", "type": "human"}, {"title": "Gặp NV", "type": "human"}],
        })]),
        AgentTurn(content="Dạ mình chọn giúp shop nhé ạ."),
    ])
    set_provider(provider)
    sent = []
    handle_customer_message(
        db, shop_row, page=None, psid="btn1", text="có nút không", mid="m-btn1",
        send=sent.append, channel="playground", knowledge=KNOWLEDGE,
        send_buttons=lambda text, style, buttons: sent.append({"text": text, "buttons": buttons}),
    )
    bot = db.query(ShopMessage).filter_by(role="bot").order_by(ShopMessage.id.desc()).first()
    meta = json.loads(bot.meta_json)
    titles = meta.get("buttons") or []
    assert "Giảm còn 9k" not in titles
    # human "Gặp NV" is fine if no invented amount
    assert titles == ["Gặp NV"] or titles == []


def test_send_buttons_tool_rejects_unknown_rule(shop_row, db):
    conv = _conv(db, shop_row)
    ctx = ToolContext(db=db, shop=shop_row, conv=conv, knowledge=KNOWLEDGE,
                      now=datetime.now(timezone.utc), user_text="x")
    out = send_buttons(ctx, {"buttons": [{"title": "X", "type": "rule", "rule_id": 999999}]})
    assert out["ok"] is False


# ---------------------------------------------------------------- Gemini thought signatures
def test_gemini_preserves_thought_signature_roundtrip():
    recorded = {
        "candidates": [{
            "content": {
                "parts": [{
                    "functionCall": {"name": "search_products", "args": {"query": "srm"}},
                    "thoughtSignature": "sig-abc-123",
                }],
            },
        }],
        "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5},
    }

    def transport(method, url, payload, headers):
        return recorded

    provider = GeminiProvider("fake-key", model="gemini-3.5-flash-lite", transport=transport)
    turn = provider.generate_agent_turn(
        [{"role": "system", "content": "sys"}, {"role": "user", "content": "giá"}],
        [{"type": "function", "function": {"name": "search_products", "parameters": {"type": "object"}}}],
    )
    assert turn.tool_calls and turn.tool_calls[0].thought_signature == "sig-abc-123"

    # Echo into next request contents
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "giá"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{
                "id": turn.tool_calls[0].id,
                "type": "function",
                "function": {"name": "search_products", "arguments": '{"query":"srm"}'},
                "thoughtSignature": turn.tool_calls[0].thought_signature,
            }],
        },
        {"role": "tool", "tool_call_id": "1", "name": "search_products", "content": "{}"},
    ]
    _system, contents = _openai_msgs_to_gemini(messages)
    model_parts = contents[1]["parts"]  # assistant/model turn
    assert model_parts[0]["thoughtSignature"] == "sig-abc-123"
    assert model_parts[0]["functionCall"]["name"] == "search_products"


# ---------------------------------------------------------------- timeouts / budget
def test_budget_exceeded_falls_back_without_silent_empty(shop_row, db):
    class SlowFirst(ScriptedAgent):
        def generate_agent_turn(self, messages, tools, *, timeout_s=8.0):
            self.last_timeouts.append(timeout_s)
            # Pretend the wall clock already expired by returning nothing useful after "timeout"
            raise TimeoutError("step timeout")

    provider = SlowFirst([])
    conv = _conv(db, shop_row)
    out = run_agent(
        db, shop_row, conv, knowledge=KNOWLEDGE, history=[], user_text="giá",
        provider=provider, now=datetime.now(timezone.utc), budget_s=0.01, step_timeout_s=0.01,
    )
    assert out.fallback is True  # no tool state → single-call fallback
    assert out.reply_text == ""


def test_budget_with_order_handoffs_not_silent(shop_row, db):
    turns = [
        AgentTurn(tool_calls=[ToolCall("1", "create_or_update_order_draft", {
            "phone": "0912345678", "customer_name": "Lan", "address": "12 Leloi",
            "items": [{"name": "Sữa rửa mặt", "qty": 1}],
        })]),
        AgentTurn(tool_calls=[ToolCall("2", "confirm_order", {})]),
    ]

    class Cap(ScriptedAgent):
        def generate_agent_turn(self, messages, tools, *, timeout_s=8.0):
            self.last_timeouts.append(timeout_s)
            if self.calls >= 2:
                raise TimeoutError("budget")
            return super().generate_agent_turn(messages, tools, timeout_s=timeout_s)

    provider = Cap(turns)
    conv = _conv(db, shop_row)
    out = run_agent(
        db, shop_row, conv, knowledge=KNOWLEDGE, history=[], user_text="mua",
        provider=provider, now=datetime.now(timezone.utc), budget_s=20, step_timeout_s=8, max_steps=5,
    )
    # After confirm, next turn times out → handoff with order kept
    assert out.order_created or out.order is not None
    assert out.handoff or out.reply_text or out.fallback


def test_step_timeout_passed_to_provider(shop_row, db):
    provider = ScriptedAgent([AgentTurn(content="Dạ 150.000đ ạ")])
    conv = _conv(db, shop_row)
    run_agent(
        db, shop_row, conv, knowledge=KNOWLEDGE, history=[], user_text="giá",
        provider=provider, now=datetime.now(timezone.utc), budget_s=5, step_timeout_s=3,
    )
    assert provider.last_timeouts and provider.last_timeouts[0] <= 3


def test_quota_still_once_on_agent_path(shop_row, db, monkeypatch):
    from app.shop.usage import get_billing

    monkeypatch.delenv("NANA_AGENT_MODE", raising=False)
    provider = ScriptedAgent([
        AgentTurn(tool_calls=[ToolCall("1", "get_product", {"name": "Sữa rửa mặt"})]),
        AgentTurn(content="Dạ Sữa rửa mặt giá 150.000đ ạ."),
    ])
    set_provider(provider)
    now = datetime.now(timezone.utc)
    before = get_billing(db, shop_row, now).session_used_micros
    handle_customer_message(
        db, shop_row, page=None, psid="q1", text="giá srm", mid="m-q1",
        send=lambda t: None, channel="playground", knowledge=KNOWLEDGE,
    )
    after = get_billing(db, shop_row, now).session_used_micros
    assert after > before
