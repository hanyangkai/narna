"""Orders left in Facebook comments: detection, one private reply, hiding phones, and the handover to Messenger."""

import json
import time

import pytest
from conftest import comment_event, fb_post, msg_event

from app.database import SessionLocal
from app.shop import comment_orders
from app.shop.addons import telegram
from app.shop.comment_orders import CommentOrder
from app.shop.crm.models import CrmCustomer, CrmIdentity
from app.shop.models import Shop, ShopComment, ShopConversation, ShopOrder

PAGE = "900000000000001"
KNOWLEDGE = {
    "shop_name": "Shop Áo", "business_type": "retail", "hotline": "0906112891",
    "products": [{"name": "Áo thun", "price": 120000}, {"name": "Quần short", "price": 150000},
                 {"name": "Váy hoa nhí", "price": 200000}],
}


@pytest.fixture()
def shop(make_shop, graph):
    return _shop(make_shop, PAGE)


def _shop(make_shop, page_id, headers=None):
    s = make_shop("bebe", headers)
    with SessionLocal() as session:  # a real shop, not the sample one
        session.get(Shop, s.id).is_demo = False
        session.commit()
    assert s.put("/knowledge", KNOWLEDGE).status_code == 200
    s.page = s.connect_page(page_id)
    assert s.put("/addons/telegram", {"enabled": True, "config": {"bot_token": "1:a", "chat_id": f"chat{s.id}"}}).status_code == 200
    return s


def say(client, text, cid="p1_c1", uid="u1", page=PAGE, value=None, **kw):
    event = comment_event(page, cid, uid, text, **kw)
    event["entry"][0]["changes"][0]["value"].update(value or {})
    return fb_post(client, event).json()["results"][0]


def switch(shop, **settings):
    r = shop.patch(f"/pages/{shop.page['id']}/comment-settings", settings)
    assert r.status_code == 200, r.text


def alerts(event="comment_order"):
    return [a for a in telegram.OUTBOX if a["event"] == event]


# ------------------------------------------------------------------ detection
@pytest.mark.parametrize("text,items,notes", [
    ("chốt 2 áo thun size M", [("Áo thun", 2)], "Size M"),
    ("chot 2 ao thun size M", [("Áo thun", 2)], "Size M"),
    ("lấy 1 size L", [], "Size L"),
    ("cho em 3 áo thun màu đen", [("Áo thun", 3)], "Màu đen"),
    ("2 áo thun, size xl", [("Áo thun", 2)], "Size XL"),
    ("mua 1 áo thun và 2 quần short", [("Áo thun", 1), ("Quần short", 2)], None),
    ("2 cái", [], "Số lượng 2"),
    ("chốt", [], None),
    ("dạ lấy 2 áo thun ạ", [("Áo thun", 2)], None),
    ("đúng rồi, lấy 1 quần short", [("Quần short", 1)], None),
    ("đặt 1 váy hoa nhí nha shop", [("Váy hoa nhí", 1)], None),
])
def test_reads_orders(text, items, notes):
    got = comment_orders.read(KNOWLEDGE, text)
    assert got is not None, text
    assert [(i["name"], i["qty"]) for i in got.get("items", [])] == items
    assert got.get("notes") == notes


@pytest.mark.parametrize("text", [
    "giá sao shop", "áo thun giá bao nhiêu", "đắt quá, 2 cái mà 300k", "mua ở đâu vậy shop", "còn size M không",
    "mua 2 cái rồi, mặc thích lắm", "không mua nữa", "mình đã mua 2 áo thun", "đừng mua áo thun nha", "tặng 2 cái đi shop", "mưa quá shop ơi", "áo đẹp quá", "lấy 2 cái có giảm không shop",
    "hàng lỗi, hoàn tiền 2 áo thun cho mình", "hủy đơn 2 áo thun giúp em", "250.000 nhé", "gọi hotline 0906112891 của shop đi",
])
def test_ignores_what_is_not_an_order(text):
    assert comment_orders.read(KNOWLEDGE, text) is None


def test_phone_alone_is_a_lead_and_unknown_goods_are_not_invented():
    assert comment_orders.read(KNOWLEDGE, "0912 345 678") == {"phone": "0912345678"}
    got = comment_orders.read(KNOWLEDGE, "chốt 2 đôi giày 0912345678")
    assert got["phone"] == "0912345678" and "items" not in got and got["notes"] == "Số lượng 2"


