"""Carrier adapters against a recording transport: request shape follows the public GHN / GHTK docs
(see docs/SHIPPING.md), responses are the documented samples. No network."""

import json
from datetime import timezone

import pytest
from shipping_helpers import reset_shipping  # noqa: F401  (autouse)

from app.shop.http import HttpError
from app.shop.shipping import ghn as ghn_mod
from app.shop.shipping import ghtk as ghtk_mod
from app.shop.shipping import registry
from app.shop.shipping.base import (
    CANCELED, CREATED, DELIVERED, DELIVERING, DELIVERY_FAILED, EXCEPTION, IN_TRANSIT, PICKED, PICKUP_FAILED,
    RETURNED, RETURNING, Credentials, Parcel, Party, ProviderError, ProviderNotAvailable, ShipmentRequest,
)
from app.shop.shipping.ghn import GHNProvider
from app.shop.shipping.ghtk import GHTKProvider


class Recorder:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def __call__(self, method, url, payload, headers):
        self.calls.append({"method": method, "url": url, "payload": payload, "headers": headers})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def req(**kw) -> ShipmentRequest:
    base = dict(
        client_code="NANA-1-7-1",
        to=Party(name="Trần Minh Anh", phone="0987654321", street="72 Lê Thánh Tôn", province="Hồ Chí Minh",
                 ward="Phường Sài Gòn", province_id=1000001, ward_id=1003647),
        parcel=Parcel(weight_g=600, items=[{"name": "Áo thun", "qty": 2, "unit_price": 142500, "weight_g": 300}]),
        cod_amount=285000, insurance_value=285000, payer="buyer", note="Gọi trước khi giao",
        pickup={"name": "Shop", "phone": "0911222333", "address": "590 CMT8", "province": "Hồ Chí Minh",
                "ward": "Phường 1"},
    )
    base.update(kw)
    return ShipmentRequest(**base)


# --------------------------------------------------------------------------- GHN
def ghn(rec, shop_ref="92837", sandbox=False):
    return GHNProvider(Credentials(token="tok-1", shop_ref=shop_ref, sandbox=sandbox), rec)


def test_ghn_headers_and_environment():
    rec = Recorder({"code": 200, "data": {"shops": []}}, {"code": 200, "data": {"shops": []}})
    ghn(rec).check_connection()
    ghn(rec, sandbox=True).check_connection()
    assert rec.calls[0]["url"].startswith("https://online-gateway.ghn.vn/shiip/public-api/v2/shop/all")
    assert rec.calls[1]["url"].startswith("https://dev-online-gateway.ghn.vn/shiip/public-api/v2/shop/all")
    assert rec.calls[0]["headers"] == {"Token": "tok-1"}  # shop listing is token-only


def test_ghn_quote_uses_new_two_level_address_fields():
    rec = Recorder({"code": 200, "message": "Success", "data": {"total": 20900, "service_fee": 20900,
                                                                   "insurance_fee": 0, "cod_fee": 0}})
    q = ghn(rec).quote(req())
    c = rec.calls[0]
    assert c["method"] == "POST" and c["url"].endswith("/v2/shipping-order/fee")
    assert c["headers"] == {"Token": "tok-1", "ShopId": "92837"}
    assert c["payload"] == {
        "service_type_id": 2, "weight": 600, "length": 20, "width": 15, "height": 10, "insurance_value": 285000,
        "cod_value": 285000, "is_new_to_address": True, "to_ward_id_v2": 1003647,
        "to_address_v2": "72 Lê Thánh Tôn, Phường Sài Gòn, Hồ Chí Minh",
    }
    assert q.total_fee == 20900


def test_ghn_quote_needs_resolved_ward_id():
    r = req()
    r.to.ward_id = None
    with pytest.raises(ProviderError) as e:
        ghn(Recorder()).quote(r)
    assert e.value.code == "address_unresolved"


def test_ghn_create_body_follows_docs():
    rec = Recorder({"code": 200, "message": "Success", "data": {
        "order_code": "LADFYR", "total_fee": 20900, "expected_delivery_time": "2026-07-15T16:59:59Z"}})
    created = ghn(rec).create(req())
    body = rec.calls[0]["payload"]
    assert rec.calls[0]["url"].endswith("/v2/shipping-order/create")
    assert body["is_new_to_address"] is True and body["to_district_name"] == ""
    assert (body["to_ward_name"], body["to_province_name"]) == ("Phường Sài Gòn", "Hồ Chí Minh")
    assert body["payment_type_id"] == 2 and body["cod_amount"] == 285000 and body["insurance_value"] == 285000
    assert body["client_order_code"] == "NANA-1-7-1" and body["required_note"] == "CHOXEMHANGKHONGTHU"
    assert body["service_type_id"] == 2 and body["weight"] == 600
    assert body["items"] == [{"name": "Áo thun", "quantity": 2, "price": 142500}]
    assert created.tracking_code == "LADFYR" and created.fee == 20900


