"""End-to-end shipping flows through the real HTTP API (mock carriers, no network)."""

import json
from datetime import datetime, timedelta, timezone

from conftest import fb_post, msg_event
from shipping_helpers import (  # noqa: F401
    ADDRESS, ADDRESS_PREFIXED, PAGE, connect_ghn, connect_ghtk, get_mock, make_order, reset_shipping, webhook,
)

from app.shop.models import ShopConversation, ShopMessage, ShopOrder
from app.shop.shipping.models import ShopShipment, ShopShipmentEvent, ShopShippingConnection


def ship(shop, order_id, **body):
    return shop.post(f"/orders/{order_id}/shipments", body)


def order_status(db, order_id):
    db.expire_all()
    return db.get(ShopOrder, order_id).status


# --------------------------------------------------------------------------- connections + secrets
def test_provider_catalog_is_public(client):
    r = client.get("/v1/shop/shipping/providers")
    assert r.status_code == 200
    by = {p["key"]: p for p in r.json()["providers"]}
    assert by["ghn"]["implemented"] and not by["jt"]["implemented"] and by["viettelpost"]["access_requirements"]


def test_connect_ghn_encrypts_token_and_never_returns_it(client, make_shop, db):
    shop = make_shop("bebe")
    conn = connect_ghn(shop)
    assert conn["status"] == "connected" and conn["shop_ref"] == "196560" and conn["token_last4"] == "1234"
    assert "ghn-token-secret-1234" not in json.dumps(conn)
    assert "ghn-token-secret-1234" not in json.dumps(shop.get("/shipping/connections").json())
    row = db.query(ShopShippingConnection).one()
    assert row.credentials_enc.startswith("enc:v1:") and "ghn-token-secret" not in row.credentials_enc
    assert row.webhook_secret_enc.startswith("enc:v1:")
    from app.shop.shipping import service

    assert service.load_credentials(row).token == "ghn-token-secret-1234"


def test_connect_ghn_autodetects_single_shop_and_validates_shop_id(client, make_shop):
    shop = make_shop("bebe")
    r = shop.c.put(shop.url("/shipping/connections/ghn"), headers=shop.h, json={"token": "tok-abcd"})
    assert r.status_code == 200 and r.json()["connection"]["shop_ref"] == "196560"
    r = shop.c.put(shop.url("/shipping/connections/ghn"), headers=shop.h, json={"token": "tok-abcd", "shop_ref": "1"})
    assert r.status_code == 422 and r.json()["code"] == "shop_not_found"


def test_connect_rejects_bad_token_and_stores_nothing(client, make_shop, db):
    shop = make_shop("bebe")
    r = shop.c.put(shop.url("/shipping/connections/ghn"), headers=shop.h, json={"token": "bad-token"})
    assert r.status_code == 401 and r.json()["code"] == "auth_failed"
    assert db.query(ShopShippingConnection).count() == 0
    r = shop.c.put(shop.url("/shipping/connections/ghtk"), headers=shop.h, json={"token": "abcd1234"})
    assert r.status_code == 422 and r.json()["code"] == "shop_ref_required"
    r = shop.c.put(shop.url("/shipping/connections/jt"), headers=shop.h, json={"token": "abcd1234"})
    assert r.status_code == 501 and r.json()["code"] == "provider_not_available"
    r = shop.c.put(shop.url("/shipping/connections/dhl"), headers=shop.h, json={"token": "abcd1234"})
    assert r.status_code == 404


def test_reconnect_keeps_token_when_blank_and_updates_settings(client, make_shop, db):
    shop = make_shop("bebe")
    connect_ghn(shop)
    r = shop.c.put(shop.url("/shipping/connections/ghn"), headers=shop.h,
                   json={"token": "", "settings": {"payer": "shop", "default_item_weight_g": 450}})
    s = r.json()["connection"]
    assert s["token_last4"] == "1234" and s["settings"]["payer"] == "shop" and s["settings"]["default_item_weight_g"] == 450
    r = shop.patch("/shipping/connections/ghn", {"settings": {"payer": "nobody"}})
    assert r.status_code == 422 and r.json()["code"] == "bad_settings"
    assert shop.post("/shipping/connections/ghn/test").json()["ok"] is True
    assert shop.c.delete(shop.url("/shipping/connections/ghn"), headers=shop.h).status_code == 200
    assert shop.get("/shipping/connections").json()["connections"] == []


