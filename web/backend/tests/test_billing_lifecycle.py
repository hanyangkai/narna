"""Cancel, keep, renew, billing details, and invoice receipts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


def _account(client, label: str) -> dict[str, str]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['apiKey']}"}


def test_cancel_keeps_plan_until_resume(client):
    headers = _account(client, "billing-cancel")
    free = client.post("/v1/billing/cancel", headers=headers)
    assert free.status_code == 400

    paid = client.post("/v1/billing/mock/set-plan", json={"plan": "cloud"}, headers=headers)
    assert paid.status_code == 200, paid.text
    before = client.get("/v1/billing/status", headers=headers).json()
    assert before["plan"] == "cloud"
    assert before["cancelAtPeriodEnd"] is False

    canceled = client.post("/v1/billing/cancel", headers=headers)
    assert canceled.status_code == 200, canceled.text
    body = canceled.json()
    assert body["plan"] == "cloud"
    assert body["cancelAtPeriodEnd"] is True
    assert body["planExpiresAt"] == before["planExpiresAt"]

    kept = client.post("/v1/billing/resume", headers=headers)
    assert kept.status_code == 200, kept.text
    assert kept.json()["cancelAtPeriodEnd"] is False
    assert kept.json()["plan"] == "cloud"


def test_renew_same_plan_adds_a_period(client):
    headers = _account(client, "billing-renew")
    first = client.post(
        "/v1/billing/crypto/checkout-session",
        json={"plan": "cloud", "asset": "usdc", "network": "base"},
        headers=headers,
    )
    assert first.status_code == 200, first.text
    expires = client.get("/v1/billing/status", headers=headers).json()["planExpiresAt"]
    second = client.post(
        "/v1/billing/crypto/checkout-session",
        json={"plan": "cloud", "asset": "usdc", "network": "base"},
        headers=headers,
    )
    assert second.status_code == 200, second.text
    status = client.get("/v1/billing/status", headers=headers).json()
    assert status["plan"] == "cloud"
    assert status["cancelAtPeriodEnd"] is False
    assert status["lastPaymentAsset"] == "usdc"
    assert status["lastPaymentNetwork"] == "base"
    assert status["lastPaymentTx"] == "0xmock"
    later = datetime.fromisoformat(status["planExpiresAt"])
    earlier = datetime.fromisoformat(expires)
    if later.tzinfo is None:
        later = later.replace(tzinfo=timezone.utc)
    if earlier.tzinfo is None:
        earlier = earlier.replace(tzinfo=timezone.utc)
    assert later - earlier == timedelta(days=30)


def test_billing_profile_and_receipt(client):
    headers = _account(client, "billing-profile")
    saved = client.put(
        "/v1/billing/profile",
        json={
            "billingName": "Cua hang A",
            "billingAddress": "12 Nguyen Hue",
            "billingTaxId": "0312345678",
            "payAsset": "usdt",
            "payNetwork": "base",
        },
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["billingName"] == "Cua hang A"
    assert saved.json()["payAsset"] == "usdt"

    paid = client.post(
        "/v1/billing/crypto/checkout-session",
        json={"plan": "cloud", "asset": "usdt", "network": "base"},
        headers=headers,
    )
    assert paid.status_code == 200, paid.text
    invoice_id = paid.json()["invoiceId"]
    receipt = client.get(f"/v1/billing/crypto/invoices/{invoice_id}/receipt", headers=headers)
    assert receipt.status_code == 200, receipt.text
    assert "Cua hang A" in receipt.text
    assert "0312345678" in receipt.text
    assert invoice_id in receipt.text

    other = _account(client, "billing-profile-other")
    hidden = client.get(f"/v1/billing/crypto/invoices/{invoice_id}/receipt", headers=other)
    assert hidden.status_code == 404
