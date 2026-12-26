"""Plans, VietQR invoices, SePay + Casso webhooks, idempotency, manual confirmation."""

from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest

from app.shop.models import Shop, ShopInvoice, ShopPaymentEvent, ShopUsageMonthly
from app.shop.plans import plan_allows
from app.shop.usage import consume, period_of, quota_status

SEPAY = {"Authorization": "Apikey sepay-test-key"}
CASSO = {"secure-token": "casso-test-token"}


@pytest.fixture()
def free_shop(client, make_shop, db):
    shop = make_shop("bebe")
    shop.set_plan(db, "free")
    return shop


def invoice(shop, amount=100_000):
    r = shop.post("/billing/invoices", {"plan": "topup", "amount": amount})
    assert r.status_code == 200, r.text
    return r.json()["invoice"]


def sepay_payload(inv, txn="9001", amount=None, content=None, kind="in"):
    return {"id": txn, "gateway": "MBBank", "transferType": kind, "transferAmount": amount or inv["amount"],
            "content": content or f"{inv['ref_code']} thanh toan nana", "code": None, "referenceCode": "FT123"}


def test_plans_catalogue_matches_pricing(client):
    plans = {p["key"]: p for p in client.get("/v1/shop/plans").json()["plans"]}
    assert (plans["free"]["price_vnd"], plans["free"]["monthly_replies"], plans["free"]["max_pages"]) == (0, 300, 50)
    assert list(plans) == ["free", "topup"], "the monthly plans are no longer sold"
    assert plans["topup"]["price_vnd"] == 50_000 and plans["topup"]["monthly_replies"] == 300
    assert {p["max_pages"] for p in plans.values()} == {50}
    assert plans["topup"]["features"] == {"ads": True, "addons": True} and plans["free"]["features"]["ads"] is False
    topup = client.get("/v1/shop/plans").json()["topup"]
    assert (topup["price_per_reply"], topup["min_amount"], topup["free_replies"]) == (100, 50_000, 300)
    assert topup["packs"][0] == {"amount": 50_000, "replies": 500}


def test_invoice_has_unique_reference_and_vietqr_link(free_shop):
    inv = invoice(free_shop)
    assert inv["ref_code"].startswith("NANA") and len(inv["ref_code"]) == 10 and inv["amount"] == 100000 and inv["replies"] == 1000
    u = urlparse(inv["qr_url"])
    assert f"{u.scheme}://{u.netloc}{u.path}" == "https://img.vietqr.io/image/970422-0123456789-compact2.png"
    q = parse_qs(u.query)
    assert q == {"amount": ["100000"], "addInfo": [inv["ref_code"]], "accountName": ["CONG TY NANA"]}
    assert inv["status"] == "pending"
    assert invoice(free_shop)["ref_code"] == inv["ref_code"], "re-opening the page reuses the pending invoice"
    assert invoice(free_shop, 50_000)["ref_code"] != inv["ref_code"]


def test_invoice_validation_and_missing_bank_config(free_shop, monkeypatch):
    assert free_shop.post("/billing/invoices", {"plan": "free"}).status_code == 400
    r = free_shop.post("/billing/invoices", {"plan": "pro"})
    assert r.status_code == 400 and r.json()["code"] == "plan_retired"
    for bad in (0, -50_000, 49_900, 50_050, 50_000_100):
        r = free_shop.post("/billing/invoices", {"plan": "topup", "amount": bad})
        assert r.status_code == 400 and r.json()["code"] == "bad_amount", bad
    assert free_shop.post("/billing/invoices", {"plan": "topup"}).json()["invoice"]["amount"] == 50_000
    monkeypatch.delenv("NANA_VIETQR_ACCOUNT_NO")
    r = free_shop.post("/billing/invoices", {"plan": "topup"})
    assert r.status_code == 503 and r.json()["code"] == "vietqr_not_configured"


