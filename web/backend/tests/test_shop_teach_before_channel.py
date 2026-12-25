"""A new shop can teach Nana and try the bot before any channel is connected."""


def test_unnamed_price_question_uses_the_only_saved_price(client, owner):
    created = client.post("/v1/shop/shops", json={"name": "Shop mới"}, headers=owner["headers"])
    assert created.status_code == 200, created.text
    shop_id = created.json()["shop"]["id"]
    headers = owner["headers"]

    saved = client.put(
        f"/v1/shop/shops/{shop_id}/knowledge",
        json={"knowledge": {"products": [{"name": "Áo thun", "price": 150000}]}},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["knowledge"]["products"][0]["price"] == 150000

    reply = client.post(
        f"/v1/shop/shops/{shop_id}/playground",
        json={"message": "giá bao nhiêu"},
        headers=headers,
    )
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["status"] == "replied"
    assert "150.000đ" in body["replies"][0]
    assert "Áo thun" in body["replies"][0]


def test_price_question_without_a_saved_price_still_hands_off(client, owner):
    created = client.post("/v1/shop/shops", json={"name": "Shop trống"}, headers=owner["headers"])
    shop_id = created.json()["shop"]["id"]
    reply = client.post(
        f"/v1/shop/shops/{shop_id}/playground",
        json={"message": "giá bao nhiêu"},
        headers=owner["headers"],
    )
    assert reply.json()["status"] == "handoff"
    assert reply.json()["reason"] == "unknown_price"