# ------------------------------------------------------------------ the main path
def test_order_comment_saves_a_lead_and_asks_once_for_what_is_missing(client, shop, graph, db):
    res = say(client, "chot 2 ao thun size M", value={"post": {"permalink_url": "https://www.facebook.com/shop/posts/9"}})
    assert res["status"] == "replied" and res["dm_sent"] is True
    lead = db.query(CommentOrder).one()
    assert (lead.comment_id, lead.post_id, lead.from_id, lead.from_name) == ("p1_c1", f"{PAGE}_post1", "u1", "Khách A")
    assert lead.source == "comment" and lead.status == "waiting_customer"
    assert json.loads(lead.draft_json)["items"] == [{"name": "Áo thun", "qty": 2, "unit_price": 120000}]
    [dm] = graph.of("private_reply")
    assert "2 x Áo thun" in dm["text"] and "Size M" in dm["text"]
    assert all(w in dm["text"] for w in ("họ tên", "số điện thoại", "địa chỉ")) and "sản phẩm/số lượng" not in dm["text"]
    assert graph.of("reply_comment") == []  # the Page has not switched public replies on
    [alert] = alerts()
    assert "chot 2 ao thun size M" in alert["text"] and "2x Áo thun" in alert["text"]
    assert db.query(ShopOrder).count() == 0
    [row] = shop.get("/comments/orders").json()["comment_orders"]
    assert row["link"] == "https://www.facebook.com/shop/posts/9?comment_id=c1" and row["status"] == "waiting_customer"


def test_answer_in_messenger_turns_the_draft_into_an_order(client, shop, graph, db):
    graph.commenters["p1_c1"] = "psid-9"
    say(client, "chốt 2 áo thun size M")
    fb_post(client, msg_event(PAGE, "psid-9", "tên Lan, sdt 0912345678, địa chỉ 12 Lê Lợi Quận 1"))
    order = db.query(ShopOrder).one()
    assert json.loads(order.items_json) == [{"name": "Áo thun", "qty": 2, "unit_price": 120000}]
    assert (order.phone, order.customer_name, order.total_amount, order.notes) == ("0912345678", "Lan", 240000, "Size M")
    lead = db.query(CommentOrder).one()
    assert lead.status == "converted" and lead.order_id == order.id


def test_new_comment_order_leaves_an_earlier_open_order_alone(client, shop, graph, db):
    fb_post(client, msg_event(PAGE, "u1", "lấy 1 quần short, tên Lan, sdt 0912345678, địa chỉ 12 Lê Lợi Quận 1"))
    first = db.query(ShopOrder).one().id
    say(client, "chốt 2 áo thun")
    fb_post(client, msg_event(PAGE, "u1", "địa chỉ 12 Lê Lợi Quận 1"))
    db.expire_all()
    names = {o.id: json.loads(o.items_json)[0]["name"] for o in db.query(ShopOrder)}
    assert len(names) == 2 and names[first] == "Quần short" and "Áo thun" in names.values()


def test_second_comment_on_the_same_post_joins_the_first(client, shop, graph, db):
    say(client, "chốt 2 áo thun", cid="p1_c1")
    say(client, "0912345678", cid="p1_c2")
    lead = db.query(CommentOrder).one()
    draft = json.loads(lead.draft_json)
    assert draft["phone"] == "0912345678" and draft["items"][0]["name"] == "Áo thun"
    assert "số điện thoại" not in graph.of("private_reply")[1]["text"]


def test_human_request_in_the_chat_marks_the_lead(client, shop, graph, db):
    say(client, "chốt 2 áo thun")
    fb_post(client, msg_event(PAGE, "u1", "cho gặp nhân viên"))
    assert db.query(CommentOrder).one().status == "needs_human"


# ------------------------------------------------------------------ phones
def test_phone_is_saved_and_the_comment_stays_visible_by_default(client, shop, graph, db):
    say(client, "lấy 1 áo thun 0912.345.678")
    assert db.query(CrmIdentity).filter_by(kind="phone").one().value == "0912345678"
    assert graph.of("hide_comment") == [] and db.query(ShopComment).one().hidden is False
    [c] = shop.get("/crm/customers").json()["customers"]
    assert c["phone"] == "0912345678"


def test_phone_comment_is_hidden_when_the_page_asks(client, shop, graph, db):
    switch(shop, hide_phone_comments=True)
    say(client, "0912345678")
    assert [c["comment_id"] for c in graph.of("hide_comment")] == ["p1_c1"]
    assert db.query(ShopComment).one().hidden is True
    say(client, "chốt 1 áo thun", cid="p1_c2", uid="u2")  # no phone, nothing to hide
    assert len(graph.of("hide_comment")) == 1
    assert shop.get("/comments/orders").json()["comment_orders"][1]["hidden"] is True


def test_failed_hide_is_not_fatal(client, shop, graph, db, caplog):
    switch(shop, hide_phone_comments=True)
    graph.fail_next = "hide_comment"
    res = say(client, "chốt 1 áo thun 0912345678")
    assert res["status"] == "replied" and db.query(ShopComment).one().hidden is False
    assert "could not hide comment" in caplog.text


