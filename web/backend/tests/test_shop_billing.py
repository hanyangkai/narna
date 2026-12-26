"""Plans, VietQR invoices, SePay + Casso webhooks, idempotency, manual confirmation."""

from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest

from app.shop.models import Shop, ShopPaymentEvent, ShopUsageMonthly
from app.shop.usage import period_of, quota_status

SEPAY = {"Authorization": "Apikey sepay-test-key"}
CASSO = {"secure-token": "casso-test-token"}


@pytest.fixture()
def free_shop(client, make_shop, db):
    shop = make_shop("bebe")
    shop.set_plan(db, "free")
    return shop


def invoice(shop, plan="pro"):
    r = shop.post("/billing/invoices", {"plan": plan})
    assert r.status_code == 200, r.text
    return r.json()["invoice"]


def sepay_payload(inv, txn="9001", amount=None, content=None, kind="in"):
    return {"id": txn, "gateway": "MBBank", "transferType": kind, "transferAmount": amount or inv["amount"],
            "content": content or f"{inv['ref_code']} thanh toan nana", "code": None, "referenceCode": "FT123"}


def test_plans_catalogue_matches_pricing(client):
    plans = {p["key"]: p for p in client.get("/v1/shop/plans").json()["plans"]}
    assert (plans["free"]["price_vnd"], plans["free"]["monthly_replies"], plans["free"]["max_pages"]) == (0, 300, 50)
    assert (plans["pro"]["price_vnd"], plans["pro"]["monthly_replies"]) == (299000, 3000)
    assert (plans["pro_plus"]["price_vnd"], plans["pro_plus"]["monthly_replies"]) == (599000, 8000)
    assert {p["max_pages"] for p in plans.values()} == {50}  # plans differ by AI messages, not Pages
    assert plans["pro"]["features"] == {"ads": True, "addons": True} and plans["free"]["features"]["ads"] is False


def test_invoice_has_unique_reference_and_vietqr_link(free_shop):
    inv = invoice(free_shop)
    assert inv["ref_code"].startswith("NANA") and len(inv["ref_code"]) == 10 and inv["amount"] == 299000
    u = urlparse(inv["qr_url"])
    assert f"{u.scheme}://{u.netloc}{u.path}" == "https://img.vietqr.io/image/970422-0123456789-compact2.png"
    q = parse_qs(u.query)
    assert q == {"amount": ["299000"], "addInfo": [inv["ref_code"]], "accountName": ["CONG TY NANA"]}
    assert inv["status"] == "pending"
    assert invoice(free_shop)["ref_code"] == inv["ref_code"], "re-opening the page reuses the pending invoice"
    assert invoice(free_shop, "pro_plus")["ref_code"] != inv["ref_code"]


def test_invoice_validation_and_missing_bank_config(free_shop, monkeypatch):
    assert free_shop.post("/billing/invoices", {"plan": "free"}).status_code == 400
    monkeypatch.delenv("NANA_VIETQR_ACCOUNT_NO")
    r = free_shop.post("/billing/invoices", {"plan": "pro"})
    assert r.status_code == 503 and r.json()["code"] == "vietqr_not_configured"


def test_sepay_webhook_rejects_bad_or_missing_key(client, free_shop):
    inv = invoice(free_shop)
    assert client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv)).status_code == 401
    assert client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv),
                       headers={"Authorization": "Apikey wrong"}).status_code == 401
    assert free_shop.get(f"/billing/invoices/{inv['ref_code']}").json()["invoice"]["status"] == "pending"


def test_sepay_payment_upgrades_plan_instantly_and_refreshes_quota(client, free_shop, db):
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
    assert status["shop"]["plan"] == "pro" and status["shop"]["effective_plan"] == "pro"
    db.expire_all()
    s = db.get(Shop, free_shop.id)
    q = quota_status(db, s)
    assert q["limit"] == 3000 and q["remaining"] == 2700 and not q["exhausted"]
    usage = db.query(ShopUsageMonthly).one()
    assert usage.warned_80 is False and usage.exhausted_notified is False
    exp = s.plan_expires_at.replace(tzinfo=timezone.utc)
    assert timedelta(days=29) < exp - datetime.now(timezone.utc) <= timedelta(days=30)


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
    first_exp = s.plan_expires_at
    client.post("/v1/shop/billing/webhooks/sepay", json=p, headers=SEPAY)
    db.expire_all()
    assert db.get(Shop, free_shop.id).plan_expires_at == first_exp, "retries must not extend the subscription"
    assert db.query(ShopPaymentEvent).count() == 1


