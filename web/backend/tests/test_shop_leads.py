"""Phones and emails customers leave in chat: saved to the CRM, tagged, reported once, erased with the customer."""

import json
import logging
from datetime import datetime, timedelta, timezone

import pytest

from conftest import comment_event, fb_post, msg_event

from app.shop import engine
from app.shop.addons import telegram
from app.shop.care import plan
from app.shop.care.models import CareJob
from app.shop.crm import leads
from app.shop.crm.models import CrmCustomer, CrmIdentity, CrmLead
from app.shop.models import Shop, ShopConversation, ShopOrder

PAGE, PAGE_B = "100069381623482", "200069381623482"
PHONE, SAID = "0912345678", "sdt cua em 0912 345 678"
ORDER = "lấy 2 tã quần size XXL, tên Lan, sđt 0912345678, địa chỉ 1 Hà Nội xa lắm"


@pytest.fixture()
def shop(make_shop):
    s = make_shop("bebe")
    s.connect_page(PAGE)
    alerts_on(s)
    return s


def alerts_on(s):
    r = s.put("/addons/telegram", {"enabled": True, "config": {"bot_token": "1:abc", "chat_id": str(s.id)}})
    assert r.status_code == 200, r.text


def say(client, who, text, page=PAGE, mid=None):
    return fb_post(client, msg_event(page, who, text, mid)).json()["results"][0]


def heard(graph, who):
    return [c["text"] for c in graph.of("send_message") if c["psid"] == who]


def alerts(event="lead_captured"):
    return [a for a in telegram.OUTBOX if a["event"] == event]


def customers(shop, **params):
    return shop.get("/crm/customers", params=params).json()["customers"]


# ------------------------------------------------------------------------------- finding
@pytest.mark.parametrize("text, want", [
    (SAID, ["0912345678"]),
    ("SĐT: 0912.345.678 nhé", ["0912345678"]),
    ("+84 912 345 678", ["0912345678"]),
    ("chốt đơn 0912345678", ["0912345678"]),
    ("sdt0912345678", ["0912345678"]),
    ("lấy 10 cái 250.000 0912345678", ["0912345678"]),
    ("0912345678/0987654321", ["0912345678", "0987654321"]),
    ("0912345678 Đ. Nguyễn Trãi", ["0912345678"]),
    ("zalo.me/0912345678", ["0912345678"]),
    ("Mail em Lan.Nt@Gmail.com nhé.", ["lan.nt@gmail.com"]),
    ("0912345678@gmail.com", ["0912345678@gmail.com"]),
    ("sđt 0912345678, email lan@shop.com.vn", ["0912345678", "lan@shop.com.vn"]),
])
def test_finds_contacts(text, want):
    assert [v for _, v in leads.find_contacts(text)] == want


@pytest.mark.parametrize("text", [
    "giá 250.000 hả shop", "840.000.000đ", "84.900.000.000", "giá 0912345678đ", "lấy 2 cái size 40", "mã đơn 0912345678",
    "ma don hang cua em la 0912345678", "DH0912345678", "đơn #0912345678", "mã vận đơn GHN0912345678", "stk 0912345678 MB",
    "https://x.vn/0912345678", "0123456789", "mã số thuế 0312345678", "@lan", "", "12/09/2026 10:30",
])
def test_leaves_other_numbers_alone(text):
    assert leads.find_contacts(text) == []


# ------------------------------------------------------------------------------- saving
def test_phone_is_linked_tagged_and_reported_once(client, shop, db, caplog):
    caplog.set_level(logging.INFO, "nana-shop")
    say(client, "khach-1", SAID)
    # Saved right away, before anyone opens the CRM.
    row = db.query(CrmIdentity).filter(CrmIdentity.kind == "phone").one()
    assert (row.shop_id, row.value) == (shop.id, PHONE)
    c, = customers(shop, segment="lead")
    assert (c["id"], c["phone"], c["tags"], c["orders"]) == (row.customer_id, PHONE, ["Đã để lại SĐT"], 0)
    alert, = alerts()
    conv = db.query(ShopConversation).one()
    assert "KHÁCH ĐỂ LẠI SĐT" in alert["text"] and PHONE in alert["text"] and "Messenger" in alert["text"]
    assert f"#{conv.id}" in alert["text"]
    assert PHONE not in caplog.text and "0912***678" in caplog.text

    say(client, "khach-1", SAID)
    say(client, "khach-1", "số em 0912.345.678 nha")
    assert len(alerts()) == 1 and db.query(CrmLead).count() == 1
    assert customers(shop)[0]["tags"] == ["Đã để lại SĐT"]
    assert db.query(ShopOrder).count() == 0


def test_webhook_sent_twice_reports_once(client, shop, db):
    say(client, "khach-1", SAID, mid="m_same")
    say(client, "khach-1", SAID, mid="m_same")
    assert len(alerts()) == 1 and db.query(CrmLead).count() == 1


def test_prices_and_order_codes_save_nothing(client, shop, db):
    say(client, "khach-1", "cái này 250.000 hả shop")
    say(client, "khach-1", "mã đơn 0912345678 của em")
    assert db.query(CrmLead).count() == 0 and alerts() == [] and customers(shop)[0]["tags"] == []