def test_page_comments_are_never_hidden_and_nested_phones_are(client, shop, graph, db):
    switch(shop, hide_phone_comments=True)
    assert say(client, "Gọi shop 0912345678", uid=PAGE)["reason"] == "own_comment"
    assert say(client, "Gọi shop 0912345678", uid=PAGE, cid="p1_c5", parent_id="p1_c1")["reason"] == "own_comment"
    assert graph.of("hide_comment") == []
    assert say(client, "sdt em 0987654321", cid="p1_c2", parent_id="p1_c1")["reason"] == "nested_reply"
    assert len(graph.of("hide_comment")) == 1 and graph.of("private_reply") == []
    assert db.query(CrmIdentity).filter_by(kind="phone").one().value == "0987654321"


def test_someone_elses_number_does_not_merge_two_profiles(client, shop, graph, db):
    say(client, "0912345678", uid="u1", cid="p1_c1")
    say(client, "0987654321", uid="u2", cid="p1_c2")
    say(client, "0912345678", uid="u2", cid="p1_c3")
    assert db.query(CrmCustomer).count() == 2


def test_service_page_is_not_asked_for_goods_and_keeps_its_fixed_text(client, make_shop, graph, db):
    s = make_shop("huyenco")
    s.connect_page(PAGE)
    say(client, "sinh 12/3/1990 sdt 0912345678")
    say(client, "0987654321", cid="p1_c2", uid="u2")
    fixed, plain = (c["text"] for c in graph.of("private_reply"))
    assert "huyenco.net" in fixed.lower()
    assert "địa chỉ" not in plain and "sản phẩm" not in plain and "0987654321" in plain
    assert db.query(CommentOrder).count() == 2
    assert {c.order_draft_json for c in db.query(ShopConversation)} == {"{}"}


def test_page_without_a_confirmed_profile_never_offers_the_demo_goods(client, make_shop, graph, db):
    s = make_shop("bebe")
    s.connect_page(PAGE)
    say(client, "chốt 2 bịch tã quần size XXL 0912345678")
    [dm] = graph.of("private_reply")
    assert "BEBE" not in dm["text"] and "Tã quần" not in dm["text"] and "địa chỉ" not in dm["text"]
    lead = db.query(CommentOrder).one()
    assert "items" not in json.loads(lead.draft_json) and lead.status == "waiting_customer"


# ------------------------------------------------------------------ private reply fails
def test_failed_private_reply_keeps_the_lead_and_never_claims_an_inbox(client, shop, graph, db):
    graph.fail_next = "private_reply"
    say(client, "chốt 2 áo thun size M")
    assert graph.of("reply_comment") == []
    lead = db.query(CommentOrder).one()
    assert lead.status == "needs_human" and lead.reason == "private_reply_failed"
    assert "Chưa nhắn riêng được" in alerts()[0]["text"]

    switch(shop, order_public_reply=True)
    graph.fail_next = "private_reply"
    say(client, "chốt 1 quần short", cid="p1_c2", uid="u2", from_name="Khách B")
    [public] = graph.of("reply_comment")
    assert "nhắn tin cho Page" in public["text"]
    assert "inbox" not in public["text"].lower() and "tin nhắn riêng" not in public["text"]


def test_public_reply_is_opt_in_and_not_repeated(client, shop, graph, db):
    switch(shop, order_public_reply=True)
    say(client, "chốt 1 áo thun 0912345678", cid="p1_c1")
    say(client, "chốt 1 áo thun", cid="p1_c2")
    [public] = graph.of("reply_comment")
    assert "tin nhắn riêng" in public["text"] and "0912345678" not in public["text"]


def test_comment_older_than_seven_days_gets_no_private_reply(client, shop, graph, db):
    say(client, "chốt 2 áo thun", value={"created_time": int(time.time()) - 8 * 86400})
    assert graph.of("private_reply") == [] and db.query(CommentOrder).one().status == "needs_human"


# ------------------------------------------------------------------ limits
def test_duplicate_webhook_makes_one_lead(client, shop, graph, db):
    say(client, "chốt 2 áo thun")
    assert say(client, "chốt 2 áo thun", value={"created_time": 2})["status"] == "duplicate"
    assert db.query(CommentOrder).count() == 1 and len(graph.of("private_reply")) == 1 and len(alerts()) == 1


def test_rate_limit_still_applies(client, shop, graph, db):
    for n in range(5):
        res = say(client, "chốt 1 áo thun", cid=f"p{n}_c{n}", post_id=f"{PAGE}_{n}")
    assert res["reason"] == "rate_limit"
    assert len(graph.of("private_reply")) == 3 and len(alerts()) == 3
    assert db.query(CommentOrder).count() == 5  # still saved for the owner


