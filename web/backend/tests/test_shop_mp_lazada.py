import hashlib
import hmac
import json
import urllib.parse
from datetime import datetime, timedelta, timezone

import pytest
from mp_support import (  # noqa: F401
    LAZADA_KEY, LAZADA_SECRET, acc_url, connect, lazada_mock, lazada_push, lazada_sign, mp_env,
)

from app.shop import security
from app.shop.channels.lazada.client import LazadaClient
from app.shop.channels.marketplace import MarketplaceError, ReauthRequired, registry
from app.shop.channels.marketplace.models import ShopMpAccount, ShopMpChatMessage, ShopMpChatSession
from app.shop.knowledge import load_knowledge, save_knowledge
from app.shop.models import ShopOrder
from app.shop.usage import get_usage

OID = "260422900198363"
SESSION = "100094063_2_1011822749_1_103"


class FakeTransport:
    def __init__(self, responses=None):
        self.calls = []
        self.responses = list(responses or [])

    def __call__(self, method, url, payload, headers):
        self.calls.append((method, url, payload))
        return self.responses.pop(0) if self.responses else {"code": "0", "data": {}}


def _client(tr):
    return LazadaClient(LAZADA_KEY, LAZADA_SECRET, tr, lambda: 1_700_000_000.0)


def _q(url):
    return dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))


def _orders(db, shop_id):
    db.expire_all()
    return {o.notes.split("]")[0].split("#")[1]: o for o in db.query(ShopOrder).filter(ShopOrder.shop_id == shop_id).all()}


def _acct(db, aid):
    db.expire_all()
    return db.get(ShopMpAccount, aid)


# ------------------------------------------------------------------ signing + requests
def test_signature_follows_official_algorithm():
    c = _client(FakeTransport())
    params = {"foo": "1", "bar": "2", "foo_bar": "3", "foobar": "4"}
    base = "/test/apibar2foo1foo_bar3foobar4"  # example from the official "Signature algorithm" page
    want = hmac.new(LAZADA_SECRET.encode(), base.encode(), hashlib.sha256).hexdigest().upper()
    assert c.sign("/test/api", params) == want and want == want.upper()


def test_requests_use_vn_gateway_form_bodies_and_sign_every_param():
    tr = FakeTransport([
        {"code": "0", "access_token": "a", "refresh_token": "r", "expires_in": 1, "refresh_expires_in": 2, "country": "vn",
         "country_user_info": [{"country": "vn", "seller_id": "1"}]},
        {"code": "0", "data": {"orders": [], "countTotal": 0}}, {"code": "0", "data": []},
        {"code": "0", "data": {"products": [], "total_products": 0}},
        {"success": True, "err_code": "0", "data": {"message_id": "m1"}},
    ])
    c = _client(tr)
    c.create_token("CODE")
    c.get_orders("tok", "vn", update_after="2026-01-01T00:00:00+00:00", update_before="2026-01-02T00:00:00+00:00")
    c.get_orders_items("tok", "vn", ["11", "22"])
    c.get_products("tok", "vn")
    c.im_send_text("tok", "vn", "S1", "Xin chào")
    (m1, u1, b1), (m2, u2, b2), (_, u3, _), (_, u4, _), (m5, u5, b5) = tr.calls
    assert u1.startswith("https://auth.lazada.com/rest/auth/token/create?") and (m1, b1) == ("POST", {"code": "CODE"})
    q1 = _q(u1)
    assert q1["app_key"] == LAZADA_KEY and q1["sign_method"] == "sha256" and q1["timestamp"] == "1700000000000"
    assert q1["sign"] == c.sign("/auth/token/create", {"app_key": LAZADA_KEY, "timestamp": q1["timestamp"],
                                                       "sign_method": "sha256", "code": "CODE"})
    assert u2.startswith("https://api.lazada.vn/rest/orders/get?") and m2 == "GET" and b2 is None
    q2 = _q(u2)
    assert q2["access_token"] == "tok" and q2["sort_by"] == "updated_at" and q2["limit"] == "100"
    assert _q(u3)["order_ids"] == "[11,22]" and u3.startswith("https://api.lazada.vn/rest/orders/items/get")
    assert _q(u4)["filter"] == "live" and _q(u4)["limit"] == "50"
    assert m5 == "POST" and u5.startswith("https://api.lazada.vn/rest/im/message/send?")
    assert b5 == {"session_id": "S1", "template_id": "1", "txt": "Xin chào"}
    assert "txt" not in _q(u5)
    base = {k: v for k, v in _q(u5).items() if k != "sign"} | b5   # body params are part of the signature
    assert _q(u5)["sign"] == c.sign("/im/message/send", base)


