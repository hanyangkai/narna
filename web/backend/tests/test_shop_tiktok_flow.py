"""TikTok Shop channel end-to-end in NANA_SHOP_MODE=mock, driven through the real HTTP API.

Covers: authorization + token refresh, signed webhooks, order sync (channel='tiktok_shop'),
product sync into knowledge, buyer chat with AI reply and human takeover. No network.
"""

from __future__ import annotations

import itertools
import json
import time

import pytest

from app.shop.channels.tiktok_shop import client as tt_client
from app.shop.channels.tiktok_shop import fixtures, order_sync, signing
from app.shop.channels.tiktok_shop.client import MockTikTokClient, set_client
from app.shop.channels.tiktok_shop.errors import TikTokApiError
from app.shop.channels.tiktok_shop.models import (
    TikTokConnection, TikTokOrderLink, TikTokProductLink, TikTokWebhookEvent,
)
from app.shop.knowledge import load_knowledge, save_knowledge
from app.shop.models import ShopConversation, ShopMessage, ShopOrder
from app.shop.security import decrypt

APP_KEY, APP_SECRET = "tt-test-app-key", "tt-test-app-secret"
TT_SHOP_ID = fixtures.MOCK_SHOP_ID
CONV = fixtures.MOCK_CONVERSATION_ID
HOOK = "/v1/shop/tiktok-shop/webhook"
BASE = "/v1/shop/tiktok-shop"

_nid = itertools.count(1000)


@pytest.fixture(autouse=True)
def tiktok_env(monkeypatch):
    monkeypatch.setenv("NANA_TIKTOK_APP_KEY", APP_KEY)
    monkeypatch.setenv("NANA_TIKTOK_APP_SECRET", APP_SECRET)
    monkeypatch.setenv("NANA_SHOP_PUBLIC_URL", "https://shop.test")
    mock = MockTikTokClient()
    set_client(mock)
    yield mock
    set_client(None)


@pytest.fixture()
def mock(tiktok_env) -> MockTikTokClient:
    return tiktok_env


def hook(client, payload: dict, *, key=APP_KEY, secret=APP_SECRET, raw: bytes | None = None, headers=None):
    body = raw if raw is not None else json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    h = {"Content-Type": "application/json", **(headers or {})}
    if secret is not None:
        h["Authorization"] = signing.webhook_signature(key, secret, body)
    return client.post(HOOK, content=body, headers=h)


def envelope(ntype: int, data: dict, shop_id: str = TT_SHOP_ID, nid: str | None = None) -> dict:
    return {"type": ntype, "tts_notification_id": nid or str(next(_nid)), "shop_id": shop_id,
            "timestamp": int(time.time()), "data": data}


def new_message(text: str, role: str = "BUYER", message_id: str | None = None, mtype: str = "TEXT",
                conv: str = CONV) -> dict:
    return envelope(14, {
        "conversation_id": conv, "message_id": message_id or f"m{next(_nid)}", "index": "1", "type": mtype,
        "content": json.dumps({"content": text}, ensure_ascii=False), "create_time": int(time.time()),
        "is_visible": True, "sender": {"im_user_id": fixtures.MOCK_BUYER_IM_ID, "role": role}})


def order_changed(order_id: str, status: str) -> dict:
    return envelope(1, {"order_id": order_id, "order_status": status, "is_on_hold_order": False,
                        "update_time": int(time.time())})


@pytest.fixture()
def shop(client, owner):
    r = client.post("/v1/shop/shops", json={"name": "Mẹ & Bé Demo"}, headers=owner["headers"])
    assert r.status_code == 200, r.text
    return r.json()["shop"]["id"]


def connect(client, owner, shop_id) -> str:
    r = client.post(f"{BASE}/shops/{shop_id}/authorize", headers=owner["headers"])
    assert r.status_code == 200, r.text
    cb = client.get(r.json()["authorize_url"], follow_redirects=False)
    assert cb.status_code == 302, cb.text
    return cb.headers["location"]


@pytest.fixture()
def connected(client, owner, shop):
    loc = connect(client, owner, shop)
    assert "tiktok=connected" in loc
    return shop


def api(client, owner, method: str, shop_id: int, path: str, **kw):
    return client.request(method, f"{BASE}/shops/{shop_id}{path}", headers=owner["headers"], **kw)


def orders_of(db, shop_id):
    db.expire_all()
    return db.query(ShopOrder).filter(ShopOrder.shop_id == shop_id, ShopOrder.source == "tiktok_shop").all()


def conn_row(db) -> TikTokConnection:
    db.expire_all()
    return db.query(TikTokConnection).one()


def bot_texts(mock) -> list[str]:
    return [c["text"] for c in mock.of("send_message")]


# =========================================================================== capabilities
def test_capabilities_are_public_and_honest():
    from fastapi.testclient import TestClient

    from app.main import app

    body = TestClient(app).get(f"{BASE}/capabilities").json()
    caps = {c["key"]: c for c in body["capabilities"]}
    assert body["market"] == "VN" and body["mode"] == "mock" and body["configured"] is True
    assert caps["customer_service"]["requires_approval"] is True
    assert caps["content_posting"]["status"] == "optional_not_implemented"
    assert caps["order_sync"]["status"] == "implemented"