def test_spam_is_not_an_order(client, shop, graph, db):
    assert say(client, "chốt 2 cái tại www.abc.com 0912345678")["status"] == "skipped_spam"
    assert db.query(CommentOrder).count() == 0 and db.query(CrmIdentity).count() == 0


def test_opted_out_customers_are_not_messaged(client, shop, graph, db):
    fb_post(client, msg_event(PAGE, "u1", "đừng nhắn tin cho mình nữa"))
    say(client, "chốt 2 áo thun")
    say(client, "chốt 1 áo thun, đừng inbox nhé", cid="p1_c2", uid="u2")
    assert graph.of("private_reply") == []
    assert {(o.status, o.reason) for o in db.query(CommentOrder)} == {("needs_human", "no_contact")}
    assert len(alerts()) == 2


def test_tag_no_contact_is_respected(client, shop, graph, db):
    say(client, "0912345678")
    c = db.query(CrmCustomer).first()
    c.tags_json = json.dumps(["Không nhắn"], ensure_ascii=False)
    db.commit()
    say(client, "chốt 2 áo thun", cid="p2_c2", post_id=f"{PAGE}_post2")
    assert len(graph.of("private_reply")) == 1


def test_owner_keyword_rule_answers_and_the_order_is_still_saved(client, shop, graph, db):
    r = shop.post("/care/rules", {"scope": "comment", "match": "keywords", "keywords": ["chốt"], "dm_text": "Chào {ten}, shop nhận đơn rồi",
                                  "enabled": True})
    assert r.status_code == 200, r.text
    say(client, "chốt 2 áo thun")
    [dm] = graph.of("private_reply")
    assert "shop nhận đơn rồi" in dm["text"]
    lead = db.query(CommentOrder).one()
    assert lead.status == "waiting_customer"
    assert json.loads(db.get(ShopConversation, lead.conversation_id).order_draft_json)["items"][0]["qty"] == 2


def test_live_is_recorded_only_when_the_payload_says_so(client, shop, graph, db):
    say(client, "chốt 1 áo thun", value={"post": {"status_type": "added_video"}})
    say(client, "chốt 1 áo thun", cid="p1_c2", uid="u2", value={"post": {"live_status": "LIVE"}})
    assert [c.is_live for c in db.query(ShopComment).order_by(ShopComment.id)] == [False, True]
    assert [o.is_live for o in db.query(CommentOrder).order_by(CommentOrder.id)] == [False, True]


# ------------------------------------------------------------------ tenants and privacy
def test_two_shops_never_see_each_other(client, make_shop, graph, db, other_owner):
    a = _shop(make_shop, PAGE)
    b = _shop(make_shop, "900000000000002", other_owner["headers"])
    switch(b, hide_phone_comments=True)
    say(client, "chốt 2 áo thun 0912345678", cid="p1_c1")
    say(client, "chốt 1 quần short 0912345678", cid="p2_c1", page="900000000000002")
    assert [c["comment_id"] for c in graph.of("hide_comment")] == ["p2_c1"]
    rows_a, rows_b = (s.get("/comments/orders").json()["comment_orders"] for s in (a, b))
    assert [r["comment_id"] for r in rows_a] == ["p1_c1"] and [r["comment_id"] for r in rows_b] == ["p2_c1"]
    assert db.query(CrmIdentity).filter_by(kind="phone").count() == 2
    assert [x["chat_id"] for x in alerts()] == [f"chat{a.id}", f"chat{b.id}"]
    assert b.patch(f"/pages/{a.page['id']}/comment-settings", {"hide_phone_comments": True}).status_code == 404
    assert client.get(f"/v1/shop/shops/{a.id}/comments/orders", headers=b.h).status_code == 404


def test_erasing_a_customer_removes_their_comment_orders(client, shop, graph, db):
    graph.commenters["p1_c1"] = "psid-9"
    say(client, "chốt 2 áo thun 0912345678")
    assert client.delete(shop.url("/customers/psid-9"), headers=shop.h).status_code == 200
    assert db.query(CommentOrder).count() == 0
    assert db.query(CrmIdentity).count() == 0 and db.query(ShopComment).count() == 0


def test_old_database_gets_the_new_columns(db):
    from sqlalchemy import text

    from app.database import engine, init_db

    with engine.begin() as conn:
        for name in ("hidden", "is_live", "link"):
            conn.execute(text(f"ALTER TABLE shop_comments DROP COLUMN {name}"))
        conn.execute(text("INSERT INTO shop_comments (shop_id, comment_id, post_id, from_id, from_name, message, status, reply_text, dm_text, "
                          "dm_sent, note, created_at) VALUES (1,'old','','','','x','ignored','','',0,'','2026-12-01 00:00:00')"))
    init_db()
    old = db.query(ShopComment).filter_by(comment_id="old").one()
    assert old.hidden is False and old.is_live is False and old.link == ""