def test_email(client, shop):
    say(client, "khach-1", "gửi báo giá qua Lan@Gmail.com giúp em")
    c, = customers(shop, q="lan@gmail")
    assert (c["email"], c["phone"], c["tags"]) == ("lan@gmail.com", "", ["Đã để lại email"])
    assert "Email: lan@gmail.com" in alerts()[0]["text"] and "ĐỂ LẠI EMAIL" in alerts()[0]["text"]


def test_phone_and_email_together_ring_once(client, shop):
    say(client, "khach-1", "sđt 0912345678 mail lan@gmail.com")
    assert customers(shop)[0]["tags"] == ["Đã để lại SĐT", "Đã để lại email"]
    assert len(alerts()) == 1 and PHONE in alerts()[0]["text"] and "lan@gmail.com" in alerts()[0]["text"]


def test_keeps_existing_tags_and_a_removed_tag_stays_removed(client, shop):
    say(client, "khach-1", "xin chào")
    cid = customers(shop)[0]["id"]
    shop.patch(f"/crm/customers/{cid}", {"tags": ["Khách quen"]})
    say(client, "khach-1", SAID)
    assert customers(shop)[0]["tags"] == ["Khách quen", "Đã để lại SĐT"]
    shop.patch(f"/crm/customers/{cid}", {"tags": ["Khách quen"]})
    say(client, "khach-1", SAID)
    assert customers(shop)[0]["tags"] == ["Khách quen"]


def test_same_phone_from_two_chats_is_one_customer(client, shop):
    say(client, "khach-1", SAID)
    say(client, "khach-2", SAID)
    c, = customers(shop)
    assert c["phone"] == PHONE and len(alerts()) == 1
    say(client, "khach-2", "mail em lan@gmail.com")  # the second chat now writes to the shared profile
    assert customers(shop)[0]["email"] == "lan@gmail.com"


def test_saved_while_a_person_is_answering(client, shop, db, graph):
    say(client, "khach-1", "xin chào")
    conv = db.query(ShopConversation).one()
    assert shop.patch(f"/conversations/{conv.id}", {"human_takeover": True}).status_code == 200
    before = len(heard(graph, "khach-1"))
    assert say(client, "khach-1", SAID)["status"] == "paused"
    assert len(alerts()) == 1 and len(heard(graph, "khach-1")) == before


def test_shops_own_hotline_is_not_a_lead(client, shop, db):
    profile = f"/pages/{shop.get('/pages').json()['pages'][0]['id']}/profile"
    k = shop.get(profile).json()["knowledge"]
    assert shop.put(profile, {"knowledge": {**k, "hotline": "0912 345 678"}}).status_code == 200
    say(client, "khach-1", "0912345678 là số shop hả")
    assert db.query(CrmLead).count() == 0


def test_playground_and_comments_are_left_out(client, shop, db):
    shop.post("/playground", {"message": SAID})
    fb_post(client, comment_event(PAGE, f"{PAGE}_c1", "nguoi-1", SAID))
    assert db.query(CrmLead).count() == 0 and alerts() == []


def test_a_crm_problem_does_not_cost_the_reply(client, shop, db, graph, monkeypatch, caplog):
    def boom(*a, **k):
        raise RuntimeError(f"failed for {PHONE}")
    monkeypatch.setattr(leads, "_save", boom)
    assert say(client, "khach-1", SAID)["status"] in ("replied", "handoff")
    assert heard(graph, "khach-1") and alerts() == [] and PHONE not in caplog.text


# ------------------------------------------------------------------------------- orders stay as they were
def test_order_message_rings_the_order_alert_only(client, shop, db):
    say(client, "khach-1", ORDER)
    order = db.query(ShopOrder).one()
    assert order.phone == PHONE and len(alerts("new_order")) == 1 and alerts() == []
    c, = customers(shop)
    assert c["tags"] == ["Đã để lại SĐT"] and c["orders"] == 1 and "lead" not in c["segments"]
    assert db.query(CrmLead).count() == 1


def test_lead_becomes_an_order_later(client, shop, db):
    say(client, "khach-1", SAID)
    say(client, "khach-1", "lấy 2 tã quần size XXL, tên Lan, địa chỉ 1 Hà Nội xa lắm")
    assert len(alerts()) == 1 and "lead" not in customers(shop)[0]["segments"]
    assert db.query(CrmCustomer).count() == 1


# ------------------------------------------------------------------------------- the confirmation line
def test_confirm_line_is_off_by_default_and_joins_the_reply(client, shop, graph):
    assert shop.get("/care/settings").json()["settings"]["lead_confirm_reply"] is False
    ask = "bên em có tã quần không, "
    say(client, "khach-1", f"{ask}{SAID}")
    assert len(heard(graph, "khach-1")) == 1 and "đã nhận được" not in heard(graph, "khach-1")[0]

    assert shop.put("/care/settings", {"lead_confirm_reply": True}).json()["settings"]["lead_confirm_reply"] is True
    say(client, "khach-2", f"{ask}sdt 0987654321")
    said, = heard(graph, "khach-2")  # one message, not two
    assert said.endswith("Dạ shop đã nhận được số điện thoại của mình rồi ạ.")
    say(client, "khach-2", f"{ask}sdt 0987654321")
    assert "đã nhận được" not in heard(graph, "khach-2")[1]
    # Saving another part of the settings keeps the switch.
    conf = shop.get("/care/settings").json()["settings"]
    assert shop.put("/care/settings", {"orders": conf["orders"]}).json()["settings"]["lead_confirm_reply"] is True