# =========================================================================== authorization
def test_authorize_callback_connects_vn_shop_and_encrypts_tokens(client, owner, shop, db, mock):
    loc = connect(client, owner, shop)
    assert loc == f"https://narna.org/social-business?tab=channels&tiktok=connected&shop_id={shop}"
    st = api(client, owner, "GET", shop, "/status").json()
    assert st["mode"] == "mock" and len(st["connections"]) == 1
    c = st["connections"][0]
    assert c["status"] == "connected" and c["region"] == "VN" and c["customer_service_enabled"] is True
    assert c["tiktok_shop_id"] == TT_SHOP_ID and "seller.customer_service" in c["granted_scopes"]
    assert "access_token" not in json.dumps(st) and "refresh_token" not in json.dumps(st)

    row = conn_row(db)
    assert row.access_token_enc.startswith("enc:v1:") and row.refresh_token_enc.startswith("enc:v1:")
    assert "mock-access" not in row.access_token_enc
    assert row.shop_cipher == fixtures.MOCK_CIPHER
    topics = [c["event_type"] for c in mock.of("subscribe_webhook")]
    assert topics == ["ORDER_STATUS_CHANGE", "NEW_MESSAGE", "SELLER_DEAUTHORIZATION",
                      "UPCOMING_AUTHORIZATION_EXPIRATION"]


def test_state_is_single_use_and_required(client, owner, shop):
    url = api(client, owner, "POST", shop, "/authorize").json()["authorize_url"]
    assert "tiktok=connected" in client.get(url, follow_redirects=False).headers["location"]
    replay = client.get(url, follow_redirects=False).headers["location"]
    assert "tiktok=error" in replay and "reason=invalid_state" in replay
    forged = client.get(f"{BASE}/oauth/callback?code=mock-auth-code&state=nope", follow_redirects=False)
    assert "reason=invalid_state" in forged.headers["location"]
    missing = client.get(f"{BASE}/oauth/callback?state=x", follow_redirects=False)
    assert "tiktok=error" in missing.headers["location"]


def test_bad_code_and_denied_authorization_do_not_connect(client, owner, shop, db):
    state = api(client, owner, "POST", shop, "/authorize").json()["state"]
    r = client.get(f"{BASE}/oauth/callback?code=garbage&state={state}", follow_redirects=False)
    assert "tiktok=error" in r.headers["location"] and "token_exchange_failed" in r.headers["location"]
    s2 = api(client, owner, "POST", shop, "/authorize").json()["state"]
    r2 = client.get(f"{BASE}/oauth/callback?error=access_denied&state={s2}", follow_redirects=False)
    assert "authorization_denied" in r2.headers["location"]
    assert db.query(TikTokConnection).count() == 0


def test_authorized_shops_api_error_surfaces_shops_fetch_failed(client, owner, shop, db, mock, monkeypatch):
    from app.shop.channels.tiktok_shop.errors import TikTokApiError

    def boom(_token):
        raise TikTokApiError(36009003, "Invalid signature", "req-shops-1")

    monkeypatch.setattr(mock, "authorized_shops", boom)
    loc = connect(client, owner, shop)
    assert "tiktok=error" in loc and "reason=shops_fetch_failed" in loc
    assert f"shop_id={shop}" in loc
    assert db.query(TikTokConnection).count() == 0


def test_authorized_shops_transport_error_surfaces_tiktok_unreachable(client, owner, shop, db, mock, monkeypatch):
    from app.shop.channels.tiktok_shop.errors import TikTokTransportError

    def down(_token):
        raise TikTokTransportError("cannot reach TikTok Shop: URLError")

    monkeypatch.setattr(mock, "authorized_shops", down)
    loc = connect(client, owner, shop)
    assert "tiktok=error" in loc and "reason=tiktok_unreachable" in loc
    assert db.query(TikTokConnection).count() == 0


def test_only_vietnam_shops_are_accepted(client, owner, shop, monkeypatch, mock):
    monkeypatch.setattr(mock, "authorized_shops", lambda token: [{**fixtures.MOCK_SHOP, "region": "TH"}])
    assert "reason=no_vn_shop" in connect(client, owner, shop)


def test_one_tiktok_shop_cannot_serve_two_nana_shops(client, owner, other_owner, connected):
    r = client.post("/v1/shop/shops", json={"name": "Khác"}, headers=other_owner["headers"])
    other_shop = r.json()["shop"]["id"]
    assert "reason=shop_taken" in connect(client, other_owner, other_shop)


def test_authorize_is_tenant_scoped(client, owner, other_owner, shop):
    assert client.post(f"{BASE}/shops/{shop}/authorize", headers=other_owner["headers"]).status_code == 404
    assert client.get(f"{BASE}/shops/{shop}/status", headers=other_owner["headers"]).status_code == 404
    assert client.post(f"{BASE}/shops/{shop}/authorize").status_code in (401, 403)


