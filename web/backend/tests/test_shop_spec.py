"""Roles, durable jobs, and member login for the shared workspace."""

from __future__ import annotations

import hashlib

from app.models import ApiKey, OrgMember
from app.passwords import hash_password
from app.shop.commerce.jobs import run_once
from app.shop.commerce.models import CommerceJob


def test_viewer_cannot_queue_a_job(client, make_shop, db, owner):
    shop = make_shop()
    member = OrgMember(
        org_id=owner["org_id"], email="viewer@example.com",
        password_hash=hash_password("ViewerPass1"), role="viewer", status="active",
    )
    db.add(member)
    db.flush()
    key = "uap_live_viewer_test_key_000000000099"
    db.add(ApiKey(org_id=owner["org_id"], key_prefix=key[:16], key_hash=hashlib.sha256(key.encode()).hexdigest(),
                  member_id=member.id, role="viewer"))
    db.commit()
    headers = {"Authorization": f"Bearer {key}"}
    readable = client.get(f"/v1/shop/shops/{shop.id}/commerce/jobs", headers=headers)
    assert readable.status_code == 200, readable.text
    blocked = client.post(
        f"/v1/shop/shops/{shop.id}/commerce/jobs",
        headers=headers,
        json={"kind": "sync", "connector": "facebook"},
    )
    assert blocked.status_code == 403


def test_queued_sync_survives_until_the_worker_runs(client, make_shop, db):
    shop = make_shop()
    queued = shop.post("/commerce/jobs", {"kind": "north_star", "brief": "30 ngay"})
    assert queued.status_code == 200, queued.text
    job_id = queued.json()["job"]["id"]
    assert queued.json()["job"]["status"] == "queued"
    row = db.get(CommerceJob, job_id)
    assert row is not None and row.status == "queued"
    assert run_once() is True
    db.expire_all()
    done = shop.get(f"/commerce/jobs/{job_id}")
    assert done.status_code == 200, done.text
    assert done.json()["job"]["status"] == "done"
    assert done.json()["job"]["result"]


def test_disabled_member_key_stops_working(client, owner, db):
    created = client.post(
        "/v1/shop/members",
        headers=owner["headers"],
        json={"email": "gone@example.com", "password": "ViewerPass1", "role": "viewer"},
    )
    assert created.status_code == 200, created.text
    login = client.post("/v1/auth/login", json={"email": "gone@example.com", "password": "ViewerPass1"})
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['apiKey']}"}
    assert client.get("/v1/shop/session", headers=headers).json()["role"] == "viewer"
    disabled = client.delete(f"/v1/shop/members/{created.json()['member']['id']}", headers=owner["headers"])
    assert disabled.status_code == 200, disabled.text
    blocked = client.get("/v1/shop/shops", headers=headers)
    assert blocked.status_code == 401


def test_facebook_history_pull_stores_messages_without_replying(client, make_shop, graph):
    shop = make_shop()
    shop.connect_page("10001")
    graph.conversations = [{
        "participants": {"data": [{"id": "10001"}, {"id": "user-9", "name": "Lan"}]},
        "messages": {"data": [{
            "id": "mid-history-1", "message": "còn hàng không",
            "from": {"id": "user-9", "name": "Lan"},
        }]},
    }]
    synced = shop.post("/commerce/connectors/facebook/sync")
    assert synced.status_code == 200, synced.text
    body = synced.json()["result"]
    assert body["pulled"] is True
    assert body["result"]["stored"] == 1
    assert graph.of("send_message") == []
    inbox = shop.get("/commerce/inbox")
    assert inbox.status_code == 200, inbox.text
    previews = " ".join(c.get("preview") or "" for c in inbox.json().get("conversations") or [])
    assert "còn hàng không" in previews
    again = shop.post("/commerce/connectors/facebook/sync")
    assert again.json()["result"]["result"]["duplicate"] == 1
    assert graph.of("send_message") == []


def test_agent_run_records_adqa(client, make_shop):
    shop = make_shop()
    run = shop.post("/commerce/agents/customer_support/run", {"command": "tin cho tra loi"})
    assert run.status_code == 200, run.text
    adqa = (run.json().get("result") or {}).get("adqa") or {}
    assert adqa.get("available") is True
    assert adqa.get("dqs") is not None


def test_live_shop_uses_shared_router_when_configured(monkeypatch):
    from app.shop import config
    from app.shop.llm.http_providers import build_provider
    from app.shop.llm.router_provider import RouterProvider

    monkeypatch.setattr(config, "is_live", lambda: True)
    monkeypatch.setenv("UAP_ROUTER_PROVIDER", "openai")
    provider = build_provider()
    assert isinstance(provider, RouterProvider)