def test_no_confirm_line_on_handoff(client, shop, graph):
    shop.put("/care/settings", {"lead_confirm_reply": True})
    assert say(client, "khach-1", "cho gặp nhân viên, sdt 0912345678")["status"] == "handoff"
    assert all("đã nhận được" not in t for t in heard(graph, "khach-1")) and len(alerts()) == 1


# ------------------------------------------------------------------------------- never messages anyone
def test_a_lead_never_starts_a_message_sequence(client, shop, db):
    steps = [{"after_minutes": 30, "text": "Chào {ten}"}]
    seq = {"name": "x", "trigger": "tag", "steps": steps, "enabled": True}
    assert shop.post("/care/sequences", {**seq, "tag": "da de lai sdt"}).status_code in (400, 422)
    say(client, "khach-1", "xin chào")
    cid = customers(shop)[0]["id"]
    shop.patch(f"/crm/customers/{cid}", {"tags": ["VIP"]})
    assert shop.post("/care/sequences", {**seq, "tag": "VIP"}).status_code == 200  # from now on: this customer is not in it
    say(client, "khach-1", SAID)
    plan.enroll_due(db, datetime.now(timezone.utc) + timedelta(seconds=5))
    assert db.query(CareJob).count() == 0


# ------------------------------------------------------------------------------- dashboard, erasure, tenants
def test_dashboard_counts_the_selected_range(client, shop, db):
    say(client, "khach-1", SAID)
    say(client, "khach-2", "sdt 0987654321, mail lan@gmail.com")
    k = shop.get("/dashboard").json()["kpis"]
    assert (k["phones_captured"], k["emails_captured"]) == (2, 1)
    db.query(CrmLead).filter(CrmLead.value == PHONE).update({"created_at": datetime.now(timezone.utc) - timedelta(days=40)})
    db.commit()
    assert shop.get("/dashboard").json()["kpis"]["phones_captured"] == 1


@pytest.mark.parametrize("by", ["psid", "profile"])
def test_erasing_a_customer_removes_phone_and_email(client, shop, db, by):
    say(client, "khach-1", "sdt 0912345678 mail lan@gmail.com")
    say(client, "khach-2", "sdt 0987654321")
    cid = next(c["id"] for c in customers(shop) if c["phone"] == PHONE)
    path = "/customers/khach-1" if by == "psid" else f"/crm/customers/{cid}"
    assert client.delete(shop.url(path), headers=shop.h).json()["deleted_conversations"] == 1
    db.expire_all()
    assert [r.value for r in db.query(CrmLead)] == ["0987654321"]
    assert [c["phone"] for c in customers(shop)] == ["0987654321"]
    assert db.query(CrmIdentity).filter(CrmIdentity.kind == "email").count() == 0


def test_two_shops_never_share_a_lead(client, shop, make_shop, other_owner, db):
    other = make_shop("bebe", headers=other_owner["headers"])
    other.connect_page(PAGE_B)
    alerts_on(other)
    say(client, "khach-1", SAID)
    assert customers(other) == [] and [a["chat_id"] for a in alerts()] == [str(shop.id)]
    say(client, "khach-9", SAID, page=PAGE_B)
    assert [a["chat_id"] for a in alerts()] == [str(shop.id), str(other.id)]
    mine, theirs = customers(shop)[0], customers(other)[0]
    assert mine["id"] != theirs["id"] and mine["phone"] == theirs["phone"] == PHONE
    assert client.get(shop.url("/dashboard"), headers=other_owner["headers"]).status_code == 404
    client.delete(shop.url("/customers/khach-1"), headers=shop.h)
    assert customers(shop) == [] and customers(other)[0]["phone"] == PHONE
    assert [r.shop_id for r in db.query(CrmLead)] == [other.id]


@pytest.mark.parametrize("channel, saved", [("instagram", 1), ("zalo", 1), ("tiktok_shop", 0)])
def test_channels(shop, db, channel, saved):
    engine.handle_customer_message(db, db.get(Shop, shop.id), page=None, psid="kh", text=SAID, mid=None,
                                   send=lambda t: None, channel=channel)
    assert db.query(CrmLead).count() == saved


def test_saving_again_reports_nothing(client, shop, db):
    say(client, "khach-1", SAID)
    s = db.get(Shop, shop.id)
    assert leads.save_contacts(db, s, [("phone", PHONE)], channel="messenger", handle="khach-3") == []
    assert json.loads(db.query(CrmCustomer).one().tags_json) == ["Đã để lại SĐT"]
