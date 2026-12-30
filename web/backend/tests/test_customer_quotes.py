"""Quote, approve, send, pay, and remind. Money goes to the business's own bank account."""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

import pytest

from app import customer_quotes as rules
from app.customer_quote_models import CustomerQuote, DebtReminder
from uap.vietqr import payload

BANK = {"seller": "Tiệm Bánh Ánh Dương", "bank": "970436", "accountNo": "0123 456 789", "accountName": "NGUYEN THI UOC"}
CAKE = {"customer": "Chị Lan", "phone": "0901234567", "items": [{"name": "Bánh kem", "quantity": 2, "unitPrice": "350.000"}]}


def _signup(client, email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {client.post('/v1/auth/signup', json={'email': email, 'password': 'password12'}).json()['apiKey']}"}


@pytest.fixture
def boss(client):
    return _signup(client, "quote-boss@example.com")


@pytest.fixture
def staff(client, boss):
    headers = _signup(client, "quote-staff@example.com")
    token = client.post("/v1/agent/members/invites", json={"role": "member"}, headers=boss).json()["invite"]["token"]
    assert client.post("/v1/agent/members/join", json={"token": token}, headers=headers).status_code == 200
    return headers


def _make(client, headers, **more):
    out = client.post("/v1/customer-quotes", json={**CAKE, **more}, headers=headers)
    assert out.status_code == 200, out.text
    return out.json()["quote"]


def _step(client, headers, quote, step, **body):
    return client.post(f"/v1/customer-quotes/{quote['id']}/{step}", json=body, headers=headers)


def test_the_code_matches_a_known_vietqr_text():
    # Made with the npm package vietnam-qr-pay 1.6.1 from the same bank, account, amount and content.
    known = "00020101021238540010A00000072701240006970436011001234567890208QRIBFTTA5303704540712500005802VN62100806BG00016304FCA7"
    assert payload("970436", "0123456789", 1250000, "BG0001") == known
    for bad in (("000000", "0123456789", 1), ("970436", "", 1), ("970436", "0123456789", 0)):
        with pytest.raises(ValueError):
            payload(*bad, "BG0001")


def test_from_draft_to_paid(client, boss):
    assert client.put("/v1/receivables/account", json=BANK, headers=boss).status_code == 200
    quote = _make(client, boss, vatPercent="8", discount=100000)
    assert (quote["code"], quote["total"], quote["status"]) == ("BG0001", 648000, "draft")
    public = f"/v1/public/customer-quotes/{quote['id']}"
    assert client.get(public).status_code == 404
    assert _step(client, boss, quote, "sent").status_code == 400
    assert _step(client, boss, quote, "approve").status_code == 200
    seen = client.get(public).json()
    assert seen["qr"] == payload("970436", "0123456789", 648000, "BG0001")
    assert "phone" not in seen and "email" not in seen
    assert _step(client, boss, quote, "sent").json()["quote"]["status"] == "sent"
    assert client.patch(f"/v1/customer-quotes/{quote['id']}", json={"discount": 0}, headers=boss).status_code == 400
    part = _step(client, boss, quote, "paid", amount="148.000").json()["quote"]
    assert (part["status"], part["owed"]) == ("sent", 500000)
    assert client.get(public).json()["qr"] == payload("970436", "0123456789", 500000, "BG0001")
    assert _step(client, boss, quote, "paid", amount=600000).status_code == 400
    assert _step(client, boss, quote, "paid").json()["quote"]["status"] == "paid"
    assert client.get(public).json()["qr"] is None
    assert client.get("/v1/receivables", headers=boss).json()["owed"] == 0


def test_the_pdf_holds_the_quote(client, boss):
    from pypdf import PdfReader

    client.put("/v1/receivables/account", json=BANK, headers=boss)
    quote = _make(client, boss, note="Giao trước 9 giờ sáng")
    _step(client, boss, quote, "approve")
    got = client.get(f"/v1/public/customer-quotes/{quote['id']}/pdf")
    assert got.headers["content-type"] == "application/pdf"
    pages = PdfReader(io.BytesIO(got.content)).pages
    words = " ".join(page.extract_text() for page in pages)
    for part in ("Tiệm Bánh Ánh Dương", "Chị Lan", "Bánh kem", "700.000đ", "Giao trước 9 giờ sáng", "0123456789", "BG0001"):
        assert part in words
    assert sum(len(page.images) for page in pages) == 1


def test_only_the_owner_approves_and_sets_the_bank(client, boss, staff):
    quote = _make(client, staff)
    assert _step(client, staff, quote, "approve").status_code == 403
    assert client.put("/v1/receivables/account", json=BANK, headers=staff).status_code == 403
    assert _step(client, boss, quote, "approve").status_code == 200
    assert client.patch(f"/v1/customer-quotes/{quote['id']}", json={"discount": 1000}, headers=staff).json()["quote"]["status"] == "draft"
    outsider = _signup(client, "quote-other@example.com")
    assert _step(client, outsider, quote, "approve").status_code == 404
    assert client.get("/v1/receivables").status_code == 401


def test_bad_input_says_what_to_fix(client, boss):
    for body in (
        {"items": []}, {"customer": ""}, {"items": [{"name": "A", "quantity": 0}]}, {"vatPercent": 120}, {"dueOn": "mai"}, {"email": "x"},
        {"items": [{"name": "A", "unitPrice": -5}]},
    ):
        out = client.post("/v1/customer-quotes", json={**CAKE, **body}, headers=boss)
        assert out.status_code == 400 and isinstance(out.json()["detail"], str), body
    assert client.put("/v1/receivables/account", json={**BANK, "bank": "123456"}, headers=boss).status_code == 400
    quote = _make(client, boss, items=[{"name": "Bánh lạ", "quantity": 1}])
    assert quote["missingPrice"] is True
    assert _step(client, boss, quote, "approve").status_code == 400


def test_reminders_wait_for_the_owner(client, boss, staff, db):
    late = (rules.today() - timedelta(days=12)).isoformat()
    quote = _make(client, boss, dueOn=late)
    assert client.post("/v1/debt-reminders", headers=boss).json()["made"] == 0  # not sent to the customer yet
    _step(client, boss, quote, "approve")
    _step(client, boss, quote, "sent")
    assert client.post("/v1/debt-reminders", headers=staff).json()["made"] == 1
    assert client.post("/v1/debt-reminders", headers=staff).json()["made"] == 0
    reminder = client.get("/v1/receivables", headers=staff).json()["reminders"][0]
    assert reminder["days"] == 12 and "700.000đ" in reminder["text"] and quote["url"] in reminder["text"]
    path = f"/v1/debt-reminders/{reminder['id']}"
    assert client.post(f"{path}/sent", headers=staff).status_code == 400
    assert client.post(f"{path}/approve", headers=staff).status_code == 403
    assert client.post(f"{path}/approve", json={"text": "Chào chị Lan"}, headers=boss).json()["reminder"]["text"] == "Chào chị Lan"
    assert client.post(f"{path}/sent", headers=staff).status_code == 200
    assert client.post("/v1/debt-reminders", headers=boss).json()["made"] == 0
    row = db.get(DebtReminder, reminder["id"])
    later = datetime.now(timezone.utc) + timedelta(days=20)
    made = rules.draft_reminders(db, row.org_id, now=later)
    assert [item.days for item in made] == [32]
    _step(client, boss, quote, "paid")
    again = client.get("/v1/receivables", headers=boss).json()["reminders"][0]
    assert client.post(f"/v1/debt-reminders/{again['id']}/approve", headers=boss).status_code == 400


def test_the_chat_only_drafts_and_reads(client, boss, db):
    made = _make(client, boss)
    org_id = db.get(CustomerQuote, made["id"]).org_id
    out = rules.run_tool(db, org_id, "customer_quote_draft", {"customer": "Anh Tú", "items": '[{"name": "Cốc sứ", "quantity": 3, "unitPrice": 50000}, {"name": "Ly"}]', "due_on": "2027-01-15"})
    assert (out["code"], out["total"], out["status"], out["missingPrice"]) == ("BG0002", "150.000đ", "draft", ["Ly"])
    assert rules.run_tool(db, org_id, "customer_quote_draft", {"customer": "Anh Tú", "items": "x"})["ok"] is False
    listed = rules.run_tool(db, org_id, "customer_quote_list", {"filter": "unpaid"})
    assert listed["count"] == 0
    from app.tenants import tenant_workspace
    from uap.agent_tools import AgentToolbelt

    seen = AgentToolbelt(workspace=tenant_workspace(org_id)).call("customer_quote_list", {"filter": "all"})
    assert seen["ok"] and seen["count"] == 2