def test_two_tiktok_shops_answer_and_sync_each_from_its_own_account(client, owner, connected, db, mock, monkeypatch):
    second = {**fixtures.MOCK_SHOP, "id": "7490000000000000002", "cipher": "CIPHER_2", "name": "Shop Hai"}
    monkeypatch.setattr(mock, "authorized_shops", lambda token: [second])
    assert "tiktok=connected" in connect(client, owner, connected)
    conns = api(client, owner, "GET", connected, "/status").json()["connections"]
    assert [c["status"] for c in conns] == ["connected", "connected"]

    api(client, owner, "POST", connected, "/sync/products")
    msg = new_message("Bỉm Bobby size L giá bao nhiêu?", conv="conv-shop-2")
    hook(client, {**msg, "shop_id": second["id"]})
    assert mock.of("send_message")[-1]["cipher"] == "CIPHER_2"
    conv = next(c for c in client.get(f"/v1/shop/shops/{connected}/conversations", headers=owner["headers"]).json()["conversations"]
                if c["psid"] == "conv-shop-2")
    assert conv["account_name"] == "Shop Hai"
    for path in (f"{BASE}/shops/{connected}/conversations/{conv['id']}/reply", f"/v1/shop/shops/{connected}/conversations/{conv['id']}/reply"):
        assert client.post(path, json={"text": "Dạ shop đây ạ"}, headers=owner["headers"]).status_code == 200
        assert mock.of("send_message")[-1]["cipher"] == "CIPHER_2"

    r = api(client, owner, "DELETE", connected, f"/connection?connection_id={conns[1]['id']}")
    assert r.json()["connection"]["tiktok_shop_id"] == second["id"]
    # its chat is not answered from the other shop, which keeps working
    assert api(client, owner, "POST", connected, f"/conversations/{conv['id']}/reply", json={"text": "x"}).status_code == 409
    assert api(client, owner, "POST", connected, "/sync/orders").status_code == 200
    assert api(client, owner, "POST", connected, f"/sync/orders?connection_id={conns[1]['id']}").status_code == 409


def test_one_expired_tiktok_shop_does_not_stop_the_other(client, owner, connected, db, mock, monkeypatch):
    monkeypatch.setattr(mock, "authorized_shops", lambda token: [{**fixtures.MOCK_SHOP, "id": "7490000000000000002"}])
    connect(client, owner, connected)
    db.expire_all()
    first = db.query(TikTokConnection).order_by(TikTokConnection.id).first()
    first.refresh_expires_at = first.access_expires_at = 1
    db.commit()
    assert api(client, owner, "POST", connected, "/sync/orders").status_code == 200
    db.expire_all()
    assert [c.status for c in db.query(TikTokConnection).order_by(TikTokConnection.id)] == ["reauth_required", "connected"]


def test_one_login_connects_every_shop_and_skips_a_taken_one(client, owner, connected, db, mock, monkeypatch):
    ids = [TT_SHOP_ID, "7490000000000000002", "7490000000000000003"]
    db.add(TikTokConnection(tiktok_shop_id=ids[2], shop_id=connected + 1000, status="connected"))
    db.commit()
    monkeypatch.setattr(mock, "authorized_shops", lambda token: [
        {**fixtures.MOCK_SHOP, "id": i, "cipher": f"C{n}"} for n, i in enumerate(ids)] + [
        {**fixtures.MOCK_SHOP, "id": "9", "region": "TH"}])
    loc = connect(client, owner, connected)
    assert "tiktok=connected" in loc and "linked=2" in loc and "skipped=1" in loc
    db.expire_all()
    mine = db.query(TikTokConnection).filter(TikTokConnection.shop_id == connected).order_by(TikTokConnection.id).all()
    assert [c.tiktok_shop_id for c in mine] == ids[:2]

    # Both share one token pair, so a refresh through either shop updates both.
    mine[0].access_expires_at = 1
    db.commit()
    assert api(client, owner, "POST", connected, f"/sync/orders?connection_id={mine[0].id}").status_code == 200
    db.expire_all()
    assert mine[1].access_expires_at == mine[0].access_expires_at > time.time()
    assert decrypt(mine[1].refresh_token_enc) == decrypt(mine[0].refresh_token_enc)
    assert len(mock.of("refresh")) == 1


def test_disconnect_forgets_tokens(client, owner, connected, db):
    assert api(client, owner, "DELETE", connected, "/connection").json()["connection"]["status"] == "disconnected"
    row = conn_row(db)
    assert row.access_token_enc == "" and row.refresh_token_enc == ""
    assert api(client, owner, "POST", connected, "/sync/orders").status_code == 409


# =========================================================================== token refresh
def test_expiring_token_is_refreshed_before_use(client, owner, connected, db, mock):
    row = conn_row(db)
    old_enc = row.access_token_enc
    row.access_expires_at = int(time.time()) + 60  # inside the 10 minute skew
    db.commit()
    assert api(client, owner, "POST", connected, "/sync/orders").status_code == 200
    assert len(mock.of("refresh")) == 1
    row = conn_row(db)
    assert row.access_token_enc != old_enc and row.access_expires_at > time.time() + 6 * 86_400
    assert row.status == "connected"
    api(client, owner, "POST", connected, "/sync/orders")
    assert len(mock.of("refresh")) == 1  # fresh token: no further refresh


def test_fresh_token_is_not_refreshed(client, owner, connected, mock):
    api(client, owner, "POST", connected, "/sync/orders")
    assert mock.of("refresh") == []


def test_rejected_refresh_token_requires_reauthorization(client, owner, connected, db, mock):
    row = conn_row(db)
    row.access_expires_at = 1
    db.commit()
    mock.fail_refresh = True
    r = api(client, owner, "POST", connected, "/sync/orders")
    assert r.status_code == 409 and r.json()["code"] == "reauth_required"
    assert conn_row(db).status == "reauth_required"
    assert api(client, owner, "GET", connected, "/status").json()["connections"][0]["status"] == "reauth_required"
    # reconnecting restores the same connection row
    assert "tiktok=connected" in connect(client, owner, connected)
    assert conn_row(db).status == "connected" and db.query(TikTokConnection).count() == 1


