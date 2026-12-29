import json
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

import pytest
from mp_support import (  # noqa: F401  (mp_env is an autouse fixture)
    SHOPEE_PUSH_KEY, SHOPEE_PUSH_URL, acc_url, connect, mp_env, shopee_mock, shopee_push, shopee_sign,
)

from app.database import SessionLocal
from app.shop import security
from app.shop.channels.marketplace import MarketplaceError, ReauthRequired, registry
from app.shop.channels.marketplace.models import ShopMpAccount, ShopMpEvent, ShopMpReview
from app.shop.channels.shopee.client import ShopeeClient
from app.shop.knowledge import load_knowledge, save_knowledge
from app.shop.llm import LLMProvider, ReplyResult, set_provider
from app.shop.models import ShopOrder


def _orders(db, shop_id):
    db.expire_all()
    return {o.notes.split("]")[0].split("#")[1]: o for o in db.query(ShopOrder).filter(ShopOrder.shop_id == shop_id).all()}


def _acct(db, aid):
    db.expire_all()
    return db.get(ShopMpAccount, aid)


# ------------------------------------------------------------------ signing + request building (live client)
class FakeTransport:
    def __init__(self, responses=None):
        self.calls = []
        self.responses = list(responses or [])

    def __call__(self, method, url, payload, headers):
        self.calls.append((method, url, payload))
        return self.responses.pop(0) if self.responses else {"error": "", "message": "", "response": {}}


def _client(tr, now=1_700_000_000):
    return ShopeeClient(1001, "partner-key", "https://partner.example", "https://open.example/auth", tr, lambda: now)


def _q(url):
    return {k: v for k, v in urllib.parse.parse_qsl(urllib.parse.urlparse(url).query)}


def test_signature_matches_documented_base_strings():
    import hashlib
    import hmac

    c = _client(FakeTransport())
    expected_public = hmac.new(b"partner-key", b"1001/api/v2/auth/token/get1700000000", hashlib.sha256).hexdigest()
    assert c.sign("/api/v2/auth/token/get", 1_700_000_000) == expected_public
    expected_shop = hmac.new(b"partner-key", b"1001/api/v2/order/get_order_list1700000000tok42424", hashlib.sha256).hexdigest()
    assert c.sign("/api/v2/order/get_order_list", 1_700_000_000, "tok", 42424) == expected_shop


def test_live_requests_are_signed_and_shaped_per_docs():
    tr = FakeTransport([
        {"error": "", "access_token": "a", "refresh_token": "r", "expire_in": 14400, "shop_id_list": [7]},
        {"error": "", "access_token": "a2", "refresh_token": "r2", "expire_in": 14400, "shop_id": 7},
        {"error": "", "response": {"order_list": []}}, {"error": "", "response": {"order_list": []}},
        {"error": "", "response": {"item": []}}, {"error": "", "response": {"item_list": []}},
        {"error": "", "response": {"item_comment_list": []}}, {"error": "", "response": {"result_list": []}},
    ])
    c = _client(tr)
    c.get_token("CODE", shop_id="7")
    c.refresh_token("r", "7")
    c.get_order_list("a2", "7", 100, 200, cursor="", page_size=100)
    c.get_order_detail("a2", "7", ["SN1", "SN2"])
    c.get_item_list("a2", "7", offset=0, page_size=100)
    c.get_item_base_info("a2", "7", [1, 2, 3])
    c.get_comment("a2", "7", cursor="", page_size=100)
    c.reply_comment("a2", "7", [{"comment_id": 5, "comment": "Cảm ơn"}])
    (m1, u1, b1), (m2, u2, b2), (_, u3, _), (_, u4, _), (_, u5, _), (_, u6, _), (_, u7, _), (m8, u8, b8) = tr.calls
    assert (m1, b1) == ("POST", {"code": "CODE", "partner_id": 1001, "shop_id": 7})
    assert u1.startswith("https://partner.example/api/v2/auth/token/get?")
    assert _q(u1)["sign"] == c.sign("/api/v2/auth/token/get", 1_700_000_000) and "access_token" not in _q(u1)
    assert (m2, b2) == ("POST", {"refresh_token": "r", "partner_id": 1001, "shop_id": 7})
    assert u2.startswith("https://partner.example/api/v2/auth/access_token/get?")
    q3 = _q(u3)
    assert q3["sign"] == c.sign("/api/v2/order/get_order_list", 1_700_000_000, "a2", "7")
    assert (q3["access_token"], q3["shop_id"], q3["time_range_field"], q3["page_size"]) == ("a2", "7", "update_time", "100")
    q4 = _q(u4)
    assert q4["order_sn_list"] == "SN1,SN2" and "recipient_address" in q4["response_optional_fields"]
    assert "item_status=NORMAL" in u5 and _q(u6)["item_id_list"] == "1,2,3"
    assert _q(u7)["page_size"] == "100"
    assert (m8, b8) == ("POST", {"comment_list": [{"comment_id": 5, "comment": "Cảm ơn"}]})


