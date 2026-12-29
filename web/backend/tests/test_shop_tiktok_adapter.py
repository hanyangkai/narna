"""TikTok Shop adapter interface + pure mapping / policy helpers."""

from __future__ import annotations

import json
import time

import pytest

from app.shop.channels.tiktok_shop import fixtures, signing
from app.shop.channels.tiktok_shop.adapter import ChannelAdapter, TikTokShopAdapter
from app.shop.channels.tiktok_shop.client import MockTikTokClient, set_client
from app.shop.channels.tiktok_shop.connection import begin_authorization, complete_authorization, consume_state
from app.shop.channels.tiktok_shop.mapping import (
    aggregate_items, map_order, money, parse_text_content, product_to_knowledge, to_nana_status,
)
from app.shop.channels.tiktok_shop.messaging import classify, offplatform_reason
from app.shop.channels.tiktok_shop.webhooks import parse_event
from app.shop.models import Shop

KEY, SECRET = "adapter-key", "adapter-secret"


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("NANA_TIKTOK_APP_KEY", KEY)
    monkeypatch.setenv("NANA_TIKTOK_APP_SECRET", SECRET)
    set_client(None)
    yield
    set_client(None)


@pytest.fixture()
def adapter(db, owner):
    shop = Shop(org_id=owner["org_id"], name="A", preset="custom", plan="free")
    db.add(shop)
    db.commit()
    client = MockTikTokClient()
    state = begin_authorization(db, shop)["state"]
    consume_state(db, state)
    [conn], _ = complete_authorization(db, shop, client, fixtures.MOCK_AUTH_CODE)
    return TikTokShopAdapter(db, shop, conn, client)


def _msg(text="xin chào", role="BUYER", mtype="TEXT"):
    return json.dumps({"type": 14, "tts_notification_id": "1", "shop_id": fixtures.MOCK_SHOP_ID,
                       "timestamp": int(time.time()), "data": {
                           "conversation_id": "c1", "message_id": "m1", "type": mtype,
                           "content": json.dumps({"content": text}), "is_visible": True,
                           "sender": {"im_user_id": "u1", "role": role}}}).encode()


def test_adapter_satisfies_the_channel_interface(adapter):
    assert isinstance(adapter, ChannelAdapter)
    assert adapter.channel == "tiktok_shop"


def test_verify_webhook_uses_authorization_header_case_insensitively(adapter):
    body = _msg()
    sig = signing.webhook_signature(KEY, SECRET, body)
    assert adapter.verify_webhook({"authorization": sig}, body)
    assert adapter.verify_webhook({"Authorization": sig}, body)
    assert not adapter.verify_webhook({"Authorization": "bad"}, body)
    assert not adapter.verify_webhook({}, body)


def test_parse_inbound_message(adapter):
    m = adapter.parse_inbound_message(_msg("Bỉm giá sao"))
    assert (m.channel, m.conversation_ref, m.message_id, m.sender, m.kind, m.text) == (
        "tiktok_shop", "c1", "m1", "buyer", "text", "Bỉm giá sao")
    assert adapter.parse_inbound_message(_msg(role="CUSTOMER_SERVICE")).kind == "staff"
    assert adapter.parse_inbound_message(_msg(role="ROBOT")).kind == "ignore"
    assert adapter.parse_inbound_message(_msg(mtype="IMAGE")).kind == "attachment"
    order_evt = json.dumps({"type": 1, "shop_id": "1", "data": {"order_id": "9", "order_status": "UNPAID"}}).encode()
    assert adapter.parse_inbound_message(order_evt) is None


def test_send_reply_bot_and_human(adapter, db):
    ok = adapter.send_reply("c1", "Dạ bạn cần gì ạ")
    assert ok.ok and ok.message_id
    sent = adapter.client.of("send_message")[0]
    assert sent["sender_role"] == "ROBOT" and sent["conversation_id"] == "c1"
    blocked = adapter.send_reply("c1", "Gọi 0901234567 nhé")
    assert not blocked.ok and "OffPlatformContent" in blocked.error
    assert len(adapter.client.of("send_message")) == 1
    assert adapter.send_reply("nope", "hi", as_human=True).error == "unknown_conversation"


def test_adapter_syncs(adapter):
    o = adapter.sync_orders()
    assert (o.created, o.updated, o.total) == (3, 0, 3)
    assert adapter.sync_orders().created == 0
    p = adapter.sync_products()
    assert (p.created, p.removed, p.skipped, p.total) == (3, 0, 0, 3)


# --------------------------------------------------------------------------- pure helpers
def test_status_mapping_covers_documented_statuses():
    expected = {"UNPAID": "new", "ON_HOLD": "new", "AWAITING_SHIPMENT": "confirmed",
                "AWAITING_COLLECTION": "confirmed", "IN_TRANSIT": "shipping", "DELIVERED": "shipping",
                "COMPLETED": "completed", "CANCEL": "canceled", "CANCELLED": "canceled"}
    assert {k: to_nana_status(k) for k in expected} == expected
    assert to_nana_status("SOMETHING_NEW") == "new"


