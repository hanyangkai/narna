"""Rows from a shared app reach the shop's orders and a Google Sheet. A local server stands in for Google."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from uap.agent_artifacts import ArtifactStore
from uap.universal_connect.vault import ConnectVault

from app import shared_app_data, shared_app_links
from app.database import SessionLocal
from app.shared_app_models import SharedAppSend
from app.shop.crm.identity import sync_shop
from app.shop.crm.models import CrmCustomer
from app.shop.models import Shop, ShopOrder
from app.tenants import tenant_workspace

SHEETS = "https://www.googleapis.com/auth/spreadsheets"
PAGE = '<!doctype html><html><head><meta name="narna-data" content="orders:private, votes:shared"></head><body>x</body></html>'
LAN = {"X-Narna-Visitor": "a" * 32}
ORDER = {"Tên": "Lan", "Số điện thoại": "0912 345 678", "Địa chỉ": "12 Lê Lợi", "Sản phẩm": "Bánh kem 20cm", "Số lượng": 2, "Tổng tiền": 500000, "Ngày lấy": "31/12"}


@pytest.fixture()
def app_id(client, owner, monkeypatch):
    monkeypatch.setattr(shared_app_data, "_adds", shared_app_data.build_rate_limiter(limit_per_min=50))
    made = ArtifactStore(tenant_workspace(owner["org_id"])).save(title="Đặt bánh", text=PAGE, kind="html")
    return client.post("/v1/apps", json={"artifactId": made["artifactId"]}, headers=owner["headers"]).json()["app"]["id"]


@pytest.fixture()
def google(monkeypatch):
    state = {"calls": [], "down": False}

    class StandIn(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            return

        def _answer(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if not state["down"]:
                state["calls"].append((self.command, self.path, body))
            data = json.dumps({"spreadsheetId": "s1", "spreadsheetUrl": "https://docs.google.com/spreadsheets/d/s1/edit", "updates": {"updatedRows": 1}}).encode()
            self.send_response(503 if state["down"] else 200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PUT = _answer  # noqa: N815

    server = ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("NARNA_CONNECT_GOOGLE_ORIGIN", f"http://127.0.0.1:{server.server_address[1]}")
    yield state
    server.shutdown()


def _connect(owner, scopes=(SHEETS,), access="read_write"):
    ConnectVault(tenant_workspace(owner["org_id"])).save(
        "sheets", access_token="tok", refresh_token="", expires_at="", scopes=list(scopes), access=access, account_id="1", account_label="Lan"
    )


def _shop(org_id, name="Tiệm bánh"):
    with SessionLocal() as db:
        shop = Shop(org_id=org_id, name=name)
        db.add(shop)
        db.commit()
        return shop.id


def _links(client, owner, app_id, body):
    return client.put(f"/v1/apps/{app_id}/links", json=body, headers=owner["headers"])


def _add(client, app_id, row, name="orders"):
    return client.post(f"/a/{app_id}/data/{name}", json={"row": row}, headers=LAN)


def _lines(google):
    return [body["values"][0] for _method, path, body in google["calls"] if ":append" in path]


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        (ORDER, ("Lan", "0912345678", 500000, 2, "Bánh kem 20cm")),
        ({"ho_ten": "Minh", "sđt": "+84 912 345 678", "Món": "Phở bò - 45.000đ"}, ("Minh", "0912345678", 45000, 1, "Phở bò - 45.000đ")),
        ({"Họ và tên": "An", "SĐT": "0987654321", "Tổng": "250k"}, ("An", "0987654321", 250000, 1, "")),
        ({"Tên": "Hà", "Điện thoại": "0987654321", "Dịch vụ": ["Sơn gel", "Cắt da"], "Tổng tiền": "200.000đ"}, ("Hà", "0987654321", 200000, 1, "Sơn gel, Cắt da")),
    ],
)
def test_reads_an_order_from_common_field_names(row, expected):
    found = shared_app_links.order_fields(row)
    assert (found["customer_name"], found["phone"], found["total"], found["qty"], found["item"]) == expected


def test_a_row_without_a_phone_is_no_order():
    assert shared_app_links.order_fields({"Tên": "Lan", "Góp ý": "ngon"}) is None
    assert shared_app_links.order_fields({"Số điện thoại": "123"}) is None


def test_a_row_becomes_an_order_and_a_customer(client, app_id, owner):
    shop_id = _shop(owner["org_id"])
    assert _links(client, owner, app_id, {"shopId": shop_id}).json()["links"]["shopId"] == shop_id
    row_id = _add(client, app_id, ORDER).json()["row"]["id"]
    _add(client, app_id, {**ORDER, "Tên": "x"}, "votes")  # a shared list is no order
    with SessionLocal() as db:
        order = db.query(ShopOrder).filter(ShopOrder.shop_id == shop_id).one()
        assert (order.source, order.status, order.total_amount, order.address) == ("app", "new", 500000, "12 Lê Lợi")
        assert json.loads(order.items_json) == [{"name": "Bánh kem 20cm", "qty": 2, "unit_price": 250000}]
        assert "Ngày lấy: 31/12" in order.notes
        sync_shop(db, shop_id)
        db.commit()
        assert [row.display_name for row in db.query(CrmCustomer).filter(CrmCustomer.shop_id == shop_id)] == ["Lan"]
    client.delete(f"/a/{app_id}/data/orders/{row_id}", headers=LAN)
    with SessionLocal() as db:
        assert db.query(ShopOrder).filter(ShopOrder.shop_id == shop_id).one().status == "canceled"


def test_an_order_on_its_way_is_not_cancelled_by_the_app(client, app_id, owner):
    shop_id = _shop(owner["org_id"])
    _links(client, owner, app_id, {"shopId": shop_id})
    row_id = _add(client, app_id, ORDER).json()["row"]["id"]
    with SessionLocal() as db:
        db.query(ShopOrder).filter(ShopOrder.shop_id == shop_id).update({"status": "shipping"})
        db.commit()
    client.delete(f"/a/{app_id}/data/orders/{row_id}", headers=LAN)
    with SessionLocal() as db:
        assert db.query(ShopOrder).filter(ShopOrder.shop_id == shop_id).one().status == "shipping"


def test_only_the_owner_connects_and_only_to_their_own_shop(client, app_id, owner, other_owner):
    assert _links(client, owner, app_id, {"shopId": _shop(other_owner["org_id"])}).status_code == 404
    assert _links(client, other_owner, app_id, {"shopId": None}).status_code == 404
    assert client.get(f"/v1/apps/{app_id}/links", headers=other_owner["headers"]).status_code == 404
    assert client.get(f"/v1/apps/{app_id}/links").status_code in (401, 403)


def test_rows_go_to_a_new_sheet(client, app_id, owner, google):
    _connect(owner)
    _add(client, app_id, {"Tên": "Trước", "sđt": "0912345678"})
    made = _links(client, owner, app_id, {"sheet": True}).json()["links"]
    assert made["sheetUrl"].endswith("/s1/edit") and _lines(google)[0][2:] == ["orders", "Mới", "Trước", "0912345678"]
    _add(client, app_id, {"món": "phở"}, "votes")  # votes stay out of a sheet with orders
    row_id = _add(client, app_id, {"Tên": "=IMPORTDATA(1)", "Ghi chú": "ít ngọt"}).json()["row"]["id"]
    assert _lines(google)[-1][3:] == ["Mới", "=IMPORTDATA(1)", "", "ít ngọt"]
    heads = [body["values"][0] for method, _path, body in google["calls"] if method == "PUT"]
    assert heads[-1] == ["Mã", "Thời gian", "Danh sách", "Trạng thái", "Tên", "sđt", "Ghi chú"]
    assert all("valueInputOption=RAW" in path for _method, path, _body in google["calls"][1:])
    client.delete(f"/a/{app_id}/data/orders/{row_id}", headers=LAN)
    assert _lines(google)[-1][3] == "Khách hủy"
    assert client.get(f"/v1/apps/{app_id}/links", headers=owner["headers"]).json()["links"]["waiting"] == 0


def test_a_line_waits_while_google_is_down_and_goes_once(client, app_id, owner, google):
    _connect(owner)
    _links(client, owner, app_id, {"sheet": True})
    google["down"] = True
    for name in ("Một", "Hai"):
        assert _add(client, app_id, {"Tên": name}).status_code == 200
    state = client.get(f"/v1/apps/{app_id}/links", headers=owner["headers"]).json()["links"]
    assert state["waiting"] == 2 and state["sheetError"] == "failed"
    google["down"] = False
    with SessionLocal() as db:
        db.query(SharedAppSend).filter(SharedAppSend.app_id == app_id).update({"next_at": datetime.now(timezone.utc) - timedelta(minutes=1)})
        db.commit()
    shared_app_links.deliver()
    shared_app_links.deliver()
    assert [line[4] for line in _lines(google)] == ["Một", "Hai"]
    state = client.get(f"/v1/apps/{app_id}/links", headers=owner["headers"]).json()["links"]
    assert state["waiting"] == 0 and state["sheetError"] == ""


def test_says_what_is_missing_before_it_makes_a_sheet(client, app_id, owner, google):
    assert _links(client, owner, app_id, {"sheet": True}).json()["detail"] == "sheet: not_connected"
    _connect(owner, [f"{SHEETS}.readonly"], "read")
    assert client.get(f"/v1/apps/{app_id}/links", headers=owner["headers"]).json()["links"]["sheets"] == "reconnect"
    assert _links(client, owner, app_id, {"sheet": True}).status_code == 409
    assert google["calls"] == []


def test_turning_the_sheet_off_stops_the_lines(client, app_id, owner, google):
    _connect(owner)
    _links(client, owner, app_id, {"sheet": True})
    assert _links(client, owner, app_id, {"sheet": False}).json()["links"]["sheetUrl"] == ""
    before = len(google["calls"])
    _add(client, app_id, {"Tên": "Lan"})
    assert len(google["calls"]) == before
