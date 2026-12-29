"""The marketing figures come from stored orders and commission, and missing data is named."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from app.marketing_facts import marketing_files
from app.shop.affiliate.models import AffiliateConversion, AffiliateItem, AffiliatePost
from app.shop.knowledge import allowed_amounts, build_system_prompt, load_knowledge, public_products, save_knowledge
from app.shop.models import Shop, ShopOrder

NOW = datetime.now(timezone.utc)


def _shop(client, db, label: str) -> tuple[Shop, dict[str, str]]:
    body = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"}).json()
    shop = Shop(org_id=int(body["orgId"]), name="Tiệm Na")
    db.add(shop)
    db.commit()
    return shop, {"Authorization": f"Bearer {body['apiKey']}"}


def _order(db, shop, days_ago: int, name: str, qty: int, price: int, **extra) -> None:
    db.add(ShopOrder(**{
        "shop_id": shop.id, "items_json": json.dumps([{"name": name, "qty": qty, "unit_price": price}]),
        "total_amount": qty * price, "status": "completed", "created_at": NOW - timedelta(days=days_ago),
        "customer_name": "Chị Hoa", "phone": "0909123456", **extra,
    }))
    db.commit()


def _sale(db, shop, order: str, status: str, amount: int, post_id: int | None, days_ago: int = 1) -> None:
    db.add(AffiliateConversion(
        shop_id=shop.id, provider="accesstrade", external_id=order, order_id=order, post_id=post_id, marketplace="shopee",
        status=status, commission=amount, ordered_at=NOW - timedelta(days=days_ago)))
    db.commit()


def test_shop_figures_compare_two_periods_and_hide_customers(client, db):
    shop, _ = _shop(client, db, "facts-shop")
    save_knowledge(db, shop.id, {"products": [
        {"name": "Áo thun", "price": 100_000, "cost": 60_000, "stock": 5},
        {"name": "Quần jean", "price": 300_000, "stock": 0},
        {"name": "Nón", "price": 50_000, "cost": 20_000, "stock": 9, "note": "Vải dù"},
    ]})
    _order(db, shop, 1, "Áo thun", 3, 100_000)
    _order(db, shop, 2, "Quần jean", 1, 300_000, source="zalo")
    _order(db, shop, 3, "Áo thun", 9, 100_000, status="canceled")
    _order(db, shop, 40, "Áo thun", 2, 100_000)
    text = marketing_files(db, shop.org_id)[0]["text"]
    assert "Đơn: 2 (tăng 100%, kỳ trước 1). Đơn hủy: 1." in text
    assert "Doanh thu: 600.000đ (tăng 200%, kỳ trước 200.000đ)" in text
    assert "- Áo thun: bán 3 (tăng 50%), doanh thu 300.000đ, lãi gộp 120.000đ, còn 5, chủ chưa ghi đặc điểm" in text
    assert "- Quần jean: bán 1 (kỳ trước không có), doanh thu 300.000đ, chưa có giá vốn, HẾT HÀNG" in text
    assert "- Nón: giá 50.000đ, giá vốn 20.000đ, lãi gộp 30.000đ một món, còn 9, đặc điểm chủ ghi: Vải dù" in text
    assert "Zalo: 1 đơn, 300.000đ" in text
    assert "giá vốn của 1 món (Quần jean)" in text and "chi phí quảng cáo" in text
    assert "Hoa" not in text and "0909" not in text
    assert "Tiếp thị liên kết" not in text


def test_cost_is_kept_but_never_used_for_public_text(client, db):
    shop, _ = _shop(client, db, "facts-cost")
    save_knowledge(db, shop.id, {"products": [{"name": "Áo thun", "price": 100_000, "cost": 61_000}]})
    # An app without the cost field saves the list again.
    save_knowledge(db, shop.id, {"products": [{"name": "Áo thun", "price": 120_000}]})
    k = load_knowledge(db, shop.id)
    assert (k["products"][0]["price"], k["products"][0]["cost"]) == (120_000, 61_000)
    assert "cost" not in public_products(k)[0]
    assert "61" not in build_system_prompt(k) and 61_000 not in allowed_amounts(k)
    save_knowledge(db, shop.id, {"products": [{"name": "Áo thun", "price": 120_000, "cost": None}]})
    assert load_knowledge(db, shop.id)["products"][0]["cost"] is None


def test_no_orders_is_missing_data_not_zero(client, db):
    shop, _ = _shop(client, db, "facts-empty")
    text = marketing_files(db, shop.org_id)[0]["text"]
    assert "Chưa có đơn nào được lưu" in text and "Doanh thu:" not in text
    assert marketing_files(db, 987654) == []


def test_affiliate_figures_keep_waiting_money_apart(client, db):
    shop, _ = _shop(client, db, "facts-affiliate")
    item = AffiliateItem(shop_id=shop.id, url="https://shopee.vn/x", marketplace="shopee", name="Tai nghe X1",
                         price=200_000, commission_rate=10, notes="Pin 6 giờ")
    db.add(item)
    db.commit()
    post = AffiliatePost(shop_id=shop.id, item_id=item.id, channel="facebook", code="facts1", status="published")
    db.add(post)
    db.commit()
    _sale(db, shop, "o1", "approved", 20_000, post.id)
    _sale(db, shop, "o2", "hold", 30_000, post.id)
    _sale(db, shop, "o3", "rejected", 10_000, None)
    _sale(db, shop, "o4", "approved", 99_000, post.id, days_ago=45)
    text = marketing_files(db, shop.org_id)[0]["text"]
    assert "đã duyệt 20.000đ, đang chờ 30.000đ (chưa phải tiền đã có), bị hủy 10.000đ. 2 đơn, kỳ trước 1 đơn." in text
    assert "- Tai nghe X1 trên Facebook: 2 đơn, đã duyệt 20.000đ, đang chờ 30.000đ, bị hủy 0đ" in text
    assert "- Đơn không gắn được với bài nào: 0 đơn" in text
    assert "hoa hồng 10%, khoảng 20.000đ một đơn, 1 bài, 1 đã đăng, đặc điểm chủ ghi: Pin 6 giờ" in text


def test_a_company_run_reads_the_figures(client, db, monkeypatch):
    shop, headers = _shop(client, db, "facts-run")
    _order(db, shop, 1, "Áo thun", 3, 100_000)
    seen: dict = {}

    def fake_job(_ws, _job_id, payload, **_kwargs):
        seen.update(payload)
        return {"ok": True}

    monkeypatch.setattr("uap.tenant_sandbox.run_workspace_job", fake_job)
    company = client.post("/v1/companies", json={"templateId": "online-shop-sales"}, headers=headers).json()["company"]
    assert [d["name"] for d in company["departments"]][0] == "Số liệu bán hàng"
    ran = client.post(f"/v1/companies/{company['companyId']}/delegate", headers=headers,
                      json={"title": "Bán thêm áo", "background": False})
    assert ran.status_code == 200, ran.text
    facts = [row for row in seen["files"] if row["name"].startswith("marketing-facts:")]
    assert len(facts) == 1 and "Áo thun: bán 3" in facts[0]["text"]