def test_catalog_lists_marketplace_sku_missing_from_knowledge(client, make_shop, db):
    from app.shop.commerce.models import CommerceListing

    shop = make_shop()
    db.add(CommerceListing(
        shop_id=shop.id, sku="sku-san", platform="shopee", external_id="ext-1",
        name="Áo sàn", price=120000, stock=2,
    ))
    db.commit()
    products = shop.get("/commerce/products").json()["products"]
    row = next(p for p in products if p["sku"] == "sku-san")
    assert row["source"] == "listing"
    assert row["cost"] is None


def test_overview_recommendations_follow_requested_language(client, make_shop):
    shop = make_shop()
    vi = shop.get("/commerce/overview")
    en = shop.get("/commerce/overview?lang=en")
    assert vi.status_code == 200, vi.text
    assert en.status_code == 200, en.text
    vi_text = " ".join(item["text"] for item in vi.json()["recommendations"])
    en_text = " ".join(item["text"] for item in en.json()["recommendations"])
    assert "kết nối" in vi_text or "hội thoại" in vi_text or "SKU" in vi_text
    assert "connect" in en_text.lower() or "conversation" in en_text.lower() or "SKU" in en_text


def test_mock_content_draft_is_labeled_template(client, make_shop):
    shop = make_shop()
    created = shop.post("/commerce/content", {"brief": "Áo thun tuần này", "platforms": ["facebook"]})
    assert created.status_code == 200, created.text
    assert created.json()["generation"] == "template"
    assert created.json()["variants"]["facebook"]["body"]
    english = shop.post("/commerce/content", {"brief": "This week's tee", "platforms": ["facebook"], "lang": "en"})
    assert english.status_code == 200, english.text
    assert english.json()["title"].startswith("Campaign ")
    assert "Message the shop" in english.json()["variants"]["facebook"]["body"]
    assert english.json()["variants"]["facebook"]["format"] == "post"


def test_agent_run_records_unpriced_cost(client, make_shop):
    shop = make_shop()
    run = shop.post("/commerce/agents/customer_support/run", {"command": "tin cho tra loi"})
    assert run.status_code == 200, run.text
    cost = (run.json().get("result") or {}).get("cost") or {}
    assert cost.get("amount") is None
    assert cost.get("model_calls") == 0
    assert cost.get("reason") == "router_mock"


def test_catalog_reads_canonical_product_when_sku_is_missing_from_knowledge(client, make_shop, db):
    from app.shop.commerce.models import CanonicalRecord

    from app.shop.models import Shop

    shop = make_shop()
    row = db.get(Shop, shop.id)
    db.add(CanonicalRecord(
        shop_id=shop.id, org_id=row.org_id, entity_type="product", platform="shopee",
        external_id="canon-1", fields_json='{"sku":"sku-canon","name":"Áo canonical","price":99000,"stock":4}',
        provenance="test", sync_status="synced",
    ))
    db.commit()
    products = shop.get("/commerce/products").json()["products"]
    row = next(p for p in products if p["sku"] == "sku-canon")
    assert row["source"] == "canonical"
    assert row["name"] == "Áo canonical"
    assert row["price"] == 99000
    assert row["cost"] is None
    inventory = shop.get("/commerce/inventory").json()
    assert inventory["source_of_truth"] == "canonical"


def test_english_skills_and_timeline_titles(client, make_shop, db):
    shop = make_shop("bebe")
    skills = shop.get("/skills", params={"lang": "en"}).json()
    consult = next(item for item in skills["skills"] if item["key"] == "consult_close")
    assert consult["name"] == "Consult and close the order"
    assert skills["agents"][0]["name"] == "Sales"
    assert consult["templates"]["consult"].startswith("Dạ")
    asked = shop.post("/skills/run", {"text": "How much is the XXL item?", "lang": "en"}).json()
    assert asked["matched"] is True
    assert asked["skill"] == "consult_close"
    assert asked["name"] == "Consult and close the order"
    assert "is in stock" in asked["reply"]


def test_english_customer_timeline_titles(client, make_shop, db):
    from tests.conftest import fb_post, msg_event
    from tests.test_shop_security_and_units import BEBE_PAGE

    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    fb_post(client, msg_event(BEBE_PAGE, "tl-en", "xin chào shop"))
    customers = shop.get("/crm/customers").json()["customers"]
    cid = customers[0]["id"]
    shop.post(f"/crm/customers/{cid}/notes", {"text": "Prefers morning delivery"})
    tl = shop.get(f"/crm/customers/{cid}/timeline", params={"lang": "en"}).json()
    assert any(event["title"] == "Customer" for event in tl["events"])
    assert any(event["title"] == "Note" for event in tl["events"])


def test_english_agent_descriptions(client, make_shop):
    shop = make_shop()
    agents = shop.get("/commerce/agents", params={"lang": "en"}).json()["agents"]
    support = next(item for item in agents if item["key"] == "customer_support")
    assert support["does"] == "Waiting messages and support drafts"