def test_ghn_shop_pays_shipping_maps_payment_type_1():
    rec = Recorder({"code": 200, "data": {"order_code": "X1", "total_fee": 1}})
    ghn(rec).create(req(payer="shop"))
    assert rec.calls[0]["payload"]["payment_type_id"] == 1


def test_ghn_heavy_parcel_uses_service_5_with_item_dimensions():
    rec = Recorder({"code": 200, "data": {"order_code": "H1", "total_fee": 1}})
    ghn(rec).create(req(parcel=Parcel(weight_g=25_000, items=[{"name": "Gạo", "qty": 5, "weight_g": 5000}])))
    body = rec.calls[0]["payload"]
    assert body["service_type_id"] == 5
    assert body["items"][0]["weight"] == 5000 and body["items"][0]["length"] == 20


def test_ghn_limits_cod_insurance_and_weight():
    p = ghn(Recorder())
    with pytest.raises(ProviderError) as e:
        p.create(req(cod_amount=50_000_001))
    assert e.value.code == "cod_too_high"
    with pytest.raises(ProviderError) as e:
        p.create(req(parcel=Parcel(weight_g=50_001)))
    assert e.value.code == "weight_too_high"
    rec = Recorder({"code": 200, "data": {"order_code": "X2", "total_fee": 1}})
    ghn(rec).create(req(insurance_value=12_000_000))
    assert rec.calls[0]["payload"]["insurance_value"] == 5_000_000  # GHN max insurance


def test_ghn_error_mapping():
    bad = HttpError(400, json.dumps({"code": 400, "message": "Sai thông tin Required Note", "code_message": "USER_ERR_COMMON",
                                     "code_message_value": "Sai thông tin đầu vào. Vui lòng thử lại."}))
    with pytest.raises(ProviderError) as e:
        ghn(Recorder(bad)).create(req())
    assert e.value.code == "user_err_common" and e.value.status == 422 and "đầu vào" in str(e.value)
    with pytest.raises(ProviderError) as e:
        ghn(Recorder(HttpError(401, '{"message":"Authorization header is required!"}'))).check_connection()
    assert e.value.code == "auth_failed" and e.value.status == 401
    with pytest.raises(ProviderError):  # 200 transport status but body code != 200
        ghn(Recorder({"code": 400, "message": "route not found service", "data": None})).create(req())


def test_ghn_cancel_batch_result():
    rec = Recorder({"code": 200, "data": [{"order_code": "A", "result": True, "message": "OK"}]},
                   {"code": 200, "data": [{"order_code": "B", "result": False,
                                           "message": "Không được phép cập nhật picked => cancel"}]})
    ghn(rec).cancel("A")
    assert rec.calls[0]["payload"]["order_codes"] == ["A"] and rec.calls[0]["url"].endswith("/v2/switch-status/cancel")
    with pytest.raises(ProviderError) as e:
        ghn(rec).cancel("B")
    assert e.value.code == "cannot_cancel" and e.value.status == 409


def test_ghn_track_and_status_map():
    rec = Recorder({"code": 200, "data": {"order_code": "A", "client_order_code": "C1", "status": "delivering",
                                          "cod_amount": 1000, "updated_date": "2026-07-15T04:49:47.811Z"}})
    u = ghn(rec).track("A")
    assert rec.calls[0]["method"] == "GET" and "order_code=A" in rec.calls[0]["url"]
    assert u.status == DELIVERING and u.client_code == "C1" and u.event_time.tzinfo == timezone.utc
    expect = {"ready_to_pick": CREATED, "storing": IN_TRANSIT, "sorting": IN_TRANSIT, "transporting": IN_TRANSIT,
              "picked": PICKED, "delivered": DELIVERED, "delivery_fail": DELIVERY_FAILED, "waiting_to_return": RETURNING,
              "returned": RETURNED, "cancel": CANCELED, "lost": EXCEPTION, "damage": EXCEPTION}
    for raw, norm in expect.items():
        assert ghn_mod.STATUS_MAP[raw] == norm
    # every status in GHN's published list is mapped
    published = ("ready_to_pick picking money_collect_picking picked storing sorting transporting delivering "
                 "money_collect_delivering delivered delivery_fail waiting_to_return return return_transporting "
                 "return_sorting returning return_fail returned cancel exception lost damage scrap").split()
    assert set(published) == set(ghn_mod.STATUS_MAP)