def test_connections_are_tenant_isolated(client, make_shop, owner, other_owner):
    shop = make_shop("bebe")
    connect_ghn(shop)
    mine = shop.get("/shipping/connections")
    assert mine.status_code == 200
    r = client.get(shop.url("/shipping/connections"), headers=other_owner["headers"])
    assert r.status_code == 404
    r = client.put(shop.url("/shipping/connections/ghn"), headers=other_owner["headers"], json={"token": "tok-abcd"})
    assert r.status_code == 404


# --------------------------------------------------------------------------- master data + normalization
def test_master_data_and_normalize(client, make_shop):
    shop = make_shop("bebe")
    connect_ghn(shop)
    connect_ghtk(shop)
    provs = shop.get("/shipping/master/provinces?provider=ghn").json()
    assert provs["supported"] and {"id": 1000001, "name": "Hồ Chí Minh"} in provs["provinces"]
    wards = shop.get("/shipping/master/wards?provider=ghn&province_id=1000002").json()
    assert "Phường Phúc Lợi" in [w["name"] for w in wards["wards"]]
    static = shop.get("/shipping/master/provinces?provider=ghtk").json()
    assert not static["supported"] and len(static["provinces"]) == 34
    n = shop.post("/shipping/address/normalize", {"address": ADDRESS, "provider": "ghn"}).json()["resolution"]
    assert n["status"] == "resolved" and n["ward"]["id"] == 1001006 and n["province"]["id"] == 1000002
    n = shop.post("/shipping/address/normalize", {"address": "1 A, phường Bến Thành, TPHCM", "provider": "ghtk"}).json()
    assert n["resolution"]["status"] == "resolved" and n["resolution"]["ward"]["id"] is None
    assert len(get_mock("ghn").of("/v3/master-data/province/all")) == 1  # cached across calls


def test_normalize_works_without_any_connection(client, make_shop):
    shop = make_shop("bebe")
    n = shop.post("/shipping/address/normalize", {"address": "5 A, phường 1, Hà Nội"}).json()["resolution"]
    assert n["status"] == "resolved" and not n["master_data"] and n["province"]["name"] == "Hà Nội"


# --------------------------------------------------------------------------- quote
def test_quote_all_connected_providers(client, make_shop):
    shop, oid = make_order(client, make_shop, address=ADDRESS_PREFIXED)
    connect_ghn(shop)
    connect_ghtk(shop)
    r = shop.post(f"/orders/{oid}/shipping/quote").json()
    by = {q["provider"]: q for q in r["quotes"]}
    assert by["ghn"]["total_fee"] == 18_000 + 3_000 * 2 and by["ghn"]["cod_amount"] == 278_000
    assert by["ghtk"]["total_fee"] == 22_000 + 5_000 and by["ghtk"]["deliverable"]
    assert r["resolution"]["status"] == "resolved"
    assert shop.post(f"/orders/{oid}/shipping/quote", {"provider": "ghn", "cod_amount": 0}).json()["quotes"][0]["cod_amount"] == 0


def test_quote_without_connection_is_409(client, make_shop):
    shop, oid = make_order(client, make_shop)
    r = shop.post(f"/orders/{oid}/shipping/quote")
    assert r.status_code == 409 and r.json()["code"] == "no_connection"


# --------------------------------------------------------------------------- create waybill
def test_create_ghn_waybill_with_cod(client, make_shop, db):
    shop, oid = make_order(client, make_shop)
    connect_ghn(shop)
    r = ship(shop, oid)
    assert r.status_code == 200, r.text
    s = r.json()["shipment"]
    assert s["provider"] == "ghn" and s["status"] == "created" and s["tracking_code"].startswith("GHNMOCK")
    assert s["cod_amount"] == 278_000 and s["fee"] == 24_000 and s["status_label"] == "Chờ lấy hàng"
    assert r.json()["order"]["status"] == "confirmed"
    sent = get_mock("ghn").of("/v2/shipping-order/create")[0]["payload"]
    assert sent["cod_amount"] == 278_000 and sent["client_order_code"] == f"NANA-{shop.id}-{oid}-1"
    assert (sent["to_ward_name"], sent["to_province_name"], sent["is_new_to_address"]) == ("Phường Phúc Lợi", "Hà Nội", True)
    assert sent["to_phone"] == "0912345678" and sent["to_address"].startswith("12 ngõ 5 Ruby City 3, Phường Phúc Lợi")
    assert sent["payment_type_id"] == 2 and sent["weight"] == 600  # 2 units x 300g default
    again = ship(shop, oid)
    assert again.status_code == 409 and again.json()["code"] == "shipment_exists"
    assert [x["id"] for x in shop.get(f"/shipments?order_id={oid}").json()["shipments"]] == [s["id"]]