def test_dashboard_uses_shop_timezone_and_currency(client, make_shop, db):
    shop = make_shop()
    saved = shop.put("/commerce/locale", {"language": "en", "currency": "USD", "timezone": "UTC"})
    assert saved.status_code == 200, saved.text
    dash = shop.get("/dashboard")
    assert dash.status_code == 200, dash.text
    assert dash.json()["timezone"] == "UTC"
    assert dash.json()["currency"] == "USD"


def test_catalog_and_orders_include_canonical_ids(client, make_shop, db):
    from app.shop.commerce.models import CanonicalRecord, CommerceListing
    from app.shop.models import Shop, ShopOrder

    from app.shop.knowledge import load_knowledge, save_knowledge

    shop = make_shop()
    row = db.get(Shop, shop.id)
    knowledge = load_knowledge(db, shop.id)
    knowledge["products"] = [{"name": "Áo thun", "aliases": ["ao-thun"], "price": 100000, "stock": 3}]
    save_knowledge(db, shop.id, knowledge)
    db.add(CommerceListing(
        shop_id=shop.id, sku="ao-thun", platform="shopee", external_id="sku-1",
        name="Áo thun", price=100000, stock=3,
    ))
    db.add(CanonicalRecord(
        shop_id=shop.id, org_id=row.org_id, entity_type="product", platform="shopee",
        external_id="sku-1", fields_json="{}", provenance="test", sync_status="synced",
    ))
    order = ShopOrder(shop_id=shop.id, customer_name="Khách", phone="", address="", items_json="[]",
                      total_amount=100000, status="new", source="shopee")
    db.add(order)
    db.flush()
    from app.shop.channels.marketplace.models import ShopMpAccount, ShopMpOrderLink
    account = ShopMpAccount(shop_id=shop.id, channel="shopee", external_shop_id="1", status="connected")
    db.add(account)
    db.flush()
    db.add(ShopMpOrderLink(account_id=account.id, shop_id=shop.id, external_order_id="SN1", order_id=order.id))
    db.add(CanonicalRecord(
        shop_id=shop.id, org_id=row.org_id, entity_type="order", platform="shopee",
        external_id="SN1", fields_json="{}", provenance="test", sync_status="synced",
    ))
    db.commit()
    products = shop.get("/commerce/products")
    assert products.status_code == 200, products.text
    listing_ids = [
        listing.get("canonical_id")
        for product in products.json()["products"]
        for listing in product.get("listings") or []
        if listing.get("external_id") == "sku-1"
    ]
    assert listing_ids and listing_ids[0]
    orders = shop.get("/commerce/orders")
    assert orders.status_code == 200, orders.text
    matched = [item for item in orders.json()["orders"] if item["id"] == order.id]
    assert matched and matched[0]["canonical_id"]
    assert matched[0]["external_id"] == "SN1"
    exported = shop.get("/commerce/export")
    assert exported.status_code == 200, exported.text
    assert exported.json()["secrets_included"] is False
    assert exported.json()["counts"]["canonical"] >= 1


def test_shop_create_without_a_name_uses_the_account(client, owner):
    created = client.post("/v1/shop/shops", headers=owner["headers"], json={"reuse_if_any": True})
    assert created.status_code == 200, created.text
    assert created.json()["created"] is True
    assert created.json()["shop"]["name"]
    again = client.post("/v1/shop/shops", headers=owner["headers"], json={})
    assert again.status_code == 200, again.text
    assert again.json()["shop"]["name"]


def test_first_shop_create_can_reuse_the_existing_shop(client, owner):
    first = client.post("/v1/shop/shops", headers=owner["headers"], json={"name": "Shop Một", "reuse_if_any": True})
    assert first.status_code == 200, first.text
    second = client.post("/v1/shop/shops", headers=owner["headers"], json={"name": "Shop Một", "reuse_if_any": True})
    assert second.status_code == 200, second.text
    assert second.json()["created"] is False
    assert second.json()["shop"]["id"] == first.json()["shop"]["id"]
    listed = client.get("/v1/shop/shops", headers=owner["headers"])
    assert len(listed.json()["shops"]) == 1


def test_owner_adds_member_and_member_can_sign_in(client, owner):
    created = client.post(
        "/v1/shop/members",
        headers=owner["headers"],
        json={"email": "ops@example.com", "password": "Operator1", "role": "operator"},
    )
    assert created.status_code == 200, created.text
    login = client.post("/v1/auth/login", json={"email": "ops@example.com", "password": "Operator1"})
    assert login.status_code == 200, login.text
    assert login.json()["role"] == "operator"
    shops = client.get("/v1/shop/shops", headers={"Authorization": f"Bearer {login.json()['apiKey']}"})
    assert shops.status_code == 200, shops.text


