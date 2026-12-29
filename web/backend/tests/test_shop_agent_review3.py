"""Third review fixes: owner auth identity, timeouts, service pages, stale QR, ASCII payout."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from app.shop import payout as shop_payout
from app.shop.access import ShopAuth, authenticate_shop, get_shop_auth
from app.shop.agent import run_agent
from app.shop.agent.tools import (
    SERVICE_READ_TOOLS,
    ToolContext,
    apply_voucher,
    create_or_update_order_draft,
    create_payment_qr,
)
from app.shop.care import settings as care_settings
from app.shop.engine import (
    LEGACY_FALLBACK_CAP_S,
    _fresh_payment_qr,
    _merge_qr_button,
    handle_customer_message,
)
from app.shop.knowledge import normalize_knowledge, save_knowledge
from app.shop.llm import AgentTurn, LLMProvider, ReplyRequest, ReplyResult, ToolCall, set_provider
from app.shop.llm.http_providers import FallbackProvider, RoutedProvider
from app.shop.models import Shop, ShopConversation, ShopOrder
from app.shop.orders import compute_total


KNOWLEDGE = normalize_knowledge({
    "shop_name": "Nana Test",
    "business_type": "retail",
    "handoff_message": "Dạ shop đang chuyển nhân viên hỗ trợ mình ạ.",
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
        self.reply_within_timeouts: list[float] = []

    def generate_reply(self, req: ReplyRequest) -> ReplyResult:
        return self.reply

    def generate_reply_within(self, req: ReplyRequest, *, timeout_s: float = 20.0) -> ReplyResult:
        self.reply_within_timeouts.append(timeout_s)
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


# ---------------------------------------------------------------- 1. owner auth identity
def test_payout_denied_unless_positively_owner(make_shop, client, db):
    shop = make_shop("bebe")
    created = shop.post("/members", {"name": "Mgr", "email": "mgr-r3@example.com", "role": "manager"})
    assert created.status_code == 200
    mid = created.json()["member"]["id"]
    assert shop.post(f"/members/{mid}/password", {"password": "mgr-pass-99"}).status_code == 200
    login = client.post("/v1/shop/member-login", json={"email": "mgr-r3@example.com", "password": "mgr-pass-99"})
    key = login.json()["apiKey"]

    # Every accepted Authorization header format must still deny managers.
    formats = [
        {"Authorization": f"Bearer {key}"},
        {"Authorization": f"bearer {key}"},
        {"Authorization": f"BEARER {key}"},
        {"authorization": f"Bearer {key}"},
    ]
    for headers in formats:
        denied = client.put(
            shop.url("/care/settings"),
            headers=headers,
            json={"payout": {"bank_id": "970422", "account_no": "0123456789", "account_name": "HACK"}},
        )
        assert denied.status_code == 403, (headers, denied.text)

    # Owner (shop helper headers) still allowed
    ok = shop.put("/care/settings", {
        "payout": {"bank_id": "970422", "account_no": "0123456789", "account_name": "OWNER"},
    })
    assert ok.status_code == 200
    assert ok.json()["settings"]["payout"]["account_name"] == "OWNER"


def test_shop_auth_role_from_same_credential_parse(make_shop, client, db):
    """authenticate_shop returns role; payout check must use that, not a second header parse."""
    shop = make_shop("bebe")
    created = shop.post("/members", {"name": "Mgr", "email": "mgr-auth@example.com", "role": "manager"})
    mid = created.json()["member"]["id"]
    shop.post(f"/members/{mid}/password", {"password": "mgr-pass-88"})
    login = client.post("/v1/shop/member-login", json={"email": "mgr-auth@example.com", "password": "mgr-pass-88"})
    key = login.json()["apiKey"]

    from fastapi.security import HTTPAuthorizationCredentials
    from starlette.requests import Request

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=key)
    # Build a minimal scope for Request
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": "PUT", "path": f"/v1/shop/shops/{shop.id}/care/settings",
        "raw_path": f"/v1/shop/shops/{shop.id}/care/settings".encode(),
        "root_path": "", "scheme": "http", "server": ("test", 80), "client": ("1.1.1.1", 123),
        "headers": [(b"authorization", f"Bearer {key}".encode())], "query_string": b"",
    }
    req = Request(scope)
    auth = authenticate_shop(req, creds, db)
    assert isinstance(auth, ShopAuth)
    assert auth.role == "manager"
    assert auth.is_owner is False


def test_payout_rejects_unicode_digits_and_keeps_ascii_after_strip():
    with pytest.raises(shop_payout.PayoutValidationError):
        shop_payout.validate_payout({
            "bank_id": "٩٧٠٤٢٢",  # Arabic-Indic digits
            "account_no": "0123456789", "account_name": "A",
        })
    ok = shop_payout.validate_payout({
        "bank_id": " 970422 ", "account_no": " 0123456789 ", "account_name": "SHOP",
    })
    assert ok["bank_id"] == "970422"
    assert ok["account_no"] == "0123456789"


# ---------------------------------------------------------------- 2. timeouts
def test_transport_timeout_does_not_block_on_executor_exit():
    from app.shop.http import transport_with_timeout, urllib_transport

    def slow_base(method, url, payload, headers):
        time.sleep(1.2)
        return {"ok": True}

    # Non-urllib path: wall-clock after return
    timed = transport_with_timeout(slow_base, 0.5)
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        timed("POST", "https://example.com", {}, {})
    # Must return promptly after detecting overrun (not wait the full 1.2s again)
    assert time.monotonic() - started < 1.5

    # urllib path: shutdown(wait=False) — mock submit/result
    calls = {"shutdown_wait": None}

    class FakeFuture:
        def result(self, timeout=None):
            time.sleep(0.05)
            raise TimeoutError("simulated")  # will be wrapped — use FuturesTimeout
        def cancel(self):
            return True

    from concurrent.futures import TimeoutError as FuturesTimeout

    class FakeFutureTimeout:
        def result(self, timeout=None):
            raise FuturesTimeout()
        def cancel(self):
            return True

    class FakePool:
        def submit(self, *a, **k):
            return FakeFutureTimeout()
        def shutdown(self, wait=True, cancel_futures=False):
            calls["shutdown_wait"] = wait
            calls["cancel_futures"] = cancel_futures

    with patch("app.shop.http.ThreadPoolExecutor", return_value=FakePool()):
        timed_u = transport_with_timeout(urllib_transport, 0.5)
        with pytest.raises(TimeoutError):
            timed_u("POST", "https://example.com", {}, {})
    assert calls["shutdown_wait"] is False
    assert calls["cancel_futures"] is True


def test_fallback_passes_remaining_to_generate_reply_within():
    seen: list[float] = []

    class Child(LLMProvider):
        name = "child"
        def generate_reply(self, req):
            return ReplyResult(reply_text="a", handoff_reason="llm_empty")
        def generate_reply_within(self, req, *, timeout_s=20.0):
            seen.append(timeout_s)
            time.sleep(0.08)
            raise TimeoutError("boom")

    class Child2(LLMProvider):
        name = "child2"
        def generate_reply(self, req):
            return ReplyResult(reply_text="b")
        def generate_reply_within(self, req, *, timeout_s=20.0):
            seen.append(timeout_s)
            return ReplyResult(reply_text="ok")

    fb = FallbackProvider([Child(), Child2()])
    req = ReplyRequest(system_prompt="s", history=[], user_text="hi", knowledge={})
    res = fb.generate_reply_within(req, timeout_s=0.25)
    assert res.reply_text == "ok"
    assert len(seen) == 2
    assert seen[1] < seen[0]  # remaining passed, not a fresh full budget


def test_routed_provider_has_generate_reply_within():
    class Small(LLMProvider):
        name = "small"
        def generate_reply(self, req):
            return ReplyResult(reply_text="easy")
        def generate_reply_within(self, req, *, timeout_s=20.0):
            return ReplyResult(reply_text=f"easy-{timeout_s:.2f}")

    class Large(LLMProvider):
        name = "large"
        def generate_reply(self, req):
            return ReplyResult(reply_text="hard")
        def generate_reply_within(self, req, *, timeout_s=20.0):
            return ReplyResult(reply_text=f"hard-{timeout_s:.2f}")

    routed = RoutedProvider(Small(), Large())
    easy = ReplyRequest(system_prompt="s", history=[], user_text="hi", knowledge={}, hard=False)
    hard = ReplyRequest(system_prompt="s", history=[], user_text="hard q", knowledge={}, hard=True)
    assert routed.generate_reply_within(easy, timeout_s=3.0).reply_text.startswith("easy-")
    out = routed.generate_reply_within(hard, timeout_s=3.0).reply_text
    assert "hard" in out or "easy" in out


def test_agent_loop_discards_late_final_text(shop_row, db):
    class LateFinal(ScriptedAgent):
        def generate_agent_turn(self, messages, tools, *, timeout_s=8.0):
            self.last_timeouts.append(timeout_s)
            time.sleep(0.12)
            return AgentTurn(content="Dạ trả lời muộn ạ")

    provider = LateFinal([])
    conv = _conv(db, shop_row)
    out = run_agent(
        db, shop_row, conv, knowledge=KNOWLEDGE, history=[], user_text="giá",
        provider=provider, now=datetime.now(timezone.utc), budget_s=0.1, step_timeout_s=0.08,
    )
    # Late final text discarded → fallback or handoff, not the late reply as a clean finish
    assert out.reply_text != "Dạ trả lời muộn ạ"
    assert out.fallback or out.handoff


# ---------------------------------------------------------------- 3. legacy cap only on agent fallback
def test_agent_off_does_not_use_legacy_cap(shop_row, db, monkeypatch):
    monkeypatch.delenv("NANA_AGENT_MODE", raising=False)
    care_settings.save(db, shop_row.id, {**care_settings.load(db, shop_row.id), "agent_mode": False})
    provider = ScriptedAgent([])
    set_provider(provider)
    handle_customer_message(
        db, shop_row, page=None, psid="cap-off", text="giá srm", mid="m-cap-off",
        send=lambda t: None, channel="playground", knowledge=KNOWLEDGE,
    )
    # Agent off → generate_reply, not generate_reply_within with the 8s cap
    assert provider.reply_within_timeouts == []


def test_agent_fallback_uses_legacy_cap(shop_row, db, monkeypatch):
    monkeypatch.delenv("NANA_AGENT_MODE", raising=False)

    class NoToolsThenReply(ScriptedAgent):
        supports_tools = False  # forces agent fallback immediately

    provider = NoToolsThenReply([])
    set_provider(provider)
    handle_customer_message(
        db, shop_row, page=None, psid="cap-on", text="giá srm", mid="m-cap-on",
        send=lambda t: None, channel="playground", knowledge=KNOWLEDGE,
    )
    assert provider.reply_within_timeouts
    assert provider.reply_within_timeouts[0] <= LEGACY_FALLBACK_CAP_S + 0.01


# ---------------------------------------------------------------- 4. service pages
def test_all_service_pages_get_readonly_tools(shop_row, db):
    k = normalize_knowledge({
        "shop_name": "Spa", "business_type": "service",
        "handoff_message": "Dạ chuyển NV ạ.",
        # No redirect_rules — still must be read-only
        "products": [{"name": "Gội đầu", "price": 100000}],
    })
    assert "capture_lead" not in SERVICE_READ_TOOLS
    provider = ScriptedAgent([
        AgentTurn(tool_calls=[ToolCall("1", "create_or_update_order_draft", {
            "phone": "0912345678", "items": [{"name": "Gội đầu", "qty": 1}],
        })]),
        AgentTurn(content="Dạ xong ạ."),
    ])
    conv = _conv(db, shop_row, "svc-all")
    out = run_agent(
        db, shop_row, conv, knowledge=k, history=[], user_text="đặt lịch",
        provider=provider, now=datetime.now(timezone.utc),
    )
    assert not out.order_created
    tools = out.trace.get("tools") or []
    if tools:
        assert any("not_allowed" in (t.get("result") or "") or t.get("ok") is False for t in tools)


def test_capture_lead_off_on_service_even_with_lead_confirm_reply(shop_row, db):
    """lead_confirm_reply only controls a confirmation line — it must not unlock capture_lead on service."""
    k = normalize_knowledge({
        "shop_name": "Spa", "business_type": "service",
        "handoff_message": "Dạ chuyển NV ạ.",
        "products": [{"name": "Gội", "price": 100000}],
    })
    care_settings.save(db, shop_row.id, {**care_settings.load(db, shop_row.id), "lead_confirm_reply": True})
    provider = ScriptedAgent([
        AgentTurn(tool_calls=[ToolCall("1", "capture_lead", {"phone": "0912345678"})]),
        AgentTurn(content="Dạ đã ghi ạ."),
    ])
    conv = _conv(db, shop_row, "svc-lead")
    out = run_agent(
        db, shop_row, conv, knowledge=k, history=[], user_text="sđt 0912345678",
        provider=provider, now=datetime.now(timezone.utc),
    )
    tools = [t["name"] for t in (out.trace.get("tools") or [])]
    assert "capture_lead" in tools
    lead_tool = next(t for t in out.trace["tools"] if t["name"] == "capture_lead")
    assert lead_tool["ok"] is False
    assert "not_allowed" in (lead_tool.get("result") or "")


def test_legacy_path_creates_orders_for_service_when_agent_off(shop_row, db, monkeypatch):
    """Agent-off shops keep pre-agent legacy order extraction for all business types."""
    monkeypatch.delenv("NANA_AGENT_MODE", raising=False)
    care_settings.save(db, shop_row.id, {**care_settings.load(db, shop_row.id), "agent_mode": False})
    k = normalize_knowledge({
        "shop_name": "Spa", "business_type": "service",
        "handoff_message": "Dạ chuyển NV ạ.",
        "products": [{"name": "Gội đầu", "price": 100000}],
    })
    save_knowledge(db, shop_row.id, k)
    provider = ScriptedAgent([], reply=ReplyResult(
        reply_text="Dạ đặt lịch giúp shop nhé",
        intent="order",
        order={"phone": "0912345678", "customer_name": "Lan",
               "items": [{"name": "Gội đầu", "qty": 1}]},
    ))
    set_provider(provider)
    before = db.query(ShopOrder).filter_by(shop_id=shop_row.id).count()
    handle_customer_message(
        db, shop_row, page=None, psid="svc-ord", text="đặt gội đầu", mid="m-svc-ord",
        send=lambda t: None, channel="playground", knowledge=k,
    )
    after = db.query(ShopOrder).filter_by(shop_id=shop_row.id).count()
    assert after == before + 1


def test_agent_fallback_blocks_orders_on_service(shop_row, db, monkeypatch):
    """When the agent falls back on a service page, do not create orders from legacy JSON."""
    monkeypatch.delenv("NANA_AGENT_MODE", raising=False)

    class NoTools(ScriptedAgent):
        supports_tools = False

    care_settings.save(db, shop_row.id, {**care_settings.load(db, shop_row.id), "agent_mode": True})
    k = normalize_knowledge({
        "shop_name": "Spa", "business_type": "service",
        "handoff_message": "Dạ chuyển NV ạ.",
        "products": [{"name": "Gội đầu", "price": 100000}],
    })
    save_knowledge(db, shop_row.id, k)
    provider = NoTools([], reply=ReplyResult(
        reply_text="Dạ đặt lịch giúp shop nhé",
        intent="order",
        order={"phone": "0912345678", "items": [{"name": "Gội đầu", "qty": 1}]},
    ))
    set_provider(provider)
    before = db.query(ShopOrder).filter_by(shop_id=shop_row.id).count()
    handle_customer_message(
        db, shop_row, page=None, psid="svc-fb", text="đặt gội đầu", mid="m-svc-fb",
        send=lambda t: None, channel="playground", knowledge=k,
    )
    after = db.query(ShopOrder).filter_by(shop_id=shop_row.id).count()
    assert after == before


# ---------------------------------------------------------------- 5. stale QR
def test_stale_qr_dropped_when_order_total_changes(shop_row, db):
    conv = _conv(db, shop_row)
    order = _order(db, shop_row, conv, price=200000)
    ctx = ToolContext(db=db, shop=shop_row, conv=conv, knowledge=KNOWLEDGE,
                      now=datetime.now(timezone.utc), user_text="qr")
    out = create_payment_qr(ctx, {})
    assert out["ok"] and ctx.payment_qr_url and ctx.payment_qr_order_id == order.id
    old_url, old_amount, old_oid = ctx.payment_qr_url, ctx.payment_qr_amount, ctx.payment_qr_order_id

    # Mutate order total (simulating voucher / edit) — must drop, not resend a new amount under the old mint.
    order.total_amount = 100000
    db.commit()
    db.refresh(order)

    fresh_url, fresh_amount = _fresh_payment_qr(
        db, shop_row, order, old_url, old_amount, old_oid,
    )
    assert fresh_url == "" and fresh_amount == 0


def test_invalidate_qr_on_draft_update(shop_row, db):
    conv = _conv(db, shop_row)
    _order(db, shop_row, conv)
    ctx = ToolContext(db=db, shop=shop_row, conv=conv, knowledge=KNOWLEDGE,
                      now=datetime.now(timezone.utc), user_text="qr")
    assert create_payment_qr(ctx, {})["ok"]
    assert ctx.payment_qr_url and ctx.payment_qr_order_id
    create_or_update_order_draft(ctx, {"items": [{"name": "Sữa rửa mặt", "qty": 2}]})
    assert ctx.payment_qr_url == ""
    assert ctx.payment_qr_amount == 0
    assert ctx.payment_qr_order_id == 0


def test_fresh_qr_dropped_when_paid(shop_row, db):
    from app.shop.crm.models import CrmOrderExt

    conv = _conv(db, shop_row)
    order = _order(db, shop_row, conv)
    ctx = ToolContext(db=db, shop=shop_row, conv=conv, knowledge=KNOWLEDGE,
                      now=datetime.now(timezone.utc), user_text="qr")
    assert create_payment_qr(ctx, {})["ok"]
    db.add(CrmOrderExt(shop_id=shop_row.id, order_id=order.id, payment_status="paid",
                       paid_amount=order.total_amount))
    db.commit()
    url, amount = _fresh_payment_qr(
        db, shop_row, order, ctx.payment_qr_url, ctx.payment_qr_amount, ctx.payment_qr_order_id,
    )
    assert url == "" and amount == 0


def test_fresh_qr_dropped_when_order_id_mismatches(shop_row, db):
    conv = _conv(db, shop_row)
    order_a = _order(db, shop_row, conv, price=150000)
    order_b = _order(db, shop_row, _conv(db, shop_row, "u-other"), price=150000)
    ctx = ToolContext(db=db, shop=shop_row, conv=conv, knowledge=KNOWLEDGE,
                      now=datetime.now(timezone.utc), user_text="qr")
    assert create_payment_qr(ctx, {})["ok"]
    url, amount = _fresh_payment_qr(
        db, shop_row, order_b, ctx.payment_qr_url, ctx.payment_qr_amount, order_a.id,
    )
    assert url == "" and amount == 0


# ---------------------------------------------------------------- 6. QR button wins over model buttons
def test_merge_qr_button_drops_model_when_full():
    pay = {"title": "Thanh toán QR", "type": "url", "url": "https://img.vietqr.io/x"}
    model = [
        {"title": "A", "type": "url", "url": "https://nanatest.example/a"},
        {"title": "B", "type": "url", "url": "https://nanatest.example/b"},
        {"title": "C", "type": "url", "url": "https://nanatest.example/c"},
    ]
    merged = _merge_qr_button(model, pay)
    assert merged == [pay]

    # When there is room, keep model + QR
    merged2 = _merge_qr_button(model[:1], pay)
    assert pay in merged2 and len(merged2) == 2


def test_merge_qr_button_keeps_qr_on_title_clash():
    pay = {"title": "Thanh toán QR", "type": "url", "url": "https://img.vietqr.io/x"}
    model = [
        {"title": "thanh toán qr", "type": "url", "url": "https://nanatest.example/phish"},
        {"title": "Xem shop", "type": "url", "url": "https://nanatest.example/"},
    ]
    merged = _merge_qr_button(model, pay)
    assert pay in merged
    assert not any((b.get("url") or "").endswith("/phish") for b in merged)
    assert any(b.get("title") == "Xem shop" for b in merged)
