"""Messenger auto-reply, 10-turn memory, quota, human handoff, order extraction."""

import json
from datetime import datetime, timedelta, timezone

from conftest import exhaust_usage, fb_post, msg_event

from app.shop.llm import LLMProvider, ReplyRequest, ReplyResult, set_provider
from app.shop.llm.mock import MockProvider
from app.shop.models import Shop, ShopConversation, ShopMessage, ShopOrder
from app.shop.addons import telegram
from app.shop.plans import TYPICAL_REPLY_MICROS, plan_spec
from app.shop.usage import get_billing, quota_status

PAGE = "100069381623482"  # BEBE STORE


class SpyProvider(LLMProvider):
    name = "spy"

    def __init__(self, reply="Dạ bạn cần gì ạ?"):
        self.requests: list[ReplyRequest] = []
        self.reply = reply
        self.inner = MockProvider()

    def generate_reply(self, req):
        self.requests.append(req)
        return ReplyResult(reply_text=self.reply, intent="other")


def bebe(make_shop):
    shop = make_shop("bebe")
    shop.connect_page(PAGE)
    return shop


def say(client, text, psid="cus1", page=PAGE):
    r = fb_post(client, msg_event(page, psid, text))
    assert r.status_code == 200, r.text
    return r.json()["results"][0]


def test_known_price_gets_accurate_reply(client, make_shop, graph):
    bebe(make_shop)
    res = say(client, "Tã quần size XXL giá bao nhiêu shop?")
    assert res["status"] == "replied"
    text = graph.of("send_message")[-1]["text"]
    assert "139.000đ" in text and "XXL" in text


def test_ambiguous_product_lists_options_instead_of_guessing(client, make_shop, graph):
    bebe(make_shop)
    say(client, "tã quần giá sao")
    text = graph.of("send_message")[-1]["text"]
    assert "149.000đ" in text and "139.000đ" in text


def test_memory_keeps_exactly_last_10_customer_turns(client, make_shop, db):
    bebe(make_shop)
    spy = SpyProvider()
    set_provider(spy)
    for i in range(1, 16):
        say(client, f"tin nhắn số {i}")
    last = spy.requests[-1]
    customer_turns = [m["text"] for m in last.history if m["role"] == "customer"]
    assert customer_turns == [f"tin nhắn số {i}" for i in range(5, 15)]  # 10 turns, current msg excluded
    assert last.user_text == "tin nhắn số 15"
    assert any(m["role"] == "bot" for m in last.history)
    # nothing is lost from storage, only from the model context
    assert db.query(ShopMessage).filter(ShopMessage.role == "customer").count() == 15


def test_system_prompt_contains_knowledge_and_hard_rules(client, make_shop):
    bebe(make_shop)
    spy = SpyProvider()
    set_provider(spy)
    say(client, "alo")
    prompt = spy.requests[0].system_prompt
    assert "149.000đ" in prompt and "KHÔNG bịa" in prompt and "CHƯA CÓ THÔNG TIN" in prompt


def test_quota_boundary_blocks_at_limit_and_alerts_owner(client, make_shop, db, graph):
    shop = bebe(make_shop)
    shop.put("/addons/telegram", {"enabled": True, "config": {"bot_token": "123:ABC", "chat_id": "42"}})
    spy = SpyProvider("Dạ vâng ạ")
    set_provider(spy)
    s = db.get(Shop, shop.id)
    s.plan, s.plan_expires_at, s.is_trial = "free", None, False
    db.commit()
    exhaust_usage(db, s)

    res = say(client, "alo 3", psid="c3")
    assert res["status"] == "quota_exhausted"
    assert spy.requests == [], "provider must not be called once quota is exhausted"
    assert "nhân viên sẽ trả lời" in graph.of("send_message")[-1]["text"]
    events = [m["event"] for m in telegram.OUTBOX]
    assert "quota_exhausted" in events
    q = quota_status(db, s)
    assert q["exhausted"] is True and q["session"]["exhausted"] is True
    conv = db.query(ShopConversation).filter_by(psid="c3").one()
    assert conv.status == "needs_human" and conv.bot_paused

    # owner is only notified once per period
    say(client, "alo 4", psid="c4")
    assert [m["event"] for m in telegram.OUTBOX].count("quota_exhausted") == 1