def test_region_selects_gateway(monkeypatch):
    from app.shop.channels.lazada import config

    assert config.api_host("vn") == "https://api.lazada.vn/rest"
    assert config.api_host("th") == "https://api.lazada.co.th/rest"
    monkeypatch.setenv("NANA_LAZADA_REGION", "sg")
    assert config.default_region() == "sg"
    monkeypatch.setenv("NANA_LAZADA_REGION", "xx")
    assert config.default_region() == "vn"


def test_authorize_url_matches_documented_format():
    q = _q(_client(FakeTransport()).authorize_url("https://api.narna.org/cb", "ST"))
    assert q == {"response_type": "code", "force_auth": "true", "redirect_uri": "https://api.narna.org/cb",
                 "client_id": LAZADA_KEY, "state": "ST"}


@pytest.mark.parametrize("resp,code,status", [
    ({"code": "IllegalAccessToken", "message": "The specified access token is invalid"}, "token_invalid", 401),
    ({"code": "ApiCallLimit", "message": "slow down"}, "rate_limited", 429),
    ({"code": "E019", "message": "bad limit"}, "lazada_E019", 502),
    ({"success": False, "err_code": "5", "err_message": "no permission"}, "lazada_im_error", 502),
])
def test_error_mapping(resp, code, status):
    with pytest.raises(MarketplaceError) as e:
        _client(FakeTransport([resp])).get_seller("t", "vn")
    assert (e.value.code, e.value.status) == (code, status)


def test_refresh_rejection_means_reauth():
    with pytest.raises(ReauthRequired):
        _client(FakeTransport([{"code": "IllegalRefreshToken", "message": "x"}])).refresh_token("old")


def test_live_mode_not_configured_without_keys(monkeypatch, make_shop):
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.delenv("NANA_LAZADA_APP_KEY")
    monkeypatch.delenv("NANA_LAZADA_APP_SECRET")
    ad = registry.get_adapter("lazada")
    assert ad.live and ad.missing_config() == ["NANA_LAZADA_APP_KEY", "NANA_LAZADA_APP_SECRET"]
    r = make_shop("bebe").post("/marketplaces/lazada/authorize")
    assert r.status_code == 503 and r.json()["code"] == "not_configured"


