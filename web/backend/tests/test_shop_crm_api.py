"""CRM + dashboard over HTTP: identity merge, segments, notes/reminders, timeline, exports, privacy, mock data."""

import csv
import io
import json
from datetime import datetime, timedelta, timezone

import pytest
from conftest import APP_SECRET, fb_post, msg_event
from test_shop_security_and_units import BEBE_PAGE, _signed_request

from app.shop.crm.models import CrmCustomer, CrmIdentity, CrmNote, CrmOrderExt, CrmReminder
from app.shop.models import Shop, ShopConversation, ShopMessage, ShopOrder

NOW = datetime.now(timezone.utc)


def mk_order(db, shop_id, phone, total=500_000, days_ago=1, status="completed", source="messenger", conv=None,
             name="Khách thử", items=None):
    o = ShopOrder(shop_id=shop_id, conversation_id=conv.id if conv else None, customer_name=name, phone=phone,
                  address="1 Đường Test", items_json=json.dumps(items or [{"name": "Trà", "qty": 1, "unit_price": total}]),
                  total_amount=total, status=status, source=source, created_at=NOW - timedelta(days=days_ago),
                  updated_at=NOW - timedelta(days=days_ago))
    db.add(o)
    db.commit()
    return o


def mk_conv(db, shop_id, psid, channel="messenger", name="Khách A", days_ago=1):
    c = ShopConversation(shop_id=shop_id, psid=psid, channel=channel, customer_name=name,
                         created_at=NOW - timedelta(days=days_ago), last_message_at=NOW - timedelta(days=days_ago))
    db.add(c)
    db.commit()
    return c


def sdel(shop, path):
    return shop.c.delete(shop.url(path), headers=shop.h)