def test_transient_refresh_failure_does_not_break_the_connection(client, owner, connected, db, mock, monkeypatch):
    from app.shop.channels.tiktok_shop.errors import TikTokTransportError

    row = conn_row(db)
    row.access_expires_at = 1
    db.commit()

    def down(_):
        raise TikTokTransportError("cannot reach TikTok Shop")

    monkeypatch.setattr(mock, "refresh", down)
    assert api(client, owner, "POST", connected, "/sync/orders").status_code == 502
    assert conn_row(db).status == "connected"


def test_auth_expired_api_error_triggers_one_refresh_and_retry(client, owner, connected, mock, monkeypatch):
    real, calls = mock.search_orders, {"n": 0}

    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TikTokApiError(105002, "Expired credentials")
        return real(*a, **k)

    monkeypatch.setattr(mock, "search_orders", flaky)
    assert api(client, owner, "POST", connected, "/sync/orders").json()["created"] == 3
    assert len(mock.of("refresh")) == 1


# =========================================================================== orders
def test_order_sync_creates_nana_orders_with_channel(client, owner, connected, db, monkeypatch):
    emitted = []
    monkeypatch.setattr(order_sync, "emit", lambda db_, shop_, ev, payload: emitted.append((ev, payload)))
    r = api(client, owner, "POST", connected, "/sync/orders").json()
    assert (r["found"], r["created"], r["updated"], r["unchanged"]) == (3, 3, 0, 0)

    rows = {o.notes.split(" · ")[0]: o for o in orders_of(db, connected)}
    shipping = rows["Đơn TikTok Shop #576461413038785001"]
    assert shipping.source == "tiktok_shop" and shipping.status == "confirmed"
    assert shipping.total_amount == 737_000
    items = json.loads(shipping.items_json)
    assert {(i["name"].split(" - ")[0], i["qty"], i["unit_price"]) for i in items} == {
        ("Bỉm Quần Bobby Size L 50 miếng", 2, 289_000), ("Sữa Tắm Gội Cetaphil Baby 230ml", 1, 159_000)}
    assert "COD" in shipping.notes and "Giao giờ hành chính" in shipping.notes
    assert "TikTok che" in shipping.notes  # masked recipient is flagged, not hidden
    assert shipping.phone.startswith("(+84)90")
    done = rows["Đơn TikTok Shop #576461413038785002"]
    assert done.status == "completed" and done.total_amount == 174_000
    unpaid = rows["Đơn TikTok Shop #576461413038785003"]
    assert unpaid.status == "new" and unpaid.address == ""

    # open orders alert the owner (add-ons); finished ones do not
    assert sorted(p["order_id"] for ev, p in emitted if ev == "new_order") == sorted([shipping.id, unpaid.id])
    assert all(p["channel"] == "tiktok_shop" for _, p in emitted)

    # visible through the existing orders API / CSV, tagged with its channel
    listed = client.get(f"/v1/shop/shops/{connected}/orders", headers=owner["headers"]).json()["orders"]
    assert {o["source"] for o in listed} == {"tiktok_shop"} and len(listed) == 3


def test_order_sync_is_idempotent_and_applies_status_changes(client, owner, connected, db, mock):
    api(client, owner, "POST", connected, "/sync/orders")
    again = api(client, owner, "POST", connected, "/sync/orders").json()
    assert again["created"] == 0 and len(orders_of(db, connected)) == 3

    target = next(o for o in mock.orders if o["id"].endswith("003"))
    target["status"] = "AWAITING_SHIPMENT"
    target["update_time"] = int(time.time())
    target["recipient_address"] = {"name": "Phạm T*** C", "phone_number": "(+84)91****000",
                                   "full_address": "*** Hai Bà Trưng, Hà Nội"}
    r = api(client, owner, "POST", connected, "/sync/orders").json()
    assert r["updated"] == 1 and r["created"] == 0
    row = next(o for o in orders_of(db, connected) if o.notes.startswith("Đơn TikTok Shop #576461413038785003"))
    assert row.status == "confirmed" and row.address == "*** Hai Bà Trưng, Hà Nội"
    assert db.query(TikTokOrderLink).count() == 3


def test_cancelled_order_status_and_never_blanking_known_details(client, owner, connected, db, mock):
    api(client, owner, "POST", connected, "/sync/orders")
    target = next(o for o in mock.orders if o["id"].endswith("001"))
    target["status"] = "CANCELLED"
    target["update_time"] = int(time.time())
    target.pop("recipient_address")  # TikTok stops returning it
    api(client, owner, "POST", connected, "/sync/orders")
    row = next(o for o in orders_of(db, connected) if "#576461413038785001" in o.notes)
    assert row.status == "canceled" and row.address.startswith("*** Lê Văn Sỹ")


def test_order_sync_paginates_and_batches_details(client, owner, connected, mock, db):
    base = mock.orders[0]
    for i in range(120):
        o = json.loads(json.dumps(base))
        o["id"] = f"9000000000000{i:05d}"
        o["update_time"] = int(time.time()) - 100
        mock.orders.append(o)
    r = api(client, owner, "POST", connected, "/sync/orders").json()
    assert r["found"] == 123 and r["created"] == 123
    assert [len(c["ids"]) for c in mock.of("get_orders")] == [50, 50, 23]
    assert len(orders_of(db, connected)) == 123