def test_sepay_webhook_rejects_bad_or_missing_key(client, free_shop):
    inv = invoice(free_shop)
    assert client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv)).status_code == 401
    assert client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv),
                       headers={"Authorization": "Apikey wrong"}).status_code == 401
    assert free_shop.get(f"/billing/invoices/{inv['ref_code']}").json()["invoice"]["status"] == "pending"


def test_sepay_payment_adds_messages_and_opens_every_feature(client, free_shop, db):
    s = db.get(Shop, free_shop.id)
    db.add(ShopUsageMonthly(shop_id=s.id, period=period_of(datetime.now(timezone.utc)), ai_replies=300,
                            warned_80=True, exhausted_notified=True))
    db.commit()
    assert quota_status(db, s)["exhausted"]
    inv = invoice(free_shop)
    r = client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv), headers=SEPAY)
    assert r.status_code == 200 and r.json() == {"success": True, "txn_id": "9001", "result": "confirmed",
                                                 "ref_code": inv["ref_code"]}
    status = free_shop.get(f"/billing/invoices/{inv['ref_code']}").json()
    assert status["invoice"]["status"] == "paid" and status["invoice"]["paid_at"]
    assert status["shop"]["plan"] == "free" and status["shop"]["effective_plan"] == "topup"
    db.expire_all()
    s = db.get(Shop, free_shop.id)
    q = quota_status(db, s)
    assert (q["credits"], q["remaining"], q["limit"], q["exhausted"]) == (1000, 1000, 1300, False)
    assert plan_allows(s, "ads") and plan_allows(s, "addons") and s.plan_expires_at is None
    usage = db.query(ShopUsageMonthly).one()
    assert usage.warned_80 is False and usage.exhausted_notified is False


def test_upgrade_unpauses_conversations_blocked_by_quota(client, free_shop, db):
    from app.shop.models import ShopConversation

    db.add(ShopConversation(shop_id=free_shop.id, psid="q", status="needs_human", bot_paused=True,
                            handoff_reason="quota_exhausted"))
    db.add(ShopConversation(shop_id=free_shop.id, psid="h", status="needs_human", bot_paused=True,
                            handoff_reason="complaint"))
    db.commit()
    inv = invoice(free_shop)
    client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv), headers=SEPAY)
    db.expire_all()
    q = db.query(ShopConversation).filter_by(psid="q").one()
    h = db.query(ShopConversation).filter_by(psid="h").one()
    assert (q.status, q.bot_paused) == ("open", False) and (h.status, h.bot_paused) == ("needs_human", True)


def test_duplicate_sepay_webhook_is_idempotent(client, free_shop, db):
    inv = invoice(free_shop)
    p = sepay_payload(inv)
    first = client.post("/v1/shop/billing/webhooks/sepay", json=p, headers=SEPAY).json()
    again = client.post("/v1/shop/billing/webhooks/sepay", json=p, headers=SEPAY)
    assert again.status_code == 200 and again.json()["result"] == "duplicate" and first["result"] == "confirmed"
    db.expire_all()
    s = db.get(Shop, free_shop.id)
    assert s.reply_credits == 1000
    client.post("/v1/shop/billing/webhooks/sepay", json=p, headers=SEPAY)
    db.expire_all()
    assert db.get(Shop, free_shop.id).reply_credits == 1000, "retries must not add messages again"
    assert db.query(ShopPaymentEvent).count() == 1


def test_second_transaction_for_same_invoice_is_not_double_applied(client, free_shop, db):
    inv = invoice(free_shop)
    client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv, txn="1"), headers=SEPAY)
    db.expire_all()
    r = client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv, txn="2"), headers=SEPAY).json()
    assert r["result"] == "already_paid"
    db.expire_all()
    assert db.get(Shop, free_shop.id).reply_credits == 1000


