"""Each Nana skill runs in mock mode: local orders, CRM, shipping rows, and VietQR URLs. No network."""

from __future__ import annotations

import json
from pathlib import Path

from app.shop.crm.models import CrmCustomer, CrmIdentity
from app.shop.knowledge import load_knowledge, save_knowledge
from app.shop.models import ShopConversation, ShopMessage, ShopOrder
from app.shop.shipping.models import ShopShipment

CLOSE = "Lấy 1 gói tã quần size XXL. Tên Lan, sđt 0912345678, địa chỉ 12 Nguyễn Trãi Hà Nội"


def _order(db, shop_id: int, *, status: str = "shipping", name: str = "Lan", phone: str = "0912345678") -> ShopOrder:
    order = ShopOrder(
        shop_id=shop_id, customer_name=name, phone=phone, address="12 Nguyễn Trãi Hà Nội",
        items_json=json.dumps([{"name": "Tã quần 3 size L, XL, XXL", "qty": 1, "unit_price": 139000}], ensure_ascii=False),
        total_amount=139000, status=status, source="messenger",
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return order


def test_catalog_lists_agents_and_six_skills(make_shop):
    shop = make_shop("bebe")
    body = shop.get("/skills").json()
    assert [a["key"] for a in body["agents"]] == ["sales", "care"]
    assert {s["key"] for s in body["skills"]} == {
        "consult_close", "faq_script", "order_status", "returns_exchange", "followup_abandoned", "reengage_customers",
    }
    by_agent = {s["agent"] for s in body["skills"]}
    assert by_agent == {"sales", "care"}
    assert all(s["enabled"] for s in body["skills"])
    assert all(s["templates"] for s in body["skills"])


def test_consult_and_close_order(make_shop, db):
    shop = make_shop("bebe")
    asked = shop.post("/skills/run", {"text": "Tã quần size XXL giá bao nhiêu?"}).json()
    assert asked["matched"] and asked["skill"] == "consult_close" and asked["agent"] == "sales"
    assert "139.000đ" in asked["reply"]
    assert asked["tools"] == []
    assert asked["tools_allowed"] == ["orders", "vietqr"]

    closed = shop.post("/skills/run", {"text": CLOSE}).json()
    assert closed["skill"] == "consult_close"
    assert "chốt đơn" in closed["replies"][0]
    assert "Lan" in closed["replies"][0]
    assert any("vietqr.io" in line and "DH" in line for line in closed["replies"])
    assert closed["tools"] == ["orders", "vietqr"]
    db.expire_all()
    order = db.query(ShopOrder).filter(ShopOrder.shop_id == shop.id).one()
    assert order.phone == "0912345678" and order.total_amount == 139000 and order.source == "skill"


def test_faq_script_answers_from_shop_knowledge(make_shop, db):
    shop = make_shop("bebe")
    knowledge = load_knowledge(db, shop.id)
    knowledge["faq"] = [{"q": "Shop mở cửa giờ nào", "a": "Dạ shop mở 8h đến 21h mỗi ngày"}]
    save_knowledge(db, shop.id, knowledge)
    hit = shop.post("/skills/run", {"text": "Shop mở cửa giờ nào vậy?"}).json()
    assert hit["skill"] == "faq_script" and hit["tools"] == []
    assert hit["reply"] == "Dạ shop mở 8h đến 21h mỗi ngày"
    miss = shop.post("/skills/run", {"skill": "faq_script", "text": "con mèo màu gì"}).json()
    assert "kịch bản shop" in miss["reply"]


def test_order_and_shipping_status(make_shop, db):
    shop = make_shop("bebe")
    order = _order(db, shop.id)
    db.add(ShopShipment(
        shop_id=shop.id, order_id=order.id, provider="ghn", client_code="C1",
        tracking_code="GHN123", status="delivering",
    ))
    db.commit()
    body = shop.post("/skills/run", {"text": "Đơn hàng của 0912345678 giao tới đâu?"}).json()
    assert body["skill"] == "order_status" and body["agent"] == "care"
    assert body["tools"] == ["orders", "crm", "shipping"]
    assert f"#{order.id}" in body["reply"]
    assert "GHN" in body["reply"] and "GHN123" in body["reply"] and "Đang giao hàng" in body["reply"]
    missing = shop.post("/skills/run", {"skill": "order_status", "text": "đơn của 0900000000"}).json()
    assert "chưa thấy đơn" in missing["reply"]


def test_returns_exchange_uses_shop_policy(make_shop, db):
    shop = make_shop("bebe")
    order = _order(db, shop.id, status="completed")
    knowledge = load_knowledge(db, shop.id)
    knowledge["return_policy"] = "Đổi trả trong 3 ngày nếu còn tem."
    save_knowledge(db, shop.id, knowledge)
    body = shop.post("/skills/run", {"text": "Mình muốn đổi trả hàng lỗi, sđt 0912345678"}).json()
    assert body["skill"] == "returns_exchange"
    assert body["tools"] == ["orders", "crm"]
    assert "3 ngày" in body["reply"] and f"#{order.id}" in body["reply"] and "hàng lỗi" in body["reply"]
    need = shop.post("/skills/run", {"skill": "returns_exchange", "text": "đổi trả giúp em"}).json()
    assert "số điện thoại" in need["reply"]


def _blank_shop(client, owner):
    r = client.post("/v1/shop/shops", json={"name": "Shop trống"}, headers=owner["headers"])
    assert r.status_code == 200, r.text
    return r.json()["shop"]["id"]


def test_follow_up_abandoned_chats(make_shop, db, client, owner):
    shop = make_shop("bebe")
    conv = ShopConversation(shop_id=shop.id, psid="cust-1", channel="messenger", customer_name="Hạnh", status="open")
    db.add(conv)
    db.flush()
    db.add(ShopMessage(conversation_id=conv.id, role="customer", text="còn tã size XXL không shop"))
    db.commit()
    body = shop.post("/skills/run", {"text": "nhắc khách hội thoại bỏ dở"}).json()
    assert body["skill"] == "followup_abandoned"
    assert "orders" in body["tools"] and "crm" in body["tools"]
    assert body["replies"] == ["Dạ Hạnh ơi, mình còn cần em hỗ trợ còn tã size XXL không shop không ạ?"]
    blank = _blank_shop(client, owner)
    quiet = client.post(f"/v1/shop/shops/{blank}/skills/run", json={"skill": "followup_abandoned"}, headers=owner["headers"])
    assert "không có hội thoại" in quiet.json()["reply"]


def test_reengage_past_customers(make_shop, db, client, owner):
    shop = make_shop("bebe")
    order = _order(db, shop.id, status="completed", name="Lan")
    cust = CrmCustomer(shop_id=shop.id, display_name="Chị Hoa")
    db.add(cust)
    db.flush()
    db.add(CrmIdentity(shop_id=shop.id, customer_id=cust.id, kind="phone", channel="", value="0912345678"))
    db.commit()
    body = shop.post("/skills/run", {"text": "chăm lại khách cũ"}).json()
    assert body["skill"] == "reengage_customers" and body["agent"] == "sales"
    assert body["tools"] == ["orders", "crm", "vietqr"]
    assert "Chị Hoa" in body["reply"] and "Tã quần" in body["reply"] and "vietqr.io" in body["reply"]
    assert f"DH{order.id}" in body["reply"]
    blank = _blank_shop(client, owner)
    empty = client.post(f"/v1/shop/shops/{blank}/skills/run", json={"skill": "reengage_customers"}, headers=owner["headers"])
    assert "chưa có khách" in empty.json()["reply"]


def test_owner_can_disable_a_skill_and_edit_its_template(make_shop):
    shop = make_shop("bebe")
    shop.put("/skills/consult_close", {"templates": {"consult": "BẢNG GIÁ {product}: {price}"}})
    edited = shop.post("/skills/run", {"text": "Tã quần size XXL giá bao nhiêu?"}).json()
    assert edited["reply"].startswith("BẢNG GIÁ Tã quần")
    saved = shop.put("/skills/consult_close", {"enabled": False}).json()["skill"]
    assert saved["enabled"] is False
    off = shop.post("/skills/run", {"skill": "consult_close", "text": "giá bao nhiêu"}).json()
    assert off["matched"] is False and off["reason"] == "disabled"
    assert shop.post("/skills/run", {"text": "Tã quần size XXL giá bao nhiêu?"}).json()["matched"] is False


def test_sales_agent_does_not_run_care_skills(make_shop, db):
    shop = make_shop("bebe")
    _order(db, shop.id)
    body = shop.post("/skills/run", {"agent": "sales", "text": "Mình muốn đổi trả hàng lỗi, sđt 0912345678"}).json()
    assert body["matched"] is False
    care = shop.post("/skills/run", {"agent": "care", "text": "Mình muốn đổi trả hàng lỗi, sđt 0912345678"}).json()
    assert care["skill"] == "returns_exchange"


def test_agent_reports_enabled_connectors_without_sending(make_shop):
    shop = make_shop("bebe")
    assert shop.post("/skills/run", {"text": "Tã quần size XXL giá bao nhiêu?"}).json()["connectors"] == []
    shop.connect_page("100069381623482")
    again = shop.post("/skills/run", {"text": "Tã quần size XXL giá bao nhiêu?"}).json()
    assert again["connectors"] == ["facebook"]
    assert again["skill"] == "consult_close"
    root = Path(__file__).resolve().parents[1] / "app" / "shop" / "skills"
    source = "\n".join(p.read_text() for p in root.glob("*.py"))
    for banned in ("channels.facebook", "channels.instagram", "channels.zalo", "channels.threads",
                   "channels.tiktok_shop", "channels.shopee", "channels.lazada", "send_text", "send_message"):
        assert banned not in source


def test_skill_routes_are_tenant_scoped(make_shop, other_owner, client):
    shop = make_shop("bebe")
    assert client.get(f"/v1/shop/shops/{shop.id}/skills", headers=other_owner["headers"]).status_code == 404
    assert shop.put("/skills/nope", {"enabled": False}).status_code == 404
    assert shop.put("/skills/consult_close", {"templates": {"nope": "x"}}).status_code == 422
    assert shop.post("/skills/run", {"agent": "warehouse", "text": "x"}).status_code == 422