def test_money_parses_vnd_strings():
    assert money("289000") == 289_000 and money("1000.4") == 1000 and money(None) == 0 and money("x") == 0


def test_aggregate_items_groups_units_by_sku_and_honours_quantity():
    lines = [{"sku_id": "a", "product_name": "Áo", "sku_name": "M", "sale_price": "100000"}] * 2 + [
        {"sku_id": "b", "product_name": "Quần", "sale_price": "50000", "quantity": 3},
        {"sku_id": "c", "product_name": "Mũ", "sale_price": "1", "display_status": "CANCELLED"}]
    assert aggregate_items(lines) == [
        {"name": "Áo - M", "qty": 2, "unit_price": 100_000}, {"name": "Quần", "qty": 3, "unit_price": 50_000}]


def test_map_order_flags_masked_pii_and_foreign_currency():
    m = map_order({"id": "1", "status": "AWAITING_SHIPMENT", "payment": {"currency": "USD", "total_amount": "5"},
                   "recipient_address": {"name": "A***", "phone_number": "09***", "full_address": "x"},
                   "line_items": []})
    assert m["masked"] and "TikTok che" in m["notes"] and "USD" in m["notes"]


def test_product_mapping_requires_active_status_and_price():
    base = {"id": "1", "title": "A", "status": "ACTIVATE",
            "skus": [{"price": {"sale_price": "100000"}, "inventory": [{"quantity": 4}, {"quantity": 6}]}]}
    assert product_to_knowledge(base) == {"name": "A", "price": 100_000, "stock": 10}
    assert product_to_knowledge({**base, "status": "FREEZE"}) is None
    assert product_to_knowledge({**base, "skus": [{"price": {"sale_price": "0"}}]}) is None
    assert product_to_knowledge({**base, "title": ""}) is None


def test_parse_text_content_variants():
    assert parse_text_content('{"content": " hi "}') == "hi"
    assert parse_text_content({"content": "x"}) == "x"
    assert parse_text_content("plain") == "plain"
    assert parse_text_content('{"url": "u"}') == ""


@pytest.mark.parametrize("text,reason", [
    ("Gọi 0901234567 nhé", "phone"), ("liên hệ +84 90 123 4567", "phone"), ("Xem www.shop.vn", "link"),
    ("https://x.test/a", "link"), ("mail a.b@gmail.com", "email"), ("Kết bạn Zalo shop nhé", "other_app"),
    ("inbox facebook shop", "other_app"),
])
def test_offplatform_detection_blocks_contact_details(text, reason):
    assert offplatform_reason(text) == reason


@pytest.mark.parametrize("text", [
    "Dạ Bỉm Quần Bobby Size L 50 miếng giá 289.000đ ạ", "Còn hàng 120 sản phẩm bạn nhé", "Combo 2 hộp giá 1.200.000đ",
    "Shop giao trong 2-3 ngày qua TikTok ạ",
])
def test_normal_replies_are_not_blocked(text):
    assert offplatform_reason(text) is None


def test_classify_ignores_invisible_and_unknown_roles():
    base = {"conversation_id": "c", "message_id": "m", "type": "TEXT", "content": '{"content":"x"}'}
    assert classify({**base, "sender": {"role": "BUYER"}, "is_visible": False}).kind == "ignore"
    assert classify({**base, "sender": {"role": "ALIEN"}}).kind == "ignore"
    assert classify({**base, "sender": {"role": "BUYER"}, "content": '{"content":"  "}'}).kind == "ignore"
    assert classify({"sender": {"role": "BUYER"}}).reason == "no_conversation"


def test_parse_event_identifies_documented_types():
    def ev(t, data, **extra):
        return parse_event(json.dumps({"type": t, "shop_id": "s", "data": data, **extra}).encode())

    assert ev(1, {}).event_type == "ORDER_STATUS_CHANGE"
    assert ev(6, {}).event_type == "SELLER_DEAUTHORIZATION"
    assert ev(7, {}).event_type == "UPCOMING_AUTHORIZATION_EXPIRATION"
    assert ev(14, {}).event_type == "NEW_MESSAGE"
    assert ev(99, {"conversation_id": "c", "message_id": "m"}).event_type == "NEW_MESSAGE"
    assert ev(99, {"order_id": "o", "order_status": "X"}).event_type == "ORDER_STATUS_CHANGE"
    assert ev(99, {}).event_type == "UNKNOWN"
    assert ev(99, {}, event_type="new_message").event_type == "NEW_MESSAGE"
    with pytest.raises(ValueError):
        parse_event(b"nope")