def customers(shop, **params):
    r = shop.get("/crm/customers", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_same_phone_on_two_channels_becomes_one_profile(client, make_shop, db):
    shop = make_shop("bebe")
    c1 = mk_conv(db, shop.id, "fb-1", "messenger", "Lan FB")
    c2 = mk_conv(db, shop.id, "ig-1", "instagram", "lan.ig")
    mk_order(db, shop.id, "0912 345 678", conv=c1, name="Lan")
    mk_order(db, shop.id, "+84912345678", conv=c2, name="Lan", days_ago=3)
    data = customers(shop)
    assert data["total"] == 1
    c = data["customers"][0]
    assert c["phone"] == "0912345678" and c["channels"] == ["instagram", "messenger"]
    assert c["orders"] == 2 and c["ltv"] == 1_000_000 and "returning" in c["segments"]
    assert customers(shop)["total"] == 1  # sync is idempotent
    assert db.query(CrmIdentity).filter_by(kind="handle").count() == 2


def test_playground_traffic_never_creates_customers_or_metrics(client, make_shop, db):
    shop = make_shop("bebe")
    r = shop.post("/playground", {"message": "lấy 1 tã quần size XXL, tên Lan, sđt 0912345678, địa chỉ 12 Nguyễn Huệ Quận 1"})
    assert r.status_code == 200
    assert customers(shop)["total"] == 0
    d = shop.get("/dashboard").json()
    assert d["kpis"]["orders"] == 0 and d["is_empty"] is True


def test_manual_merge_moves_everything_and_blocks_bad_input(client, make_shop, other_owner, db):
    shop = make_shop("bebe")
    mk_conv(db, shop.id, "zl-1", "zalo_oa", "Mai Zalo")
    c2 = mk_conv(db, shop.id, "fb-2", "messenger", "Mai FB")
    mk_order(db, shop.id, "0988000111", conv=c2)
    people = customers(shop)["customers"]
    assert len(people) == 2
    by_name = {p["display_name"]: p["id"] for p in people}
    a, b = by_name["Mai FB"] if "Mai FB" in by_name else by_name["Khách thử"], by_name["Mai Zalo"]
    shop.post(f"/crm/customers/{b}/notes", {"text": "Thích màu hồng"})
    shop.patch(f"/crm/customers/{b}", {"tags": ["Zalo"]})
    shop.patch(f"/crm/customers/{a}", {"tags": ["VIP tay"]})
    assert shop.post(f"/crm/customers/{a}/merge", {"source_id": a}).status_code == 422
    assert shop.post(f"/crm/customers/{a}/merge", {"source_id": 99999}).status_code == 404
    r = shop.post(f"/crm/customers/{a}/merge", {"source_id": b})
    assert r.status_code == 200, r.text
    c = r.json()["customer"]
    assert c["id"] == a and sorted(c["tags"]) == ["VIP tay", "Zalo"] and len(c["notes"]) == 1
    assert {i["kind"] for i in c["identities"]} == {"phone", "handle"} and len(c["identities"]) == 3
    assert c["merged_from"] == [b]
    assert customers(shop)["total"] == 1
    assert shop.get(f"/crm/customers/{b}").status_code == 404


def test_other_tenants_cannot_read_or_touch_crm(client, make_shop, other_owner, db):
    shop = make_shop("bebe")
    mk_order(db, shop.id, "0901112223")
    cid = customers(shop)["customers"][0]["id"]
    h = other_owner["headers"]
    base = f"/v1/shop/shops/{shop.id}"
    for path in ("/dashboard", "/crm/customers", f"/crm/customers/{cid}", f"/crm/customers/{cid}/timeline",
                 "/crm/export/customers.csv", "/crm/export/orders.csv", "/crm/reminders"):
        assert client.get(base + path, headers=h).status_code == 404, path
    assert client.post(base + f"/crm/customers/{cid}/notes", json={"text": "x"}, headers=h).status_code == 404
    assert client.delete(base + f"/crm/customers/{cid}", headers=h).status_code == 404
    assert client.get(base + "/dashboard").status_code in (401, 403)


def test_segments_vip_unpaid_inactive_new_and_filters(client, make_shop, db):
    shop = make_shop("bebe")
    mk_order(db, shop.id, "0900000001", 3_000_000, days_ago=60, name="Vip Cũ")
    mk_order(db, shop.id, "0900000001", 3_000_000, days_ago=50, name="Vip Cũ")
    mk_order(db, shop.id, "0900000002", 200_000, days_ago=1, name="Mới")
    unpaid = mk_order(db, shop.id, "0900000003", 400_000, days_ago=4, name="Nợ")
    mk_conv(db, shop.id, "lead-1", name="Người xem")
    assert shop.patch(f"/crm/orders/{unpaid.id}", {"payment_status": "unpaid"}).status_code == 200
    seg = lambda s, **kw: sorted(c["display_name"] for c in customers(shop, segment=s, **kw)["customers"])  # noqa: E731
    assert seg("vip") == ["Vip Cũ"]
    assert seg("returning") == ["Vip Cũ"]
    assert seg("new") == ["Mới", "Người xem", "Nợ"]  # a brand-new lead is new too
    assert seg("unpaid") == ["Nợ"]
    assert seg("inactive") == ["Vip Cũ"]
    assert seg("inactive", inactive_days=200) == []
    assert seg("lead") == ["Người xem"]
    assert seg("vip", vip_min=100_000) == ["Mới", "Nợ", "Vip Cũ"]
    counts = customers(shop)["segment_counts"]
    assert counts["vip"] == 1 and counts["unpaid"] == 1 and counts["lead"] == 1
    assert customers(shop, q="nợ")["total"] == 1 and customers(shop, q="0900000002")["total"] == 1
    assert customers(shop, sort="name")["customers"][0]["display_name"] == "Mới"
    assert customers(shop, limit=2, offset=2)["customers"].__len__() == 2
    assert shop.get("/crm/customers", params={"segment": "bogus"}).status_code == 422
    tagged = customers(shop, q="vip")["customers"][0]["id"]
    shop.patch(f"/crm/customers/{tagged}", {"tags": [" Khách quen ", "", "Khách quen", "x" * 80]})
    assert customers(shop, tag="Khách quen")["total"] == 1
    assert len(shop.get(f"/crm/customers/{tagged}").json()["customer"]["tags"][1]) == 32


def test_notes_reminders_and_followup_list(client, make_shop, db):
    shop = make_shop("bebe")
    mk_order(db, shop.id, "0900000010")
    cid = customers(shop)["customers"][0]["id"]
    note = shop.post(f"/crm/customers/{cid}/notes", {"text": "  Gọi lại thứ 6  "}).json()["note"]
    assert note["text"] == "Gọi lại thứ 6"
    assert shop.post(f"/crm/customers/{cid}/notes", {"text": ""}).status_code == 422
    past = (NOW - timedelta(days=1)).isoformat()
    future = (NOW + timedelta(days=3)).isoformat()
    r1 = shop.post(f"/crm/customers/{cid}/reminders", {"text": "Hỏi thăm", "due_at": past}).json()["reminder"]
    shop.post(f"/crm/customers/{cid}/reminders", {"text": "Mời mua tiếp", "due_at": future})
    naive = shop.post(f"/crm/customers/{cid}/reminders", {"text": "Giờ VN", "due_at": "2030-01-02T09:00:00"}).json()["reminder"]
    assert naive["due_at"].startswith("2030-01-02T02:00:00")  # 09:00 Vietnam == 02:00 UTC
    assert [r["text"] for r in shop.get("/crm/reminders", params={"status": "due"}).json()["reminders"]] == ["Hỏi thăm"]
    assert len(shop.get("/crm/reminders").json()["reminders"]) == 3
    assert shop.get("/dashboard").json()["followups"] == {"open": 3, "due": 1}
    done = shop.patch(f"/crm/reminders/{r1['id']}", {"done": True}).json()["reminder"]
    assert done["done_at"] and not done["overdue"]
    assert shop.get("/dashboard").json()["followups"] == {"open": 2, "due": 0}
    assert len(shop.get("/crm/reminders", params={"status": "done"}).json()["reminders"]) == 1
    summary = customers(shop)["customers"][0]
    assert summary["open_reminders"] == 2 and summary["next_reminder_at"]
    assert sdel(shop, f"/crm/reminders/{r1['id']}").status_code == 200
    assert sdel(shop, f"/crm/customers/{cid}/notes/{note['id']}").status_code == 200
    assert sdel(shop, f"/crm/customers/{cid}/notes/{note['id']}").status_code == 404
    assert shop.patch("/crm/reminders/9999", {"done": True}).status_code == 404


def test_timeline_merges_messages_orders_payments_shipments_and_notes(client, make_shop, db):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    fb_post(client, msg_event(BEBE_PAGE, "tl-1", "xin chào shop"))
    fb_post(client, msg_event(BEBE_PAGE, "tl-1", "lấy 1 tã quần size XXL, tên Lan, sđt 0912345678, địa chỉ 12 Nguyễn Huệ Quận 1"))
    order = db.query(ShopOrder).one()
    shop.patch(f"/crm/orders/{order.id}", {"payment_status": "paid", "payment_method": "VietQR", "shipping_status": "delivering",
                                          "carrier": "GHN", "tracking_code": "GHN123"})
    cid = customers(shop)["customers"][0]["id"]
    shop.post(f"/crm/customers/{cid}/notes", {"text": "Khách dễ tính"})
    shop.post(f"/crm/customers/{cid}/reminders", {"text": "Nhắc", "due_at": (NOW + timedelta(days=1)).isoformat()})
    tl = shop.get(f"/crm/customers/{cid}/timeline").json()
    types = [e["type"] for e in tl["events"]]
    assert set(types) == {"message", "order", "payment", "shipment", "note", "reminder"}
    assert any(e["type"] == "message" and e["role"] == "customer" and "xin chào" in e["detail"] for e in tl["events"])
    ship = next(e for e in tl["events"] if e["type"] == "shipment")
    assert ship["status"] == "in_transit" and ship["carrier"] == "GHN" and ship["tracking_code"] == "GHN123"
    assert [e["at"] for e in tl["events"]] == sorted((e["at"] for e in tl["events"]), reverse=True)
    page1 = shop.get(f"/crm/customers/{cid}/timeline", params={"limit": 3}).json()
    assert len(page1["events"]) == 3 and page1["next_before"]
    page2 = shop.get(f"/crm/customers/{cid}/timeline", params={"limit": 50, "before": page1["next_before"]}).json()
    assert not ({e["at"] for e in page1["events"][:-1]} & {e["at"] for e in page2["events"]})
    det = shop.get(f"/crm/customers/{cid}").json()["customer"]
    assert det["recent_orders"][0]["payment_status"] == "paid" and det["phone"] == "0912345678"
    assert shop.get("/crm/customers/99999/timeline").status_code == 404


def test_order_facts_feed_receivables_vietqr_and_shipping(client, make_shop, db):
    shop = make_shop("bebe")
    a = mk_order(db, shop.id, "0900000021", 600_000, days_ago=2)
    b = mk_order(db, shop.id, "0900000022", 250_000, days_ago=1)
    c = mk_order(db, shop.id, "0900000023", 100_000, days_ago=1, status="canceled")
    d0 = shop.get("/dashboard").json()
    assert d0["receivables"]["unknown_payment_orders"] == 2 and d0["receivables"]["total_outstanding"] == 0
    assert d0["shipping"]["counts"] == {"delivered": 2} and d0["shipping"]["inferred"] == 2
    shop.patch(f"/crm/orders/{a.id}", {"payment_status": "paid", "payment_method": "vietqr"})
    shop.patch(f"/crm/orders/{b.id}", {"payment_method": "cod", "shipping_status": "in_transit"})
    shop.patch(f"/crm/orders/{c.id}", {"payment_status": "unpaid"})
    d = shop.get("/dashboard").json()
    assert d["payments"]["vietqr_received_amount"] == 600_000 and d["payments"]["vietqr_received_count"] == 1
    assert d["receivables"]["cod_amount"] == 250_000 and d["receivables"]["unpaid_amount"] == 0
    assert d["shipping"]["counts"] == {"delivered": 1, "in_transit": 1}
    assert shop.patch(f"/crm/orders/{a.id}", {"payment_status": "nope"}).status_code == 422
    assert shop.patch(f"/crm/orders/{a.id}", {"shipping_status": "nope"}).status_code == 422
    assert shop.patch("/crm/orders/9999", {"payment_status": "paid"}).status_code == 404
    again = shop.patch(f"/crm/orders/{a.id}", {"payment_status": "unpaid"}).json()["order"]
    assert again["paid_amount"] == 0 and shop.get("/dashboard").json()["payments"]["vietqr_received_amount"] == 0


def test_native_order_columns_added_by_other_modules_win(client, make_shop, db, monkeypatch):
    shop = make_shop("bebe")
    o = mk_order(db, shop.id, "0900000031", 700_000)
    shop.patch(f"/crm/orders/{o.id}", {"payment_status": "unpaid", "payment_method": "vietqr"})
    ShopOrder.channel = property(lambda self: "tiktok_shop")  # simulate a future channel column
    ShopOrder.payment_status = property(lambda self: "paid")
    try:
        d = shop.get("/dashboard").json()
        assert [c["channel"] for c in d["by_channel"]] == ["tiktok_shop"]
        assert d["receivables"]["unpaid_orders"] == 0 and d["payments"]["total_received_amount"] == 700_000
    finally:
        del ShopOrder.channel, ShopOrder.payment_status


def test_dashboard_contract_and_range_validation(client, make_shop, db):
    shop = make_shop("bebe")
    mk_order(db, shop.id, "0900000041", 100_000, days_ago=0)
    d = shop.get("/dashboard").json()
    assert d["schema_version"] == 1 and d["currency"] == "VND" and d["timezone"] == "Asia/Ho_Chi_Minh"
    assert set(d) >= {"range", "kpis", "series", "by_channel", "conversion", "top_products", "customers", "receivables",
                      "payments", "shipping", "bot", "quota", "quota_history", "followups", "is_empty", "mode"}
    assert d["range"]["days"] == 30 and len(d["series"]) == 30 and d["kpis"]["orders"] == 1
    assert d["quota"]["limit"] == 3000 and d["quota"]["used"] == 0
    w = shop.get("/dashboard", params={"granularity": "week"}).json()
    assert 4 <= len(w["series"]) <= 6
    m = shop.get("/dashboard", params={"granularity": "month", "from": "2026-01-15", "to": "2026-03-02"}).json()
    assert [s["bucket"] for s in m["series"]] == ["2026-01-01", "2026-02-01", "2026-03-01"]
    assert m["range"]["previous"] == {"from": "2025-11-29", "to": "2026-01-14"}
    one = shop.get("/dashboard", params={"from": "2026-01-01", "to": "2026-01-01"}).json()
    assert one["kpis"]["orders"] == 0 and len(one["series"]) == 1
    assert shop.get("/dashboard", params={"from": "2026-02-01", "to": "2026-01-01"}).status_code == 422
    assert shop.get("/dashboard", params={"from": "2020-01-01", "to": "2026-01-01"}).status_code == 422
    assert shop.get("/dashboard", params={"granularity": "hour"}).status_code == 422
    assert shop.get("/dashboard", params={"from": "garbage"}).status_code == 422


def test_dashboard_reflects_real_bot_traffic_and_quota(client, make_shop, db):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    fb_post(client, msg_event(BEBE_PAGE, "bot-1", "xin chào shop"))
    fb_post(client, msg_event(BEBE_PAGE, "bot-1", "lấy 1 tã quần size XXL, tên Lan, sđt 0912345678, địa chỉ 12 Nguyễn Huệ Quận 1"))
    d = shop.get("/dashboard").json()
    assert d["bot"]["customer_messages"] == 2 and d["bot"]["bot_replies"] >= 1 and d["bot"]["human_replies"] == 0
    assert d["bot"]["auto_rate"] == 100.0 and d["bot"]["response_time"]["bot"]["n"] >= 1
    assert d["conversion"] == {"conversations": 1, "converted": 1, "conversion_rate": 100.0}
    assert d["kpis"]["orders"] == 1 and d["kpis"]["new_customers"] == 1
    assert d["quota"]["used"] >= 1 and d["by_channel"][0]["channel"] == "messenger"
    assert d["top_products"] and d["is_empty"] is False


def test_csv_exports_have_bom_filters_and_defuse_formulas(client, make_shop, db):
    shop = make_shop("bebe")
    mk_order(db, shop.id, "0900000051", 900_000, days_ago=2, name="=cmd|' /C calc'!A0")
    mk_order(db, shop.id, "0900000052", 100_000, days_ago=40, name="Cũ")
    r = shop.get("/crm/export/customers.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"] and r.text.startswith("\ufeff")
    rows = list(csv.reader(io.StringIO(r.text.lstrip("\ufeff"))))
    assert rows[0][:3] == ["id", "ten", "so_dien_thoai"] and len(rows) == 3
    assert any(row[1].startswith("'=cmd") for row in rows[1:])
    assert len(list(csv.reader(io.StringIO(shop.get("/crm/export/customers.csv", params={"segment": "new"}).text)))) == 2
    today = NOW.astimezone(timezone(timedelta(hours=7))).date()
    orows = list(csv.DictReader(io.StringIO(shop.get("/crm/export/orders.csv").text.lstrip("\ufeff"))))
    assert len(orows) == 2 and orows[0]["kenh"] == "messenger" and orows[0]["tong_tien"] == "900000"
    ranged = shop.get("/crm/export/orders.csv", params={"from": (today - timedelta(days=7)).isoformat(), "to": today.isoformat()})
    assert len(list(csv.DictReader(io.StringIO(ranged.text.lstrip("\ufeff"))))) == 1
    assert shop.get("/crm/export/orders.csv", params={"from": today.isoformat()}).status_code == 422


def _crm_rows(db, psid_like: str = ""):
    return {"customers": db.query(CrmCustomer).count(), "identities": db.query(CrmIdentity).count(),
            "notes": db.query(CrmNote).count(), "reminders": db.query(CrmReminder).count()}


def test_meta_data_deletion_callback_purges_crm_data_across_channels(client, make_shop, db):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    fb_post(client, msg_event(BEBE_PAGE, "FBUSER1", "lấy 1 tã quần size XXL, tên Lan, sđt 0912345678, địa chỉ 12 Nguyễn Huệ Quận 1"))
    ig = mk_conv(db, shop.id, "ig-lan", "instagram", "lan.ig")
    mk_order(db, shop.id, "0912345678", conv=ig, name="Lan", source="instagram")
    keep_conv = mk_conv(db, shop.id, "other-user", "messenger", "Người khác")
    mk_order(db, shop.id, "0977777777", conv=keep_conv, name="Người khác")
    db.add(ShopMessage(conversation_id=ig.id, role="customer", text="chào"))
    db.commit()
    people = customers(shop)["customers"]
    lan = next(p for p in people if p["phone"] == "0912345678")
    assert lan["channels"] == ["instagram", "messenger"]
    shop.post(f"/crm/customers/{lan['id']}/notes", {"text": "ghi chú riêng tư"})
    shop.post(f"/crm/customers/{lan['id']}/reminders", {"text": "nhắc", "due_at": NOW.isoformat()})
    other = next(p for p in people if p["phone"] == "0977777777")
    shop.post(f"/crm/customers/{other['id']}/notes", {"text": "giữ lại"})

    r = client.post("/v1/shop/data-deletion", data={"signed_request": _signed_request({"user_id": "FBUSER1"})})
    assert r.status_code == 200
    db.expire_all()
    assert db.query(CrmIdentity).filter(CrmIdentity.value.in_(["FBUSER1", "ig-lan", "0912345678"])).count() == 0
    assert db.query(CrmNote).filter_by(text="ghi chú riêng tư").count() == 0 and db.query(CrmReminder).count() == 0
    assert db.query(ShopConversation).filter(ShopConversation.psid.in_(["FBUSER1", "ig-lan"])).count() == 0
    assert db.query(ShopOrder).filter_by(phone="0912345678").count() == 0
    assert {o.customer_name for o in db.query(ShopOrder)} == {"[đã xóa]", "Người khác"}
    after = customers(shop)
    assert [p["phone"] for p in after["customers"]] == ["0977777777"]
    assert db.query(CrmNote).filter_by(text="giữ lại").count() == 1
    assert after["customers"][0]["orders"] == 1
    # the erased person must not be rebuilt by a later sync from anonymised orders
    assert customers(shop)["total"] == 1
    assert shop.get("/dashboard").json()["kpis"]["orders"] == 3  # anonymised orders still count in totals


def test_owner_erase_endpoints_purge_crm(client, make_shop, db):
    shop = make_shop("bebe")
    c1 = mk_conv(db, shop.id, "fb-erase", "messenger", "Hoa")
    mk_order(db, shop.id, "0933333333", conv=c1, name="Hoa")
    mk_order(db, shop.id, "0944444444", name="Chỉ SĐT")  # phone-only profile, no chat handle
    people = customers(shop)["customers"]
    assert len(people) == 2
    shop.post(f"/crm/customers/{people[0]['id']}/notes", {"text": "n"})
    r = client.delete(f"/v1/shop/shops/{shop.id}/customers/fb-erase", headers=shop.h)  # existing endpoint
    assert r.status_code == 200
    db.expire_all()
    assert db.query(CrmIdentity).filter_by(value="fb-erase").count() == 0 and db.query(CrmNote).count() == 0
    phone_only = next(p for p in customers(shop)["customers"] if p["phone"] == "0944444444")
    r = sdel(shop, f"/crm/customers/{phone_only['id']}")
    assert r.status_code == 200
    db.expire_all()
    assert _crm_rows(db) == {"customers": 0, "identities": 0, "notes": 0, "reminders": 0}
    assert db.query(ShopOrder).filter(ShopOrder.phone != "").count() == 0


def test_demo_data_mock_mode_seeds_dashboard_and_is_clearly_fake(client, make_shop, db, monkeypatch):
    # Orders count back from now, so a second seed moments later can move one across midnight.
    from app.shop.crm import mock_data

    seed, now = mock_data.seed_demo, datetime.now(timezone.utc)
    monkeypatch.setattr(mock_data, "seed_demo", lambda *args, **kwargs: seed(*args, **{"now": now, **kwargs}))
    shop = make_shop("huyenco")
    assert shop.get("/dashboard").json()["is_empty"] is True
    r = shop.post("/crm/demo-data")
    assert r.status_code == 200 and r.json()["seeded"] is True and r.json()["orders"] > 50
    assert shop.post("/crm/demo-data").json() == {"seeded": False, "reason": "already_seeded"}
    d = shop.get("/dashboard").json()
    assert d["is_empty"] is False and d["kpis"]["orders"] > 10 and d["kpis"]["revenue"] > 0
    assert len(d["by_channel"]) >= 4 and d["top_products"] and d["receivables"]["total_outstanding"] > 0
    assert d["payments"]["vietqr_received_amount"] > 0 and len(d["shipping"]["counts"]) >= 2
    assert d["bot"]["bot_replies"] > 0 and d["bot"]["human_replies"] > 0 and d["quota"]["used"] > 0
    assert sum(s["revenue"] for s in d["series"]) == d["kpis"]["revenue"]
    assert sum(c["revenue"] for c in d["by_channel"]) == d["kpis"]["revenue"]
    assert sum(s["orders"] for s in d["series"]) == d["kpis"]["orders"]
    assert all(o.notes.startswith("[DEMO]") for o in db.query(ShopOrder))
    assert all(c.psid.startswith("demo-") for c in db.query(ShopConversation))
    people = customers(shop, limit=200)
    assert all("(mẫu)" in p["display_name"] for p in people["customers"] if p["display_name"] and "Khách #" not in p["display_name"])
    assert all(p["phone"].startswith("09000") for p in people["customers"] if p["phone"])
    assert people["segment_counts"]["vip"] > 0 and people["segment_counts"]["returning"] > 0
    assert any(len(p["channels"]) > 1 for p in people["customers"]), "cross-channel merge should appear in fixtures"
    first = [e for e in shop.get("/dashboard").json()["series"]]
    shop.post("/crm/demo-data", params={"reset": True})
    assert shop.get("/dashboard").json()["series"] == first  # deterministic
    cleared = sdel(shop, "/crm/demo-data").json()
    assert cleared["orders"] > 0
    assert shop.get("/dashboard").json()["is_empty"] is True and customers(shop)["total"] == 0
    assert db.query(CrmOrderExt).count() == 0


def test_demo_data_is_refused_in_live_mode(client, make_shop, monkeypatch):
    shop = make_shop("bebe")
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.setenv("NANA_SHOP_LIVE_DEMO_EMAILS", "demo-review@narna.org")
    assert shop.post("/crm/demo-data").status_code == 409
    assert sdel(shop, "/crm/demo-data").status_code == 409
    assert shop.get("/dashboard").json()["mode"] == "live"


def test_demo_data_allowed_in_live_mode_for_reviewer_email(client, make_shop, owner, monkeypatch, db):
    from app.models import Organization

    shop = make_shop("bebe")
    org = db.get(Organization, owner["org_id"])
    org.email = "demo-review@narna.org"
    db.add(org)
    db.commit()
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.setenv("NANA_SHOP_LIVE_DEMO_EMAILS", "demo-review@narna.org")
    r = shop.post("/crm/demo-data")
    assert r.status_code == 200 and r.json()["seeded"] is True


def test_existing_orders_csv_and_order_patch_still_work(client, make_shop, db):
    shop = make_shop("bebe")
    o = mk_order(db, shop.id, "0900000061")
    assert shop.patch(f"/orders/{o.id}", {"status": "shipping"}).status_code == 200
    assert "0900000061" in shop.get("/orders.csv").text
    assert shop.get("/dashboard").json()["shipping"]["counts"] == {"in_transit": 1}