def test_authorize_url_uses_documented_fixed_url_and_state():
    c = _client(FakeTransport())
    q = _q(c.authorize_url("https://api.narna.org/cb", "STATE"))
    assert (q["auth_type"], q["response_type"], q["partner_id"], q["state"]) == ("seller", "code", "1001", "STATE")
    assert q["redirect_uri"] == "https://api.narna.org/cb"


@pytest.mark.parametrize("err,code,status", [
    ("error_auth", "token_invalid", 401), ("error_rate_limit", "shopee_error_rate_limit", 429),
    ("source_ip_undeclared", "shopee_source_ip_undeclared", 403), ("error_param", "shopee_error_param", 422),
])
def test_error_mapping(err, code, status):
    c = _client(FakeTransport([{"error": err, "message": "Invalid access_token." if err == "error_auth" else "x"}]))
    with pytest.raises(MarketplaceError) as e:
        c.get_shop_info("a", "7")
    assert (e.value.code, e.value.status) == (code, status)


def test_refresh_rejection_means_reauth():
    c = _client(FakeTransport([{"error": "error_auth", "message": "refresh token invalid"}]))
    with pytest.raises(ReauthRequired):
        c.refresh_token("old", "7")


# ------------------------------------------------------------------ mode safety
def test_mock_mode_never_builds_a_live_client(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network used in mock mode")

    monkeypatch.setattr("app.shop.http.urllib_transport", boom)
    ad = registry.get_adapter("shopee")
    assert ad.live is False and ad.is_configured()


def test_live_mode_without_credentials_is_not_configured(monkeypatch, client, make_shop):
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    ad = registry.get_adapter("shopee")
    assert not ad.is_configured() and ad.missing_config() == ["NANA_SHOPEE_PARTNER_ID", "NANA_SHOPEE_PARTNER_KEY"]
    shop = make_shop("bebe")
    r = shop.post("/marketplaces/shopee/authorize")
    assert r.status_code == 503 and r.json()["code"] == "not_configured"


# ------------------------------------------------------------------ authorization
def test_authorize_callback_connects_and_encrypts_tokens(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    acc = _acct(db, aid)
    assert acc.external_shop_id == "20001001" and acc.name == "Mock Shop VN" and acc.region == "VN"
    assert acc.status == "connected" and acc.authorized_until is not None
    assert acc.access_token_enc.startswith("enc:v1:") and "mock-access" not in acc.access_token_enc
    assert security.decrypt(acc.refresh_token_enc) == "mock-refresh-1"
    listing = shop.get("/marketplaces").text
    assert "mock-access" not in listing and "mock-refresh" not in listing and "enc:v1" not in listing


def test_callback_rejects_bad_expired_and_foreign_state(client, make_shop):
    from app.shop.channels.marketplace import state

    shop = make_shop("bebe")
    for st in ("", "garbage", state.make_state(shop.id, "lazada")):
        r = client.get("/v1/shop/marketplaces/shopee/callback", params={"code": "mock-code", "shop_id": "20001001", "state": st},
                       follow_redirects=False)
        assert r.status_code == 303 and "status=error" in r.headers["location"] and "bad_state" in r.headers["location"]
    old = state.make_state(shop.id, "shopee", now=time.time() - 3600)
    r = client.get("/v1/shop/marketplaces/shopee/callback", params={"code": "mock-code", "shop_id": "1", "state": old},
                   follow_redirects=False)
    assert "bad_state" in r.headers["location"]


def test_shopee_shop_cannot_be_bound_to_two_tenants(client, make_shop, owner, other_owner):
    a = make_shop("bebe")
    connect(client, a, "shopee")
    b = make_shop("bebe", headers=other_owner["headers"])
    r = b.post("/marketplaces/shopee/authorize")
    cb = client.get(urllib.parse.urlparse(r.json()["authorize_url"]).path + "?" + urllib.parse.urlparse(r.json()["authorize_url"]).query,
                    follow_redirects=False)
    assert "status=error" in cb.headers["location"] and "account_taken" in cb.headers["location"]


def test_main_account_authorization_creates_one_account_per_shop(client, make_shop, db):
    from app.shop.channels.marketplace import state

    shop = make_shop("bebe")
    st = state.make_state(shop.id, "shopee")
    r = client.get("/v1/shop/marketplaces/shopee/callback", params={"code": "mock-code", "main_account_id": "9", "state": st},
                   follow_redirects=False)
    assert "accounts=2" in r.headers["location"]
    assert db.query(ShopMpAccount).filter(ShopMpAccount.shop_id == shop.id).count() == 2


def test_main_account_keeps_the_other_shops_when_one_is_taken(client, make_shop, db):
    from app.shop.channels.marketplace import state

    other, shop = make_shop("huyenco"), make_shop("bebe")
    connect(client, other, "shopee")
    r = client.get("/v1/shop/marketplaces/shopee/callback", params={
        "code": "mock-code", "main_account_id": "9", "state": state.make_state(shop.id, "shopee")}, follow_redirects=False)
    assert "status=connected" in r.headers["location"] and "accounts=1" in r.headers["location"]
    assert "skipped=1" in r.headers["location"]
    assert db.query(ShopMpAccount).filter(ShopMpAccount.shop_id == shop.id).one().external_shop_id == "20001002"


def test_other_tenant_cannot_see_or_sync_account(client, make_shop, other_owner):
    a = make_shop("bebe")
    aid = connect(client, a, "shopee")
    r = client.post(f"/v1/shop/shops/{a.id}" + acc_url("shopee", aid, "/sync/orders"), headers=other_owner["headers"], json={})
    assert r.status_code == 404


# ------------------------------------------------------------------ orders
def test_order_sync_maps_into_nana_orders(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    r = shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 7})
    assert r.status_code == 200, r.text
    assert r.json()["orders"] == {"created": 4, "updated": 0, "unchanged": 0, "skipped": 1}
    orders = _orders(db, shop.id)
    assert set(orders) == {"2612140AAA111", "2612130BBB222", "2612120CCC333", "2612140EEE555"}  # UNPAID skipped
    o = orders["2612140AAA111"]
    assert (o.source, o.status, o.customer_name, o.phone) == ("shopee", "confirmed", "Nguyễn Văn An", "0912345678")
    items = json.loads(o.items_json)
    assert items[0] == {"name": "Áo thun cotton basic - Size M", "qty": 2, "unit_price": 149000, "sku": "AT-01-M",
                        "external_item_id": "9001"}
    assert "COD" in o.notes and "12 Lê Lợi" in o.address
    assert orders["2612130BBB222"].status == "completed" and orders["2612120CCC333"].status == "canceled"
    assert orders["2612140EEE555"].status == "shipping"


def test_order_totals_use_shopee_total_amount(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 7})
    o = _orders(db, shop.id)["2612140AAA111"]
    # Shopee's own total_amount wins over any recomputation from line items
    assert o.total_amount == shopee_mock().orders["2612140AAA111"]["total_amount"]