def test_ghn_webhook_payload_parsing():
    p = ghn(Recorder())
    base = {"ShopID": 196560, "Time": "2026-07-15T04:49:47.811Z", "OrderCode": "LADFYR",
            "ClientOrderCode": "NANA-1-7-1", "Status": "delivered", "Reason": "", "ReasonCode": "",
            "CODAmount": 285000, "TotalFee": 33000}
    u = p.parse_webhook({**base, "Type": "switch_status"})
    assert (u.tracking_code, u.client_code, u.status, u.event_type) == ("LADFYR", "NANA-1-7-1", DELIVERED, "status")
    u = p.parse_webhook({**base, "Type": "update_fee"})
    assert u.event_type == "fee" and u.fee == 33000 and u.status is None
    u = p.parse_webhook({**base, "Type": "update_cod", "CODAmount": 100000})
    assert u.event_type == "cod" and u.cod_amount == 100000
    assert p.parse_webhook({**base, "Type": "create", "Status": "ready_to_pick"}).status is None
    fail = p.parse_webhook({**base, "Type": "switch_status", "Status": "delivery_fail", "Reason": "Khách hẹn lại"})
    assert fail.status == DELIVERY_FAILED and fail.reason == "Khách hẹn lại"
    assert p.parse_webhook({"Type": "switch_status"}) is None


# --------------------------------------------------------------------------- GHTK
def ghtk(rec):
    return GHTKProvider(Credentials(token="tok-2", shop_ref="S308157"), rec)


def test_ghtk_fee_query_and_headers():
    rec = Recorder({"success": True, "message": "", "fee": {"name": "area1", "fee": 30400, "insurance_fee": 15000,
                                                           "delivery": True}})
    q = ghtk(rec).quote(req())
    c = rec.calls[0]
    assert c["method"] == "GET" and c["url"].startswith("https://services.giaohangtietkiem.vn/services/shipment/fee?")
    assert c["headers"] == {"Token": "tok-2", "X-Client-Source": "S308157"}
    for frag in ("pick_province=", "pick_ward=", "province=H%E1%BB%93+Ch%C3%AD+Minh", "weight=600", "value=285000"):
        assert frag in c["url"]
    assert (q.total_fee, q.insurance_fee, q.deliverable) == (30400, 15000, True)


def test_ghtk_create_payload_follows_docs():
    rec = Recorder({"success": True, "message": "", "order": {
        "partner_id": "NANA-1-7-1", "label": "S1.A1.2001297581", "fee": "30400", "insurance_fee": "15000",
        "estimated_deliver_time": "Chiều 2017-07-01", "status_id": 2}})
    created = ghtk(rec).create(req(note="x" * 300))
    c = rec.calls[0]
    assert c["method"] == "POST" and c["url"] == "https://services.giaohangtietkiem.vn/services/shipment/order"
    o, products = c["payload"]["order"], c["payload"]["products"]
    assert o["id"] == "NANA-1-7-1" and o["pick_money"] == 285000 and o["value"] == 285000
    assert o["is_freeship"] == 0 and o["hamlet"] == "Khác" and o["pick_option"] == "cod"
    assert (o["province"], o["ward"], o["address"], o["tel"]) == ("Hồ Chí Minh", "Phường Sài Gòn", "72 Lê Thánh Tôn",
                                                                  "0987654321")
    assert (o["pick_name"], o["pick_tel"], o["pick_ward"]) == ("Shop", "0911222333", "Phường 1")
    assert len(o["note"]) == 120  # GHTK note limit
    assert products == [{"name": "Áo thun", "weight": 0.3, "quantity": 2, "price": 142500}]  # weight in kg
    assert created.tracking_code == "S1.A1.2001297581" and created.fee == 30400


def test_ghtk_shop_pays_shipping_sets_is_freeship():
    rec = Recorder({"success": True, "order": {"label": "S1", "fee": "1"}})
    ghtk(rec).create(req(payer="shop"))
    assert rec.calls[0]["payload"]["order"]["is_freeship"] == 1


def test_ghtk_pickup_address_id_takes_priority():
    rec = Recorder({"success": True, "order": {"label": "S2", "fee": "1"}})
    ghtk(rec).create(req(pickup={"address_id": "88256", "name": "Kho", "phone": "0987654321"}))
    assert rec.calls[0]["payload"]["order"]["pick_address_id"] == "88256"


def test_ghtk_requires_pickup_config():
    with pytest.raises(ProviderError) as e:
        ghtk(Recorder()).create(req(pickup={}))
    assert e.value.code == "pickup_required"


