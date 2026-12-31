"""What came in, what went out, who may see the totals, and that nothing is written twice."""

from __future__ import annotations

import io

import pytest
from test_customer_quotes import _make, _signup, _step

from app import cash_book as book
from app.customer_quotes import today
from app.tenants import tenant_workspace
from uap.social_outbox import write_request

MONTH = today().isoformat()[:7]


@pytest.fixture
def boss(client):
    return _signup(client, "book-boss@example.com")


@pytest.fixture
def staff(client, boss):
    headers = _signup(client, "book-staff@example.com")
    token = client.post("/v1/agent/members/invites", json={"role": "member"}, headers=boss).json()["invite"]["token"]
    assert client.post("/v1/agent/members/join", json={"token": token}, headers=headers).status_code == 200
    return headers


def _add(client, headers, kind="out", amount="500.000", category="utilities", **more):
    return client.post("/v1/cash-book", json={"kind": kind, "amount": amount, "category": category, **more}, headers=headers)


def _read(client, headers, month=MONTH):
    out = client.get(f"/v1/cash-book?month={month}", headers=headers)
    assert out.status_code == 200, out.text
    return out.json()


def test_the_month_adds_up_and_owner_money_is_kept_apart(client, boss):
    for kind, amount, category in (("in", 2_000_000, "sales"), ("in", 5_000_000, "owner_in"), ("out", "500.000", "utilities"), ("out", 300_000, "owner_out")):
        assert _add(client, boss, kind, amount, category).status_code == 200
    total = _read(client, boss)["summary"]
    assert (total["in"], total["out"], total["left"]) == (7_000_000, 800_000, 6_200_000)
    assert (total["businessIn"], total["businessOut"]) == (2_000_000, 500_000)
    assert _read(client, boss, book.before(MONTH))["summary"]["count"] == 0


def test_the_same_press_twice_is_written_once(client, boss):
    first, second = (_add(client, boss, requestId="press-1").json()["entry"]["id"] for _ in range(2))
    assert first == second and _read(client, boss)["total"] == 1


@pytest.mark.parametrize("bad", [
    {"kind": "maybe"}, {"amount": "0"}, {"amount": "-5"}, {"amount": "nhiều"}, {"category": "sales"}, {"date": "2999-01-01"}, {"date": "hôm qua"},
])
def test_what_cannot_be_true_is_refused(client, boss, bad):
    out = client.post("/v1/cash-book", json={"kind": "out", "amount": 1000, "category": "rent", **bad}, headers=boss)
    assert out.status_code == 400 and out.json()["detail"]
    assert _read(client, boss)["total"] == 0


def test_a_payment_on_a_quote_is_in_the_book_and_leaves_with_it(client, boss):
    quote = _make(client, boss)
    _step(client, boss, quote, "approve")
    assert _step(client, boss, quote, "paid", amount=200_000).status_code == 200
    assert _step(client, boss, quote, "paid").status_code == 200
    assert _step(client, boss, quote, "paid").status_code == 400
    data = _read(client, boss)
    assert data["summary"]["in"] == 700_000 and [row["amount"] for row in data["entries"]] == [500_000, 200_000]
    assert client.delete(f"/v1/cash-book/{data['entries'][0]['id']}", headers=boss).status_code == 400
    assert _step(client, boss, quote, "unpaid").status_code == 200
    assert _read(client, boss)["summary"]["in"] == 0


def test_staff_write_and_see_their_own_but_never_the_totals(client, boss, staff):
    secret = _add(client, boss, amount=9_000_000, category="payroll").json()["entry"]["id"]
    own = _add(client, staff, amount=50_000, category="goods").json()["entry"]["id"]
    seen = _read(client, staff)
    assert seen["summary"] is None and [row["id"] for row in seen["entries"]] == [own]
    assert client.get("/v1/cash-book/export", headers=staff).status_code == 403
    assert client.delete(f"/v1/cash-book/{secret}", headers=staff).status_code == 404
    assert _read(client, boss)["total"] == 2
    assert client.delete(f"/v1/cash-book/{own}", headers=staff).status_code == 200
    assert _read(client, boss)["total"] == 1