def test_second_transaction_for_same_invoice_is_not_double_applied(client, free_shop, db):
    inv = invoice(free_shop)
    client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv, txn="1"), headers=SEPAY)
    db.expire_all()
    exp = db.get(Shop, free_shop.id).plan_expires_at
    r = client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv, txn="2"), headers=SEPAY).json()
    assert r["result"] == "already_paid"
    db.expire_all()
    assert db.get(Shop, free_shop.id).plan_expires_at == exp


@pytest.mark.parametrize("kw,expected", [
    ({"amount": 100000}, "amount_mismatch"),
    ({"amount": 400000}, "amount_mismatch"),
    ({"content": "chuyen tien an trua"}, "no_reference"),
    ({"content": "NANAZZZZZZ"}, "unknown_reference"),
])
def test_unmatched_payments_never_upgrade(client, free_shop, db, kw, expected):
    inv = invoice(free_shop)
    r = client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv, **kw), headers=SEPAY)
    assert r.status_code == 200 and r.json()["result"] == expected
    db.expire_all()
    assert db.get(Shop, free_shop.id).plan == "free"


def test_outgoing_transfers_are_ignored(client, free_shop, db):
    inv = invoice(free_shop)
    r = client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv, kind="out"), headers=SEPAY)
    assert r.json()["result"] == "ignored_outgoing" and db.query(ShopPaymentEvent).count() == 0


def test_reference_is_found_despite_bank_formatting(client, free_shop, db):
    inv = invoice(free_shop)
    ref = inv["ref_code"]
    messy = f"MBVCB.123.{ref[:4].lower()} {ref[4:].lower()} CK pro"
    r = client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv, content=messy), headers=SEPAY).json()
    assert r["result"] == "confirmed"


def test_casso_v1_list_payload_and_idempotency(client, free_shop, db):
    inv = invoice(free_shop, "pro_plus")
    body = {"error": 0, "data": [
        {"id": 555, "tid": "T1", "description": f"CK {inv['ref_code']}", "amount": 599000, "when": "2026-12-13 10:00:00"},
        {"id": 556, "description": "tien ra", "amount": -50000},
    ]}
    assert client.post("/v1/shop/billing/webhooks/casso", json=body).status_code == 401
    assert client.post("/v1/shop/billing/webhooks/casso", json=body, headers={"secure-token": "bad"}).status_code == 401
    r = client.post("/v1/shop/billing/webhooks/casso", json=body, headers=CASSO)
    assert r.status_code == 200 and r.json()["error"] == 0
    assert [x["result"] for x in r.json()["results"]] == ["confirmed"]
    db.expire_all()
    assert db.get(Shop, free_shop.id).plan == "pro_plus"
    again = client.post("/v1/shop/billing/webhooks/casso", json=body, headers=CASSO).json()
    assert again["results"][0]["result"] == "duplicate"


def test_casso_v2_single_object_payload(client, free_shop, db):
    inv = invoice(free_shop)
    body = {"error": 0, "data": {"id": 777, "reference": "FT9", "description": f"{inv['ref_code']}", "amount": 299000}}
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
    assert db.get(Shop, free_shop.id).plan == "pro"


def test_admin_endpoint_disabled_without_token(client, monkeypatch):
    monkeypatch.delenv("NANA_SHOP_ADMIN_TOKEN")
    assert client.post("/v1/shop/admin/invoices/NANAAAAAAA/confirm", headers={"X-Admin-Token": ""}).status_code == 503


def test_renewal_extends_from_current_expiry_and_expiry_downgrades(client, free_shop, db):
    inv = invoice(free_shop)
    client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv, txn="a"), headers=SEPAY)
    db.expire_all()
    first = db.get(Shop, free_shop.id).plan_expires_at.replace(tzinfo=timezone.utc)
    inv2 = invoice(free_shop)
    assert inv2["ref_code"] != inv["ref_code"]
    client.post("/v1/shop/billing/webhooks/sepay", json=sepay_payload(inv2, txn="b"), headers=SEPAY)
    db.expire_all()
    s = db.get(Shop, free_shop.id)
    assert s.plan_expires_at.replace(tzinfo=timezone.utc) == first + timedelta(days=30)
    s.plan_expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    db.commit()
    overview = free_shop.get("").json()
    assert overview["shop"]["effective_plan"] == "free" and overview["quota"]["limit"] == 300
    assert free_shop.get("/ads/summary").status_code == 402


def test_owner_cannot_read_another_shops_invoice(client, free_shop, other_owner, make_shop):
    inv = invoice(free_shop)
    other = make_shop("huyenco", headers=other_owner["headers"])
    assert other.get(f"/billing/invoices/{inv['ref_code']}").status_code == 404
