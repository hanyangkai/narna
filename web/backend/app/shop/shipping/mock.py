"""Stateful fixture transports that replay GHN / GHTK response shapes (copied from their public docs).

Used whenever `NANA_SHOP_MODE` is not `live`, so the real adapter code (request building + response parsing)
runs end-to-end in dev, CI and demos with zero network access. IDs other than the ones quoted in the GHN docs
(HCM `1000001`, ward `1003646`) are made up for fixtures only.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

from ..http import HttpError, Transport


def _carrier_now() -> datetime:
    """'Last updated' time the fake carrier reports: now, rounded UP to the second (carriers send
    whole seconds), so a status set in the mock is never older than a shipment created this second."""
    return datetime.now(timezone.utc).replace(microsecond=0) + timedelta(seconds=1)

# province_id -> (name, extension_names)
GHN_PROVINCES: dict[int, tuple[str, list[str]]] = {
    1000001: ("Hồ Chí Minh", ["hồ chí minh", "tp.hồ chí minh", "thành phố hồ chí minh", "hcm", "ho chi minh"]),
    1000002: ("Hà Nội", ["hà nội", "thành phố hà nội", "hn", "ha noi"]),
    1000003: ("Đà Nẵng", ["đà nẵng", "thành phố đà nẵng", "da nang"]),
    1000004: ("Cần Thơ", ["cần thơ", "thành phố cần thơ", "can tho"]),
}
GHN_WARDS: dict[int, list[tuple[int, str]]] = {
    1000001: [(1003646, "Phường Vũng Tàu"), (1003647, "Phường Sài Gòn"), (1003648, "Phường Bến Thành"),
              (1003649, "Phường Tân Định"), (1003650, "Phường Tân Phú"), (1003651, "Phường 1")],
    1000002: [(1001001, "Phường Ba Đình"), (1001002, "Phường Cầu Giấy"), (1001003, "Phường Láng"),
              (1001004, "Phường Đống Đa"), (1001005, "Xã Thanh Trì"),
              (1001006, "Phường Phúc Lợi")],
    1000003: [(1002001, "Phường Hải Châu"), (1002002, "Xã Hòa Vang")],
    1000004: [(1004001, "Phường Ninh Kiều"), (1004002, "Phường Cái Răng")],
}


class MockCarrier:
    def __init__(self, provider: str):
        self.provider = provider
        self.calls: list[dict[str, Any]] = []
        self.orders: dict[str, dict[str, Any]] = {}
        self.fail_next: tuple[str, int, str] | None = None  # (path fragment, http status, body)
        self._seq = 0

    # ---- helpers for tests ---------------------------------------------------------
    def set_status(self, tracking_code: str, raw_status: str) -> None:
        self.orders[tracking_code]["status"] = raw_status

    def of(self, fragment: str) -> list[dict[str, Any]]:
        return [c for c in self.calls if fragment in c["path"]]

    # ---- dispatch ------------------------------------------------------------------
    def __call__(self, method: str, url: str, payload: dict[str, Any] | None, headers: dict[str, str]) -> dict[str, Any]:
        u = urlparse(url)
        query = {k: v[0] for k, v in parse_qs(u.query).items()}
        self.calls.append({"method": method, "path": u.path, "query": query, "payload": payload,
                           "headers": dict(headers)})
        if self.fail_next and self.fail_next[0] in u.path:
            _, status, body = self.fail_next
            self.fail_next = None
            raise HttpError(status, body)
        if not headers.get("Token") or headers.get("Token") == "bad-token":
            raise HttpError(401, json.dumps({"code": 401, "message": "Authorization header is required!"}))
        handler = self._ghn if self.provider == "ghn" else self._ghtk
        return handler(method, u.path, query, payload or {}, headers)

    # ---- GHN ---------------------------------------------------------------------
    def _ghn_err(self, message: str, code: str = "USER_ERR_COMMON") -> HttpError:
        return HttpError(400, json.dumps({"code": 400, "message": message, "data": None, "code_message": code,
                                          "code_message_value": message}))

    def _ghn(self, method: str, path: str, q: dict[str, str], body: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        ok = lambda data: {"code": 200, "message": "Success", "data": data}  # noqa: E731
        if path.endswith("/v2/shop/all"):
            return ok({"last_offset": 1, "shops": [{
                "_id": 196560, "name": "GHN Shirt Shop", "phone": "0395297295", "ward_code": "21007",
                "address": "7, 28 Đ. Thành Thái, Phường 10, Quận 10, TP. Hồ Chí Minh", "district_id": 1452,
                "client_id": 2509893, "status": 1}]})
        if str(headers.get("ShopId", "")) != "196560":
            raise self._ghn_err("CLIENT_NOT_OWNER_OF_SHOP", "CLIENT_NOT_OWNER_OF_SHOP")
        if path.endswith("/v3/master-data/province/all"):
            return ok([{"_id": i, "name": n, "extension_names": ext, "type": "province", "parent_id": 1, "status": 1}
                       for i, (n, ext) in GHN_PROVINCES.items()])
        if path.endswith("/v3/master-data/ward/all-by-province-id"):
            pid = int(q.get("province_id", 0))
            wards = GHN_WARDS.get(pid)
            return ok([{"_id": i, "name": n, "extension_names": [n.lower()], "type": "ward", "parent_id": pid,
                        "status": 1} for i, n in wards] if wards else None)
        if path.endswith("/v2/shipping-order/fee"):
            if not body.get("weight"):
                raise self._ghn_err("Sai thông tin weight")
            valid = {i for ws in GHN_WARDS.values() for i, _ in ws}
            if not body.get("is_new_to_address") or body.get("to_ward_id_v2") not in valid or not body.get("to_address_v2"):
                raise self._ghn_err("WARD_IS_INVALID", "WARD_IS_INVALID")
            fee = 18_000 + 3_000 * math.ceil(body["weight"] / 500)
            return ok({"total": fee, "service_fee": fee, "insurance_fee": 0, "cod_fee": 0})
        if path.endswith("/v2/shipping-order/create"):
            for k in ("to_name", "to_phone", "to_address", "to_ward_name", "to_province_name"):
                if not body.get(k):
                    raise self._ghn_err(f"Thiếu {k}")
            if body.get("required_note") not in ("KHONGCHOXEMHANG", "CHOXEMHANGKHONGTHU", "CHOTHUHANG"):
                raise self._ghn_err("Sai thông tin Required Note")
            cc = body.get("client_order_code")
            prev = next((c for c, o in self.orders.items() if cc and o["client_code"] == cc), None)
            if prev:
                code = prev
            else:
                self._seq += 1
                code = f"GHNMOCK{self._seq:04d}"
                self.orders[code] = {"client_code": cc or "", "status": "ready_to_pick", "request": body}
            fee = 18_000 + 3_000 * math.ceil(max(body.get("weight", 1), 1) / 500)
            return ok({"order_code": code, "total_fee": fee, "fee": {"main_service": fee},
                       "expected_delivery_time": "2026-12-20T16:59:59Z"})
        if path.endswith("/v2/switch-status/cancel"):
            out = []
            for code in body.get("order_codes", []):
                if code not in self.orders:
                    raise self._ghn_err("Lỗi gọi API: corev2_tenant_order_detail - Đơn hàng không tồn tại")
                st = self.orders[code]["status"]
                if st in ("ready_to_pick", "picking", "money_collect_picking"):
                    self.orders[code]["status"] = "cancel"
                    out.append({"order_code": code, "result": True, "message": "OK"})
                elif st == "cancel":
                    out.append({"order_code": code, "result": True, "message": "OK"})
                else:
                    out.append({"order_code": code, "result": False,
                                "message": f"Không được phép cập nhật {st} => cancel"})
            return ok(out)
        if path.endswith("/v2/shipping-order/detail"):
            code = q.get("order_code", "")
            if code not in self.orders:
                raise self._ghn_err("Đơn hàng không tồn tại")
            o = self.orders[code]
            return ok({"order_code": code, "client_order_code": o["client_code"], "status": o["status"],
                       "cod_amount": o["request"].get("cod_amount", 0), "leadtime": "2026-12-20T16:59:59Z",
                       "updated_date": _carrier_now().strftime("%Y-%m-%dT%H:%M:%S.000Z")})
        raise HttpError(404, "not found")

    # ---- GHTK --------------------------------------------------------------------
    def _ghtk(self, method: str, path: str, q: dict[str, str], body: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        if not headers.get("X-Client-Source"):
            return {"success": False, "message": "Thiếu mã đối tác X-Client-Source"}
        if path.endswith("/services/shipment/list_pick_add"):
            return {"success": True, "message": "", "data": [
                {"pick_address_id": "88256", "address": "Số nhà 105, Phường Mai Động, Hà Nội",
                 "pick_tel": "0987654321", "pick_name": "Kho chính"}]}
        if path.endswith("/services/shipment/fee"):
            for k in ("province", "ward", "weight"):
                if not q.get(k):
                    return {"success": False, "message": f"Thiếu tham số {k}"}
            if not q.get("pick_address_id") and not (q.get("pick_province") and q.get("pick_ward")):
                return {"success": False, "message": "Thiếu địa chỉ lấy hàng"}
            w = int(q["weight"])
            fee = 22_000 + 5_000 * max(math.ceil(w / 500) - 1, 0)
            return {"success": True, "message": "", "fee": {
                "name": "area1", "fee": fee, "insurance_fee": int(int(q.get("value") or 0) * 0.005), "delivery": True,
                "extFees": []}}
        if path.endswith("/services/shipment/order"):
            o, products = body.get("order") or {}, body.get("products") or []
            if not o or not products:
                return {"success": False, "message": "Chưa có thông tin order"}
            for k in ("id", "name", "tel", "address", "province", "ward", "pick_money", "value"):
                if o.get(k) in (None, ""):
                    return {"success": False, "message": f"Thiếu trường {k}"}
            if not (o.get("street") or o.get("hamlet")):
                return {"success": False, "message": "Thiếu street hoặc hamlet"}
            if any(v["client_code"] == o["id"] for v in self.orders.values()):
                code = next(c for c, v in self.orders.items() if v["client_code"] == o["id"])
                return {"success": False, "message": "Mã đơn hàng của bạn đã tồn tại trên hệ thống GHTK",
                        "error": {"code": "ORDER_ID_EXIST", "partner_id": o["id"], "ghtk_label": code,
                                  "status": self.orders[code]["status"]}}
            self._seq += 1
            code = f"S1.A1.{2000000000 + self._seq}"
            self.orders[code] = {"client_code": o["id"], "status": "2", "request": body}
            return {"success": True, "message": "", "order": {
                "partner_id": o["id"], "label": code, "area": "1", "fee": "30400", "insurance_fee": "15000",
                "tracking_id": 2000000000 + self._seq, "estimated_pick_time": "Sáng 2026-12-15",
                "estimated_deliver_time": "Chiều 2026-12-16", "products": [], "status_id": 2}}
        if "/services/shipment/cancel/" in path:
            code = path.rsplit("/", 1)[-1]
            o = self.orders.get(code)
            if o is None:
                return {"success": False, "message": "Không tìm thấy đơn hàng"}
            if o["status"] == "-1":
                return {"success": False, "message": "Đơn hàng đã đã ở trạng thái hủy"}
            if o["status"] not in ("1", "2", "12"):
                return {"success": False, "message": "Đơn đã lấy hàng, không thể hủy đơn."}
            o["status"] = "-1"
            return {"success": True, "message": "", "log_id": "mock"}
        if "/services/shipment/v2/" in path:
            code = path.rsplit("/", 1)[-1]
            o = self.orders.get(code)
            if o is None:
                return {"success": False, "message": "Không tìm thấy đơn hàng"}
            return {"success": True, "message": "", "order": {
                "label_id": code, "partner_id": o["client_code"], "status": o["status"], "status_text": "",
                "modified": (_carrier_now() + timedelta(hours=7)).strftime("%Y-%m-%d %H:%M:%S"), "message": "", "ship_money": "30400",
                "pick_money": (o["request"].get("order") or {}).get("pick_money", 0)}}
        return {"success": False, "message": "not found"}


_MOCKS: dict[str, MockCarrier] = {}


def get_mock(provider: str) -> MockCarrier:
    if provider not in _MOCKS:
        _MOCKS[provider] = MockCarrier(provider)
    return _MOCKS[provider]


def reset_mocks() -> None:
    _MOCKS.clear()


def mock_transport(provider: str) -> Transport:
    return get_mock(provider)