def test_create_ghtk_waybill_and_cod_override(client, make_shop):
    shop, oid = make_order(client, make_shop, address=ADDRESS_PREFIXED)
    connect_ghtk(shop, payer="shop")
    r = ship(shop, oid, cod_amount=100_000, note="Giao giờ hành chính")
    assert r.status_code == 200, r.text
    assert r.json()["shipment"]["provider"] == "ghtk" and r.json()["shipment"]["tracking_code"].startswith("S1.A1.")
    sent = get_mock("ghtk").of("/services/shipment/order")[0]["payload"]["order"]
    assert sent["pick_money"] == 100_000 and sent["is_freeship"] == 1 and sent["note"] == "Giao giờ hành chính"
    assert sent["province"] == "Hà Nội" and sent["ward"] == "phường Phúc Lợi"  # GHTK takes names as text


def test_text_only_carrier_suggests_ward_candidates_and_accepts_owner_choice(client, make_shop):
    shop, oid = make_order(client, make_shop)  # ward written without "phường": GHTK has no master data to match it
    connect_ghtk(shop)
    r = ship(shop, oid)
    assert r.status_code == 422 and r.json()["code"] == "address_unresolved"
    assert [w["name"] for w in r.json()["resolution"]["candidates"]["wards"]] == ["Phúc Lợi", "Long Biên"]
    ok = ship(shop, oid, address={"ward": "Phường Phúc Lợi"})
    assert ok.status_code == 200
    assert get_mock("ghtk").of("/services/shipment/order")[0]["payload"]["order"]["ward"] == "Phường Phúc Lợi"


def test_provider_must_be_chosen_when_several_connected(client, make_shop):
    shop, oid = make_order(client, make_shop, address=ADDRESS_PREFIXED)
    connect_ghn(shop)
    connect_ghtk(shop)
    r = ship(shop, oid)
    assert r.status_code == 422 and r.json()["code"] == "provider_required"
    assert ship(shop, oid, provider="ghn").status_code == 200


def test_incomplete_order_and_unresolved_address_are_422(client, make_shop, db):
    shop, oid = make_order(client, make_shop, address="Số 9 đường Lạ, phường Không Có, Hà Nội")
    connect_ghn(shop)
    r = ship(shop, oid)
    body = r.json()
    assert r.status_code == 422 and body["code"] == "address_unresolved"
    assert body["resolution"]["status"] == "unresolved" and body["resolution"]["candidates"]["wards"]
    assert not get_mock("ghn").of("/v2/shipping-order/create")  # nothing sent to the carrier
    # owner picks the ward from the candidates -> succeeds
    ward = next(w for w in body["resolution"]["candidates"]["wards"] if w["name"] == "Phường Láng")
    ok = ship(shop, oid, address={"province_id": 1000002, "ward_id": ward["id"]})
    assert ok.status_code == 200 and get_mock("ghn").of("/v2/shipping-order/create")[0]["payload"]["to_ward_name"] == "Phường Láng"
    # incomplete order
    order = db.get(ShopOrder, oid)
    order.phone = "123"
    order.status = "new"
    db.commit()
    shop2, oid2 = make_order(client, make_shop, psid="b2")
    o2 = db.get(ShopOrder, oid2)
    o2.customer_name = ""
    db.commit()
    connect_ghn(shop2)
    r = ship(shop2, oid2)
    assert r.status_code == 422 and r.json()["code"] == "order_incomplete" and "họ tên" in r.json()["missing"][0]


def test_carrier_rejection_marks_failed_and_allows_retry(client, make_shop, db):
    shop, oid = make_order(client, make_shop, address=ADDRESS_PREFIXED)
    connect_ghtk(shop, pickup={})
    r = ship(shop, oid)
    assert r.status_code == 422 and r.json()["code"] == "pickup_required"
    row = db.query(ShopShipment).one()
    assert row.status == "failed" and row.error
    shop.patch("/shipping/connections/ghtk", {"settings": {"pickup": {
        "name": "Shop", "phone": "0987654321", "address": "1 Lê Lợi", "province": "Hà Nội", "ward": "Phường Ba Đình"}}})
    ok = ship(shop, oid)
    assert ok.status_code == 200
    assert ok.json()["shipment"]["client_code"].endswith("-2")  # unique code per attempt (GHTK forbids reuse)
    assert order_status(db, oid) == "confirmed"