@pytest.mark.parametrize("kw,expected", [
    ({"amount": 90000}, "amount_mismatch"),
    ({"amount": 400000}, "amount_mismatch"),
    ({"content": "chuyen tien an trua"}, "no_reference"),
    ({"content": "NANAZZZZZZ"}, "unknown_reference"),
])
def test_unmatched_payments_never_upgrade(client, free_shop, db, kw, expected):
    inv = invoice(free_shop)
    r = client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv, **kw), headers=SEPAY)
    assert r.status_code == 200 and r.json()["result"] == expected
    db.expire_all()
    s = db.get(Shop, free_shop.id)
    assert (s.reply_credits, s.replies_bought) == (0, 0) and not plan_allows(s, "ads")


def test_outgoing_transfers_are_ignored(client, free_shop, db):
    inv = invoice(free_shop)
    r = client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv, kind="out"), headers=SEPAY)
    assert r.json()["result"] == "ignored_outgoing" and db.query(ShopPaymentEvent).count() == 0


def test_reference_is_found_despite_bank_formatting(client, free_shop, db):
    inv = invoice(free_shop)
    ref = inv["ref_code"]
    messy = f"MBVCB.123.{ref[:4].lower()} {ref[4:].lower()} CK nap tin"
    r = client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv, content=messy), headers=SEPAY).json()
    assert r["result"] == "confirmed"


def test_casso_v1_list_payload_and_idempotency(client, free_shop, db):
    inv = invoice(free_shop, 500_000)
    body = {"error": 0, "data": [
        {"id": 555, "tid": "T1", "description": f"CK {inv['ref_code']}", "amount": 500000, "when": "2026-12-13 10:00:00"},
        {"id": 556, "description": "tien ra", "amount": -50000},
    ]}
    assert client.post("/v1/shop/billing/webhooks/casso", json=body).status_code == 401
    assert client.post("/v1/shop/billing/webhooks/casso", json=body, headers={"secure-token": "bad"}).status_code == 401
    r = client.post("/v1/shop/billing/webhooks/casso", json=body, headers=CASSO)
    assert r.status_code == 200 and r.json()["error"] == 0
    assert [x["result"] for x in r.json()["results"]] == ["confirmed"]
    db.expire_all()
    assert db.get(Shop, free_shop.id).reply_credits == 5000
    again = client.post("/v1/shop/billing/webhooks/casso", json=body, headers=CASSO).json()
    assert again["results"][0]["result"] == "duplicate"


def test_casso_v2_single_object_payload(client, free_shop, db):
    inv = invoice(free_shop)
    body = {"error": 0, "data": {"id": 777, "reference": "FT9", "description": f"{inv['ref_code']}", "amount": 100000}}
    r = client.post("/v1/shop/billing/webhooks/casso", json=body, headers={"Secure-Token": "casso-test-token"})
    assert r.json()["results"][0]["result"] == "confirmed"


def test_same_txn_id_from_different_providers_do_not_collide(client, free_shop, db):
    inv = invoice(free_shop)
    client.post("/v1/shop/billing/webhooks/casso",
                json={"data": [{"id": 1, "description": "no ref", "amount": 5}]}, headers=CASSO)
    r = client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv, txn="1"), headers=SEPAY).json()
    assert r["result"] == "confirmed"


def test_webhooks_fail_closed_when_secrets_unconfigured(client, monkeypatch):
    monkeypatch.delenv("NANA_SEPAY_API_KEY")
    monkeypatch.delenv("NANA_CASSO_SECURE_TOKEN")
    assert client.post("/v1/shop/billing/webhooks/sepay", json={}, headers=SEPAY).status_code == 503
    assert client.post("/v1/shop/billing/webhooks/casso", json={}, headers=CASSO).status_code == 503


