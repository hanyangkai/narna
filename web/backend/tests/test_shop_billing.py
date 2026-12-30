"""Legacy billing entrypoints still work under the unified subscription invoice system (Casso-first)."""

from datetime import datetime, timezone

import pytest

from app.shop.models import Shop, ShopInvoice, ShopPaymentEvent
from app.shop.plans import plan_allows
from app.shop.usage import quota_status

CASSO = {"secure-token": "casso-test-token"}
SEPAY = {"Authorization": "Apikey sepay-test-key"}


@pytest.fixture()
def free_shop(client, make_shop, db):
    shop = make_shop("bebe")
    shop.set_plan(db, "free")
    return shop


def invoice(shop, plan="pro", period="month"):
    r = shop.post("/billing/invoices", {"plan": plan, "period": period})
    assert r.status_code == 200, r.text
    return r.json()["invoice"]


def test_topup_plan_is_retired(free_shop):
    r = free_shop.post("/billing/invoices", {"plan": "topup", "amount": 50_000})
    assert r.status_code == 400 and r.json()["code"] == "plan_retired"


def test_free_plan_needs_no_payment(free_shop):
    assert free_shop.post("/billing/invoices", {"plan": "free"}).status_code == 400


def test_manual_admin_confirmation(client, free_shop, db):
    inv = invoice(free_shop)
    url = f"/v1/shop/admin/invoices/{inv['ref_code']}/confirm"
    assert client.post(url).status_code == 401
    r = client.post(url, headers={"X-Admin-Token": "admin-test-token"})
    assert r.status_code == 200 and r.json()["invoice"]["status"] == "paid"
    assert client.post(url, headers={"X-Admin-Token": "admin-test-token"}).json()["already_paid"] is True
    db.expire_all()
    assert db.get(Shop, free_shop.id).plan == "pro"


def test_owner_cannot_read_another_shops_invoice(client, free_shop, other_owner, make_shop):
    inv = invoice(free_shop)
    other = make_shop("huyenco", headers=other_owner["headers"])
    assert other.get(f"/billing/invoices/{inv['ref_code']}").status_code == 404


def test_webhooks_fail_closed_when_secrets_unconfigured(client, monkeypatch):
    monkeypatch.delenv("NANA_SEPAY_API_KEY")
    monkeypatch.delenv("NANA_CASSO_SECURE_TOKEN")
    assert client.post("/v1/shop/billing/webhooks/sepay", json={}, headers=SEPAY).status_code == 503
    assert client.post("/v1/shop/billing/webhooks/casso", json={}, headers=CASSO).status_code == 503


def test_casso_still_primary_path(client, free_shop, db):
    inv = invoice(free_shop)
    body = {"error": 0, "data": {"id": 777, "reference": "FT9", "description": inv["ref_code"], "amount": inv["amount"]}}
    r = client.post("/v1/shop/billing/webhooks/casso", json=body, headers={"Secure-Token": "casso-test-token"})
    assert r.json()["results"][0]["result"] == "confirmed"
    assert plan_allows(db.get(Shop, free_shop.id), "ads")


def test_paid_plan_features_open(free_shop, db):
    s = db.get(Shop, free_shop.id)
    s.plan = "pro"
    s.plan_expires_at = datetime.now(timezone.utc).replace(year=2099)
    db.commit()
    assert plan_allows(s, "ads") and plan_allows(s, "posts") and plan_allows(s, "vouchers")
    assert not plan_allows(s, "branded_footer")


def test_quota_status_exposes_session_and_week_bars(free_shop, db):
    q = quota_status(db, db.get(Shop, free_shop.id))
    assert "session" in q and "week" in q
    assert "percent" in q["session"] and "reset_at" in q["week"]
    assert q["exhausted"] is False