def test_ghtk_error_mapping_and_cancel():
    dup = {"success": False, "message": "Mã đơn hàng của bạn đã tồn tại trên hệ thống GHTK",
           "error": {"code": "ORDER_ID_EXIST", "ghtk_label": "S1.A1.1737345"}}
    with pytest.raises(ProviderError) as e:
        ghtk(Recorder(dup)).create(req())
    assert e.value.code == "order_id_exist"
    rec = Recorder({"success": True, "message": ""},
                   {"success": False, "message": "Đơn hàng đã đã ở trạng thái hủy"},
                   {"success": False, "message": "Đơn đã lấy hàng, không thể hủy đơn."})
    p = ghtk(rec)
    p.cancel("S1.A1.1")
    assert rec.calls[0]["method"] == "POST" and rec.calls[0]["url"].endswith("/services/shipment/cancel/S1.A1.1")
    p.cancel("S1.A1.1")  # already canceled is success
    with pytest.raises(ProviderError) as e:
        p.cancel("S1.A1.1")
    assert e.value.code == "cannot_cancel"
    with pytest.raises(ProviderError) as e:
        ghtk(Recorder(HttpError(401, "nope"))).check_connection()
    assert e.value.code == "auth_failed"


def test_ghtk_track_and_status_map():
    rec = Recorder({"success": True, "order": {"label_id": "S1", "partner_id": "C1", "status": "4",
                                               "modified": "2026-12-15 11:49:47", "ship_money": "16500",
                                               "pick_money": 47000}})
    u = ghtk(rec).track("S1")
    assert u.status == DELIVERING and u.fee == 16500 and u.cod_amount == 47000
    assert u.event_time.isoformat().startswith("2026-12-15T04:49:47")  # 11:49 +07:00
    m = ghtk_mod.STATUS_MAP
    assert (m[-1], m[1], m[2], m[3], m[5], m[6], m[7], m[9], m[11], m[12], m[13], m[20], m[21]) == (
        CANCELED, CREATED, CREATED, PICKED, DELIVERED, DELIVERED, PICKUP_FAILED, DELIVERY_FAILED, RETURNED,
        "picking", EXCEPTION, RETURNING, RETURNED)
    assert all(m[k] is None for k in (123, 127, 128, 45, 49, 410))  # shipper notes are informational


def test_ghtk_webhook_json_and_form_values():
    p = ghtk(Recorder())
    u = p.parse_webhook({"partner_id": "NANA-1-7-1", "label_id": "S1.A1.1", "status_id": 5,
                         "action_time": "2016-11-02T12:18:39+07:00", "reason": "", "weight": 2.4, "fee": 15000,
                         "pick_money": 100000, "return_part_package": 0})
    assert (u.tracking_code, u.client_code, u.status, u.fee) == ("S1.A1.1", "NANA-1-7-1", DELIVERED, 15000)
    u = p.parse_webhook({"partner_id": "X", "label_id": "S1", "status_id": "9", "reason_code": "132",
                         "reason": "KH hẹn giao lại quá 3 lần", "fee": "1500"})  # form-encoded: strings
    assert u.status == DELIVERY_FAILED and u.reason.startswith("KH hẹn") and u.fee == 1500
    assert p.parse_webhook({"partner_id": "X", "label_id": "S1", "status_id": 123}).status is None
    assert p.parse_webhook({"partner_id": "X"}) is None


# --------------------------------------------------------------------------- catalog / safety
def test_planned_carriers_are_stubs_with_access_requirements():
    cat = {c["key"]: c for c in registry.catalog()}
    assert set(cat) == {"ghn", "ghtk", "viettelpost", "jt"}
    assert cat["ghn"]["implemented"] and cat["ghtk"]["implemented"]
    assert not cat["viettelpost"]["implemented"] and "Partner" in cat["viettelpost"]["access_requirements"]
    assert not cat["jt"]["implemented"] and "open.jtexpress.vn" in cat["jt"]["access_requirements"]
    vtp = registry.build_provider("viettelpost", Credentials(token="t"))
    with pytest.raises(ProviderNotAvailable):
        vtp.create(req())
    with pytest.raises(ProviderNotAvailable):
        vtp.check_connection()


def test_transport_is_mock_by_default_and_urllib_only_when_live(monkeypatch):
    from app.shop.http import urllib_transport
    from app.shop.shipping.mock import MockCarrier

    assert isinstance(registry.get_transport("ghn"), MockCarrier)
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    assert registry.get_transport("ghn") is urllib_transport
    monkeypatch.setenv("NANA_SHOP_MODE", "mock")
    assert isinstance(registry.get_transport("ghtk"), MockCarrier)


def test_network_failures_become_provider_errors():
    for p in (ghn(Recorder(TimeoutError("timed out"))), ghtk(Recorder(OSError("unreachable")))):
        with pytest.raises(ProviderError) as e:
            p.check_connection()
        assert e.value.code == "network_error" and e.value.status == 502