def test_quota_warning_fires_once_at_80_percent(client, make_shop, db):
    shop = bebe(make_shop)
    shop.put("/addons/telegram", {"enabled": True, "config": {"bot_token": "123:ABC", "chat_id": "42"}})
    set_provider(SpyProvider("ok ạ"))
    s = db.get(Shop, shop.id)
    s.plan, s.plan_expires_at, s.is_trial = "pro", None, False
    db.commit()
    limit = int(plan_spec(s)["session_micros"])
    row = get_billing(db, s)
    row.session_started_at = datetime.now(timezone.utc)
    # Two typical replies cross 80% of the 5-hour session bar.
    row.session_used_micros = int(limit * 0.80) - 2 * TYPICAL_REPLY_MICROS
    db.commit()
    say(client, "a", psid="p1")
    assert "quota_warning" not in [m["event"] for m in telegram.OUTBOX]
    say(client, "b", psid="p2")  # reaches 80%
    say(client, "c", psid="p3")
    assert [m["event"] for m in telegram.OUTBOX].count("quota_warning") == 1
    q = quota_status(db, s)
    assert q["warned"] is True and q["percent"] >= 80


def test_human_request_and_complaint_trigger_handoff(client, make_shop, db, graph):
    shop = bebe(make_shop)
    shop.put("/addons/telegram", {"enabled": True, "config": {"bot_token": "123:ABC", "chat_id": "42"}})
    cases = {
        "u_human": ("cho mình gặp nhân viên với", "human_requested"),
        "u_angry": ("shop giao hàng tệ quá, mình muốn khiếu nại", "complaint"),
    }
    for psid, (text, reason) in cases.items():
        res = say(client, text, psid=psid)
        assert res["status"] == "handoff" and res["reason"] == reason, (text, res)
        conv = db.query(ShopConversation).filter_by(psid=psid).one()
        assert conv.status == "needs_human" and conv.bot_paused and conv.paused_until is not None
    alerts = [m for m in telegram.OUTBOX if m["event"] == "handoff"]
    assert len(alerts) == 2 and "CẦN NGƯỜI TRẢ LỜI" in alerts[0]["text"]


def test_missing_stock_is_answered_from_the_entered_size(client, make_shop, graph):
    bebe(make_shop)
    res = say(client, "tã quần size XXL còn hàng không shop", psid="u_stock")
    assert res["status"] == "replied", res
    text = graph.of("send_message")[-1]["text"]
    assert "139.000đ" in text and "XXL" in text
    assert "shop xác nhận lại tồn kho" in text


def test_bot_stays_silent_while_paused_and_resumes_after_owner_toggle(client, make_shop, db, graph):
    shop = bebe(make_shop)
    say(client, "gặp nhân viên", psid="cus")
    sent_before = len(graph.of("send_message"))
    res = say(client, "tã quần XXL giá sao", psid="cus")
    assert res["status"] == "paused" and len(graph.of("send_message")) == sent_before

    conv = db.query(ShopConversation).filter_by(psid="cus").one()
    r = shop.patch(f"/conversations/{conv.id}", {"human_takeover": False})
    assert r.status_code == 200 and r.json()["conversation"]["status"] == "open"
    res = say(client, "tã quần XXL giá sao", psid="cus")
    assert res["status"] == "replied"


def test_pause_expires_automatically(client, make_shop, db):
    bebe(make_shop)
    say(client, "gặp nhân viên", psid="cus")
    conv = db.query(ShopConversation).filter_by(psid="cus").one()
    conv.paused_until = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    assert say(client, "tã quần XXL giá sao", psid="cus")["status"] == "replied"


def test_owner_reply_from_inbox_pauses_bot_and_respects_24h_window(client, make_shop, db, graph):
    shop = bebe(make_shop)
    say(client, "alo", psid="cus")
    conv = db.query(ShopConversation).filter_by(psid="cus").one()
    r = shop.post(f"/conversations/{conv.id}/reply", {"text": "Dạ chị ơi em Hà đây ạ"})
    assert r.status_code == 200 and graph.of("send_message")[-1]["text"].startswith("Dạ chị ơi")
    db.refresh(conv)
    assert conv.bot_paused
    conv.last_customer_at = datetime.now(timezone.utc) - timedelta(hours=30)
    db.commit()
    assert shop.post(f"/conversations/{conv.id}/reply", {"text": "hello"}).status_code == 409