def test_ghn_cod_cap_is_enforced(client, make_shop):
    shop, oid = make_order(client, make_shop)
    connect_ghn(shop)
    r = ship(shop, oid, cod_amount=60_000_000)
    assert r.status_code == 422 and r.json()["code"] == "cod_too_high"


# --------------------------------------------------------------------------- cancel
def test_cancel_then_recreate(client, make_shop, db):
    shop, oid = make_order(client, make_shop)
    connect_ghn(shop)
    s = ship(shop, oid).json()["shipment"]
    r = shop.post(f"/shipments/{s['id']}/cancel")
    assert r.status_code == 200 and r.json()["shipment"]["status"] == "canceled"
    assert get_mock("ghn").orders[s["tracking_code"]]["status"] == "cancel"
    assert order_status(db, oid) == "confirmed"
    again = ship(shop, oid)
    assert again.status_code == 200
    assert again.json()["shipment"]["client_code"].endswith("-2") and again.json()["shipment"]["tracking_code"] != s["tracking_code"]


def test_cancel_after_pickup_is_refused(client, make_shop):
    shop, oid = make_order(client, make_shop)
    connect_ghn(shop)
    s = ship(shop, oid).json()["shipment"]
    get_mock("ghn").set_status(s["tracking_code"], "picked")
    shop.post(f"/shipments/{s['id']}/refresh")
    r = shop.post(f"/shipments/{s['id']}/cancel")
    assert r.status_code == 409 and r.json()["code"] == "cannot_cancel"
    # carrier-side refusal is also surfaced
    shop2, oid2 = make_order(client, make_shop, psid="b2")
    connect_ghn(shop2)
    s2 = ship(shop2, oid2).json()["shipment"]
    get_mock("ghn").set_status(s2["tracking_code"], "picked")  # carrier moved on, NaNa has not polled yet
    r = shop2.post(f"/shipments/{s2['id']}/cancel")
    assert r.status_code == 409 and r.json()["code"] == "cannot_cancel"


# --------------------------------------------------------------------------- webhooks
def ghn_event(code, status, t="2026-12-15T05:00:00.000Z", typ="switch_status", client_code="", **kw):
    return {"ShopID": 196560, "Time": t, "OrderCode": code, "ClientOrderCode": client_code, "Type": typ,
            "Status": status, "Reason": "", "ReasonCode": "", "CODAmount": 278000, "TotalFee": 0, **kw}


def test_ghn_webhook_drives_status_and_order(client, make_shop, db):
    shop, oid = make_order(client, make_shop)
    conn = connect_ghn(shop)
    s = ship(shop, oid).json()["shipment"]
    code = s["tracking_code"]
    for status, minute, order_expected in (("picked", 1, "shipping"), ("transporting", 2, "shipping"),
                                           ("delivering", 3, "shipping"), ("delivered", 4, "completed")):
        r = webhook(client, conn, ghn_event(code, status, t=f"2026-12-15T05:0{minute}:00.000Z"))
        assert r.status_code == 200 and r.json()["status"] == "applied", r.text
        assert order_status(db, oid) == order_expected
    got = shop.get(f"/shipments/{s['id']}").json()["shipment"]
    assert got["status"] == "delivered" and [e["status"] for e in got["events"]][-4:] == [
        "picked", "in_transit", "delivering", "delivered"]


def test_webhook_auth(client, make_shop):
    shop, oid = make_order(client, make_shop)
    conn = connect_ghn(shop)
    code = ship(shop, oid).json()["shipment"]["tracking_code"]
    ev = ghn_event(code, "picked")
    assert webhook(client, conn, ev, hash_="").status_code == 403  # no secret
    assert webhook(client, conn, ev, hash_="wrong-secret").status_code == 403
    path = conn["webhook_url"].split("narna.org")[1].split("?")[0]
    assert client.post(path, json=ev).status_code == 403
    secret = conn["webhook_url"].split("hash=")[1]
    assert client.post(path, json=ev, headers={"X-Nana-Token": secret}).status_code == 200  # GHN custom-header mode
    assert client.post("/v1/shop/shipping/webhooks/ghn/999?hash=x", json=ev).status_code == 404
    assert client.post(path.replace("/ghn/", "/ghtk/") + f"?hash={secret}", json=ev).status_code == 404