def test_manual_admin_confirmation_fallback(client, free_shop, db):
    inv = invoice(free_shop)
    url = f"/v1/shop/admin/invoices/{inv['ref_code']}/confirm"
    assert client.post(url).status_code == 401
    assert client.post(url, headers={"X-Admin-Token": "wrong"}).status_code == 401
    r = client.post(url, headers={"X-Admin-Token": "admin-test-token"})
    assert r.status_code == 200 and r.json()["invoice"]["status"] == "paid" and r.json()["already_paid"] is False
    assert client.post(url, headers={"X-Admin-Token": "admin-test-token"}).json()["already_paid"] is True
    assert client.post("/v1/shop/admin/invoices/NANAXXXXXX/confirm", headers={"X-Admin-Token": "admin-test-token"}).status_code == 404
    db.expire_all()
    assert db.get(Shop, free_shop.id).reply_credits == 1000, "confirming twice adds the messages once"


def test_admin_endpoint_disabled_without_token(client, monkeypatch):
    monkeypatch.delenv("NANA_SHOP_ADMIN_TOKEN")
    assert client.post("/v1/shop/admin/invoices/NANAAAAAAA/confirm", headers={"X-Admin-Token": ""}).status_code == 503


def _spent(db, shop_id, n):
    db.add(ShopUsageMonthly(shop_id=shop_id, period=period_of(datetime.now(timezone.utc)), ai_replies=n))
    db.commit()


def test_free_messages_go_first_then_the_balance_and_never_below_zero(free_shop, db):
    s, now = db.get(Shop, free_shop.id), datetime.now(timezone.utc)
    s.reply_credits = s.replies_bought = 2
    _spent(db, s.id, 299)
    left = []
    for _ in range(4):
        consume(db, s, now)
        db.commit()
        q = quota_status(db, s, now)
        left.append((q["free_remaining"], q["credits"], q["exhausted"]))
    assert left == [(0, 2, False), (0, 1, False), (0, 0, True), (0, 0, True)]


def test_balance_does_not_expire_and_free_messages_return_each_month(free_shop, db):
    s = db.get(Shop, free_shop.id)
    s.reply_credits = s.replies_bought = 500
    _spent(db, s.id, 300)
    assert quota_status(db, s)["remaining"] == 500
    later = quota_status(db, s, datetime.now(timezone.utc) + timedelta(days=400))
    assert (later["used"], later["free_remaining"], later["credits"], later["remaining"]) == (0, 300, 500, 800)


def test_features_stay_open_after_the_balance_is_spent(free_shop, db):
    s = db.get(Shop, free_shop.id)
    s.reply_credits, s.replies_bought = 0, 500
    db.commit()
    assert free_shop.get("").json()["shop"]["effective_plan"] == "topup" and plan_allows(s, "ads")


def test_paying_shop_is_warned_once_when_100_messages_are_left(free_shop, db):
    s, now = db.get(Shop, free_shop.id), datetime.now(timezone.utc)
    s.reply_credits, s.replies_bought = 102, 500
    _spent(db, s.id, 300)
    assert [consume(db, s, now)[1] for _ in range(4)] == [False, True, False, False]


def test_old_monthly_plan_keeps_its_messages_until_it_ends(free_shop, db):
    s = db.get(Shop, free_shop.id)
    s.plan, s.plan_expires_at = "pro", datetime.now(timezone.utc) + timedelta(days=5)
    s.reply_credits = s.replies_bought = 500
    db.commit()
    q = free_shop.get("").json()
    assert q["shop"]["effective_plan"] == "pro" and q["quota"]["remaining"] == 3500
    s.plan_expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    db.commit()
    q = free_shop.get("").json()
    assert q["shop"]["effective_plan"] == "topup" and q["quota"]["remaining"] == 800
    s.reply_credits = s.replies_bought = 0
    db.commit()
    overview = free_shop.get("").json()
    assert overview["shop"]["effective_plan"] == "free" and overview["quota"]["limit"] == 300
    assert free_shop.get("/ads/summary").status_code == 402


