"""USD subscriptions, Claude-style usage windows, Casso VietQR matching, unmatched review."""

from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest

from app.shop.metering import micros_from_trace, to_micros
from app.shop.migrate_subscriptions import run as run_migration
from app.shop.models import Shop, ShopInvoice, ShopOrgBilling, ShopPaymentEvent
from app.shop.plans import (
    FREE_SESSION_MICROS,
    FREE_WEEKLY_MICROS,
    SESSION_HOURS,
    TYPICAL_REPLY_MICROS,
    usd_to_vnd,
)
from app.shop.usage import add_extra_usage, consume, get_billing, quota_status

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


def casso_payload(inv, txn="555", amount=None, description=None):
    return {
        "error": 0,
        "data": [{
            "id": txn,
            "tid": f"T{txn}",
            "description": description if description is not None else f"CK {inv['ref_code']} thanh toan",
            "amount": amount if amount is not None else inv["amount"],
            "when": "2026-12-29 10:00:00",
        }],
    }


def test_plans_catalogue_is_usd_subscriptions(client, db):
    body = client.get("/v1/shop/plans").json()
    keys = [p["key"] for p in body["plans"]]
    assert keys == ["free", "pro", "business"]
    by = {p["key"]: p for p in body["plans"]}
    assert by["free"]["price_usd_month"] == 0 and by["pro"]["price_usd_month"] == 20
    assert by["business"]["price_usd_month"] == 40 and by["pro"]["price_usd_year"] == 200
    assert by["free"]["max_pages"] == 1 and by["business"]["max_pages"] == 3
    assert by["free"]["max_staff"] == 1 and by["pro"]["max_staff"] == 3
    assert by["free"]["features"]["branded_footer"] is True
    assert by["pro"]["features"]["vouchers"] is True and by["free"]["features"]["posts"] is False
    assert by["free"]["usage_mult"] == 1 and by["pro"]["usage_mult"] == 10 and by["business"]["usage_mult"] == 35
    assert by["pro"]["session_hours"] == 5
    assert body["trial_days"] == 7 and body["session_hours"] == 5 and body["yearly_months_charged"] == 10
    assert body["topup"]["retired"] is True
    assert body["fx"]["configured"] is True and body["fx"]["usd_vnd"] >= 1000
    assert body["fx_required"] is False


def test_usd_vnd_invoice_locking(free_shop, db, monkeypatch):
    from app.shop import billing as billing_mod

    billing_mod.set_fx_rate(db, 25_000)
    inv = invoice(free_shop, "pro", "month")
    assert inv["amount_usd_cents"] == 2000
    assert inv["usd_vnd_rate"] == 25_000
    assert inv["amount"] == usd_to_vnd(2000, 25_000) == 500_000
    assert inv["ref_code"].startswith("NARNA") and inv["ref_code"] == f"NARNA{inv['id']}"
    u = urlparse(inv["qr_url"])
    q = parse_qs(u.query)
    assert q["amount"] == [str(inv["amount"])] and q["addInfo"] == [inv["ref_code"]]
    # Changing FX later must not alter an already-locked invoice.
    billing_mod.set_fx_rate(db, 30_000)
    status = free_shop.get(f"/billing/invoices/{inv['ref_code']}").json()["invoice"]
    assert status["amount"] == 500_000 and status["usd_vnd_rate"] == 25_000


def test_casso_webhook_matches_reference_and_activates(client, free_shop, db):
    inv = invoice(free_shop)
    # Messy bank formatting still finds NARNA…
    messy = f"MBVCB.123.{inv['ref_code'][:5].lower()} {inv['ref_code'][5:].lower()} CK"
    r = client.post("/v1/shop/billing/webhooks/casso", json=casso_payload(inv, description=messy), headers=CASSO)
    assert r.status_code == 200 and r.json()["results"][0]["result"] == "confirmed"
    db.expire_all()
    s = db.get(Shop, free_shop.id)
    assert s.plan == "pro" and s.plan_expires_at and s.is_trial is False
    assert free_shop.get(f"/billing/invoices/{inv['ref_code']}").json()["invoice"]["status"] == "paid"