def test_webhook_secret_rotation_invalidates_old_url(client, make_shop):
    shop, oid = make_order(client, make_shop)
    conn = connect_ghn(shop)
    code = ship(shop, oid).json()["shipment"]["tracking_code"]
    new_url = shop.post("/shipping/connections/ghn/webhook/rotate").json()["webhook_url"]
    assert new_url != conn["webhook_url"]
    assert webhook(client, conn, ghn_event(code, "picked")).status_code == 403
    assert webhook(client, {"webhook_url": new_url}, ghn_event(code, "picked")).status_code == 200


def test_webhook_is_idempotent_ordered_and_ignores_unknowns(client, make_shop, db):
    shop, oid = make_order(client, make_shop)
    conn = connect_ghn(shop)
    s = ship(shop, oid).json()["shipment"]
    code = s["tracking_code"]
    ev = ghn_event(code, "delivering", t="2026-12-15T06:00:00.000Z")
    assert webhook(client, conn, ev).json()["status"] == "applied"
    assert webhook(client, conn, ev).json()["status"] == "duplicate"  # carrier retry
    stale = webhook(client, conn, ghn_event(code, "picked", t="2026-12-15T05:00:00.000Z")).json()
    assert stale["status"] == "recorded" and stale["shipment_status"] == "delivering"  # out-of-order: kept
    assert webhook(client, conn, ghn_event("NOPE123", "picked")).json() == {"status": "ignored", "reason": "unknown_shipment"}
    assert webhook(client, conn, {"hello": "world"}).json()["status"] == "ignored"
    assert db.query(ShopShipmentEvent).filter_by(shipment_id=s["id"], event_type="status").count() == 3  # api + 2 webhook
    # terminal state is not reopened by a late event
    webhook(client, conn, ghn_event(code, "delivered", t="2026-12-15T07:00:00.000Z"))
    late = webhook(client, conn, ghn_event(code, "delivering", t="2026-12-15T08:00:00.000Z")).json()
    assert late["shipment_status"] == "delivered"


def test_webhook_matches_by_client_code_and_updates_fee_and_cod(client, make_shop, db):
    shop, oid = make_order(client, make_shop)
    conn = connect_ghn(shop)
    s = ship(shop, oid).json()["shipment"]
    r = webhook(client, conn, ghn_event("", "ready_to_pick", typ="update_fee", client_code=s["client_code"],
                                        TotalFee=33000, OrderCode=s["tracking_code"]))
    assert r.json()["status"] == "recorded"
    r = webhook(client, conn, ghn_event(s["tracking_code"], "", typ="update_cod", CODAmount=150000))
    assert r.status_code == 200
    got = shop.get(f"/shipments/{s['id']}").json()["shipment"]
    assert got["fee"] == 33000 and got["cod_amount"] == 150000 and got["status"] == "created"
    by_client = webhook(client, conn, {**ghn_event("OTHERCODE", "picked", t="2026-12-15T09:00:00.000Z"),
                                       "ClientOrderCode": s["client_code"]})
    assert by_client.json()["status"] == "applied"