def test_invoice_for_an_old_plan_made_before_the_change_is_still_honoured(client, free_shop, db):
    db.add(ShopInvoice(shop_id=free_shop.id, plan="pro", amount=299_000, ref_code="NANAABC234"))
    db.commit()
    body = {"id": "old1", "transferType": "in", "transferAmount": 299_000, "content": "NANAABC234"}
    r = client.post("/v1/shop/billing/webhooks/sepay", json=body, headers=SEPAY).json()
    db.expire_all()
    s = db.get(Shop, free_shop.id)
    assert r["result"] == "confirmed" and s.plan == "pro" and s.plan_expires_at and s.reply_credits == 0


def test_owner_cannot_read_another_shops_invoice(client, free_shop, other_owner, make_shop):
    inv = invoice(free_shop)
    other = make_shop("huyenco", headers=other_owner["headers"])
    assert other.get(f"/billing/invoices/{inv['ref_code']}").status_code == 404


def test_paused_topups_refuse_new_invoices_but_honour_earlier_transfers(client, free_shop, db, monkeypatch):
    inv = invoice(free_shop)
    monkeypatch.delenv("NANA_TOPUP_ENABLED")
    assert client.get("/v1/shop/plans").json()["topup"]["open"] is False
    r = free_shop.post("/billing/invoices", {"plan": "topup", "amount": 50_000})
    assert r.status_code == 503 and r.json()["code"] == "topup_paused"
    r = client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv), headers=SEPAY).json()
    assert r["result"] == "confirmed"
    db.expire_all()
    assert db.get(Shop, free_shop.id).reply_credits == 1000


@pytest.fixture()
def two_shops(client, owner):
    ids = [client.post("/v1/shop/shops", json={"name": n}, headers=owner["headers"]).json()["shop"]["id"]
           for n in ("Shop A", "Shop B")]
    return ids, owner["headers"]


def test_shops_of_one_account_share_the_free_messages(client, two_shops, db):
    (a, b), h = two_shops
    _spent(db, a, 200)
    q = client.get(f"/v1/shop/shops/{b}", headers=h).json()["quota"]
    assert (q["used"], q["free_remaining"], q["remaining"]) == (200, 100, 100), "a second shop adds no free messages"
    _spent(db, b, 100)
    assert quota_status(db, db.get(Shop, a))["exhausted"]


def test_a_topup_from_any_shop_serves_the_whole_account(client, two_shops, db):
    from app.shop.models import ShopConversation

    (a, b), h = two_shops
    _spent(db, a, 300)
    db.add(ShopConversation(shop_id=a, psid="q", status="needs_human", bot_paused=True, handoff_reason="quota_exhausted"))
    db.commit()
    inv = client.post(f"/v1/shop/shops/{b}/billing/invoices", json={"amount": 50_000}, headers=h).json()["invoice"]
    client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv), headers=SEPAY)
    db.expire_all()
    for shop_id in (a, b):
        s = db.get(Shop, shop_id)
        assert quota_status(db, s)["credits"] == 500 and plan_allows(s, "ads")
    assert db.query(ShopConversation).filter_by(psid="q").one().bot_paused is False
    consume(db, db.get(Shop, b), datetime.now(timezone.utc))
    db.commit()
    assert quota_status(db, db.get(Shop, a))["credits"] == 499
    c = client.post("/v1/shop/shops", json={"name": "Shop C"}, headers=h).json()["shop"]
    assert c["effective_plan"] == "topup", "a shop added later has the features too"
    assert len(client.get(f"/v1/shop/shops/{a}/billing/invoices", headers=h).json()["invoices"]) == 1


def test_another_account_never_shares_the_balance(client, two_shops, other_owner, db):
    (a, _), _h = two_shops
    db.get(Shop, a).reply_credits = 500
    db.commit()
    other = client.post("/v1/shop/shops", json={"name": "Khac"}, headers=other_owner["headers"]).json()["shop"]["id"]
    assert quota_status(db, db.get(Shop, other))["remaining"] == 300


def test_an_account_can_open_at_most_twenty_shops(client, owner):
    codes = [client.post("/v1/shop/shops", json={"name": f"S{i}"}, headers=owner["headers"]).status_code for i in range(21)]
    assert codes == [200] * 20 + [409]