def test_duplicate_casso_webhook_is_idempotent(client, free_shop, db):
    inv = invoice(free_shop)
    body = casso_payload(inv, txn="dup1")
    first = client.post("/v1/shop/billing/webhooks/casso", json=body, headers=CASSO).json()
    again = client.post("/v1/shop/billing/webhooks/casso", json=body, headers=CASSO).json()
    assert first["results"][0]["result"] == "confirmed"
    assert again["results"][0]["result"] == "duplicate"
    assert db.query(ShopPaymentEvent).count() == 1
    assert db.get(Shop, free_shop.id).plan == "pro"


def test_wrong_amount_goes_to_admin_review_never_activates(client, free_shop, db):
    inv = invoice(free_shop)
    r = client.post(
        "/v1/shop/billing/webhooks/casso",
        json=casso_payload(inv, txn="wa1", amount=inv["amount"] - 1000),
        headers=CASSO,
    ).json()
    assert r["results"][0]["result"] == "amount_mismatch"
    assert r["results"][0]["needs_review"] is True
    db.expire_all()
    assert db.get(Shop, free_shop.id).plan == "free"
    unmatched = client.get("/v1/shop/admin/payments/unmatched", headers={"X-Admin-Token": "admin-test-token"}).json()
    assert any(p["txn_id"] == "wa1" and p["needs_review"] for p in unmatched["payments"])


def test_missing_reference_goes_to_admin_review(client, free_shop, db):
    inv = invoice(free_shop)
    r = client.post(
        "/v1/shop/billing/webhooks/casso",
        json=casso_payload(inv, txn="nr1", description="chuyen tien an trua 599000"),
        headers=CASSO,
    ).json()
    assert r["results"][0]["result"] == "no_reference"
    assert db.get(Shop, free_shop.id).plan == "free"
    unmatched = client.get("/v1/shop/admin/payments/unmatched", headers={"X-Admin-Token": "admin-test-token"}).json()
    assert any(p["txn_id"] == "nr1" for p in unmatched["payments"])


def test_backfill_existing_unmatched_casso_into_review_list(client, free_shop, db):
    # Simulate a historical Casso row (e.g. 599k on 2026-12-15) stored before needs_review existed.
    ev = ShopPaymentEvent(
        provider="casso", txn_id="hist-599k", amount=599_000, ref_code="",
        result="no_reference", needs_review=False, raw_json='{"amount":599000}',
    )
    db.add(ev)
    db.commit()
    from app.shop.billing import backfill_unmatched_review_flags

    assert backfill_unmatched_review_flags(db) == 1
    db.commit()
    unmatched = client.get("/v1/shop/admin/payments/unmatched", headers={"X-Admin-Token": "admin-test-token"}).json()
    assert any(p["txn_id"] == "hist-599k" and p["needs_review"] for p in unmatched["payments"])


def test_sepay_optional_still_works_when_configured(client, free_shop, db):
    inv = invoice(free_shop)
    r = client.post(
        "/v1/shop/billing/webhooks/sepay",
        json={
            "id": "s1", "transferType": "in", "transferAmount": inv["amount"],
            "content": inv["ref_code"], "code": None,
        },
        headers=SEPAY,
    )
    assert r.status_code == 200 and r.json()["result"] == "confirmed"
    assert db.get(Shop, free_shop.id).plan == "pro"


def test_session_window_rollover(free_shop, db):
    s = db.get(Shop, free_shop.id)
    now = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)
    # Fill most of the session.
    row = get_billing(db, s, now)
    row.session_started_at = now
    row.session_used_micros = FREE_SESSION_MICROS - TYPICAL_REPLY_MICROS
    db.commit()
    consume(db, s, now, micros=TYPICAL_REPLY_MICROS)
    db.commit()
    assert quota_status(db, s, now)["session"]["exhausted"] is True
    # After 5 hours the session rolls over.
    later = now + timedelta(hours=SESSION_HOURS, minutes=1)
    q = quota_status(db, s, later)
    assert q["session"]["exhausted"] is False and q["session"]["percent"] == 0.0


def test_weekly_reset(free_shop, db):
    from app.shop.usage import week_key_of

    s = db.get(Shop, free_shop.id)
    now = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)  # Tuesday
    row = get_billing(db, s, now)
    row.week_key = week_key_of(now, s)
    row.extra_usage_micros = 50_000
    row.prepaid_credit_micros = 80_000  # converted prepaid — must survive the reset
    row.week_used_micros = FREE_WEEKLY_MICROS
    db.commit()
    assert quota_status(db, s, now)["week"]["exhausted"] is False  # the credits still cover replies
    # Next ISO week clears weekly use and purchased extra only.
    next_week = now + timedelta(days=7)
    q = quota_status(db, s, next_week)
    assert q["week"]["exhausted"] is False
    billing = get_billing(db, s, next_week)
    assert billing.extra_usage_micros == 0
    assert billing.prepaid_credit_micros == 80_000