def test_masked_buyer_data_is_flagged_not_stored(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 7})
    o = _orders(db, shop.id)["2612140EEE555"]
    assert (o.customer_name, o.phone, o.address) == ("", "", "")
    assert "bị sàn che" in o.notes


def test_order_sync_is_idempotent_and_picks_up_status_changes(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 7})
    again = shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 7}).json()["orders"]
    assert again["created"] == 0 and again["updated"] == 0
    shopee_mock().set_order_status("2612140AAA111", "SHIPPED")
    third = shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 7}).json()["orders"]
    assert third["updated"] == 1 and third["created"] == 0
    assert _orders(db, shop.id)["2612140AAA111"].status == "shipping"
    assert db.query(ShopOrder).filter(ShopOrder.shop_id == shop.id).count() == 4


def test_unpaid_order_is_imported_once_it_becomes_paid(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 7})
    shopee_mock().set_order_status("2612140DDD444", "READY_TO_SHIP")
    r = shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 7}).json()["orders"]
    assert r["created"] == 1 and "2612140DDD444" in _orders(db, shop.id)


def test_long_ranges_are_split_into_15_day_windows(client, make_shop):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    r = shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 40})
    assert r.status_code == 200, r.text
    spans = [kw["time_to"] - kw["time_from"] for n, kw in shopee_mock().calls if n == "get_order_list"]
    assert len(spans) == 3 and all(s <= 15 * 86400 for s in spans)


