"""GHN (Giao Hàng Nhanh) Express API adapter.

Docs (verified 2026-12-14): https://developer.ghn.vn/en/docs/getting-started/overview
Machine-readable copy:      https://developer.ghn.vn/llms-full.txt

Only the 2-level address model (province + ward, `is_new_to_address: true`) that GHN introduced after the
1 July 2025 administrative merger is used. Auth is a `Token` header (+ `ShopId`); GHN has no webhook signature,
so inbound callbacks are authenticated by a per-connection secret (see service/router).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

from .. import config
from ..http import HttpError
from .base import (
    CANCELED, CREATED, DELIVERED, DELIVERING, DELIVERY_FAILED, EXCEPTION, IN_TRANSIT, PICKED, PICKING, RETURNED,
    RETURNING, Created, Credentials, ProviderError, Quote, ShipmentRequest, ShippingProvider, TrackingUpdate, Unit,
    clip,
)

PROD = "https://online-gateway.ghn.vn/shiip/public-api"
STAGING = "https://dev-online-gateway.ghn.vn/shiip/public-api"

STATUS_MAP: dict[str, str] = {
    "ready_to_pick": CREATED,
    "picking": PICKING,
    "money_collect_picking": PICKING,
    "picked": PICKED,
    "storing": IN_TRANSIT,
    "sorting": IN_TRANSIT,
    "transporting": IN_TRANSIT,
    "delivering": DELIVERING,
    "money_collect_delivering": DELIVERING,
    "delivered": DELIVERED,
    "delivery_fail": DELIVERY_FAILED,
    "waiting_to_return": RETURNING,
    "return": RETURNING,
    "return_transporting": RETURNING,
    "return_sorting": RETURNING,
    "returning": RETURNING,
    "return_fail": RETURNING,
    "returned": RETURNED,
    "cancel": CANCELED,
    "exception": EXCEPTION,
    "lost": EXCEPTION,
    "damage": EXCEPTION,
    "scrap": EXCEPTION,
}


def parse_iso(s: Any) -> datetime | None:
    if not s or not isinstance(s, str):
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class GHNProvider(ShippingProvider):
    key = "ghn"
    title = "Giao Hàng Nhanh (GHN)"
    supports_master_data = True
    docs_url = "https://developer.ghn.vn/en/docs/getting-started/overview"
    credential_fields = (
        {"name": "token", "label": "Token API", "secret": True, "required": True},
        {"name": "shop_ref", "label": "ShopId", "secret": False, "required": False},
    )
    access_requirements = (
        "Tài khoản GHN Express. Tự lấy Token tại developer.ghn.vn → Quản lý token (OTP gửi về SĐT chủ tài khoản), "
        "ShopId trong thông tin tài khoản. Môi trường thử nghiệm (developer.ghn.dev) dùng token riêng."
    )

    def __init__(self, creds: Credentials, transport):
        super().__init__(creds, transport)
        self.base = config.env("NANA_GHN_BASE_URL").rstrip("/") or (STAGING if creds.sandbox else PROD)

    # ---- transport ------------------------------------------------------------------
    def _headers(self, with_shop: bool = True) -> dict[str, str]:
        h = {"Token": self.creds.token}
        if with_shop and self.creds.shop_ref:
            h["ShopId"] = str(self.creds.shop_ref)
        return h

    def _call(self, method: str, path: str, payload: dict[str, Any] | None = None,
              query: dict[str, Any] | None = None, with_shop: bool = True) -> Any:
        url = f"{self.base}{path}" + (f"?{urlencode(query)}" if query else "")
        try:
            body = self.transport(method, url, payload, self._headers(with_shop))
        except HttpError as e:
            raise self._error(e) from e
        except (OSError, ValueError) as e:  # URLError / timeout / non-JSON body
            raise ProviderError(f"Không kết nối được tới GHN: {e}", code="network_error", status=502) from e
        if isinstance(body, dict) and int(body.get("code") or 200) != 200:
            raise ProviderError(str(body.get("message") or body), code=str(body.get("code_message") or "ghn_error"),
                                status=400)
        return body.get("data") if isinstance(body, dict) else body

    @staticmethod
    def _error(e: HttpError) -> ProviderError:
        msg, code = e.body[:200], "ghn_error"
        try:
            j = json.loads(e.body)
            msg = str(j.get("code_message_value") or j.get("message") or msg)
            code = str(j.get("code_message") or code)
        except (json.JSONDecodeError, AttributeError):
            pass
        if e.status in (401, 403):
            return ProviderError(f"GHN từ chối token/quyền truy cập: {msg}", code="auth_failed", status=401)
        return ProviderError(msg, code=code.lower(), status=422 if e.status == 400 else 502)

    # ---- connection / master data ---------------------------------------------------
    def list_shops(self) -> list[dict[str, Any]]:
        data = self._call("GET", "/v2/shop/all", query={"offset": 0, "limit": 50}, with_shop=False) or {}
        return [s for s in (data.get("shops") or []) if s.get("status", 1) == 1]

    def check_connection(self) -> dict[str, Any]:
        shops = self.list_shops()
        wanted = str(self.creds.shop_ref or "")
        shop = next((s for s in shops if str(s.get("_id")) == wanted), None) if wanted else None
        return {
            "shops": [{"id": s["_id"], "name": s.get("name", ""), "address": s.get("address", ""),
                       "phone": s.get("phone", "")} for s in shops],
            "shop": ({"id": shop["_id"], "name": shop.get("name", ""), "address": shop.get("address", "")}
                     if shop else None),
        }

    @staticmethod
    def _unit(d: dict[str, Any]) -> Unit:
        return Unit(id=d.get("_id"), name=d.get("name", ""), aliases=tuple(d.get("extension_names") or ()),
                    parent_id=d.get("parent_id"))

    def list_provinces(self) -> list[Unit]:
        data = self._call("GET", "/v3/master-data/province/all", query={"offset": 0, "limit": 200}) or []
        return [self._unit(d) for d in data if d.get("status", 1) == 1]

    def list_wards(self, province_id: int) -> list[Unit]:
        data = self._call("GET", "/v3/master-data/ward/all-by-province-id",
                          query={"province_id": province_id, "offset": 0, "limit": 200}) or []
        return [self._unit(d) for d in data if d.get("status", 1) == 1]

    # ---- shipping ---------------------------------------------------------------------
    MAX_COD = 50_000_000
    MAX_INSURANCE = 5_000_000

    def _limits(self, req: ShipmentRequest) -> int:
        if req.cod_amount > self.MAX_COD:
            raise ProviderError("GHN giới hạn COD tối đa 50.000.000đ/đơn", code="cod_too_high", status=422)
        if req.parcel.weight_g > 50_000:
            raise ProviderError("GHN giới hạn khối lượng tối đa 50kg/đơn", code="weight_too_high", status=422)
        return min(req.insurance_value, self.MAX_INSURANCE)

    @staticmethod
    def _service_type(weight_g: int) -> int:
        return 5 if weight_g >= 20_000 else 2

    def _items(self, req: ShipmentRequest, heavy: bool) -> list[dict[str, Any]]:
        out = []
        n = max(len(req.parcel.items), 1)
        for it in req.parcel.items:
            row: dict[str, Any] = {"name": clip(str(it.get("name", "Hàng hóa")), 512),
                                   "quantity": max(int(it.get("qty") or 1), 1),
                                   "price": int(it.get("unit_price") or 0)}
            if heavy:  # service_type_id=5 needs per-item weight and dimensions
                row.update(weight=int(it.get("weight_g") or req.parcel.weight_g // n), length=req.parcel.length_cm,
                           width=req.parcel.width_cm, height=req.parcel.height_cm)
            out.append(row)
        return out

    def quote(self, req: ShipmentRequest) -> Quote:
        p, to = req.parcel, req.to
        insurance = self._limits(req)
        if not to.ward_id:
            raise ProviderError("Chưa xác định được phường/xã theo danh mục GHN", code="address_unresolved", status=422)
        weight = max(p.weight_g, 1)
        heavy = weight >= 20_000
        body: dict[str, Any] = {
            "service_type_id": self._service_type(weight), "weight": weight, "length": p.length_cm,
            "width": p.width_cm, "height": p.height_cm, "insurance_value": insurance,
            "cod_value": req.cod_amount, "is_new_to_address": True, "to_ward_id_v2": to.ward_id,
            "to_address_v2": to.full_address(),
        }
        if heavy:
            body["items"] = self._items(req, True)
        d = self._call("POST", "/v2/shipping-order/fee", body) or {}
        return Quote(
            provider=self.key, total_fee=int(d.get("total") or 0), service_fee=int(d.get("service_fee") or 0),
            insurance_fee=int(d.get("insurance_fee") or 0), cod_fee=int(d.get("cod_fee") or 0), raw=d,
        )

    def create(self, req: ShipmentRequest) -> Created:
        p, to = req.parcel, req.to
        insurance = self._limits(req)
        weight = max(p.weight_g, 1)
        heavy = weight >= 20_000
        content = "; ".join(f"{i.get('name', '')} x{i.get('qty', 1)}" for i in p.items) or "Hàng hóa"
        body: dict[str, Any] = {
            "payment_type_id": 1 if req.payer == "shop" else 2,
            "required_note": req.required_note,
            "client_order_code": clip(req.client_code, 50),
            "to_name": clip(to.name, 1024), "to_phone": to.phone, "to_address": clip(to.full_address(), 1024),
            "to_ward_name": to.ward, "to_district_name": "", "to_province_name": to.province,
            "is_new_to_address": True,
            "cod_amount": req.cod_amount, "insurance_value": insurance, "order_value": insurance,
            "content": clip(content, 2000), "note": clip(req.note, 5000),
            "weight": weight, "length": p.length_cm, "width": p.width_cm, "height": p.height_cm,
            "service_type_id": self._service_type(weight),
            "items": self._items(req, heavy),
        }
        d = self._call("POST", "/v2/shipping-order/create", body) or {}
        code = d.get("order_code")
        if not code:
            raise ProviderError("GHN không trả về mã vận đơn", code="no_tracking_code")
        return Created(tracking_code=str(code), status=CREATED, raw_status="ready_to_pick",
                       fee=int(d.get("total_fee") or 0), expected_delivery=d.get("expected_delivery_time"), raw=d)

    def cancel(self, tracking_code: str, client_code: str = "") -> None:
        res = self._call("POST", "/v2/switch-status/cancel", {
            "order_codes": [tracking_code], "reason_code": "GHN-CANCEL-OTHER", "reason": "Shop hủy đơn trên NaNa",
        }) or []
        row = next((r for r in res if r.get("order_code") == tracking_code), res[0] if res else {})
        if not row.get("result", False):
            raise ProviderError(str(row.get("message") or "GHN không cho hủy đơn ở trạng thái hiện tại"),
                                code="cannot_cancel", status=409)

    def track(self, tracking_code: str, client_code: str = "") -> TrackingUpdate:
        d = self._call("GET", "/v2/shipping-order/detail", query={"order_code": tracking_code}) or {}
        raw = str(d.get("status") or "")
        return TrackingUpdate(
            tracking_code=str(d.get("order_code") or tracking_code), client_code=str(d.get("client_order_code") or ""),
            status=STATUS_MAP.get(raw), raw_status=raw, event_time=parse_iso(d.get("updated_date")),
            cod_amount=d.get("cod_amount"), raw={"leadtime": d.get("leadtime")},
        )

    # ---- webhook ---------------------------------------------------------------------
    def parse_webhook(self, payload: dict[str, Any]) -> TrackingUpdate | None:
        code = payload.get("OrderCode")
        if not code:
            return None
        etype = str(payload.get("Type") or "")
        raw = str(payload.get("Status") or "")
        upd = TrackingUpdate(
            tracking_code=str(code), client_code=str(payload.get("ClientOrderCode") or ""), raw_status=raw,
            reason=str(payload.get("Reason") or ""), event_time=parse_iso(payload.get("Time")),
            raw={"type": etype, "reason_code": payload.get("ReasonCode") or ""},
        )
        if etype == "switch_status":
            upd.event_type, upd.status = "status", STATUS_MAP.get(raw)
        elif etype == "update_fee":
            upd.event_type = "fee"
            total = int(payload.get("TotalFee") or 0)
            upd.fee = total or None
        elif etype == "update_cod":
            upd.event_type, upd.cod_amount = "cod", int(payload.get("CODAmount") or 0)
        else:  # create / cod transfer / update_weight / ...: acknowledge, nothing to apply
            upd.event_type = "other"
        return upd
