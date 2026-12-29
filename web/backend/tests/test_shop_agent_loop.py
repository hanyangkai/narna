"""Tool-calling shop agent: multi-step loop, safety, quota once, provider fallback."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from app.shop.agent import agent_mode_enabled, run_agent
from app.shop.agent.flags import env_allows
from app.shop.agent.tools import ToolContext, search_products
from app.shop.care import settings as care_settings
from app.shop.engine import handle_customer_message
from app.shop.knowledge import normalize_knowledge, save_knowledge
from app.shop.llm import AgentTurn, LLMProvider, ReplyRequest, ReplyResult, ToolCall, set_provider
from app.shop.models import Shop, ShopConversation, ShopMessage
from app.shop.orders import load_draft
from app.shop.usage import get_billing


KNOWLEDGE = normalize_knowledge({
    "shop_name": "Nana Test",
    "business_type": "retail",
    "tone": "thân thiện",
    "shipping_policy": "Ship nội thành 30.000đ",
    "products": [
        {"name": "Sữa rửa mặt", "price": 150000, "aliases": ["srm"], "stock": 5},
        {"name": "Kem dưỡng", "price": 220000},
    ],
    "faq": [{"q": "Giờ mở cửa", "a": "9h-21h"}],
})


class ScriptedAgent(LLMProvider):
    """Emits a fixed sequence of agent turns, then falls back for generate_reply."""

    name = "scripted"
    supports_tools = True

    def __init__(self, turns: list[AgentTurn], reply: ReplyResult | None = None):
        self.turns = list(turns)
        self.calls = 0
        self.reply = reply or ReplyResult(reply_text="Dạ fallback ạ", intent="other")
        self.model = "script-1"

    def generate_reply(self, req: ReplyRequest) -> ReplyResult:
        return self.reply

    def generate_agent_turn(self, messages, tools, *, timeout_s=8.0) -> AgentTurn:
        if self.calls >= len(self.turns):
            return AgentTurn(content="Dạ em hết bước ạ")
        turn = self.turns[self.calls]
        self.calls += 1
        return turn


class NoToolsProvider(LLMProvider):
    name = "no-tools"
    supports_tools = False

    def generate_reply(self, req: ReplyRequest) -> ReplyResult:
        return ReplyResult(
            reply_text="Dạ single-call ạ", intent="faq",
            trace={"provider": "no-tools", "model": "x", "tokensIn": 1, "tokensOut": 1, "ms": 1},
        )


@pytest.fixture()
def shop_row(make_shop, db):
    helper = make_shop("bebe")
    shop = db.get(Shop, helper.id)
    save_knowledge(db, shop.id, KNOWLEDGE)
    care_settings.save(db, shop.id, {**care_settings.load(db, shop.id), "agent_mode": True})
    return shop


def _conv(db, shop, psid="u1"):
    conv = ShopConversation(shop_id=shop.id, psid=psid, channel="playground", customer_name="")
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def test_env_allows_shop_ids(monkeypatch):
    monkeypatch.setenv("NANA_AGENT_MODE", "10,20")
    assert env_allows(10) is True
    assert env_allows(99) is False
    monkeypatch.setenv("NANA_AGENT_MODE", "true")
    assert env_allows(1) is True
    monkeypatch.delenv("NANA_AGENT_MODE", raising=False)
    assert env_allows(1) is None


def test_agent_mode_flag_default_off(shop_row, db, monkeypatch):
    monkeypatch.delenv("NANA_AGENT_MODE", raising=False)
    care_settings.save(db, shop_row.id, {**care_settings.load(db, shop_row.id), "agent_mode": False})
    assert agent_mode_enabled(db, shop_row) is False
    care_settings.save(db, shop_row.id, {**care_settings.load(db, shop_row.id), "agent_mode": True})
    assert agent_mode_enabled(db, shop_row) is True


def test_provider_without_tools_falls_back(shop_row, db):
    conv = _conv(db, shop_row)
    out = run_agent(
        db, shop_row, conv, knowledge=KNOWLEDGE, history=[], user_text="giá srm",
        provider=NoToolsProvider(), now=datetime.now(timezone.utc),
    )
    assert out.fallback and not out.used_agent


def test_product_lookup_then_order_multi_step(shop_row, db):
    conv = _conv(db, shop_row)
    provider = ScriptedAgent([
        AgentTurn(tool_calls=[ToolCall("1", "search_products", {"query": "sữa rửa mặt"})]),
        AgentTurn(tool_calls=[ToolCall("2", "create_or_update_order_draft", {
            "customer_name": "Lan", "phone": "0912345678", "address": "12 Lê Lợi Q1",
            "items": [{"name": "Sữa rửa mặt", "qty": 1}],
        })]),
        AgentTurn(tool_calls=[ToolCall("3", "confirm_order", {})]),
        AgentTurn(content="Dạ shop đã lên đơn Sữa rửa mặt giá 150.000đ cho mình ạ."),
    ])
    out = run_agent(
        db, shop_row, conv, knowledge=KNOWLEDGE, history=[], user_text="mua sữa rửa mặt",
        provider=provider, now=datetime.now(timezone.utc),
    )
    assert not out.fallback
    assert out.order is not None and out.order_created
    assert out.order.total_amount == 150000
    assert 150000 in out.allowed_amounts
    assert "150.000" in out.reply_text
    assert len(out.trace["tools"]) == 3
    assert out.trace["path"] == "agent"


def test_missing_phone_asks_for_phone(shop_row, db):
    conv = _conv(db, shop_row)
    provider = ScriptedAgent([
        AgentTurn(tool_calls=[ToolCall("1", "create_or_update_order_draft", {
            "items": [{"name": "Sữa rửa mặt", "qty": 1}], "customer_name": "Lan",
        })]),
        AgentTurn(tool_calls=[ToolCall("2", "confirm_order", {})]),
        AgentTurn(content="Dạ mình cho shop xin thêm số điện thoại để lên đơn nhé ạ."),
    ])
    out = run_agent(
        db, shop_row, conv, knowledge=KNOWLEDGE, history=[], user_text="mua srm tên Lan",
        provider=provider, now=datetime.now(timezone.utc),
    )
    assert out.order is None
    assert not out.order_created
    draft = load_draft(conv)
    assert draft.get("items") and not draft.get("phone")
    assert "điện thoại" in out.reply_text.lower()


def test_price_in_reply_must_match_tool_data(shop_row, db):
    conv = _conv(db, shop_row)
    ctx = ToolContext(
        db=db, shop=shop_row, conv=conv, knowledge=KNOWLEDGE,
        now=datetime.now(timezone.utc), user_text="giá",
    )
    result = search_products(ctx, {"query": "Sữa rửa mặt"})
    assert result["matches"][0]["price"] == 150000
    assert 150000 in ctx.allowed_amounts


def test_handoff_tool_stops_loop(shop_row, db):
    conv = _conv(db, shop_row)
    provider = ScriptedAgent([
        AgentTurn(tool_calls=[ToolCall("1", "handoff_to_human", {
            "reason": "complaint", "reply": "model should not be shown",
        })]),
        AgentTurn(content="should not run"),
    ])
    out = run_agent(
        db, shop_row, conv, knowledge=KNOWLEDGE, history=[], user_text="tôi muốn khiếu nại",
        provider=provider, now=datetime.now(timezone.utc),
    )
    assert out.handoff and out.handoff_reason == "complaint"
    assert provider.calls == 1
    assert out.reply_text == "" and out.handoff_reply == ""  # engine uses shop handoff_message


def test_step_cap(shop_row, db):
    conv = _conv(db, shop_row)
    endless = [AgentTurn(tool_calls=[ToolCall(str(i), "get_points", {})]) for i in range(10)]
    provider = ScriptedAgent(endless)
    out = run_agent(
        db, shop_row, conv, knowledge=KNOWLEDGE, history=[], user_text="điểm",
        provider=provider, now=datetime.now(timezone.utc), max_steps=5,
    )
    assert provider.calls == 5
    assert len(out.trace["tools"]) == 5


def test_engine_agent_path_and_quota_once(shop_row, db, monkeypatch):
    monkeypatch.delenv("NANA_AGENT_MODE", raising=False)
    provider = ScriptedAgent([
        AgentTurn(tool_calls=[ToolCall("1", "get_product", {"name": "Sữa rửa mặt"})]),
        AgentTurn(content="Dạ Sữa rửa mặt giá 150.000đ ạ."),
    ])
    set_provider(provider)
    now = datetime.now(timezone.utc)
    before = get_billing(db, shop_row, now).session_used_micros
    sent = []
    res = handle_customer_message(
        db, shop_row, page=None, psid="agent-q", text="giá sữa rửa mặt", mid="m-agent-1",
        send=sent.append, channel="playground", knowledge=KNOWLEDGE,
    )
    assert res.status == "replied" and res.counted
    assert sent and "150.000" in sent[0]
    bot = db.query(ShopMessage).filter_by(role="bot").order_by(ShopMessage.id.desc()).first()
    meta = json.loads(bot.meta_json)
    assert meta["trace"]["path"] == "agent"
    assert meta["trace"]["tools"]
    after = get_billing(db, shop_row, now).session_used_micros
    assert after > before


def test_engine_falls_back_when_provider_lacks_tools(shop_row, db, monkeypatch):
    monkeypatch.delenv("NANA_AGENT_MODE", raising=False)
    set_provider(NoToolsProvider())
    sent = []
    res = handle_customer_message(
        db, shop_row, page=None, psid="fb1", text="giá sữa rửa mặt bao nhiêu", mid="m-fb-1",
        send=sent.append, channel="playground", knowledge=KNOWLEDGE,
    )
    assert res.status == "replied"
    assert "single-call" in (res.reply or "")
    bot = db.query(ShopMessage).filter_by(role="bot").order_by(ShopMessage.id.desc()).first()
    assert json.loads(bot.meta_json)["trace"]["path"] == "model"


def test_invented_price_blocked_even_in_agent_mode(shop_row, db, monkeypatch):
    monkeypatch.delenv("NANA_AGENT_MODE", raising=False)
    provider = ScriptedAgent([
        AgentTurn(tool_calls=[ToolCall("1", "search_products", {"query": "Sữa rửa mặt"})]),
        AgentTurn(content="Dạ Sữa rửa mặt giá 99.000đ thôi ạ."),
    ])
    set_provider(provider)
    sent = []
    res = handle_customer_message(
        db, shop_row, page=None, psid="bad-price", text="giá srm", mid="m-bad-1",
        send=sent.append, channel="playground", knowledge=KNOWLEDGE,
    )
    assert res.status == "handoff"
    assert res.reason
