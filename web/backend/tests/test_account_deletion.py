"""DELETE /v1/auth/account removes the caller's org, shops and their data, and nothing else."""

from __future__ import annotations

from conftest import fb_post, msg_event

from app.models import ApiKey, Organization
from app.shop.models import Shop, ShopConversation, ShopMessage, ShopOrder

PAGE = "100069381623482"


def test_delete_account_removes_everything_owned(client, make_shop, db, owner, other_owner):
    shop = make_shop("bebe")
    other = make_shop("bebe", headers=other_owner["headers"])
    assert shop.post("/pages", {"page_id": PAGE, "access_token": "EAAB-secret-token-1234"}).status_code == 200
    fb_post(client, msg_event(PAGE, "cus-order", "lấy 2 tã quần size XXL, tên Lan, sđt 0912345678, địa chỉ 12 Ruby City 3 Long Biên"))
    assert db.query(ShopMessage).count() > 0

    r = client.delete("/v1/auth/account", headers=owner["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["deleted"] is True

    db.expire_all()
    assert db.get(Organization, owner["org_id"]) is None
    assert db.query(ApiKey).filter(ApiKey.org_id == owner["org_id"]).count() == 0
    assert db.query(Shop).filter(Shop.id == shop.id).count() == 0
    assert db.query(ShopConversation).filter(ShopConversation.shop_id == shop.id).count() == 0
    assert db.query(ShopOrder).filter(ShopOrder.shop_id == shop.id).count() == 0
    assert db.query(ShopMessage).count() == 0

    # The key no longer works; the other owner is untouched.
    assert client.get("/v1/auth/me", headers=owner["headers"]).status_code == 401
    assert db.get(Organization, other_owner["org_id"]) is not None
    assert client.get(f"/v1/shop/shops/{other.id}", headers=other_owner["headers"]).status_code == 200


def test_delete_account_requires_a_key(client):
    assert client.delete("/v1/auth/account").status_code == 401


def test_review_demo_account_has_sample_data_and_a_working_key(client, db):
    from app.shop.review_demo import ensure_review_account

    out = ensure_review_account(db, "AppReview@narna.org")
    h = {"Authorization": f"Bearer {out['api_key']}"}
    shops = client.get("/v1/shop/shops", headers=h).json()["shops"]
    assert [s["id"] for s in shops] == [out["shop_id"]]
    assert client.get(f"/v1/shop/shops/{out['shop_id']}/conversations", headers=h).json()["conversations"]
    assert client.get(f"/v1/shop/shops/{out['shop_id']}/orders", headers=h).json()["orders"]
    again = ensure_review_account(db, "appreview@narna.org")  # idempotent: same org and shop
    assert (again["org_id"], again["shop_id"]) == (out["org_id"], out["shop_id"])
