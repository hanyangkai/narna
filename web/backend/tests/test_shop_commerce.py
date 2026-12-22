"""Social Commerce Intelligence: connector honesty, catalog, command center, tenant isolation."""

from __future__ import annotations

from app.shop.commerce.sdk import PENDING
from app.shop.models import ShopOrder


def test_connector_catalog_declares_real_and_pending_platforms(client):
    r = client.get("/v1/shop/commerce/connectors")
    assert r.status_code == 200, r.text
    body = r.json()
    keys = {c["key"] for c in body["connectors"]}
    for required in ("facebook", "instagram", "zalo", "threads", "shopee", "lazada", "tiktok_shop",
                     "shopify", "youtube", "google_ads"):
        assert required in keys
    shopify = next(c for c in body["connectors"] if c["key"] == "shopify")
    assert shopify["implementation"] == "pending"
    assert shopify["capabilities"]["orders"]["status"] == PENDING
    shopee = next(c for c in body["connectors"] if c["key"] == "shopee")
    assert shopee["capabilities"]["chat"]["status"] == "not_possible"
    assert shopee["capabilities"]["orders"]["status"] == "available"
    facebook = next(c for c in body["connectors"] if c["key"] == "facebook")
    assert facebook["capabilities"]["publish_post"]["status"] == "available"
    threads = next(c for c in body["connectors"] if c["key"] == "threads")
    assert threads["capabilities"]["inbound_messages"]["status"] in ("not_possible", "unsupported")


def test_pending_connector_never_fakes_success(client, make_shop):
    shop = make_shop()
    r = shop.post("/commerce/connectors/shopify/operate?operation=write")
    assert r.status_code == 409, r.text
    body = r.json()
    assert body["code"] == "unavailable"
    assert body.get("ok") is not True
    sync = shop.post("/commerce/connectors/shopify/sync")
    assert sync.status_code == 409
    assert sync.json().get("ok") is not True


def test_health_dashboard_lists_pending_and_missing_connections(client, make_shop):
    shop = make_shop()
    r = shop.get("/commerce/health")
    assert r.status_code == 200, r.text
    body = r.json()
    by_key = {c["key"]: c for c in body["connectors"]}
    assert by_key["youtube"]["health"]["status"] == "pending"
    assert by_key["facebook"]["health"]["status"] in ("not_connected", "connected")
    assert "dead_letters" in body


def test_content_studio_adapts_per_platform_and_requires_approval(client, make_shop):
    shop = make_shop()
    created = shop.post("/commerce/content", {
        "brief": "Ra mat mau moi",
        "platforms": ["facebook", "instagram", "tiktok", "shopee"],
        "product_name": "",
    })
    assert created.status_code == 200, created.text
    data = created.json()
    variants = data["variants"]
    bodies = [variants[p]["body"] for p in variants]
    assert len(set(bodies)) == len(bodies)
    assert data["identical_cross_post"] is False
    assert variants["shopee"]["publish"]["status"] == "prepare_only"
    assert variants["tiktok"]["publish"]["status"] == "pending"
    submitted = shop.post(f"/commerce/content/{data['id']}/submit")
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["published"] is False
    assert submitted.json()["approval_id"]


def test_calendar_and_inbox_and_listening(client, make_shop):
    shop = make_shop()
    shop.post("/commerce/content", {"brief": "Lich tuan", "platforms": ["facebook"]})
    cal = shop.get("/commerce/calendar?view=week")
    assert cal.status_code == 200
    assert cal.json()["view"] == "week"
    inbox = shop.get("/commerce/inbox")
    assert inbox.status_code == 200
    assert "limitations" in inbox.json()
    listen = shop.get("/commerce/listening")
    assert listen.status_code == 200
    assert listen.json()["brand_monitoring_public_web"]["status"] == "unavailable"


def test_catalog_inventory_and_price_change_needs_approval(client, make_shop, db):
    shop = make_shop("bebe")
    products = shop.get("/commerce/products")
    assert products.status_code == 200, products.text
    items = products.json()["products"]
    assert items, "preset shop should already have knowledge products"
    sku = items[0]["sku"]
    inv = shop.get("/commerce/inventory")
    assert inv.status_code == 200
    assert inv.json()["source_of_truth"] == "catalog"
    price = shop.post("/commerce/pricing/propose", {"sku": sku, "price": 199000})
    assert price.status_code == 200, price.text
    assert price.json()["approval_required"] is True
    pricing = shop.get("/commerce/pricing")
    assert pricing.json()["competitor_prices"]["status"] == "unavailable"


def test_analytics_does_not_invent_profit(client, make_shop, db):
    shop = make_shop("bebe")
    db.add(ShopOrder(shop_id=shop.id, customer_name="Lan", phone="0900000001",
                     items_json='[{"name":"Ao","qty":1,"unit_price":100000}]',
                     total_amount=100000, status="completed", source="messenger"))
    db.commit()
    r = shop.get("/commerce/analytics")
    assert r.status_code == 200, r.text
    kpis = r.json()["kpis"]
    assert kpis["revenue"] >= 100000
    assert kpis["gross_profit"] is None
    assert kpis["roas"] is None
    assert "product_cost" in r.json()["missing_fields"]
    assert r.json()["invented"] is False
    asked = shop.post("/commerce/analytics/ask", {"question": "Which platform generated the highest contribution margin?"})
    assert asked.status_code == 200
    assert asked.json()["missing_fields"]


def test_command_center_and_agents_persist_real_runs(client, make_shop):
    shop = make_shop()
    cmd = shop.post("/commerce/command", {"text": "Find unanswered customer messages."})
    assert cmd.status_code == 200, cmd.text
    assert cmd.json()["intent"] == "unanswered"
    assert cmd.json()["verification"]["faked_connector_success"] is False
    run = shop.post("/commerce/agents/chief_growth_officer/run", {"command": "Launch a new product"})
    assert run.status_code == 200, run.text
    assert run.json()["status"] in ("completed", "blocked")
    assert run.json()["tasks"]
    listed = shop.get("/commerce/agents")
    assert any(a["key"] == "customer_support" for a in listed.json()["agents"])


def test_refund_is_approval_only(client, make_shop, db):
    shop = make_shop()
    order = ShopOrder(shop_id=shop.id, customer_name="Minh", phone="0900000002",
                      items_json="[]", total_amount=50000, status="completed", source="shopee")
    db.add(order)
    db.commit()
    db.refresh(order)
    r = shop.post(f"/commerce/orders/{order.id}/refund")
    assert r.status_code == 200, r.text
    assert r.json()["executed"] is False
    assert r.json()["approval_required"] is True


def test_tenant_isolation(client, make_shop, other_owner):
    shop = make_shop()
    r = client.get(f"/v1/shop/shops/{shop.id}/commerce/overview", headers=other_owner["headers"])
    assert r.status_code == 404
    work = client.get("/v1/shop/commerce/workspaces", headers=other_owner["headers"])
    assert work.status_code == 200
    assert work.json()["shops"] == []


def test_overview_payload(client, make_shop):
    shop = make_shop()
    r = shop.get("/commerce/overview")
    assert r.status_code == 200, r.text
    body = r.json()
    for key in ("connected_channels", "sales", "recent_orders", "recommendations", "pending_approvals"):
        assert key in body


def test_retry_and_event_key_are_stable():
    from app.shop.commerce.sync import backoff_seconds, event_key
    assert event_key("shopee", b"abc") == event_key("shopee", b"abc")
    assert event_key("shopee", b"abc") != event_key("lazada", b"abc")
    assert backoff_seconds(1) < backoff_seconds(3)