def test_analytics_and_orders_read_canonical_amounts(client, make_shop, db):
    from datetime import datetime, timezone

    from app.shop.channels.marketplace.models import ShopMpAccount, ShopMpOrderLink
    from app.shop.commerce.models import CanonicalRecord
    from app.shop.models import Shop, ShopOrder

    shop = make_shop()
    row = db.get(Shop, shop.id)
    order = ShopOrder(
        shop_id=shop.id, customer_name="Lan", phone="", address="",
        items_json='[{"name":"Ao","qty":1,"unit_price":100000}]',
        total_amount=100000, status="completed", source="shopee",
    )
    db.add(order)
    db.flush()
    account = ShopMpAccount(shop_id=shop.id, channel="shopee", external_shop_id="1", status="connected")
    db.add(account)
    db.flush()
    db.add(ShopMpOrderLink(account_id=account.id, shop_id=shop.id, external_order_id="SN-CANON", order_id=order.id))
    db.add(CanonicalRecord(
        shop_id=shop.id, org_id=row.org_id, entity_type="order", platform="shopee",
        external_id="SN-CANON",
        fields_json='{"status":"completed","total_amount":250000,"currency":"VND","items":[{"name":"Ao","qty":1}]}',
        provenance="shopee:test", sync_status="synced",
        source_timestamp=datetime.now(timezone.utc),
    ))
    db.add(CanonicalRecord(
        shop_id=shop.id, org_id=row.org_id, entity_type="order", platform="tiktok_shop",
        external_id="TT-ONLY",
        fields_json='{"status":"completed","total_amount":40000,"currency":"VND","items":[]}',
        provenance="tiktok_shop:test", sync_status="synced",
        source_timestamp=datetime.now(timezone.utc),
    ))
    db.commit()

    analytics = shop.get("/commerce/analytics")
    assert analytics.status_code == 200, analytics.text
    body = analytics.json()
    assert body["sales_by_platform"]["shopee"]["revenue"] == 250000
    assert body["sales_by_platform"]["tiktok_shop"]["revenue"] == 40000
    assert body["kpis"]["gross_profit"] is None
    assert body["invented"] is False
    assert "shop_ci_canonical" in body["sources"]

    orders = shop.get("/commerce/orders")
    assert orders.status_code == 200, orders.text
    listed = orders.json()["orders"]
    linked = [item for item in listed if item.get("external_id") == "SN-CANON"]
    assert linked and linked[0]["order_value"] == 250000
    only = [item for item in listed if item.get("external_id") == "TT-ONLY"]
    assert only and only[0]["order_value"] == 40000
    assert only[0]["canonical_id"]


def test_legacy_orders_are_backfilled_without_overwriting_owner_amounts(client, make_shop, db):
    from app.shop.commerce.models import CanonicalRecord
    from app.shop.models import ShopOrder

    shop = make_shop()
    order = ShopOrder(
        shop_id=shop.id, customer_name="Minh", phone="", address="",
        items_json="[]", total_amount=88000, status="new", source="messenger",
    )
    db.add(order)
    db.commit()
    orders = shop.get("/commerce/orders")
    assert orders.status_code == 200, orders.text
    matched = [item for item in orders.json()["orders"] if item["id"] == order.id]
    assert matched and matched[0]["canonical_id"]
    assert matched[0]["order_value"] == 88000
    db.expire_all()
    legacy = (db.query(CanonicalRecord)
              .filter(CanonicalRecord.shop_id == shop.id, CanonicalRecord.external_id == f"shop-{order.id}")
              .one())
    assert legacy.provenance == "legacy_shop"


def test_content_and_inbox_expose_canonical_records(client, make_shop, db):
    from app.shop.models import ShopComment, ShopConversation

    shop = make_shop()
    created = shop.post("/commerce/content", {"brief": "Canonical draft", "platforms": ["facebook"], "lang": "en"})
    assert created.status_code == 200, created.text
    assert created.json()["canonical_id"]
    listed = shop.get("/commerce/content")
    assert listed.status_code == 200, listed.text
    assert listed.json()["items"][0]["canonical_id"] == created.json()["canonical_id"]

    db.add(ShopConversation(shop_id=shop.id, psid="psid-1", channel="messenger", customer_name="Lan", status="open"))
    db.add(ShopComment(shop_id=shop.id, comment_id="cmt-1", message="còn hàng không", from_name="Minh", status="needs_human"))
    db.commit()
    inbox = shop.get("/commerce/inbox")
    assert inbox.status_code == 200, inbox.text
    conversations = inbox.json()["conversations"]
    comments = inbox.json()["comments"]
    assert conversations and conversations[0]["canonical_id"]
    assert comments and comments[0]["canonical_id"]

    run = shop.post("/commerce/agents/business_intelligence/run", {"command": "revenue"})
    assert run.status_code == 200, run.text
    assert run.json()["result"]["evidence"]
