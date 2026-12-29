"""Trợ lý Nana: owner chat commands."""

from datetime import datetime, timedelta, timezone

from conftest import fb_post, msg_event

from app.shop.knowledge import load_knowledge
from app.shop.models import ShopOrder, ShopPost, ShopOwnerChat

PAGE = "100069381623482"


def chat(shop, text):
    r = shop.post("/assistant/chat", {"message": text})
    assert r.status_code == 200, r.text
    return r.json()


def bebe(make_shop):
    shop = make_shop("bebe")
    shop.connect_page(PAGE)
    return shop


def test_help_for_unknown_command(client, make_shop):
    out = chat(bebe(make_shop), "xin chào nana")
    assert out["action"] == "help" and "Tóm tắt đơn hôm nay" in out["reply"]


def test_orders_today_summary(client, make_shop, db):
    shop = bebe(make_shop)
    assert chat(shop, "Tóm tắt đơn hôm nay")["data"]["count"] == 0
    fb_post(client, msg_event(PAGE, "c1", "lấy 2 tã quần size XXL, tên Lan, sđt 0912345678, địa chỉ 1 Hà Nội xa lắm"))
    old = ShopOrder(shop_id=shop.id, phone="0900", total_amount=999, created_at=datetime.now(timezone.utc) - timedelta(days=3))
    db.add(old)
    db.commit()
    out = chat(shop, "hôm nay có bao nhiêu đơn?")
    assert out["action"] == "orders_today" and out["data"]["count"] == 1 and out["data"]["revenue"] == 278000
    assert "278.000đ" in out["reply"] and "Lan" in out["reply"]


def test_lists_conversations_needing_a_human(client, make_shop):
    shop = bebe(make_shop)
    assert chat(shop, "Hội thoại nào cần người xử lý?")["data"]["count"] == 0
    fb_post(client, msg_event(PAGE, "angry", "gặp nhân viên cho mình"))
    out = chat(shop, "có hội thoại nào cần xử lý không")
    assert out["action"] == "needs_human" and out["data"]["count"] == 1 and "human_requested" in out["reply"]


def test_draft_post_creates_draft_but_never_publishes(client, make_shop, graph, db):
    shop = bebe(make_shop)
    out = chat(shop, "Soạn bài đăng về tã quần size XXL")
    assert out["action"] == "draft_post"
    post = out["data"]["post"]
    assert post["status"] == "draft" and "139.000đ" in post["message"]
    assert graph.of("publish_post") == []
    assert db.query(ShopPost).one().status == "draft"
    assert "chưa đăng" in out["reply"]


def test_huyenco_draft_points_to_website(client, make_shop):
    shop = make_shop("huyenco")
    out = chat(shop, "viết bài đăng giới thiệu trang")
    assert "https://huyenco.net" in out["data"]["post"]["message"]


def test_ads_performance_question(client, make_shop, graph):
    shop = bebe(make_shop)
    assert "chưa kết nối" in chat(shop, "hiệu quả quảng cáo 7 ngày qua thế nào")["reply"].lower()
    graph.insights["campaign"] = [{"campaign_name": "A", "spend": "100000", "impressions": "1000", "clicks": "10",
                                   "actions": [{"action_type": "onsite_conversion.messaging_conversation_started_7d", "value": "5"}]}]
    shop.post("/ads/account", {"ad_account_id": "555", "access_token": "tok"})
    out = chat(shop, "Phân tích hiệu quả quảng cáo 30 ngày qua")
    assert out["action"] == "ads_summary" and "30 ngày qua" in out["reply"] and "20.000đ/tin nhắn" in out["reply"]
    assert graph.of("ads_insights")[-1]["date_preset"] == "last_30d"


def test_ads_question_on_free_plan_points_to_upgrade(client, make_shop, db):
    shop = bebe(make_shop)
    shop.set_plan(db, "free")
    out = chat(shop, "hiệu quả quảng cáo hôm nay")
    assert out["action"] == "ads_locked" and "Thanh toán" in out["reply"]


def test_update_price_command_changes_what_the_bot_quotes(client, make_shop, db, graph):
    shop = bebe(make_shop)
    out = chat(shop, "Cập nhật giá tã quần XXL thành 135k")
    assert out["action"] == "price_updated" and out["data"] == {
        "product": "Tã quần 3 size L, XL, XXL", "old_price": 139000, "new_price": 135000}
    assert [p["price"] for p in load_knowledge(db, shop.id)["products"]][:2] == [149000, 135000]
    fb_post(client, msg_event(PAGE, "c1", "tã quần size XXL giá sao shop"))
    text = graph.of("send_message")[-1]["text"]
    assert "135.000đ" in text and "139.000đ" not in text.split("giá cũ")[0]


def test_update_price_ambiguity_and_unknown_product(client, make_shop, db):
    shop = bebe(make_shop)
    assert chat(shop, "cập nhật giá tã quần thành 100k")["action"] == "price_update_failed"
    assert chat(shop, "đổi giá xe máy thành 100k")["action"] == "price_update_failed"
    assert chat(shop, "đổi giá tã quần XXL")["action"] == "price_update_failed"
    assert [p["price"] for p in load_knowledge(db, shop.id)["products"]][:2] == [149000, 139000]


def test_add_faq_command_feeds_the_bot(client, make_shop, db, graph):
    shop = bebe(make_shop)
    out = chat(shop, "Thêm FAQ: Shop có xuất hóa đơn không? Có, bên mình xuất hóa đơn VAT khi khách yêu cầu")
    assert out["action"] == "faq_added"
    fb_post(client, msg_event(PAGE, "c1", "shop có xuất hóa đơn không"))
    assert "hóa đơn VAT" in graph.of("send_message")[-1]["text"]
    assert chat(shop, "thêm faq: chỉ có câu hỏi")["action"] == "faq_failed"


def test_quota_question(client, make_shop):
    out = chat(bebe(make_shop), "Còn bao nhiêu tin nhắn AI tháng này?")
    assert out["action"] == "quota"
    assert "Phiên hiện tại" in out["reply"] and "Tuần này" in out["reply"]
    assert "session" in out["data"] and "week" in out["data"]


def test_history_is_persisted_and_empty_message_rejected(client, make_shop, db):
    shop = bebe(make_shop)
    chat(shop, "tóm tắt đơn hôm nay")
    hist = shop.get("/assistant/history").json()["messages"]
    assert [m["role"] for m in hist] == ["owner", "nana"]
    assert db.query(ShopOwnerChat).count() == 2
    assert shop.post("/assistant/chat", {"message": ""}).status_code == 422


def test_assistant_is_tenant_scoped(client, make_shop, other_owner, owner):
    shop = bebe(make_shop)
    r = client.post(f"/v1/shop/shops/{shop.id}/assistant/chat", json={"message": "tóm tắt đơn hôm nay"},
                    headers=other_owner["headers"])
    assert r.status_code == 404