def test_order_webhook_syncs_just_that_order(client, owner, connected, db, mock):
    target = mock.orders[1]
    r = hook(client, order_changed(target["id"], "COMPLETED"))
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    assert [c["ids"] for c in mock.of("get_orders")] == [[target["id"]]]
    assert len(orders_of(db, connected)) == 1
    target["status"], target["update_time"] = "CANCEL", int(time.time()) + 5
    hook(client, order_changed(target["id"], "CANCEL"))
    assert orders_of(db, connected)[0].status == "canceled"


# =========================================================================== products
def test_product_sync_feeds_knowledge_without_touching_manual_entries(client, owner, connected, db, mock):
    save_knowledge(db, connected, {"products": [
        {"name": "Khăn Ướt Bobby 100 tờ", "price": 40_000, "stock": 5},  # same title as a TikTok listing
        {"name": "Tã dán Huggies", "price": 199_000, "stock": 9}]})
    r = api(client, owner, "POST", connected, "/sync/products").json()
    assert r == {"added": 2, "updated": 0, "removed": 0, "skipped_manual": 1, "total": 3}

    db.expire_all()
    k = load_knowledge(db, connected)
    prods = {p["name"]: p for p in k["products"]}
    assert prods["Khăn Ướt Bobby 100 tờ"]["price"] == 40_000  # manual entry untouched
    assert prods["Tã dán Huggies"]["price"] == 199_000
    bim = prods["Bỉm Quần Bobby Size L 50 miếng"]
    assert bim["price"] == 289_000 and bim["stock"] == 120
    assert "Bình sữa cổ rộng 240ml (ngừng bán)" not in prods  # deactivated listings are not sold

    # idempotent; price + stock follow TikTok; unlisted products disappear from the bot's knowledge
    mock.products[0]["skus"][0]["price"]["sale_price"] = "299000"
    mock.products[0]["skus"][0]["inventory"][0]["quantity"] = 0
    mock.products[1]["status"] = "SELLER_DEACTIVATED"
    r2 = api(client, owner, "POST", connected, "/sync/products").json()
    assert (r2["added"], r2["updated"], r2["removed"]) == (0, 1, 1)
    db.expire_all()
    prods = {p["name"]: p for p in load_knowledge(db, connected)["products"]}
    assert prods["Bỉm Quần Bobby Size L 50 miếng"]["price"] == 299_000
    assert prods["Bỉm Quần Bobby Size L 50 miếng"]["stock"] == 0
    assert "Sữa Tắm Gội Cetaphil Baby 230ml" not in prods and "Tã dán Huggies" in prods
    assert db.query(TikTokProductLink).count() == 1


def test_multi_sku_products_expose_every_price_as_a_combo(client, owner, connected, db):
    # the bot may only quote prices that exist in knowledge: combos make 49.000đ quotable
    api(client, owner, "POST", connected, "/sync/products")
    db.expire_all()
    khan = next(p for p in load_knowledge(db, connected)["products"] if p["name"].startswith("Khăn Ướt"))
    assert khan["price"] == 45_000 and {c["price"] for c in khan["combos"]} == {45_000, 49_000}


# =========================================================================== webhook transport
def test_webhook_requires_valid_signature(client, connected, mock):
    payload = new_message("xin chào")
    assert hook(client, payload, secret=None).status_code == 401
    assert hook(client, payload, secret="wrong").status_code == 401
    assert hook(client, payload, key="other-key").status_code == 401
    assert mock.of("send_message") == []


def test_webhook_fails_closed_when_unconfigured(client, monkeypatch):
    monkeypatch.delenv("NANA_TIKTOK_APP_SECRET")
    assert hook(client, new_message("hi")).status_code == 503


def test_webhook_signature_covers_the_raw_bytes(client, connected, mock):
    body = json.dumps(new_message("xin chào")).encode()  # default separators != signed bytes below
    sig = signing.webhook_signature(APP_KEY, APP_SECRET, body)
    tampered = body.replace(b"xin ch", b"xin  ch")
    r = client.post(HOOK, content=tampered, headers={"Authorization": sig})
    assert r.status_code == 401
    assert client.post(HOOK, content=body, headers={"Authorization": sig}).status_code == 200


def test_duplicate_notification_is_processed_once(client, connected, db, mock):
    payload = new_message("xin chào", message_id="mDUP")
    assert hook(client, payload).json()["status"] == "accepted"
    again = hook(client, payload)
    assert again.status_code == 200 and again.json()["status"] == "duplicate"
    assert len(mock.of("send_message")) == 1
    assert db.query(TikTokWebhookEvent).filter(TikTokWebhookEvent.notification_id == payload["tts_notification_id"]).count() == 1


def test_unknown_shop_and_malformed_bodies_are_acknowledged_safely(client, connected, db, mock):
    r = hook(client, new_message("hi", ), )
    assert r.status_code == 200
    stranger = new_message("hi")
    stranger["shop_id"] = "000"
    assert hook(client, stranger).status_code == 200
    db.expire_all()
    ev = db.query(TikTokWebhookEvent).filter(
        TikTokWebhookEvent.notification_id == stranger["tts_notification_id"]).one()
    assert ev.status == "ignored" and ev.detail == "unknown_shop"
    assert hook(client, {}, raw=b"not json").json() == {"status": "ignored", "reason": "malformed"}
    assert hook(client, {}, raw=b"[1,2]").json()["status"] == "ignored"