def test_structured_order_extraction_single_message(client, make_shop, db, graph):
    shop = bebe(make_shop)
    shop.put("/addons/telegram", {"enabled": True, "config": {"bot_token": "123:ABC", "chat_id": "42"}})
    res = say(client, "Mình lấy 2 bịch tã quần size XXL nhé. Tên Nguyễn Thị Lan, sđt 0912 345 678, "
                      "địa chỉ: 12 ngõ 5 Ruby City 3, Phúc Lợi, Long Biên, Hà Nội")
    assert res["status"] == "replied" and res["order_id"]
    order = db.get(ShopOrder, res["order_id"])
    assert order.status == "new"
    assert order.customer_name == "Nguyễn Thị Lan"
    assert order.phone == "0912345678"
    assert "Ruby City 3" in order.address
    items = json.loads(order.items_json)
    assert items == [{"name": "Tã quần 3 size L, XL, XXL", "qty": 2, "unit_price": 139000}]
    assert order.total_amount == 278000
    reply = graph.of("send_message")[-1]["text"]
    assert "278.000đ" in reply  # computed total is allowed through the price guard
    alert = [m for m in telegram.OUTBOX if m["event"] == "new_order"]
    assert len(alert) == 1 and "ĐƠN MỚI" in alert[0]["text"] and "0912345678" in alert[0]["text"]


def test_order_details_collected_across_turns_and_order_enriched(client, make_shop, db):
    bebe(make_shop)
    r1 = say(client, "mình muốn mua tã quần size XXL", psid="multi")
    assert r1["order_id"] is None
    assert "xin thêm" in db.query(ShopMessage).filter_by(role="bot").order_by(ShopMessage.id.desc()).first().text
    r2 = say(client, "sđt 0987654321", psid="multi")
    assert r2["order_id"], "order is created once phone + product are known"
    order = db.get(ShopOrder, r2["order_id"])
    assert order.address == "" and order.customer_name == ""
    r3 = say(client, "tên Mai, địa chỉ 5 Nguyễn Trãi Hà Nội", psid="multi")
    assert r3["order_id"] == order.id
    db.refresh(order)
    assert order.customer_name == "Mai" and "Nguyễn Trãi" in order.address
    assert db.query(ShopOrder).count() == 1


def test_ambiguous_order_item_asks_which_product(client, make_shop, db, graph):
    bebe(make_shop)
    res = say(client, "lấy 1 bịch tã quần size L, sđt 0987654321", psid="amb")
    assert res["order_id"] is None
    assert "loại nào" in graph.of("send_message")[-1]["text"]


def test_price_guard_blocks_invented_prices_from_any_provider(client, make_shop, db, graph):
    bebe(make_shop)
    set_provider(SpyProvider("Dạ tã quần bên em chỉ 77.000đ thôi ạ"))
    res = say(client, "alo shop")
    assert res["status"] == "handoff" and res["reason"] == "unverified_price"
    assert "77.000" not in graph.of("send_message")[-1]["text"]


def test_provider_failure_degrades_to_human_handoff(client, make_shop, db):
    class Boom(LLMProvider):
        def generate_reply(self, req):
            raise RuntimeError("llm down")

    bebe(make_shop)
    set_provider(Boom())
    res = say(client, "alo shop")
    assert res["status"] == "handoff" and res["reason"] == "provider_error"


def test_send_failure_is_not_counted_against_quota(client, make_shop, db, graph):
    shop = bebe(make_shop)
    graph.fail_next = "send_message"
    say(client, "alo", psid="x1")
    from app.shop.usage import quota_status

    s = db.get(Shop, shop.id)
    q = quota_status(db, s)
    assert q["session"]["percent"] == 0 and q["week"]["percent"] == 0 and q["exhausted"] is False


def test_attachment_only_message_goes_to_human(client, make_shop, db):
    bebe(make_shop)
    ev = msg_event(PAGE, "att1", "")
    ev["entry"][0]["messaging"][0]["message"]["attachments"] = [{"type": "image"}]
    res = fb_post(client, ev).json()["results"][0]
    assert res["status"] == "handoff" and res["reason"] == "attachment"