# ------------------------------------------------------------------ authorization + tokens
def test_authorize_callback_connects_vn_seller(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    acc = _acct(db, aid)
    assert (acc.external_shop_id, acc.region, acc.name, acc.status) == ("100094063", "vn", "Mock Lazada Shop VN", "connected")
    assert acc.access_expires_at is not None and acc.refresh_expires_at is not None
    assert security.decrypt(acc.access_token_enc) == "mock-lz-access-1" and "mock-lz" not in acc.refresh_token_enc
    assert lazada_mock().regions_seen[-1] == "vn"
    assert "mock-lz" not in shop.get("/marketplaces").text


def test_refresh_rotates_and_persists_new_refresh_token(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    for n in (2, 3):
        acc = db.get(ShopMpAccount, aid)
        acc.access_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
        assert shop.post(acc_url("lazada", aid, "/sync/orders"), {"days": 3}).status_code == 200
        assert security.decrypt(_acct(db, aid).refresh_token_enc) == f"mock-lz-refresh-{n}"


def test_stale_refresh_token_requires_reauth(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    acc = db.get(ShopMpAccount, aid)
    acc.refresh_token_enc = security.encrypt("stale")
    acc.access_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    r = shop.post(acc_url("lazada", aid, "/sync/orders"))
    assert r.status_code == 409 and r.json()["code"] == "reauth_required" and _acct(db, aid).status == "reauth_required"


def test_rejected_access_token_is_refreshed_once(client, make_shop):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    lazada_mock().expire_access_token()
    assert shop.post(acc_url("lazada", aid, "/sync/orders"), {"days": 3}).status_code == 200
    assert [n for n, _ in lazada_mock().calls].count("refresh_token") == 1


# ------------------------------------------------------------------ orders
def test_order_sync_maps_statuses_items_and_totals(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    r = shop.post(acc_url("lazada", aid, "/sync/orders"), {"days": 7})
    assert r.status_code == 200, r.text
    assert r.json()["orders"] == {"created": 4, "updated": 0, "unchanged": 0, "skipped": 1}
    orders = _orders(db, shop.id)
    assert "260422900198366" not in orders  # unpaid
    pending = orders[OID]
    assert (pending.source, pending.status, pending.customer_name, pending.phone) == ("lazada", "new", "Trần Thị Bình", "0987654321")
    assert pending.address == "45 Nguyễn Huệ, Phường Bến Nghé, Hồ Chí Minh"
    assert pending.total_amount == 199000 + 20000
    done = orders["260422900198364"]
    assert done.status == "completed" and done.total_amount == 2 * 250000 + 20000
    assert json.loads(done.items_json) == [{"name": "Ví da nam", "qty": 2, "unit_price": 250000, "sku": "SKU-B",
                                            "external_item_id": "5001"}]
    assert orders["260422900198365"].status == "canceled" and orders["260422900198367"].status == "shipping"
    assert "COD" in pending.notes and "Gọi trước khi giao" in pending.notes


def test_masked_lazada_buyer_data_is_not_stored(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    shop.post(acc_url("lazada", aid, "/sync/orders"), {"days": 7})
    o = _orders(db, shop.id)["260422900198367"]
    assert (o.customer_name, o.phone, o.address) == ("", "", "") and "bị sàn che" in o.notes


def test_lazada_sync_is_idempotent_and_tracks_changes(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    shop.post(acc_url("lazada", aid, "/sync/orders"), {"days": 7})
    again = shop.post(acc_url("lazada", aid, "/sync/orders"), {"days": 7}).json()["orders"]
    assert again["created"] == 0 and again["updated"] == 0
    lazada_mock().set_status(OID, ["ready_to_ship"])
    assert shop.post(acc_url("lazada", aid, "/sync/orders"), {"days": 7}).json()["orders"]["updated"] == 1
    assert _orders(db, shop.id)[OID].status == "confirmed"
    assert db.query(ShopOrder).filter(ShopOrder.shop_id == shop.id).count() == 4


def test_items_are_fetched_in_batches_of_at_most_50(client, make_shop):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    shop.post(acc_url("lazada", aid, "/sync/orders"), {"days": 7})
    batches = [kw["order_ids"] for n, kw in lazada_mock().calls if n == "get_orders_items"]
    assert batches and all(len(b) <= 50 for b in batches)


def test_status_derivation_rules():
    from app.shop.channels.lazada.adapter import derive_status

    assert derive_status(["pending"])[0] == "new"
    assert derive_status(["packed", "ready_to_ship"])[0] == "confirmed"
    assert derive_status(["shipped"])[0] == "shipping"
    assert derive_status(["delivered", "delivered"])[0] == "completed"
    assert derive_status(["canceled", "returned"])[0] == "canceled"
    assert derive_status(["delivered", "canceled"])[0] == "completed"   # partial cancel keeps the sale
    assert derive_status(["shipped", "canceled"])[0] == "shipping"


# ------------------------------------------------------------------ products
def test_product_sync_prices_variants_and_inactive_skus(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    r = shop.post(acc_url("lazada", aid, "/sync/products"))
    assert r.status_code == 200 and r.json()["products"] == {"added": 2, "updated": 0, "skipped": 0, "fetched": 2}
    prods = {p["name"]: p for p in load_knowledge(db, shop.id)["products"]}
    shirt = prods["Áo sơ mi trắng"]
    assert (shirt["price"], shirt["old_price"], shirt["stock"]) == (199000, 249000, 17)
    assert shirt["combos"] == [{"label": "S", "price": 199000}, {"label": "M", "price": 249000}]
    assert prods["Ví da nam"]["stock"] == 0 and "Sản phẩm ngừng bán" not in prods
    assert "Lazada" in shirt["note"]


def test_expired_special_price_is_ignored():
    from app.shop.channels.lazada.adapter import LazadaAdapter

    sku = {"price": 100000, "special_price": 70000, "special_from_date": "2020-01-01 00:00:00", "special_to_date": "2020-02-01 00:00:00"}
    assert LazadaAdapter._active_price(sku, datetime.now(timezone.utc)) == (100000, None)
    sku["special_to_date"] = "2999-01-01 00:00:00"
    assert LazadaAdapter._active_price(sku, datetime.now(timezone.utc)) == (70000, 100000)


def test_lazada_product_sync_keeps_owner_data(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    k = load_knowledge(db, shop.id)
    k["products"].append({"name": "Áo sơ mi trắng", "price": 210000, "stock": 3})
    save_knowledge(db, shop.id, k)
    shop.post(acc_url("lazada", aid, "/sync/products"))
    p = {p["name"]: p for p in load_knowledge(db, shop.id)["products"]}["Áo sơ mi trắng"]
    assert p["price"] == 210000 and p["stock"] == 3


# ------------------------------------------------------------------ push
def _order_push(oid=OID, status="ready_to_ship", seller="100094063", ts=1603766859530):
    return {"seller_id": seller, "message_type": 0, "timestamp": ts, "site": "lazada_vn",
            "data": {"order_status": status, "trade_order_id": oid, "trade_order_line_id": "1", "status_update_time": 1}}


def test_push_signature_is_hmac_of_app_key_plus_body(client, make_shop):
    make_shop("bebe")
    assert lazada_push(client, _order_push(), secret=None).status_code == 401
    assert lazada_push(client, _order_push(), secret="wrong").status_code == 403
    body = json.dumps(_order_push()).encode()
    assert lazada_sign(body) == hmac.new(LAZADA_SECRET.encode(), LAZADA_KEY.encode() + body, hashlib.sha256).hexdigest()
    ok = lazada_push(client, _order_push())
    assert ok.status_code == 200


def test_push_without_credentials_is_503(client, monkeypatch):
    monkeypatch.delenv("NANA_LAZADA_APP_SECRET")
    assert lazada_push(client, _order_push(), secret="x").status_code == 503


def test_order_push_syncs_one_order_and_dedupes(client, make_shop, db):
    shop = make_shop("bebe")
    connect(client, shop, "lazada")
    assert lazada_push(client, _order_push()).status_code == 200
    assert list(_orders(db, shop.id)) == [OID]
    n = [c for c, _ in lazada_mock().calls].count("get_order")
    assert lazada_push(client, _order_push()).status_code == 200
    assert [c for c, _ in lazada_mock().calls].count("get_order") == n


def test_push_for_unknown_seller_and_unhandled_types_are_acked(client, make_shop, db):
    shop = make_shop("bebe")
    connect(client, shop, "lazada")
    assert lazada_push(client, _order_push(seller="999")).status_code == 200
    assert lazada_push(client, {"seller_id": "100094063", "message_type": 42, "data": {}}).status_code == 200
    assert db.query(ShopOrder).filter(ShopOrder.shop_id == shop.id).count() == 0


def test_token_expiry_alert_sets_warning(client, make_shop):
    shop = make_shop("bebe")
    connect(client, shop, "lazada")
    r = lazada_push(client, {"seller_id": "100094063", "message_type": 8, "data": {"auth_expiry_time": 1}, "timestamp": 5})
    assert r.status_code == 200
    acc = next(m for m in shop.get("/marketplaces").json()["marketplaces"] if m["channel"] == "lazada")["accounts"][0]
    assert "authorization_expiring" in acc["warnings"]


# ------------------------------------------------------------------ IM chat behind the feature flag
def _caps(shop):
    return next(m for m in shop.get("/marketplaces").json()["marketplaces"] if m["channel"] == "lazada")["capabilities"]


def _im_push(text="Chào shop", mid="mx1", ts=1700000000000):
    return {"seller_id": "100094063", "message_type": 2, "data": {
        "session_id": SESSION, "message_id": mid, "content": json.dumps({"txt": text}), "from_account_id": "1011822749",
        "from_account_type": 1, "to_account_id": "100094063", "to_account_type": 2, "send_time": ts, "template_id": 1,
        "type": 1, "site_id": "VN", "auto_reply": False, "status": 0}, "timestamp": ts}


def test_chat_is_flagged_off_by_default_and_documents_requirements(client, make_shop):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    chat = _caps(shop)["chat"]
    assert chat["status"] == "flagged" and chat["enabled"] is False
    assert "ERP IM Chat" in chat["reason"] and "Service Provider" in chat["reason"] and "NANA_LAZADA_IM_ENABLED" in chat["reason"]
    r = shop.get(acc_url("lazada", aid, "/chat/sessions"))
    assert r.status_code == 409 and r.json()["code"] == "chat_disabled"
    assert shop.post(acc_url("lazada", aid, "/chat/sync")).json()["code"] == "chat_disabled"
    assert lazada_push(client, _im_push()).status_code == 200
    assert not [c for c, _ in lazada_mock().calls if c.startswith("im_")]


def test_im_push_is_ignored_while_flag_off(client, make_shop, db):
    shop = make_shop("bebe")
    connect(client, shop, "lazada")
    lazada_push(client, _im_push())
    assert db.query(ShopMpChatSession).count() == 0


@pytest.fixture()
def im_on(monkeypatch):
    monkeypatch.setenv("NANA_LAZADA_IM_ENABLED", "1")


def test_chat_history_sync_lists_sessions_and_messages(client, make_shop, im_on):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    assert _caps(shop)["chat"]["enabled"] is True
    r = shop.post(acc_url("lazada", aid, "/chat/sync"))
    assert r.status_code == 200 and r.json()["chat"] == {"sessions": 1, "messages": 2}
    s = shop.get(acc_url("lazada", aid, "/chat/sessions")).json()["sessions"][0]
    assert s["session_id"] == SESSION and s["unread"] == 1
    msgs = shop.get(acc_url("lazada", aid, f"/chat/sessions/{s['id']}/messages")).json()["messages"]
    assert [m["text"] for m in msgs] == ["Áo sơ mi trắng còn size M không shop?", "Chào shop"]
    assert all(m["direction"] == "in" for m in msgs)


def test_manual_history_sync_is_rate_limited_to_respect_lazada_no_polling_rule(client, make_shop, im_on):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    assert shop.post(acc_url("lazada", aid, "/chat/sync")).status_code == 200
    r = shop.post(acc_url("lazada", aid, "/chat/sync"))
    assert r.status_code == 429 and r.json()["code"] == "sync_too_frequent"


def test_inbound_push_stores_message_and_drafts_but_never_sends(client, make_shop, db, im_on):
    shop = make_shop("huyenco")
    aid = connect(client, shop, "lazada")
    assert lazada_push(client, _im_push("xin chào shop")).status_code == 200
    s = db.query(ShopMpChatSession).one()
    db.refresh(s)
    assert s.unread == 1 and s.draft_for_message_id == "mx1"
    assert s.draft_text and not s.needs_human
    assert lazada_mock().sent == []   # nothing leaves without the owner's explicit send
    assert db.query(ShopMpChatMessage).count() == 1
    assert lazada_push(client, _im_push("xin chào shop")).status_code == 200  # duplicate delivery
    assert db.query(ShopMpChatMessage).count() == 1
    assert aid


def test_policy_topics_are_handed_to_a_human_not_drafted(client, make_shop, db, im_on):
    shop = make_shop("huyenco")
    connect(client, shop, "lazada")
    lazada_push(client, _im_push("Tôi muốn khiếu nại, hàng giao sai", mid="m-complaint"))
    s = db.query(ShopMpChatSession).one()
    db.refresh(s)
    assert s.needs_human is True and s.draft_text == ""


def test_owner_sends_reply_explicitly(client, make_shop, db, im_on):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    shop.post(acc_url("lazada", aid, "/chat/sync"))
    sid = shop.get(acc_url("lazada", aid, "/chat/sessions")).json()["sessions"][0]["id"]
    d = shop.post(acc_url("lazada", aid, f"/chat/sessions/{sid}/draft"))
    assert d.status_code == 200 and lazada_mock().sent == []
    empty = shop.post(acc_url("lazada", aid, f"/chat/sessions/{sid}/send"), {"text": ""})
    assert empty.status_code == 422 and lazada_mock().sent == []
    r = shop.post(acc_url("lazada", aid, f"/chat/sessions/{sid}/send"), {"text": "Dạ shop còn size M ạ"})
    assert r.status_code == 200 and r.json()["message"]["direction"] == "out"
    assert lazada_mock().sent == [{"session_id": SESSION, "text": "Dạ shop còn size M ạ", "message_id": "out-1"}]
    s = shop.get(acc_url("lazada", aid, f"/chat/sessions/{sid}/messages")).json()["session"]
    assert s["unread"] == 0 and s["draft_text"] == ""


def test_chat_drafts_consume_ai_quota_and_stop_when_exhausted(client, make_shop, db, im_on):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    shop.post(acc_url("lazada", aid, "/chat/sync"))
    sid = shop.get(acc_url("lazada", aid, "/chat/sessions")).json()["sessions"][0]["id"]
    from app.shop.models import Shop
    from app.shop.channels.marketplace.service import utcnow

    s = db.get(Shop, shop.id)
    u = get_usage(db, s, utcnow())
    u.ai_replies = 10_000
    db.commit()
    r = shop.post(acc_url("lazada", aid, f"/chat/sessions/{sid}/draft"))
    assert r.status_code == 402 and r.json()["code"] == "quota_exhausted"


def test_lazada_reviews_are_not_claimed(client, make_shop):
    shop = make_shop("bebe")
    aid = connect(client, shop, "lazada")
    assert _caps(shop)["reviews"]["status"] == "deferred"
    assert shop.post(acc_url("lazada", aid, "/sync/reviews")).json()["code"] == "reviews_not_supported"
