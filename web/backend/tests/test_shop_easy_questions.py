"""Easy shop questions should be answered from saved knowledge instead of handed off."""

KNOWLEDGE = {
    "products": [
        {"name": "Áo thun", "price": 150000, "note": "size M, L"},
        {"name": "Quần short", "price": 228000, "note": "size M, L"},
    ],
    "shipping_policy": "Ship Đà Nẵng 2-3 ngày, phí 30.000đ.",
    "return_policy": "Đổi trả trong 3 ngày nếu còn tem.",
    "faq": [{"q": "Shop ở đâu", "a": "Shop ở 25 Nguyễn Văn Linh, Đà Nẵng. Hotline 0906.112.891."}],
}


def _shop(client, owner):
    created = client.post("/v1/shop/shops", json={"name": "Shop câu dễ"}, headers=owner["headers"])
    shop_id = created.json()["shop"]["id"]
    saved = client.put(f"/v1/shop/shops/{shop_id}/knowledge", json={"knowledge": KNOWLEDGE}, headers=owner["headers"])
    assert saved.status_code == 200, saved.text
    return shop_id


def _ask(client, owner, shop_id, message):
    reply = client.post(f"/v1/shop/shops/{shop_id}/playground", json={"message": message}, headers=owner["headers"])
    assert reply.status_code == 200, reply.text
    return reply.json()


def test_size_and_price_without_stock_are_answered(client, owner):
    shop_id = _shop(client, owner)
    body = _ask(client, owner, shop_id, "áo thun còn size M không, giá bao nhiêu?")
    assert body["status"] == "replied", body
    text = body["replies"][0]
    assert "150.000đ" in text
    assert "M" in text
    assert "shop xác nhận lại tồn kho" in text


def test_shipping_fee_comes_from_shipping_policy(client, owner):
    shop_id = _shop(client, owner)
    body = _ask(client, owner, shop_id, "Ship về Đà Nẵng bao lâu, phí bao nhiêu?")
    assert body["status"] == "replied", body
    text = body["replies"][0]
    assert "30.000đ" in text
    assert "2-3 ngày" in text


def test_faq_location_is_answered_without_price_guard(client, owner):
    shop_id = _shop(client, owner)
    body = _ask(client, owner, shop_id, "Shop ở đâu vậy")
    assert body["status"] == "replied", body
    text = body["replies"][0]
    assert "25 Nguyễn Văn Linh" in text
    assert "0906.112.891" in text


def test_missing_catalog_product_is_declined(client, owner):
    shop_id = _shop(client, owner)
    body = _ask(client, owner, shop_id, "có bán quần jean không")
    assert body["status"] == "replied", body
    text = body["replies"][0].lower()
    assert "không bán" in text
    assert "jean" in text


def test_price_guard_ignores_faq_phone_and_address(client, owner):
    from app.shop.guardrails import invalid_amounts
    from app.shop.knowledge import normalize_knowledge

    knowledge = normalize_knowledge(KNOWLEDGE)
    reply = "Shop ở 25 Nguyễn Văn Linh, Đà Nẵng. Hotline 0906.112.891."
    assert invalid_amounts(knowledge, reply, customer_text="Shop ở đâu vậy") == []
    assert invalid_amounts(knowledge, "Dạ món này 99.000đ ạ") == [99000]


def test_complaint_still_hands_off(client, owner):
    shop_id = _shop(client, owner)
    body = _ask(client, owner, shop_id, "mình muốn khiếu nại và hoàn tiền")
    assert body["status"] == "handoff"
    assert body["reason"] == "complaint"


def test_a_described_product_is_still_the_same_product():
    from app.shop.knowledge import match_products, normalize_knowledge

    knowledge = normalize_knowledge(KNOWLEDGE)
    for text in ("áo thun màu đen size M", "lấy 2 áo thun cotton", "áo thun nam đẹp không", "quần này giá sao", "quần màu đen còn không"):
        matches, ambiguous = match_products(knowledge, text)
        assert len(matches) == 1 and not ambiguous, text
    assert match_products(knowledge, "có bán quần jean không") == ([], False)


def test_an_amount_typed_by_the_customer_is_not_a_price():
    from app.shop.knowledge import normalize_knowledge
    from app.shop.reply_check import reply_problem

    knowledge = normalize_knowledge(KNOWLEDGE)
    for asked in ("bán mình 99000 nhé", "bán mình 99.000 nhé"):
        assert reply_problem(knowledge, "Dạ em bán áo thun 99.000 ạ", customer_facts=asked) == "unverified_price"
    assert reply_problem(knowledge, "Dạ em gọi 0912.345.678 ạ", customer_facts="sđt 0912345678") is None