def test_event_type_is_inferred_from_payload_shape_when_numeric_type_unknown(client, connected, db, mock):
    ev = new_message("xin chào")
    ev["type"] = 99
    assert hook(client, ev).json()["event_type"] == "NEW_MESSAGE"


# =========================================================================== buyer chat
def seed_knowledge(db, shop_id, **extra):
    save_knowledge(db, shop_id, {"shop_name": "Mẹ & Bé Demo", **extra})


def test_buyer_question_is_answered_from_synced_products(client, owner, connected, db, mock):
    api(client, owner, "POST", connected, "/sync/products")
    assert hook(client, new_message("Bỉm Bobby size L giá bao nhiêu shop?")).status_code == 200
    sent = mock.of("send_message")
    assert len(sent) == 1 and sent[0]["conversation_id"] == CONV and sent[0]["sender_role"] == "ROBOT"
    assert "289.000" in sent[0]["text"]

    db.expire_all()
    conv = db.query(ShopConversation).one()
    assert conv.channel == "tiktok_shop" and conv.psid == CONV and conv.shop_id == connected
    roles = [m.role for m in db.query(ShopMessage).filter(ShopMessage.conversation_id == conv.id).order_by(ShopMessage.id)]
    assert roles == ["customer", "bot"]
    bot = db.query(ShopMessage).filter(ShopMessage.role == "bot").one()
    assert bot.mid == f"tts:{sent[0]['message_id']}"  # stamped so its echo webhook is recognised


def test_own_reply_echoes_never_trigger_another_reply(client, owner, connected, db, mock):
    api(client, owner, "POST", connected, "/sync/products")
    hook(client, new_message("Bỉm Bobby size L giá bao nhiêu?"))
    mid = mock.of("send_message")[0]["message_id"]
    for role in ("ROBOT", "SYSTEM", "SHOP"):
        hook(client, new_message("Dạ Bỉm Quần Bobby ...", role=role, message_id=mid if role == "SHOP" else None))
    assert len(mock.of("send_message")) == 1
    db.expire_all()
    assert db.query(ShopConversation).one().bot_paused is False  # an echo is not a human takeover


def test_human_reply_in_seller_center_pauses_the_bot(client, owner, connected, db, mock):
    api(client, owner, "POST", connected, "/sync/products")
    hook(client, new_message("Bỉm Bobby size L giá bao nhiêu?"))
    r = hook(client, new_message("Dạ em chào chị, em tư vấn ạ", role="CUSTOMER_SERVICE"))
    assert r.status_code == 200
    db.expire_all()
    conv = db.query(ShopConversation).one()
    assert conv.bot_paused is True
    hook(client, new_message("Sữa tắm Cetaphil giá bao nhiêu?"))
    assert len(mock.of("send_message")) == 1  # bot stays silent while a human has the chat
    owner_msg = db.query(ShopMessage).filter(ShopMessage.role == "owner").one()
    assert "tư vấn" in owner_msg.text and owner_msg.mid


def test_owner_reply_from_nana_inbox_sends_as_customer_service_and_pauses_bot(client, owner, connected, db, mock):
    api(client, owner, "POST", connected, "/sync/products")
    hook(client, new_message("Bỉm Bobby size L giá bao nhiêu?"))
    cid = api(client, owner, "GET", connected, "/conversations").json()["conversations"][0]["id"]

    r = api(client, owner, "POST", connected, f"/conversations/{cid}/reply", json={"text": "Dạ shop gửi hàng hôm nay ạ"})
    assert r.status_code == 200 and r.json()["conversation"]["bot_paused"] is True
    last = mock.of("send_message")[-1]
    assert last["sender_role"] == "CUSTOMER_SERVICE" and last["text"] == "Dạ shop gửi hàng hôm nay ạ"

    hook(client, new_message("Sữa tắm Cetaphil giá bao nhiêu?"))
    assert len(mock.of("send_message")) == 2  # bot did not answer

    # owner hands the chat back to the bot
    resumed = api(client, owner, "PATCH", connected, f"/conversations/{cid}", json={"human_takeover": False})
    assert resumed.json()["conversation"]["bot_paused"] is False
    hook(client, new_message("Sữa tắm Cetaphil giá bao nhiêu?"))
    assert "159.000" in mock.of("send_message")[-1]["text"]

    detail = api(client, owner, "GET", connected, f"/conversations/{cid}").json()
    assert [m["role"] for m in detail["messages"]][:3] == ["customer", "bot", "owner"]


def test_owner_reply_after_messaging_window_closed_is_409(client, owner, connected, mock):
    hook(client, new_message("xin chào"))
    cid = api(client, owner, "GET", connected, "/conversations").json()["conversations"][0]["id"]
    mock.send_error = TikTokApiError(45109001, "Unable to send messages due to conversation rules")
    r = api(client, owner, "POST", connected, f"/conversations/{cid}/reply", json={"text": "alo"})
    assert r.status_code == 409


def test_complaint_hands_off_to_a_human(client, owner, connected, db, mock):
    hook(client, new_message("Shop giao sai hàng, tôi muốn khiếu nại"))
    db.expire_all()
    conv = db.query(ShopConversation).one()
    assert conv.status == "needs_human" and conv.bot_paused is True and conv.handoff_reason == "complaint"
    assert len(mock.of("send_message")) == 1  # only the polite handoff line


