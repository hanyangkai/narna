"""GHTK (Giao Hàng Tiết Kiệm) Open API adapter.

Docs (verified 2026-12-14): https://docs.giaohangtietkiem.vn/ — pages under /docs/submit-order/:
`submit-order-express` (create), `calculate-shipping-fee`, `api-cancel-order`, `tracking-status`, `webhook`,
`api-get-pick-addresses`.

Auth is a `Token` header plus `X-Client-Source: <partner code>`. GHTK publishes no province/ward master-data
API (addresses are free-text names; province + ward are required, district is optional) and its webhook has
no signature (the doc's example callback URL carries `?hash=XXX`), so callbacks are authenticated with a
per-connection secret in that `hash` query parameter.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote, urlencode

from .. import config
from ..http import HttpError
from .base import (
    CANCELED, CREATED, DELIVERED, DELIVERING, DELIVERY_FAILED, EXCEPTION, PICKED, PICKING, PICKUP_FAILED, RETURNED,
    RETURNING, Created, Credentials, ProviderError, Quote, ShipmentRequest, ShippingProvider, TrackingUpdate, clip,
)

BASE = "https://services.giaohangtietkiem.vn"
_VN = timezone(timedelta(hours=7))

STATUS_MAP: dict[int, str | None] = {
    -1: CANCELED,
    1: CREATED,
    2: CREATED,
    3: PICKED,
    4: DELIVERING,
    5: DELIVERED,
    6: DELIVERED,  # đã đối soát: still delivered
    7: PICKUP_FAILED,
    8: None,  # hoãn lấy hàng: informational, order is still waiting for pickup
    9: DELIVERY_FAILED,
    10: DELIVERING,  # delay giao hàng
    11: RETURNED,
    12: PICKING,
    13: EXCEPTION,  # đơn hàng bồi hoàn
    20: RETURNING,
    21: RETURNED,
    # Shipper-reported codes are informational only per the GHTK docs, not order states.
    123: None, 127: None, 128: None, 45: None, 49: None, 410: None,
}


def _int(v: Any) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def parse_time(s: Any) -> datetime | None:
    if not s or not isinstance(s, str):
        return None
    try:
        dt = datetime.fromisoformat(s.strip().replace(" ", "T"))
    except ValueError:
        return None
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=_VN).astimezone(timezone.utc)


class GHTKProvider(ShippingProvider):
    key = "ghtk"
    title = "Giao Hàng Tiết Kiệm (GHTK)"
    supports_master_data = False
    docs_url = "https://docs.giaohangtietkiem.vn/"
    credential_fields = (
        {"name": "token", "label": "API Token", "secret": True, "required": True},
        {"name": "shop_ref", "label": "Mã đối tác (X-Client-Source)", "secret": False, "required": True},
    )
    access_requirements = (
        "Tài khoản GHTK đã đăng ký dịch vụ kết nối API (khachhang.giaohangtietkiem.vn → Cài đặt → Kết nối API, "
        "hoặc đăng ký tại ghtk.vn/for-business). Cần API Token và Mã đối tác (PARTNER_CODE) gửi trong header "
        "X-Client-Source. Webhook cấu hình do GHTK/đối tác thiết lập URL callback."
    )

    def __init__(self, creds: Credentials, transport):
        super().__init__(creds, transport)
        self.base = config.env("NANA_GHTK_BASE_URL").rstrip("/") or BASE

    # ---- transport ------------------------------------------------------------------
    def _headers(self) -> dict[str, str]:
        h = {"Token": self.creds.token}
        if self.creds.shop_ref:
            h["X-Client-Source"] = str(self.creds.shop_ref)
        return h

    def _call(self, method: str, path: str, payload: dict[str, Any] | None = None,
              query: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self.base}{path}" + (f"?{urlencode(query)}" if query else "")
        try:
            body = self.transport(method, url, payload, self._headers())
        except HttpError as e:
            if e.status in (401, 403):
                raise ProviderError("GHTK từ chối token/mã đối tác", code="auth_failed", status=401) from e
            raise ProviderError(e.body[:200] or f"HTTP {e.status}", code="ghtk_error") from e
        except (OSError, ValueError) as e:  # URLError / timeout / non-JSON body
            raise ProviderError(f"Không kết nối được tới GHTK: {e}", code="network_error", status=502) from e
        if not isinstance(body, dict):
            raise ProviderError("GHTK trả về dữ liệu không hợp lệ", code="ghtk_error")
        if body.get("success") is False:
            msg = str(body.get("message") or "GHTK báo lỗi")
            err = body.get("error") or {}
            code = str(err.get("code") or "ghtk_error").lower()
            if "token" in msg.lower() and ("không hợp lệ" in msg.lower() or "invalid" in msg.lower()):
                code = "auth_failed"
            raise ProviderError(msg, code=code, status=401 if code == "auth_failed" else 422)
        return body

    # ---- connection / master data -----------------------------------------------------
    def list_pickup_points(self) -> list[dict[str, Any]]:
        body = self._call("GET", "/services/shipment/list_pick_add")
        return [{"id": str(d.get("pick_address_id", "")), "name": d.get("pick_name", ""),
                 "phone": d.get("pick_tel", ""), "address": d.get("address", "")} for d in body.get("data") or []]

    def check_connection(self) -> dict[str, Any]:
        return {"pickup_points": self.list_pickup_points()}

    # ---- shipping ---------------------------------------------------------------------
    @staticmethod
    def _pickup_ok(pk: dict[str, Any]) -> bool:
        return bool(pk.get("address_id")) or all(pk.get(k) for k in ("address", "province", "ward"))

    def quote(self, req: ShipmentRequest) -> Quote:
        pk, to = req.pickup or {}, req.to
        if not self._pickup_ok(pk):
            raise ProviderError("Chưa cấu hình địa chỉ lấy hàng cho GHTK", code="pickup_required", status=422)
        q: dict[str, Any] = {
            "province": to.province, "ward": to.ward, "address": to.street, "weight": max(req.parcel.weight_g, 1),
            "value": req.insurance_value, "transport": req.transport,
        }
        if to.district:
            q["district"] = to.district
        if pk.get("address_id"):
            q["pick_address_id"] = pk["address_id"]
        else:
            q.update(pick_province=pk["province"], pick_ward=pk["ward"], pick_address=pk["address"])
            if pk.get("district"):
                q["pick_district"] = pk["district"]
        fee = self._call("GET", "/services/shipment/fee", query=q).get("fee") or {}
        return Quote(
            provider=self.key, total_fee=int(fee.get("fee") or 0), service_fee=int(fee.get("fee") or 0),
            insurance_fee=int(fee.get("insurance_fee") or 0), deliverable=bool(fee.get("delivery", True)), raw=fee,
        )

    def create(self, req: ShipmentRequest) -> Created:
        pk, to, p = req.pickup or {}, req.to, req.parcel
        if not self._pickup_ok(pk):
            raise ProviderError("Chưa cấu hình địa chỉ lấy hàng cho GHTK", code="pickup_required", status=422)
        n = max(len(p.items), 1)
        products = [{
            "name": clip(str(it.get("name", "Hàng hóa")), 200),
            "weight": round(int(it.get("weight_g") or p.weight_g // n) / 1000, 3),
            "quantity": max(int(it.get("qty") or 1), 1), "price": int(it.get("unit_price") or 0),
        } for it in p.items] or [{"name": "Hàng hóa", "weight": round(p.weight_g / 1000, 3), "quantity": 1}]
        order: dict[str, Any] = {
            "id": req.client_code, "pick_name": pk.get("name") or "Shop", "pick_tel": pk.get("phone", ""),
            "pick_money": req.cod_amount, "name": to.name, "tel": to.phone, "address": to.street,
            "province": to.province, "ward": to.ward, "hamlet": "Khác", "is_freeship": 1 if req.payer == "shop" else 0,
            "value": req.insurance_value, "note": clip(req.note, 120), "transport": req.transport,
            "pick_option": "cod", "use_return_address": 0,
        }
        if to.district:
            order["district"] = to.district
        if pk.get("address_id"):
            order["pick_address_id"] = pk["address_id"]
        for k_src, k_dst in (("address", "pick_address"), ("province", "pick_province"), ("ward", "pick_ward"),
                             ("district", "pick_district")):
            if pk.get(k_src):
                order[k_dst] = pk[k_src]
        body = self._call("POST", "/services/shipment/order", {"products": products, "order": order})
        o = body.get("order") or {}
        label = o.get("label") or o.get("tracking_id")
        if not label:
            raise ProviderError("GHTK không trả về mã vận đơn", code="no_tracking_code")
        return Created(
            tracking_code=str(label), status=CREATED, raw_status=str(o.get("status_id") or 2),
            fee=_int(o.get("fee")) or 0, expected_delivery=o.get("estimated_deliver_time"), raw=o,
        )

    def cancel(self, tracking_code: str, client_code: str = "") -> None:
        try:
            self._call("POST", f"/services/shipment/cancel/{quote(tracking_code, safe='.')}")
        except ProviderError as e:
            if "đã ở trạng thái hủy" in str(e).lower() or "đã hủy" in str(e).lower():
                return
            raise ProviderError(str(e), code="cannot_cancel", status=409) from e

    def track(self, tracking_code: str, client_code: str = "") -> TrackingUpdate:
        body = self._call("GET", f"/services/shipment/v2/{quote(tracking_code, safe='.')}")
        o = body.get("order") or {}
        sid = _int(o.get("status"))
        return TrackingUpdate(
            tracking_code=str(o.get("label_id") or tracking_code), client_code=str(o.get("partner_id") or ""),
            status=STATUS_MAP.get(sid) if sid is not None else None, raw_status=str(o.get("status") or ""),
            reason=str(o.get("message") or ""), event_time=parse_time(o.get("modified")),
            fee=_int(o.get("ship_money")), cod_amount=_int(o.get("pick_money")),
        )

    # ---- webhook ---------------------------------------------------------------------
    def parse_webhook(self, payload: dict[str, Any]) -> TrackingUpdate | None:
        label = payload.get("label_id")
        sid = _int(payload.get("status_id"))
        if not label or sid is None:
            return None
        return TrackingUpdate(
            tracking_code=str(label), client_code=str(payload.get("partner_id") or ""), event_type="status",
            status=STATUS_MAP.get(sid), raw_status=str(sid), reason=str(payload.get("reason") or ""),
            event_time=parse_time(payload.get("action_time")), fee=_int(payload.get("fee")) or None,
            cod_amount=_int(payload.get("pick_money")),
            raw={"reason_code": payload.get("reason_code") or "", "return_part_package": payload.get("return_part_package")},
        )