def test_prepaid_credit_survives_weekly_reset_and_burns_after_plan(free_shop, db):
    from app.shop.usage import add_prepaid_credit, week_key_of

    s = db.get(Shop, free_shop.id)
    now = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)
    add_prepaid_credit(db, s, 3 * TYPICAL_REPLY_MICROS)
    add_extra_usage(db, s, 2 * TYPICAL_REPLY_MICROS)
    row = get_billing(db, s, now)
    row.week_key = week_key_of(now, s)
    row.week_used_micros = FREE_WEEKLY_MICROS  # plan allowance exhausted; next burns credits
    db.commit()
    consume(db, s, now, micros=TYPICAL_REPLY_MICROS)
    db.commit()
    row = get_billing(db, s, now)
    assert row.prepaid_credit_micros == 2 * TYPICAL_REPLY_MICROS  # prepaid before extra
    assert row.extra_usage_micros == 2 * TYPICAL_REPLY_MICROS
    next_week = now + timedelta(days=7)
    row = get_billing(db, s, next_week)
    assert row.prepaid_credit_micros == 2 * TYPICAL_REPLY_MICROS
    assert row.extra_usage_micros == 0


def test_extra_usage_invoice_ignores_client_tampered_amounts(free_shop, db, monkeypatch):
    from app.shop.plans import EXTRA_USAGE_PACKS, extra_usage_pack

    pack = extra_usage_pack("standard")
    r = free_shop.post("/billing/invoices", {
        "plan": "extra",
        "pack": "standard",
        "amount_usd_cents": 1,  # tamper: $0.01
        "extra_micros": 9_999_999,  # tamper: huge units
        "amount": 1,
    })
    assert r.status_code == 200, r.text
    inv = r.json()["invoice"]
    assert inv["amount_usd_cents"] == pack["price_usd_cents"] == EXTRA_USAGE_PACKS["standard"]["price_usd_cents"]
    assert inv["extra_micros"] == pack["micros"]
    assert inv["usd_vnd_rate"] == 25_000
    assert inv["amount"] == usd_to_vnd(pack["price_usd_cents"], 25_000)
    # Unknown pack rejected.
    bad = free_shop.post("/billing/invoices", {"plan": "extra", "pack": "hacked", "amount_usd_cents": 1})
    assert bad.status_code == 400 and bad.json()["code"] == "unknown_pack"


def test_checkout_blocked_when_fx_rate_unset(client, free_shop, db, monkeypatch):
    from app.shop import billing as billing_mod
    from app.shop.models import ShopFxRate

    monkeypatch.delenv("NANA_USD_VND_RATE", raising=False)
    db.query(ShopFxRate).delete()
    db.commit()
    assert billing_mod.get_fx_rate(db) is None
    cat = client.get("/v1/shop/plans").json()
    assert cat["fx_required"] is True and cat["payments_open"] is False
    assert cat["fx"]["usd_vnd"] is None
    r = free_shop.post("/billing/invoices", {"plan": "pro", "period": "month"})
    assert r.status_code == 503 and r.json()["code"] == "fx_unset"


def test_limit_hit_hands_off_to_human_inbox(client, free_shop, db, graph):
    from app.shop.engine import handle_customer_message
    from app.shop.models import ShopConversation, ShopPage
    from app.shop.knowledge import save_knowledge

    s = db.get(Shop, free_shop.id)
    page = ShopPage(shop_id=s.id, page_id="111", name="P", status="connected", token_enc="x")
    db.add(page)
    # Confirmed knowledge so guardrails do not hand off before quota runs.
    save_knowledge(db, s.id, {
        "shop_name": "Test", "business_type": "retail", "products": [{"name": "Áo", "price": 100000}],
        "unconfirmed": False,
    })
    row = get_billing(db, s)
    row.session_started_at = datetime.now(timezone.utc)
    row.session_used_micros = FREE_SESSION_MICROS
    db.commit()

    sent = []
    result = handle_customer_message(
        db, s, page=page, psid="cust1", text="Chao shop", mid="m1",
        send=lambda t: sent.append(t), channel="messenger",
    )
    assert result.status == "quota_exhausted", result
    db.expire_all()
    conv = db.query(ShopConversation).filter_by(psid="cust1").one()
    assert conv.status == "needs_human" and conv.handoff_reason == "quota_exhausted"
    assert sent, "customer must still get a handoff reply — never silently drop"