def test_order_intent_is_redirected_to_tiktok_checkout_not_collected_in_chat(client, owner, connected, db, mock):
    api(client, owner, "POST", connected, "/sync/products")
    hook(client, new_message("Mình muốn mua 2 bịch Bỉm Bobby size L, sdt 0912345678, giao Quận 3"))
    sent = mock.of("send_message")
    assert len(sent) == 1 and "TikTok Shop" in sent[0]["text"] and "Mua ngay" in sent[0]["text"]
    db.expire_all()
    assert db.query(ShopOrder).filter(ShopOrder.source == "tiktok_shop").count() == 0
    conv = db.query(ShopConversation).one()
    assert conv.order_draft_json in ("{}", "") and conv.active_order_id is None
    assert conv.bot_paused is False  # still a normal bot chat afterwards


def test_ai_reply_with_contact_details_is_blocked_and_handed_to_a_human(client, owner, connected, db, mock):
    seed_knowledge(db, connected, faq=[{"q": "Shop làm việc giờ nào", "a": "Gọi hotline 0901234567 hoặc zalo shop nhé"}])
    hook(client, new_message("Shop làm việc giờ nào"))
    assert mock.of("send_message") == []  # nothing steering the buyer off TikTok was sent
    db.expire_all()
    conv = db.query(ShopConversation).one()
    assert conv.status == "needs_human" and conv.bot_paused is True and conv.handoff_reason == "offplatform_phone"
    bot = db.query(ShopMessage).filter(ShopMessage.role == "bot").one()
    assert "send_error" in bot.meta_json


def test_buyer_image_is_handed_to_a_human(client, owner, connected, db, mock):
    ev = new_message("", mtype="IMAGE")
    ev["data"]["content"] = json.dumps({"url": "https://example.test/a.jpg", "width": "10", "height": "10"})
    hook(client, ev)
    db.expire_all()
    conv = db.query(ShopConversation).one()
    assert conv.status == "needs_human" and conv.handoff_reason == "attachment"


def test_system_and_card_messages_are_not_answered(client, connected, mock):
    for mtype in ("BUYER_ENTER_FROM_PRODUCT", "PRODUCT_CARD", "ORDER_CARD", "NOTIFICATION"):
        hook(client, new_message("", mtype=mtype))
    assert mock.of("send_message") == []


def test_chat_is_ignored_until_customer_service_scope_is_granted(client, owner, shop, db, mock):
    mock.granted_scopes = ["seller.order.info", "seller.product.basic"]  # CS scope not approved yet
    assert "tiktok=connected" in connect(client, owner, shop)
    c = api(client, owner, "GET", shop, "/status").json()["connections"][0]
    assert c["customer_service_enabled"] is False
    assert [x["event_type"] for x in mock.of("subscribe_webhook")] == [
        "ORDER_STATUS_CHANGE", "SELLER_DEAUTHORIZATION", "UPCOMING_AUTHORIZATION_EXPIRATION"]
    hook(client, new_message("xin chào"))
    assert mock.of("send_message") == []
    db.expire_all()
    assert db.query(ShopConversation).count() == 0
    # orders still work without the CS scope
    assert api(client, owner, "POST", shop, "/sync/orders").json()["created"] == 3


def test_message_quota_applies_to_tiktok_chats(client, owner, connected, db, mock):
    from datetime import datetime, timezone

    from app.shop.models import Shop
    from app.shop.usage import get_usage

    usage = get_usage(db, db.get(Shop, connected), datetime.now(timezone.utc))
    usage.ai_replies = 300  # Free plan cap
    db.commit()
    hook(client, new_message("xin chào"))
    sent = mock.of("send_message")
    assert len(sent) == 1 and "nhân viên" in sent[0]["text"]
    db.expire_all()
    assert db.query(ShopConversation).one().handoff_reason == "quota_exhausted"


def test_conversations_are_tenant_scoped(client, owner, other_owner, connected):
    hook(client, new_message("xin chào"))
    cid = api(client, owner, "GET", connected, "/conversations").json()["conversations"][0]["id"]
    assert client.get(f"{BASE}/shops/{connected}/conversations", headers=other_owner["headers"]).status_code == 404
    # Inbox is unified across channels: a TikTok chat shows up beside Messenger, and can be filtered.
    unified = client.get(f"/v1/shop/shops/{connected}/conversations", headers=owner["headers"]).json()
    assert [c["id"] for c in unified["conversations"]] == [cid]
    assert unified["conversations"][0]["channel"] == "tiktok_shop"
    only = client.get(f"/v1/shop/shops/{connected}/conversations", params={"channel": "tiktok_shop"},
                      headers=owner["headers"]).json()
    assert [c["id"] for c in only["conversations"]] == [cid]
    other_shop = client.post("/v1/shop/shops", json={"name": "B"}, headers=owner["headers"]).json()["shop"]["id"]
    assert api(client, owner, "GET", other_shop, f"/conversations/{cid}").status_code == 404
    assert client.get(f"/v1/shop/shops/{other_shop}/conversations", headers=owner["headers"]).json()["conversations"] == []