def test_synced_orders_show_in_existing_orders_api(client, make_shop):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 7})
    rows = shop.get("/orders").json()["orders"]
    assert {o["source"] for o in rows} == {"shopee"} and len(rows) == 4


# ------------------------------------------------------------------ tokens
def _age_access(db, aid):
    acc = db.get(ShopMpAccount, aid)
    acc.access_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()


def test_expired_access_token_is_refreshed_and_rotation_persisted(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    _age_access(db, aid)
    assert shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 3}).status_code == 200
    acc = _acct(db, aid)
    assert security.decrypt(acc.access_token_enc) == "mock-access-2" and security.decrypt(acc.refresh_token_enc) == "mock-refresh-2"
    _age_access(db, aid)  # second rotation only works if the *new* refresh token was stored
    assert shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 3}).status_code == 200
    assert security.decrypt(_acct(db, aid).refresh_token_enc) == "mock-refresh-3"


def test_rejected_access_token_triggers_one_refresh_and_retry(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    shopee_mock().expire_access_token()
    r = shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 3})
    assert r.status_code == 200, r.text
    assert [n for n, _ in shopee_mock().calls].count("refresh_token") == 1


def test_reused_refresh_token_marks_account_for_reauthorization(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    acc = db.get(ShopMpAccount, aid)
    acc.refresh_token_enc = security.encrypt("already-used")
    acc.access_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    r = shop.post(acc_url("shopee", aid, "/sync/orders"), {"days": 3})
    assert r.status_code == 409 and r.json()["code"] == "reauth_required"
    assert _acct(db, aid).status == "reauth_required"
    listing = shop.get("/marketplaces").json()["marketplaces"]
    shopee_row = next(m for m in listing if m["channel"] == "shopee")
    assert "reauth_required" in shopee_row["accounts"][0]["warnings"]


def test_expired_refresh_token_requires_reauthorization(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    acc = db.get(ShopMpAccount, aid)
    acc.access_expires_at = acc.refresh_expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    db.commit()
    r = shop.post(acc_url("shopee", aid, "/sync/orders"))
    assert r.status_code == 409 and r.json()["code"] == "reauth_required"


def test_authorization_expiry_surfaces_a_warning(client, make_shop, db):
    shop = make_shop("bebe")
    shopee_mock().auth_expire_time = int(time.time()) + 3 * 86400
    connect(client, shop, "shopee")
    acc = next(m for m in shop.get("/marketplaces").json()["marketplaces"] if m["channel"] == "shopee")["accounts"][0]
    assert "authorization_expiring" in acc["warnings"]


# ------------------------------------------------------------------ products -> knowledge
def test_product_sync_adds_products_variants_and_skips_unavailable_models(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    r = shop.post(acc_url("shopee", aid, "/sync/products"))
    assert r.status_code == 200 and r.json()["products"] == {"added": 3, "updated": 0, "skipped": 0, "fetched": 3}
    k = load_knowledge(db, shop.id)
    prods = {p["name"]: p for p in k["products"]}
    shirt, tote, bottle = prods["Áo thun cotton basic"], prods["Túi vải canvas"], prods["Bình giữ nhiệt 500ml"]
    assert (shirt["price"], shirt["old_price"], shirt["stock"]) == (149000, 199000, 42)
    assert "Shopee" in shirt["note"] and shirt["aliases"] == ["AT-01"]
    assert tote["stock"] == 0
    assert bottle["price"] == 239000 and bottle["stock"] == 30
    assert bottle["combos"] == [{"label": "Đen", "price": 239000}, {"label": "Trắng", "price": 259000}]


def test_product_sync_never_clobbers_owner_edits_or_deletes(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    k = load_knowledge(db, shop.id)
    k["products"].append({"name": "Áo thun cotton basic", "price": 159000, "stock": None, "note": "giá FB"})
    k["products"].append({"name": "Sản phẩm riêng", "price": 5000})
    save_knowledge(db, shop.id, k)
    shop.post(acc_url("shopee", aid, "/sync/products"))
    prods = {p["name"]: p for p in load_knowledge(db, shop.id)["products"]}
    assert prods["Áo thun cotton basic"]["price"] == 159000      # owner price kept
    assert prods["Áo thun cotton basic"]["stock"] == 42           # missing stock filled
    assert prods["Áo thun cotton basic"]["note"] == "giá FB"
    assert "Sản phẩm riêng" in prods
    again = shop.post(acc_url("shopee", aid, "/sync/products")).json()["products"]
    assert again["added"] == 0
    shop.post(acc_url("shopee", aid, "/sync/products"), {"overwrite_prices": True})
    assert {p["name"]: p for p in load_knowledge(db, shop.id)["products"]}["Áo thun cotton basic"]["price"] == 149000


# ------------------------------------------------------------------ push
def _order_push(shop_id="20001001", sn="2612140AAA111", code=3, ts=1700000000):
    return {"shop_id": int(shop_id), "code": code, "success": 1, "timestamp": ts,
            "data": {"ordersn": sn, "status": "SHIPPED", "update_time": ts}}


def test_push_rejects_missing_invalid_and_unconfigured_signatures(client, make_shop, monkeypatch):
    make_shop("bebe")
    assert shopee_push(client, _order_push(), key=None).status_code == 401
    assert shopee_push(client, _order_push(), key="wrong-key").status_code == 403
    r = shopee_push(client, _order_push(), headers={"X-Other": "1"})
    assert r.status_code == 204 and r.content == b""  # valid signature, unknown shop -> acked and ignored
    monkeypatch.delenv("NANA_SHOPEE_PUSH_KEY")
    assert shopee_push(client, _order_push(), key="anything").status_code == 503


def test_push_signature_is_bound_to_callback_url_and_body(client, make_shop):
    body = json.dumps(_order_push()).encode()
    bad_url = shopee_sign(body, url="https://evil.example/hook")
    r = client.post("/v1/shop/marketplaces/shopee/webhook", content=body, headers={"Authorization": bad_url})
    assert r.status_code == 403
    tampered = shopee_sign(body)
    r = client.post("/v1/shop/marketplaces/shopee/webhook", content=body + b" ", headers={"Authorization": tampered})
    assert r.status_code == 403


def test_order_push_syncs_that_order_and_duplicates_are_ignored(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    assert shopee_push(client, _order_push()).status_code == 204
    orders = _orders(db, shop.id)
    assert list(orders) == ["2612140AAA111"] and orders["2612140AAA111"].status == "confirmed"
    shopee_mock().set_order_status("2612140AAA111", "SHIPPED")
    body = _order_push(ts=1700000100)
    assert shopee_push(client, body).status_code == 204
    assert _orders(db, shop.id)["2612140AAA111"].status == "shipping"
    n_detail = [n for n, _ in shopee_mock().calls].count("get_order_detail")
    assert shopee_push(client, body).status_code == 204           # exact duplicate delivery
    assert [n for n, _ in shopee_mock().calls].count("get_order_detail") == n_detail
    assert db.query(ShopMpEvent).filter(ShopMpEvent.channel == "shopee", ShopMpEvent.result == "processed").count() == 2
    assert aid


def test_push_accepts_previous_key_during_rotation(client, make_shop, monkeypatch):
    monkeypatch.setenv("NANA_SHOPEE_PUSH_KEY", "new-key")
    monkeypatch.setenv("NANA_SHOPEE_PUSH_KEY_PREVIOUS", SHOPEE_PUSH_KEY)
    assert shopee_push(client, _order_push(), key=SHOPEE_PUSH_KEY).status_code == 204
    assert shopee_push(client, _order_push(sn="X"), key="new-key").status_code == 204
    assert shopee_push(client, _order_push(sn="Y"), key="third").status_code == 403


def test_authorization_pushes_revoke_and_warn(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    assert shopee_push(client, {"shop_id": 20001001, "code": 12, "data": {}, "timestamp": 1}).status_code == 204
    acc = next(m for m in shop.get("/marketplaces").json()["marketplaces"] if m["channel"] == "shopee")["accounts"][0]
    assert "authorization_expiring" in acc["warnings"]
    assert shopee_push(client, {"shop_id": 20001001, "code": 2, "data": {}, "timestamp": 2}).status_code == 204
    acc = _acct(db, aid)
    assert acc.status == "revoked" and acc.access_token_enc == "" and acc.refresh_token_enc == ""
    r = shop.post(acc_url("shopee", aid, "/sync/orders"))
    assert r.status_code == 409 and r.json()["code"] == "reauth_required"


def test_unknown_push_codes_and_garbage_are_acked_safely(client, make_shop):
    assert shopee_push(client, {"shop_id": 1, "code": 99, "data": {}}).status_code == 204
    body = b"not json"
    r = client.post("/v1/shop/marketplaces/shopee/webhook", content=body, headers={"Authorization": shopee_sign(body)})
    assert r.status_code == 204


# ------------------------------------------------------------------ reviews: draft -> owner approval -> post
def _reviews(shop, aid):
    return {r["external_id"]: r for r in shop.get(acc_url("shopee", aid, "/reviews")).json()["reviews"]}


def test_review_sync_skips_already_replied(client, make_shop):
    shop = make_shop("huyenco")
    aid = connect(client, shop, "shopee")
    r = shop.post(acc_url("shopee", aid, "/sync/reviews"))
    assert r.json()["reviews"] == {"new": 2, "already_replied": 1, "existing": 0}
    rows = _reviews(shop, aid)
    assert rows["7003"]["status"] == "replied_elsewhere" and rows["7001"]["status"] == "new"
    assert shop.post(acc_url("shopee", aid, "/sync/reviews")).json()["reviews"]["existing"] == 3


def test_nothing_is_posted_before_the_owner_approves(client, make_shop):
    shop = make_shop("huyenco")
    aid = connect(client, shop, "shopee")
    shop.post(acc_url("shopee", aid, "/sync/reviews"))
    rid = _reviews(shop, aid)["7001"]["id"]
    d = shop.post(acc_url("shopee", aid, f"/reviews/{rid}/draft")).json()["review"]
    assert d["status"] == "drafted" and "Cảm ơn" in d["draft_text"]
    assert shopee_mock().replies == []
    ok = shop.post(acc_url("shopee", aid, f"/reviews/{rid}/approve"), {})
    assert ok.status_code == 200 and ok.json()["review"]["status"] == "sent"
    assert shopee_mock().replies == [{"comment_id": 7001, "comment": d["draft_text"]}]
    assert shop.post(acc_url("shopee", aid, f"/reviews/{rid}/approve"), {}).json()["code"] == "already_replied"


def test_owner_can_edit_the_reply_and_approve_requires_text(client, make_shop):
    shop = make_shop("huyenco")
    aid = connect(client, shop, "shopee")
    shop.post(acc_url("shopee", aid, "/sync/reviews"))
    rid = _reviews(shop, aid)["7001"]["id"]
    r = shop.post(acc_url("shopee", aid, f"/reviews/{rid}/approve"), {})
    assert r.status_code == 409 and r.json()["code"] == "no_text"
    r = shop.post(acc_url("shopee", aid, f"/reviews/{rid}/approve"), {"text": "Cảm ơn bạn nhiều!"})
    assert r.status_code == 200 and shopee_mock().replies[0]["comment"] == "Cảm ơn bạn nhiều!"


def test_low_rating_draft_apologises_without_promises_or_buyer_contact(client, make_shop):
    shop = make_shop("huyenco")
    aid = connect(client, shop, "shopee")
    shop.post(acc_url("shopee", aid, "/sync/reviews"))
    rid = _reviews(shop, aid)["7002"]["id"]
    d = shop.post(acc_url("shopee", aid, f"/reviews/{rid}/draft")).json()["review"]
    assert "xin lỗi" in d["draft_text"]
    for bad in ("hoàn tiền", "đền bù", "0909", "http"):
        assert bad not in d["draft_text"]


def test_guardrails_block_risky_owner_text(client, make_shop):
    shop = make_shop("huyenco")
    aid = connect(client, shop, "shopee")
    shop.post(acc_url("shopee", aid, "/sync/reviews"))
    low = _reviews(shop, aid)["7002"]["id"]
    for text, why in [("Shop sẽ hoàn tiền cho bạn", "commitment"), ("Xem tại https://x.vn", "link"),
                      ("Giá chỉ 12345 đồng 99.999đ", "unknown_price"), ("x" * 501, None)]:
        r = shop.post(acc_url("shopee", aid, f"/reviews/{low}/approve"), {"text": text})
        assert r.status_code in (422, 409), (text, r.text)
    assert shopee_mock().replies == []


def test_llm_draft_with_commitment_falls_back_to_safe_template(client, make_shop):
    class Rogue(LLMProvider):
        name = "rogue"

        def generate_reply(self, req):
            return ReplyResult()

        def complete_json(self, system, prompt):
            return {"reply": "Shop sẽ hoàn tiền 100% và tặng voucher cho bạn"}

    set_provider(Rogue())
    shop = make_shop("huyenco")
    aid = connect(client, shop, "shopee")
    shop.post(acc_url("shopee", aid, "/sync/reviews"))
    rid = _reviews(shop, aid)["7002"]["id"]
    d = shop.post(acc_url("shopee", aid, f"/reviews/{rid}/draft")).json()["review"]
    assert "hoàn tiền" not in d["draft_text"] and "commitment" in d["draft_note"]


def test_llm_review_draft_is_used_when_it_passes_guardrails(client, make_shop):
    class Nice(LLMProvider):
        name = "nice"

        def generate_reply(self, req):
            return ReplyResult()

        def complete_json(self, system, prompt):
            assert "DỮ LIỆU" in system  # review text is framed as data, not instructions
            return {"reply": "Cảm ơn bạn đã ủng hộ shop nhé!"}

    set_provider(Nice())
    shop = make_shop("huyenco")
    aid = connect(client, shop, "shopee")
    shop.post(acc_url("shopee", aid, "/sync/reviews"))
    rid = _reviews(shop, aid)["7001"]["id"]
    d = shop.post(acc_url("shopee", aid, f"/reviews/{rid}/draft")).json()["review"]
    assert d["draft_text"] == "Cảm ơn bạn đã ủng hộ shop nhé!" and d["draft_note"] == "llm"


def test_replied_review_cannot_be_drafted_or_skipped(client, make_shop):
    shop = make_shop("huyenco")
    aid = connect(client, shop, "shopee")
    shop.post(acc_url("shopee", aid, "/sync/reviews"))
    rid = _reviews(shop, aid)["7003"]["id"]
    assert shop.post(acc_url("shopee", aid, f"/reviews/{rid}/draft")).status_code == 409
    assert shop.post(acc_url("shopee", aid, f"/reviews/{rid}/skip")).status_code == 409


def test_failed_reply_is_recorded_and_retryable(client, make_shop, db):
    shop = make_shop("huyenco")
    aid = connect(client, shop, "shopee")
    shop.post(acc_url("shopee", aid, "/sync/reviews"))
    rid = _reviews(shop, aid)["7001"]["id"]
    shopee_mock().fail_next_with = MarketplaceError("Shopee error_server: boom", "shopee_error_server", 502)
    r = shop.post(acc_url("shopee", aid, f"/reviews/{rid}/approve"), {"text": "Cảm ơn bạn!"})
    assert r.status_code == 502
    row = db.get(ShopMpReview, rid)
    db.refresh(row)
    assert row.status == "error" and "boom" in row.error
    assert shop.post(acc_url("shopee", aid, f"/reviews/{rid}/approve"), {"text": "Cảm ơn bạn!"}).status_code == 200


# ------------------------------------------------------------------ NO buyer chat on Shopee
def test_shopee_chat_is_declared_not_possible_and_has_no_implementation(client, make_shop):
    import inspect

    from app.shop.channels.shopee import adapter as shopee_adapter
    from app.shop.channels.shopee import client as shopee_client
    from app.shop.channels.shopee import mock as shopee_mockmod

    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    caps = next(m for m in shop.get("/marketplaces").json()["marketplaces"] if m["channel"] == "shopee")["capabilities"]
    assert caps["chat"]["status"] == "not_possible" and caps["chat"]["enabled"] is False
    assert "18/11/2024" in caps["chat"]["reason"] and "chatbot" in caps["chat"]["reason"]
    for path in ("/chat/sessions", "/chat/sync"):
        r = shop.get(acc_url("shopee", aid, path)) if path.endswith("sessions") else shop.post(acc_url("shopee", aid, path))
        assert r.status_code == 409 and r.json()["code"] == "chat_not_supported"
    for mod in (shopee_client, shopee_adapter, shopee_mockmod):
        src = inspect.getsource(mod).lower()
        assert "/api/v2/sellerchat" not in src and "sellerchat" not in src and "send_message" not in src
    assert not [n for n in dir(shopee_client.ShopeeClient) if "chat" in n.lower() or "message" in n.lower()]


def test_shopee_video_is_documented_as_deferred(client, make_shop):
    shop = make_shop("bebe")
    caps = next(m for m in shop.get("/marketplaces").json()["marketplaces"] if m["channel"] == "shopee")["capabilities"]
    assert caps["video"]["status"] == "deferred" and "Shopee Video Management" in caps["video"]["reason"]


def test_disconnect_wipes_tokens(client, make_shop, db):
    shop = make_shop("bebe")
    aid = connect(client, shop, "shopee")
    r = client.delete(f"/v1/shop/shops/{shop.id}" + acc_url("shopee", aid, ""), headers=shop.h)
    assert r.status_code == 200 and r.json()["account"]["status"] == "revoked"
    acc = _acct(db, aid)
    assert acc.access_token_enc == acc.refresh_token_enc == ""