def test_trial_expiry_downgrades_to_free(free_shop, db):
    from app.shop.plans import apply_trial, downgrade_if_expired

    s = db.get(Shop, free_shop.id)
    apply_trial(s, datetime.now(timezone.utc) - timedelta(days=8))
    db.commit()
    assert downgrade_if_expired(s) is True
    db.commit()
    assert s.plan == "free" and s.plan_expires_at is None
    overview = free_shop.get("").json()
    assert overview["shop"]["effective_plan"] == "free"


def test_prepaid_balance_conversion(db, make_shop, owner):
    shop = make_shop("bebe")
    s = db.get(Shop, shop.id)
    s.plan, s.reply_credits, s.replies_bought = "free", 500, 500
    db.commit()
    summary = run_migration(db)
    db.commit()
    db.expire_all()
    s = db.get(Shop, shop.id)
    billing = get_billing(db, s)
    assert s.reply_credits == 0
    # Converted prepaid lands in the non-expiring bucket — not weekly extra.
    assert billing.prepaid_credit_micros == 500 * TYPICAL_REPLY_MICROS
    assert billing.extra_usage_micros == 0
    assert summary["converted_replies"] >= 500


def test_migration_preserves_active_paid_plan_and_snapshots(db, make_shop, owner):
    from app.shop.migrate_subscriptions import plan_report
    from app.shop.models import ShopSubscriptionMigrationSnapshot
    from app.shop.plans import aware

    shop = make_shop("bebe")
    s = db.get(Shop, shop.id)
    exp = datetime.now(timezone.utc) + timedelta(days=20)
    s.plan, s.plan_expires_at, s.is_trial = "pro_plus", exp, False
    s.reply_credits = 10
    db.commit()
    report = plan_report(db)
    assert any(r["shop_id"] == shop.id and r["to_plan"] == "business" for r in report["shops"])
    summary = run_migration(db)
    db.commit()
    db.expire_all()
    s = db.get(Shop, shop.id)
    assert s.plan == "business"
    assert aware(s.plan_expires_at) is not None
    assert abs((aware(s.plan_expires_at) - exp).total_seconds()) < 2
    assert summary["preserved_paid_shops"] >= 1
    snaps = db.query(ShopSubscriptionMigrationSnapshot).filter_by(shop_id=shop.id).all()
    assert snaps and snaps[0].plan == "pro_plus"


def test_reviewer_shop_id_2_stays_business(db, make_shop, owner, other_owner, client):
    # Create shops until id 2 exists for a dedicated org.
    a = make_shop("bebe")
    b = make_shop("huyenco", headers=other_owner["headers"])
    # Ensure ids are 1 and 2 in fresh DB.
    assert {a.id, b.id} == {1, 2} or b.id == 2 or a.id == 2
    target_id = 2
    target = db.get(Shop, target_id)
    target.plan = "free"
    target.reply_credits = 0
    db.commit()
    run_migration(db)
    db.commit()
    db.expire_all()
    assert db.get(Shop, target_id).plan == "business"


def test_new_org_gets_pro_trial(client, owner, db):
    r = client.post("/v1/shop/shops", json={"name": "Trial Shop"}, headers=owner["headers"])
    assert r.status_code == 200
    shop = r.json()["shop"]
    assert shop["effective_plan"] == "pro" and shop["is_trial"] is True
    assert shop["plan_expires_at"]


def test_metering_uses_token_trace(free_shop, db):
    s = db.get(Shop, free_shop.id)
    now = datetime.now(timezone.utc)
    micros = micros_from_trace({"tokensIn": 1000, "tokensOut": 500, "model": "gemini-2.0-flash"})
    assert micros >= 1
    consume(db, s, now, trace={"tokensIn": 1000, "tokensOut": 500, "model": "gemini-2.0-flash"})
    db.commit()
    assert get_billing(db, s, now).session_used_micros == micros


