"""Customers and products from Excel or CSV: right columns, no duplicates, and nothing saved before the owner says so."""

from __future__ import annotations

import base64
import io

import pytest
from openpyxl import Workbook

from app.shop import sheet_import as imp
from app.shop.crm.models import CrmCustomer, CrmIdentity, CrmNote
from app.shop.knowledge import load_knowledge, save_knowledge


def _xlsx(*rows) -> bytes:
    book = Workbook()
    book.active.title = "Hướng dẫn"
    book.active.append(["File mẫu của cửa hàng"])
    sheet = book.create_sheet("Dữ liệu")
    for row in rows:
        sheet.append(list(row))
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


PEOPLE = _xlsx(
    ["DANH SÁCH KHÁCH HÀNG THÁNG 12"],
    [],
    ["STT", "Họ và tên", "Số điện thoại", "Email", "Địa chỉ", "Nhóm khách hàng", "Ghi chú"],
    [1, "Nguyễn Thị Lan", 901234567, "LAN@example.com", "5 Nguyễn Huệ", "VIP; Quen", "Thích ít ngọt"],
    [2, "Trần Văn Tú", "+84 912 345 678", None, None, None, None],
    [3, "Chị Lan", "0901.234.567", None, None, "VIP", None],
    [4, "Không số", "123", None, None, None, None],
    [None, None, None, None, None, None, None],
)


def _send(shop, data, kind="customers", step="preview", **more):
    return shop.c.post(shop.url(f"/import/{step}"), headers=shop.h, json={"kind": kind, "filename": "a", "content": base64.b64encode(data).decode(), **more})


def test_a_real_customer_file_lands_in_the_right_places(make_shop, db):
    shop = make_shop()
    seen = _send(shop, PEOPLE).json()
    named = {field: seen["columns"][at] for field, at in seen["mapping"].items()}
    assert named == {"phone": "Số điện thoại", "email": "Email", "name": "Họ và tên", "address": "Địa chỉ", "tags": "Nhóm khách hàng", "note": "Ghi chú"}
    assert (seen["new"], seen["updated"], seen["skipped"]) == (2, 0, 1)
    assert [row["row"] for row in seen["problems"]] == [7]
    assert db.query(CrmCustomer).filter(CrmCustomer.shop_id == shop.id).count() == 0
    assert _send(shop, PEOPLE, step="run").json()["new"] == 2
    phones = {row.value: row.customer_id for row in db.query(CrmIdentity).filter(CrmIdentity.shop_id == shop.id, CrmIdentity.kind == "phone")}
    assert set(phones) == {"0901234567", "0912345678"}
    lan = db.get(CrmCustomer, phones["0901234567"])
    assert (lan.display_name, lan.tags_json) == ("Nguyễn Thị Lan", '["VIP", "Quen"]')
    assert {n.text for n in db.query(CrmNote).filter(CrmNote.customer_id == lan.id)} == {"Địa chỉ: 5 Nguyễn Huệ", "Thích ít ngọt"}
    again = _send(shop, PEOPLE, step="run").json()
    assert (again["new"], again["updated"], again["unchanged"]) == (0, 0, 2)
    assert db.query(CrmCustomer).filter(CrmCustomer.shop_id == shop.id).count() == 2
    listed = shop.c.get(shop.url("/crm/customers"), headers=shop.h).json()
    assert {row["phone"] for row in listed["customers"]} == set(phones)


def test_a_phone_and_an_email_of_two_people_do_not_join_them(make_shop, db):
    shop = make_shop()
    _send(shop, _xlsx(["Tên", "SĐT", "Email"], ["A", "0901111111", ""], ["B", "0902222222", "b@example.com"]), step="run")
    out = _send(shop, _xlsx(["Tên", "SĐT", "Email"], ["A", "0901111111", "b@example.com"]), step="run").json()
    assert out["new"] == 0 and "hai khách khác nhau" in out["problems"][0]["reason"]
    assert db.query(CrmCustomer).filter(CrmCustomer.shop_id == shop.id).count() == 2


def test_products_update_by_name_and_keep_the_rest(make_shop, db):
    shop = make_shop()
    save_knowledge(db, shop.id, {"shop_name": "Tiệm", "products": [{"name": "Bánh kem", "price": 300000, "note": "Đặt trước 1 ngày", "aliases": ["banh sinh nhat"]}]})
    file = "Tên hàng;Giá bán;Giá vốn;Tồn kho;ĐVT\nBÁNH KEM;350.000đ;200.000;5;cái\nBánh sinh nhật;360.000;;;\nTrà đào;35000;;;ly\nTrà vải;liên hệ;;;ly\n".encode("utf-8-sig")
    seen = _send(shop, file, "products").json()
    assert (seen["new"], seen["updated"]) == (2, 1)
    assert "liên hệ" in seen["problems"][0]["reason"]
    assert len(load_knowledge(db, shop.id)["products"]) == 1
    _send(shop, file, "products", "run")
    db.expire_all()
    saved = load_knowledge(db, shop.id)
    assert saved["shop_name"] == "Tiệm"
    first = saved["products"][0]
    assert (first["name"], first["price"], first["cost"], first["stock"], first["unit"], first["note"]) == ("Bánh kem", 360000, 200000, 5, "cái", "Đặt trước 1 ngày")
    assert [(p["name"], p["price"]) for p in saved["products"][1:]] == [("Trà đào", 35000), ("Trà vải", None)]


def test_the_owner_can_correct_the_columns(make_shop):
    shop = make_shop()
    file = _xlsx(["Tên", "Cột lạ"], ["Hoa", "0903333333"])
    assert "số điện thoại" in _send(shop, file).json()["need"]
    assert _send(shop, file, step="run").status_code == 400
    assert _send(shop, file, mapping={"name": 0, "phone": 1}).json()["new"] == 1


def test_files_that_cannot_be_read_say_why(make_shop, other_owner):
    shop = make_shop()
    for data in (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1old", b"PK\x03\x04broken", b"\x00\x01\x02\x03", b"1,2,3\n4,5,6\n", b""):
        out = _send(shop, data)
        assert out.status_code == 400 and "file" in out.json()["detail"].lower() or "tiêu đề" in out.json()["detail"], data
    assert shop.c.post(shop.url("/import/run"), headers=other_owner["headers"], json={"kind": "customers", "content": ""}).status_code == 404


def test_phones_as_people_type_them():
    for raw, want in {901234567: "0901234567", 901234567.0: "0901234567", "84901234567": "0901234567", "090 123 4567 / 0912345678": "0901234567", "0901234567 - 0912345678": "0901234567", "12": "", None: ""}.items():
        assert imp.phone_of(raw) == want, raw
