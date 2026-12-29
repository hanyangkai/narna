"""Who to message next: reasons, suggested text, one-time sending and opt-out."""

import json
from datetime import datetime, timedelta, timezone

from conftest import fb_post, msg_event
from test_shop_crm_api import mk_conv, mk_order
from test_shop_security_and_units import BEBE_PAGE

from app.shop.crm.models import CrmFollowupDone, CrmOrderExt
from app.shop.models import ShopConversation, ShopMessage


def ago(**kw):
    return datetime.now(timezone.utc) - timedelta(**kw)


def talk(db, conv, text, at, role="customer"):
    db.add(ShopMessage(conversation_id=conv.id, role=role, text=text, created_at=at))
    if role == "customer":
        conv.last_customer_at = at
    conv.last_message_at = at
    db.commit()


def chat(client, shop, db, psid, text, **kw):
    """A real Messenger chat on a connected Page, moved back in time."""
    fb_post(client, msg_event(BEBE_PAGE, psid, text))
    conv = db.query(ShopConversation).filter_by(psid=psid).one()
    at = ago(**kw)
    for m in db.query(ShopMessage).filter_by(conversation_id=conv.id):
        m.created_at = at
    conv.last_customer_at = conv.last_message_at = at
    conv.status, conv.bot_paused, conv.paused_until = "open", False, None
    db.commit()
    return conv


def rows(shop):
    r = shop.get("/crm/followups")
    assert r.status_code == 200, r.text
    return r.json()


def product(shop):
    return shop.get("/knowledge").json()["knowledge"]["products"][0]["name"]


def test_asked_but_not_bought_names_the_product_and_sends_once(client, make_shop, db):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    name = product(shop)
    conv = chat(client, shop, db, "fu-1", f"{name} còn hàng không shop", hours=5)
    data = rows(shop)
    row = data["followups"][0]
    assert data["total"] == 1 and row["reason"] == "asked" and row["asked"] == [name]
    assert name in row["suggested_text"] and row["send"]["allowed"] and row["send"]["until"]
    detail = shop.get(f"/crm/customers/{row['customer_id']}").json()["customer"]
    assert detail["asked"] == [name]

    body = {"customer_id": row["customer_id"], "key": row["key"], "text": "Mình còn cần không ạ?"}
    assert shop.post("/crm/followups/send", {**body, "text": "   "}).status_code == 422
    assert shop.post("/crm/followups/send", body).status_code == 200
    assert shop.post("/crm/followups/send", body).status_code == 409
    db.expire_all()
    sent = db.query(ShopMessage).filter_by(conversation_id=conv.id, role="owner").all()
    assert [m.text for m in sent] == ["Mình còn cần không ạ?"]
    assert db.get(ShopConversation, conv.id).bot_paused is False  # Nana can still answer the customer
    assert rows(shop)["total"] == 0


def test_failed_send_keeps_the_suggestion(client, make_shop, db, monkeypatch):
    from app.shop import router as shop_router
    from fastapi import HTTPException

    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    chat(client, shop, db, "fu-2", "shop ơi tư vấn em với", hours=5)
    row = rows(shop)["followups"][0]

    def boom(*a, **k):
        raise HTTPException(status_code=502, detail="facebook down")

    monkeypatch.setattr(shop_router, "reply_conversation", boom)
    body = {"customer_id": row["customer_id"], "key": row["key"], "text": "Alo"}
    assert shop.post("/crm/followups/send", body).status_code == 502
    assert rows(shop)["total"] == 1 and db.query(CrmFollowupDone).count() == 0


def test_closed_window_cannot_be_sent_but_stays_listed(client, make_shop, db):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    chat(client, shop, db, "late", "shop ơi tư vấn em với", hours=30)
    chat(client, shop, db, "open", "shop ơi tư vấn em với", hours=20)
    data = rows(shop)
    assert [r["send"]["allowed"] for r in data["followups"]] == [True, False] and data["sendable"] == 1
    late = data["followups"][1]
    r = shop.post("/crm/followups/send", {"customer_id": late["customer_id"], "key": late["key"], "text": "Alo"})
    assert r.status_code == 409 and "24 giờ" in r.json()["detail"]
    assert shop.post("/crm/followups/done", {"customer_id": late["customer_id"], "key": late["key"]}).status_code == 200
    assert rows(shop)["total"] == 1


def test_who_is_left_alone(client, make_shop, db):
    shop = make_shop("bebe")
    for psid, text, when in (("fresh", "shop ơi", {"minutes": 20}), ("old", "shop ơi", {"days": 9}),
                             ("stop", "đừng nhắn cho mình nữa", {"hours": 5}), ("no", "thôi không mua nữa nhé", {"hours": 5}),
                             ("tagged", "shop ơi", {"hours": 5})):
        talk(db, mk_conv(db, shop.id, psid, name=psid), text, ago(**when))
    buyer = mk_conv(db, shop.id, "buyer", name="buyer")
    talk(db, buyer, "cảm ơn shop", ago(hours=5))
    mk_order(db, shop.id, "0900000301", conv=buyer, days_ago=1)
    data = rows(shop)
    assert [r["name"] for r in data["followups"]] == ["tagged"]
    shop.patch(f"/crm/customers/{data['followups'][0]['customer_id']}", {"tags": [data["no_contact_tag"]]})
    assert rows(shop)["total"] == 0