def test_another_business_sees_nothing(client, boss):
    entry = _add(client, boss).json()["entry"]["id"]
    other = _signup(client, "book-other@example.com")
    assert _read(client, other)["total"] == 0
    assert client.delete(f"/v1/cash-book/{entry}", headers=other).status_code == 404
    assert client.get("/v1/cash-book").status_code == 401


def test_the_file_holds_the_month_and_a_note_is_never_a_formula(client, boss):
    from openpyxl import load_workbook

    _add(client, boss, "in", 2_000_000, "sales")
    _add(client, boss, note='=HYPERLINK("http://x")')
    out = client.get(f"/v1/cash-book/export?month={MONTH}", headers=boss)
    page = load_workbook(io.BytesIO(out.content)).active
    note = next(cell for row in page.iter_rows() for cell in row if str(cell.value).startswith("=HYPERLINK"))
    assert note.data_type == "s"
    assert [page.cell(4, 2).value, page.cell(4, 3).value, page.cell(5, 2).value] == ["=SUM(B2:B3)", "=SUM(C2:C3)", "=B4-C4"]


def test_the_chat_writes_for_the_person_and_hides_totals_from_staff(client, boss, staff):
    org = client.get("/v1/auth/me", headers=boss).json()["orgId"]
    ws = tenant_workspace(org)
    _read(client, boss)
    _read(client, staff)
    from uap.org_members import MemberStore

    people = {row["role"]: row["principal"] for row in MemberStore(ws).list_members()}
    said = {"kind": "out", "amount": 500000, "category": "utilities", "note": "Tiền điện"}
    first = write_request(ws, "cash_entry_add", {**said, "principal": people["member"]})
    assert first["ok"] and first["sameAmountSameDay"] == 0
    assert write_request(ws, "cash_entry_add", {**said, "principal": people["owner"]})["sameAmountSameDay"] == 1
    assert write_request(ws, "cash_book_read", {"principal": people["owner"]})["thisMonth"]["moneyOut"] == "1.000.000đ"
    for who in (people["member"], "", "owner:999999"):
        refused = write_request(ws, "cash_book_read", {"principal": who})
        assert not refused["ok"] and "thisMonth" not in refused
    assert not write_request(ws, "cash_entry_add", {**said, "principal": ""})["ok"]
    assert _read(client, boss)["total"] == 2


def test_the_chat_knows_the_book_and_only_for_those_who_may_see_it(client, boss, staff, db):
    """Seen live on 2026-12-31: with 0 shop orders the chat said 0 income while the book held 2.8 million."""
    from app.business_context import ask_files_for_org
    from app.models import Organization

    _add(client, boss, "in", 2_800_000, "sales")
    org = db.query(Organization).filter(Organization.email == "book-boss@example.com").one()
    other = db.query(Organization).filter(Organization.email == "book-staff@example.com").one()

    def told(principal):
        return [row["text"] for row in ask_files_for_org(db, org.id, None, principal=principal) if row["name"].startswith("cash-book")]

    assert "2.800.000" in told(f"owner:{org.id}")[0]
    assert told(f"owner:{other.id}") == [] and told(None) == []


def test_the_first_screen_has_todays_money_and_debts_but_staff_do_not_see_the_totals(client, boss, staff):
    _add(client, boss, "in", 2_500_000, "sales")
    _add(client, boss, "out", 400_000)
    quote = _make(client, boss)
    _step(client, boss, quote, "approve")
    _step(client, boss, quote, "sent")
    seen = client.get("/v1/business-today", headers=boss).json()
    assert seen["money"] == {"in": 2_500_000, "out": 400_000, "monthLeft": 2_100_000, "monthCount": 2}
    assert seen["owed"] == quote["total"] and seen["overdue"] == 0
    assert client.get("/v1/business-today", headers=staff).json()["money"] is None
