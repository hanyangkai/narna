"""Payments under a crash and under real parallel load. The model of the same rules: specs/formal/ShopPayments.tla.

The parallel tests need PostgreSQL, where row locks exist: set NARNA_TEST_PG_URL (CI does). SQLite runs one writer
at a time and would pass even without the locks.
"""

from __future__ import annotations

import os
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import Organization
from app.shop import billing
from app.shop.models import Shop, ShopInvoice, ShopPaymentEvent
from app.shop.plans import aware
from app.shop.usage import add_prepaid_credit, consume, get_billing
from test_shop_subscriptions import CASSO, casso_payload, free_shop, invoice  # noqa: F401

PG_URL = os.environ.get("NARNA_TEST_PG_URL", "")
NOW = datetime(2026, 12, 30, 3, 0, tzinfo=timezone.utc)
URL = "/v1/shop/billing/webhooks/casso"
ADMIN = {"X-Admin-Token": "admin-test-token"}


def test_a_crash_before_activation_leaves_the_payment_to_be_retried(client, free_shop, db, monkeypatch):  # noqa: F811
    inv = invoice(free_shop)
    real = billing.activate_subscription

    def stop(*_a, **_k):
        raise RuntimeError("server stopped")

    monkeypatch.setattr(billing, "activate_subscription", stop)
    with pytest.raises(RuntimeError):
        client.post(URL, json=casso_payload(inv, txn="crash"), headers=CASSO)
    assert db.query(ShopPaymentEvent).count() == 0

    monkeypatch.setattr(billing, "activate_subscription", real)
    again = client.post(URL, json=casso_payload(inv, txn="crash"), headers=CASSO).json()
    assert again["results"][0]["result"] == "confirmed"
    db.expire_all()
    assert db.get(Shop, free_shop.id).plan == "pro"


def test_paying_the_same_invoice_twice_goes_to_review(client, free_shop, db):  # noqa: F811
    inv = invoice(free_shop)
    client.post(URL, json=casso_payload(inv, txn="p1"), headers=CASSO)
    second = client.post(URL, json=casso_payload(inv, txn="p2"), headers=CASSO).json()["results"][0]
    assert second["result"] == "already_paid" and second["needs_review"] is True


def test_the_bank_feed_after_a_manual_confirm_needs_no_review(client, free_shop, db):  # noqa: F811
    inv = invoice(free_shop)
    client.post(f"/v1/shop/admin/invoices/{inv['ref_code']}/confirm", headers=ADMIN)
    late = client.post(URL, json=casso_payload(inv, txn="late"), headers=CASSO).json()["results"][0]
    assert late["result"] == "already_paid" and late["needs_review"] is False


def test_one_transfer_cannot_be_matched_to_two_invoices(client, free_shop, db):  # noqa: F811
    first = invoice(free_shop)
    client.post(URL, json=casso_payload(first, txn="m1", description="khong ro"), headers=CASSO)
    event = db.query(ShopPaymentEvent).one()
    other = ShopInvoice(shop_id=free_shop.id, ref_code="NARNA9999", plan="pro", amount=first["amount"])
    db.add(other)
    db.commit()
    assert billing.resolve_unmatched(db, event.id, invoice_ref=first["ref_code"])["result"] == "confirmed"
    with pytest.raises(billing.BillingError):
        billing.resolve_unmatched(db, event.id, invoice_ref="NARNA9999")
    db.refresh(other)
    assert other.status != "paid"


@pytest.fixture()
def pg():
    if not PG_URL:
        pytest.skip("needs NARNA_TEST_PG_URL")
    engine = create_engine(PG_URL, pool_size=20)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    make = sessionmaker(bind=engine, autoflush=False)
    with make() as db:
        org = Organization(name="race", plan="free", email="race@example.com")
        db.add(org)
        db.flush()
        shop = Shop(org_id=org.id, name="Race", plan="free")
        db.add(shop)
        db.flush()
        get_billing(db, shop, NOW)
        db.commit()
        make.shop_id = shop.id  # type: ignore[attr-defined]
    yield make
    Base.metadata.drop_all(engine)
    engine.dispose()


def _together(make, jobs) -> None:
    gate, errors = threading.Barrier(len(jobs)), []

    def run(job) -> None:
        with make() as db:
            try:
                shop = db.get(Shop, make.shop_id)
                get_billing(db, shop, NOW)  # both have read the balance before either changes it
                gate.wait(20)
                job(db, shop)
                db.commit()
            except Exception as e:  # noqa: BLE001
                errors.append(e)

    threads = [threading.Thread(target=run, args=(job,)) for job in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert errors == []


def _invoices(make, count: int, **values) -> list[str]:
    with make() as db:
        refs = [f"NARNA{8000 + i}" for i in range(count)]
        db.add_all([ShopInvoice(shop_id=make.shop_id, ref_code=r, amount=100_000, **values) for r in refs])
        db.commit()
    return refs


def _pay(ref: str, txn: str):
    return lambda db, _shop: billing._process(db, "casso", txn, 100_000, [ref], {}, NOW)


def test_credit_bought_and_credit_spent_at_once_both_count(pg):
    with pg() as db:
        shop = db.get(Shop, pg.shop_id)
        row = get_billing(db, shop, NOW)
        row.week_used_micros, row.prepaid_credit_micros = 10**9, 1_000  # the plan is used up: replies burn credit
        db.commit()
    adds = [lambda db, shop: add_prepaid_credit(db, shop, 500)] * 5
    burns = [lambda db, shop: consume(db, shop, NOW, micros=10)] * 5
    _together(pg, adds + burns)
    with pg() as db:
        assert get_billing(db, db.get(Shop, pg.shop_id), NOW).prepaid_credit_micros == 1_000 + 5 * 500 - 5 * 10


def test_two_months_paid_at_once_give_two_months(pg):
    refs = _invoices(pg, 4, plan="pro", period="month")
    _together(pg, [_pay(ref, f"t{i}") for i, ref in enumerate(refs)])
    with pg() as db:
        assert aware(db.get(Shop, pg.shop_id).plan_expires_at) == NOW + timedelta(days=30 * 4)


def test_many_transfers_for_one_invoice_activate_once_and_the_rest_are_reviewed(pg):
    (ref,) = _invoices(pg, 1, plan="pro", period="month")
    _together(pg, [_pay(ref, f"t{i}") for i in range(4)])
    with pg() as db:
        assert aware(db.get(Shop, pg.shop_id).plan_expires_at) == NOW + timedelta(days=30)
        results = sorted((e.result, e.needs_review) for e in db.query(ShopPaymentEvent))
        assert results == [("already_paid", True)] * 3 + [("confirmed", False)]