def test_waiting_customer_comes_first_without_a_canned_text(client, make_shop, db):
    shop = make_shop("bebe")
    talk(db, mk_conv(db, shop.id, "a", name="A"), "shop ơi", ago(hours=5))
    b = mk_conv(db, shop.id, "b", name="B")
    talk(db, b, "cho mình đổi hàng", ago(minutes=30))
    b.status = "needs_human"
    db.commit()
    first = rows(shop)["followups"][0]
    assert first["name"] == "B" and first["reason"] == "waiting" and first["suggested_text"] == ""
    assert first["last_customer_message"] == "cho mình đổi hàng"
    talk(db, b, "Dạ được ạ", ago(minutes=5), role="owner")
    assert [r["name"] for r in rows(shop)["followups"]] == ["A"]


def test_order_reasons_and_marketplace_buyers_are_skipped(client, make_shop, db):
    shop = make_shop("bebe")
    owe = mk_order(db, shop.id, "0900000401", 400_000, days_ago=4, status="confirmed", name="Nợ")
    db.add(CrmOrderExt(shop_id=shop.id, order_id=owe.id, payment_status="unpaid"))
    db.commit()
    mk_order(db, shop.id, "0900000402", days_ago=5, name="Vừa nhận")
    mk_order(db, shop.id, "0900000403", days_ago=40, name="Mua lại")
    for d in (36, 24, 12):  # buys every 12 days
        mk_order(db, shop.id, "0900000404", days_ago=d, name="Đều đặn", items=[{"name": "Sữa", "qty": 1, "unit_price": 1}])
    mk_order(db, shop.id, "0900000405", days_ago=40, name="Khách Shopee", source="shopee")
    mk_order(db, shop.id, "0900000406", days_ago=200, name="Quá lâu")
    data = rows(shop)
    got = {r["name"]: r["reason"] for r in data["followups"]}
    # "Đều đặn" was delivered 12 days ago, so the after-sale question comes before the next purchase.
    assert got == {"Nợ": "unpaid", "Vừa nhận": "aftercare", "Mua lại": "rebuy", "Đều đặn": "aftercare"}
    assert "400.000đ" in next(r for r in data["followups"] if r["name"] == "Nợ")["suggested_text"]
    steady = next(r for r in data["followups"] if r["name"] == "Đều đặn")
    shop.post("/crm/followups/done", {"customer_id": steady["customer_id"], "key": steady["key"]})
    assert all(not r["send"]["allowed"] and r["phone"] for r in data["followups"])


def test_other_tenant_staff_and_erasure(client, make_shop, other_owner, db):
    from app.shop.access import allowed

    shop = make_shop("bebe")
    talk(db, mk_conv(db, shop.id, "x", name="X"), "shop ơi", ago(hours=5))
    row = rows(shop)["followups"][0]
    base, body = f"/v1/shop/shops/{shop.id}/crm/followups", {"customer_id": row["customer_id"], "key": row["key"]}
    assert client.get(base, headers=other_owner["headers"]).status_code == 404
    assert client.post(f"{base}/done", json=body, headers=other_owner["headers"]).status_code == 404
    assert allowed("staff", "POST", f"{base}/send") and not allowed("staff", "DELETE", f"/v1/shop/shops/{shop.id}/crm/customers/1")
    shop.post("/crm/followups/done", body)
    assert db.query(CrmFollowupDone).count() == 1
    assert shop.c.delete(shop.url(f"/crm/customers/{row['customer_id']}"), headers=shop.h).status_code == 200
    assert db.query(CrmFollowupDone).count() == 0


def test_merge_keeps_what_was_handled(client, make_shop, db):
    shop = make_shop("bebe")
    for p in ("m1", "m2"):
        talk(db, mk_conv(db, shop.id, p, name=p), "shop ơi", ago(hours=5))
    a, b = rows(shop)["followups"]
    for r in (a, b):
        shop.post("/crm/followups/done", {"customer_id": r["customer_id"], "key": r["key"]})
    r = shop.post(f"/crm/customers/{a['customer_id']}/merge", {"source_id": b["customer_id"]})
    assert r.status_code == 200, r.text
    assert {d.customer_id for d in db.query(CrmFollowupDone)} == {a["customer_id"]} and rows(shop)["total"] == 0


def test_unfinished_order_is_suggested_as_a_draft(client, make_shop, db):
    shop = make_shop("bebe")
    conv = mk_conv(db, shop.id, "d", name="Chị Lan")
    talk(db, conv, "lấy 1 cái", ago(hours=5))
    conv.order_draft_json = json.dumps({"items": [{"name": "Tã quần", "qty": 1}]})
    db.commit()
    row = rows(shop)["followups"][0]
    assert row["reason"] == "draft" and row["suggested_text"].startswith("Dạ chị Lan ơi") and "Tã quần" in row["suggested_text"]