def test_ghtk_webhook_form_encoded_with_hash_secret(client, make_shop, db):
    shop, oid = make_order(client, make_shop, address=ADDRESS_PREFIXED)
    conn = connect_ghtk(shop)
    s = ship(shop, oid).json()["shipment"]
    form = (f"label_id={s['tracking_code']}&partner_id={s['client_code']}&action_time=2026-12-15T12:18:39%2B07:00"
            f"&status_id=5&reason_code=&reason=&weight=2.4&fee=15000&pick_money=278000&return_part_package=0")
    r = webhook(client, conn, data=form, headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 200 and r.json()["status"] == "applied", r.text
    got = shop.get(f"/shipments/{s['id']}").json()["shipment"]
    assert got["status"] == "delivered" and got["fee"] == 15000 and order_status(db, oid) == "completed"
    bad = webhook(client, conn, data=form, hash_="nope", headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert bad.status_code == 403


def test_ghtk_shipper_note_is_informational(client, make_shop):
    shop, oid = make_order(client, make_shop, address=ADDRESS_PREFIXED)
    conn = connect_ghtk(shop)
    s = ship(shop, oid).json()["shipment"]
    r = webhook(client, conn, {"label_id": s["tracking_code"], "partner_id": s["client_code"], "status_id": 123,
                               "action_time": "2026-12-15T12:00:00+07:00"})
    assert r.json()["status"] == "recorded"
    assert shop.get(f"/shipments/{s['id']}").json()["shipment"]["status"] == "created"


def test_return_flow_cancels_order(client, make_shop, db):
    shop, oid = make_order(client, make_shop)
    conn = connect_ghn(shop)
    code = ship(shop, oid).json()["shipment"]["tracking_code"]
    for i, st in enumerate(("picked", "delivery_fail", "return", "returned")):
        webhook(client, conn, ghn_event(code, st, t=f"2026-12-15T0{5 + i}:00:00.000Z"))
    assert order_status(db, oid) == "canceled"
    assert shop.get(f"/shipments?order_id={oid}").json()["shipments"][0]["status"] == "returned"


# --------------------------------------------------------------------------- polling
def test_polling_refresh_and_bulk_sync(client, make_shop, db):
    shop, oid = make_order(client, make_shop)
    connect_ghn(shop)
    s = ship(shop, oid).json()["shipment"]
    get_mock("ghn").set_status(s["tracking_code"], "delivering")
    r = shop.post(f"/shipments/{s['id']}/refresh").json()
    assert r["result"]["applied"] and r["shipment"]["status"] == "delivering" and r["shipment"]["last_polled_at"]
    assert order_status(db, oid) == "shipping"
    again = shop.post(f"/shipments/{s['id']}/refresh").json()
    assert not again["result"]["applied"]  # no change
    get_mock("ghn").set_status(s["tracking_code"], "delivered")
    out = shop.post("/shipping/sync").json()
    assert out == {"checked": 1, "changed": 1, "errors": []}
    assert order_status(db, oid) == "completed"
    assert shop.post("/shipping/sync").json()["checked"] == 0  # delivered shipments are no longer polled


def test_polling_ghtk(client, make_shop):
    shop, oid = make_order(client, make_shop, address=ADDRESS_PREFIXED)
    connect_ghtk(shop)
    s = ship(shop, oid).json()["shipment"]
    get_mock("ghtk").set_status(s["tracking_code"], "3")
    assert shop.post(f"/shipments/{s['id']}/refresh").json()["shipment"]["status"] == "picked"


def test_sync_isolates_per_shipment_errors(client, make_shop):
    shop, oid = make_order(client, make_shop)
    connect_ghn(shop)
    ship(shop, oid)
    get_mock("ghn").fail_next = ("/shipping-order/detail", 500, "boom")
    out = shop.post("/shipping/sync").json()
    assert out["checked"] == 1 and out["changed"] == 0 and len(out["errors"]) == 1


# --------------------------------------------------------------------------- Messenger notification (24h window)
def test_notify_draft_then_send_inside_window(client, make_shop, db, graph):
    shop, oid = make_order(client, make_shop)
    connect_ghn(shop)
    s = ship(shop, oid).json()["shipment"]
    n = s["notify"]
    assert n["state"] == "draft" and n["can_send"] and s["tracking_code"] in n["draft"] and "278.000đ" in n["draft"]
    before = len(graph.of("send_message"))
    r = shop.post(f"/shipments/{s['id']}/notify", {"text": "Dạ shop đã gửi đơn ạ, mã " + s["tracking_code"]})
    assert r.status_code == 200 and r.json()["shipment"]["notify"]["state"] == "sent"
    assert len(graph.of("send_message")) == before + 1
    sent = graph.of("send_message")[-1]
    assert sent["psid"] == "buyer1" and sent["text"].startswith("Dạ shop đã gửi đơn")
    conv = db.query(ShopConversation).filter_by(psid="buyer1").one()
    last = db.query(ShopMessage).filter_by(conversation_id=conv.id).order_by(ShopMessage.id.desc()).first()
    assert last.role == "owner" and json.loads(last.meta_json)["kind"] == "shipping_update"
    db.refresh(conv)
    assert not conv.bot_paused  # a shipping update must not take over the conversation


def test_notify_refused_outside_24h_window(client, make_shop, db, graph):
    shop, oid = make_order(client, make_shop)
    connect_ghn(shop)
    s = ship(shop, oid).json()["shipment"]
    conv = db.query(ShopConversation).filter_by(psid="buyer1").one()
    conv.last_customer_at = datetime.now(timezone.utc) - timedelta(hours=30)
    db.commit()
    got = shop.get(f"/shipments/{s['id']}").json()["shipment"]["notify"]
    assert got["state"] == "draft" and not got["can_send"] and got["blocked_reason"] == "outside_24h_window"
    before = len(graph.of("send_message"))
    r = shop.post(f"/shipments/{s['id']}/notify", {})
    assert r.status_code == 409 and r.json()["code"] == "outside_24h_window"
    assert len(graph.of("send_message")) == before


def test_status_change_refreshes_draft_and_auto_notify_respects_window(client, make_shop, db, graph):
    shop, oid = make_order(client, make_shop)
    conn = connect_ghn(shop, auto_notify=True)
    s = ship(shop, oid).json()["shipment"]
    assert s["notify"]["state"] == "draft"  # creation only drafts; auto-send is for carrier updates
    before = len(graph.of("send_message"))
    webhook(client, conn, ghn_event(s["tracking_code"], "delivering", t="2026-12-15T06:00:00.000Z"))
    assert len(graph.of("send_message")) == before + 1
    assert "đang được giao" in graph.of("send_message")[-1]["text"]
    assert shop.get(f"/shipments/{s['id']}").json()["shipment"]["notify"]["state"] == "sent"
    # window closes: the next update only leaves a draft
    conv = db.query(ShopConversation).filter_by(psid="buyer1").one()
    conv.last_customer_at = datetime.now(timezone.utc) - timedelta(hours=48)
    db.commit()
    webhook(client, conn, ghn_event(s["tracking_code"], "delivered", t="2026-12-15T07:00:00.000Z"))
    assert len(graph.of("send_message")) == before + 1
    n = shop.get(f"/shipments/{s['id']}").json()["shipment"]["notify"]
    assert n["state"] == "draft" and "giao thành công" in n["draft"] and not n["can_send"]


def test_no_auto_notify_by_default(client, make_shop, graph):
    shop, oid = make_order(client, make_shop)
    conn = connect_ghn(shop)
    s = ship(shop, oid).json()["shipment"]
    before = len(graph.of("send_message"))
    webhook(client, conn, ghn_event(s["tracking_code"], "picked", t="2026-12-15T06:00:00.000Z"))
    assert len(graph.of("send_message")) == before


def test_playground_orders_cannot_be_notified(client, make_shop, db):
    shop = make_shop("bebe")
    r = shop.post("/playground", {"message": "Mình lấy 2 bịch tã quần size XXL. Tên Lan, sđt 0912345678, "
                                             "địa chỉ: 5 A, phường Phúc Lợi, Hà Nội"})
    oid = r.json()["order_id"]
    assert oid
    connect_ghn(shop)
    s = ship(shop, oid).json()["shipment"]
    assert s["notify"]["state"] == "draft" and not s["notify"]["can_send"] and s["notify"]["blocked_reason"] == "not_messenger"
    assert shop.post(f"/shipments/{s['id']}/notify", {}).status_code == 409


# --------------------------------------------------------------------------- isolation + safety
def test_cross_tenant_orders_and_shipments_are_hidden(client, make_shop, other_owner):
    shop, oid = make_order(client, make_shop)
    connect_ghn(shop)
    s = ship(shop, oid).json()["shipment"]
    h = other_owner["headers"]
    assert client.post(shop.url(f"/orders/{oid}/shipments"), json={}, headers=h).status_code == 404
    assert client.get(shop.url(f"/shipments/{s['id']}"), headers=h).status_code == 404
    other = make_shop("huyenco", headers=h)
    assert other.get(f"/shipments/{s['id']}").status_code == 404
    assert other.get("/shipments").json()["shipments"] == []


def test_connect_requires_api_key(client, make_shop):
    shop = make_shop("bebe")
    assert client.put(shop.url("/shipping/connections/ghn"), json={"token": "abcd1234"}).status_code in (401, 403)


def test_no_carrier_traffic_leaves_the_mock_in_default_mode(client, make_shop):
    """Whole flow in mock mode only ever talks to the in-memory carriers (urlopen is blocked by the autouse fixture)."""
    shop, oid = make_order(client, make_shop)
    connect_ghn(shop)
    ship(shop, oid)
    assert get_mock("ghn").calls and all(c["path"].startswith("/shiip/") for c in get_mock("ghn").calls)