# =========================================================================== lifecycle events
def test_seller_deauthorization_stops_everything_and_wipes_tokens(client, owner, connected, db, mock):
    r = hook(client, envelope(6, {"message": f"Shop_id {TT_SHOP_ID} is deauthorized from your APP by merchant."}))
    assert r.status_code == 200
    row = conn_row(db)
    assert row.status == "deauthorized" and row.access_token_enc == "" and row.refresh_token_enc == ""
    assert api(client, owner, "POST", connected, "/sync/orders").status_code == 409
    hook(client, new_message("xin chào"))
    assert mock.of("send_message") == []
    assert api(client, owner, "GET", connected, "/status").json()["connections"][0]["status"] == "deauthorized"
    # the seller can authorize again
    assert "tiktok=connected" in connect(client, owner, connected)
    assert conn_row(db).status == "connected"


def test_upcoming_expiration_is_recorded_for_the_reauthorization_reminder(client, owner, connected, db):
    exp = int(time.time()) + 30 * 86_400
    hook(client, envelope(7, {"message": "Authorization expiring in 30 days", "expiration_time": str(exp)}))
    assert conn_row(db).authorization_expires_at == exp
    st = api(client, owner, "GET", connected, "/status").json()["connections"][0]
    assert st["authorization_expires_at"] == exp and st["status"] == "connected"


# =========================================================================== operator cron
def test_admin_sync_requires_token_and_reconciles_everything(client, owner, connected, db, mock, monkeypatch):
    assert client.post(f"{BASE}/admin/sync").status_code == 403
    assert client.post(f"{BASE}/admin/sync", headers={"X-Admin-Token": "nope"}).status_code == 403
    row = conn_row(db)
    row.access_expires_at = int(time.time()) + 3600  # < 2 days: the cron refreshes it proactively
    db.commit()
    r = client.post(f"{BASE}/admin/sync", headers={"X-Admin-Token": "admin-test-token"})
    assert r.status_code == 200
    res = r.json()["results"][0]
    assert res["orders"]["created"] == 3 and res["products"]["added"] == 3
    assert len(mock.of("refresh")) == 1
    monkeypatch.delenv("NANA_SHOP_ADMIN_TOKEN")
    assert client.post(f"{BASE}/admin/sync", headers={"X-Admin-Token": ""}).status_code == 503


# =========================================================================== live mode (fake transport)
def test_live_mode_runs_the_same_flow_over_the_signed_transport(client, owner, shop, db, monkeypatch):
    """NANA_SHOP_MODE=live with a recording transport: proves the live code path end to end, no network."""
    from urllib.parse import parse_qsl, urlsplit

    set_client(None)
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.setenv("NANA_TIKTOK_SERVICE_ID", "svc-123")
    now = int(time.time())
    seen: list[tuple[str, str, dict]] = []

    def transport(method, url, body, headers):
        parts = urlsplit(url)
        q = dict(parse_qsl(parts.query))
        seen.append((method, parts.path, q))
        assert parts.scheme == "https"
        if parts.path == "/api/v2/token/get":
            assert q["auth_code"] == "real-code" and q["grant_type"] == "authorized_code"
            return {"code": 0, "data": {
                "access_token": "AT1", "access_token_expire_in": now + 7 * 86400, "refresh_token": "RT1",
                "refresh_token_expire_in": now + 90 * 86400, "seller_name": "Live Shop", "seller_base_region": "VN",
                "granted_scopes": ["seller.order.info"]}}
        assert headers["x-tts-access-token"] == "AT1"
        sign = q.pop("sign")
        assert signing.sign_request(APP_SECRET, parts.path, q, body) == sign
        if parts.path == "/authorization/202309/shops":
            return {"code": 0, "data": {"shops": [{**fixtures.MOCK_SHOP, "id": "LIVE1", "cipher": "LIVECIPHER"}]}}
        if parts.path == "/order/202309/orders/search":
            return {"code": 0, "data": {"orders": [], "next_page_token": ""}}
        return {"code": 0, "data": {}}

    monkeypatch.setattr(tt_client, "urllib_bytes_transport", transport)

    r = client.post(f"{BASE}/shops/{shop}/authorize", headers=owner["headers"]).json()
    assert r["mode"] == "live"
    assert r["authorize_url"].startswith("https://services.tiktokshop.com/open/authorize?service_id=svc-123&state=")
    cb = client.get(f"{BASE}/oauth/callback?code=real-code&state={r['state']}", follow_redirects=False)
    assert "tiktok=connected" in cb.headers["location"]
    assert api(client, owner, "POST", shop, "/sync/orders").json()["found"] == 0
    paths = [p for _, p, _ in seen]
    assert paths[:2] == ["/api/v2/token/get", "/authorization/202309/shops"]
    assert paths.count("/event/202309/webhooks") == 3  # no NEW_MESSAGE: CS scope was not granted
    assert paths[-1] == "/order/202309/orders/search"
    assert all(q.get("shop_cipher") == "LIVECIPHER" for _, p, q in seen if p.startswith("/order/"))


def test_live_mode_without_credentials_fails_closed(client, owner, shop, monkeypatch):
    set_client(None)
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.delenv("NANA_TIKTOK_SERVICE_ID", raising=False)
    r = client.post(f"{BASE}/shops/{shop}/authorize", headers=owner["headers"])
    assert r.status_code == 503 and r.json()["code"] == "tiktok_not_configured"
    monkeypatch.delenv("NANA_TIKTOK_APP_KEY")
    cb = client.get(f"{BASE}/oauth/callback?code=x&state=y", follow_redirects=False)
    assert "tiktok=error" in cb.headers["location"]