def test_admin_can_resolve_unmatched_to_invoice(client, free_shop, db):
    inv = invoice(free_shop)
    client.post(
        "/v1/shop/billing/webhooks/casso",
        json=casso_payload(inv, txn="fix1", description="no ref here", amount=inv["amount"]),
        headers=CASSO,
    )
    ev = db.query(ShopPaymentEvent).filter_by(txn_id="fix1").one()
    r = client.post(
        f"/v1/shop/admin/payments/unmatched/{ev.id}/resolve",
        json={"invoice_ref": inv["ref_code"]},
        headers={"X-Admin-Token": "admin-test-token"},
    )
    assert r.status_code == 200 and r.json()["payment"]["result"] == "confirmed"
    assert db.get(Shop, free_shop.id).plan == "pro"


def test_usage_reaches_the_limit_when_costs_do_not_divide_it(free_shop, db):
    """Each reply's cost is recorded even past the limit; otherwise the bar stops short and replies are free forever."""
    s = db.get(Shop, free_shop.id)
    now = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)
    cost = FREE_SESSION_MICROS // 3 + 1
    sent = 0
    while not quota_status(db, s, now)["exhausted"]:
        consume(db, s, now, micros=cost)
        sent += 1
        assert sent < 10
    assert sent == 3


def test_all_prepaid_credit_is_usable_within_one_week(free_shop, db):
    from app.shop.usage import add_prepaid_credit

    s = db.get(Shop, free_shop.id)
    now = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)
    add_prepaid_credit(db, s, 10 * TYPICAL_REPLY_MICROS)
    get_billing(db, s, now).week_used_micros = FREE_WEEKLY_MICROS
    db.commit()
    sent = 0
    while not quota_status(db, s, now)["week"]["exhausted"]:
        consume(db, s, now, micros=TYPICAL_REPLY_MICROS)
        sent += 1
    assert sent == 10 and get_billing(db, s, now).prepaid_credit_micros == 0


def test_second_shop_starts_on_the_account_plan(client, owner, db):
    first = client.post("/v1/shop/shops", json={"name": "A"}, headers=owner["headers"]).json()["shop"]
    s = db.get(Shop, first["id"])
    s.plan, s.plan_expires_at, s.is_trial = "business", datetime.now(timezone.utc) + timedelta(days=9), False
    db.commit()
    second = client.post("/v1/shop/shops", json={"name": "B"}, headers=owner["headers"]).json()["shop"]
    assert second["effective_plan"] == "business" and second["plan_expires_at"][:10] == s.plan_expires_at.date().isoformat()


def test_switching_plans_keeps_the_value_of_paid_days(free_shop, db):
    from app.shop.billing import activate_subscription
    from app.shop.plans import aware

    s = db.get(Shop, free_shop.id)
    now = datetime.now(timezone.utc)
    s.plan, s.plan_expires_at, s.is_trial = "pro", now + timedelta(days=20), False
    activate_subscription(db, s, "business", "month", now)
    assert round((aware(s.plan_expires_at) - now).total_seconds() / 86400) == 40  # 30 days + 20 Pro days at half the price
    s.plan, s.plan_expires_at, s.is_trial = "pro", now + timedelta(days=5), True
    activate_subscription(db, s, "pro", "month", now)
    assert round((aware(s.plan_expires_at) - now).total_seconds() / 86400) == 30  # trial days are not paid days


def test_migration_keeps_paid_plan_without_end_date(db, make_shop, owner):
    shop = make_shop("bebe")
    s = db.get(Shop, shop.id)
    s.plan, s.plan_expires_at, s.is_trial = "pro", None, False
    db.commit()
    run_migration(db)
    db.commit()
    assert s.plan == "pro" and s.plan_expires_at is None


def test_free_plan_cannot_schedule_posts(free_shop, db):
    r = free_shop.post("/posts/1/schedule", {"scheduled_at": "2030-01-01T00:00:00Z"})
    assert r.status_code == 402


def test_quota_notice_for_comments_is_sent_once(free_shop, db):
    from conftest import exhaust_usage

    from app.shop.usage import mark_exhausted_notified

    s = db.get(Shop, free_shop.id)
    exhaust_usage(db, s)
    assert mark_exhausted_notified(db, s) is True and mark_exhausted_notified(db, s) is False


def test_telegram_quota_alerts_read_like_text(free_shop, db):
    from app.shop.addons.telegram import format_alert

    q = quota_status(db, db.get(Shop, free_shop.id))
    for event in ("quota_warning", "quota_exhausted"):
        text = format_alert(event, {"shop_name": "A", **q})
        assert "nếu có" not in text and "+00:00" not in text
