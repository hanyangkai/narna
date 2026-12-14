"""Offline Lazada stand-in (NANA_SHOP_MODE=mock) returning the documented response shapes of the LAZOP endpoints
Nana uses, with refresh-token rotation and per-region routing."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import urlencode

from ..marketplace.base import MarketplaceError, ReauthRequired

MOCK_CODE = "mock-lazada-code"
MOCK_SELLER_ID = "100094063"


def _lz_time(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone(timedelta(hours=7))).strftime("%Y-%m-%d %H:%M:%S +0700")


class MockLazadaClient:
    def __init__(self, clock: Callable[[], float] = time.time):
        self._clock = clock
        self.reset()

    def reset(self) -> None:
        now = self._clock()
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.sent: list[dict[str, Any]] = []
        self.regions_seen: list[str] = []
        self._n = 0
        self._access = ""
        self._refresh = ""
        self.fail_next_with: MarketplaceError | None = None
        self.orders: dict[str, dict[str, Any]] = {
            "260422900198363": self._order("260422900198363", ["pending"], now - 1800),
            "260422900198364": self._order("260422900198364", ["delivered", "delivered"], now - 86400 * 2, units=2),
            "260422900198365": self._order("260422900198365", ["canceled"], now - 86400),
            "260422900198366": self._order("260422900198366", ["unpaid"], now - 600),
            "260422900198367": self._order("260422900198367", ["shipped"], now - 7200, masked=True),
        }
        self.items = {
            "260422900198363": [self._item("260422900198363", "SKU-A", "Áo sơ mi trắng", 199000)],
            "260422900198364": [self._item("260422900198364", "SKU-B", "Ví da nam", 250000),
                                self._item("260422900198364", "SKU-B", "Ví da nam", 250000)],
            "260422900198365": [self._item("260422900198365", "SKU-A", "Áo sơ mi trắng", 199000)],
            "260422900198366": [self._item("260422900198366", "SKU-A", "Áo sơ mi trắng", 199000)],
            "260422900198367": [self._item("260422900198367", "SKU-C", "Nón lưỡi trai", 99000)],
        }
        self.products = [
            {"item_id": 5001, "status": "Active", "primary_category": 1, "attributes": {"name": "Áo sơ mi trắng"},
             "skus": [{"SkuId": 1, "SellerSku": "SKU-A-S", "Status": "active", "quantity": 10, "price": 249000,
                       "special_price": 199000, "saleProp": {"size": "S"}},
                      {"SkuId": 2, "SellerSku": "SKU-A-M", "Status": "active", "quantity": 7, "price": 249000,
                       "special_price": 0, "saleProp": {"size": "M"}}]},
            {"item_id": 5002, "status": "Active", "primary_category": 1, "attributes": {"name": "Ví da nam"},
             "skus": [{"SkuId": 3, "SellerSku": "SKU-B", "Status": "active", "quantity": 0, "price": 250000}]},
            {"item_id": 5003, "status": "Active", "primary_category": 1, "attributes": {"name": "Sản phẩm ngừng bán"},
             "skus": [{"SkuId": 4, "SellerSku": "SKU-X", "Status": "inactive", "quantity": 3, "price": 10000}]},
        ]
        self.sessions = [
            {"session_id": "100094063_2_1011822749_1_103", "buyer_id": 1011822749, "title": "khach_lazada",
             "summary": "Shop còn hàng không?", "unread_count": 1, "last_message_time": int(now * 1000) - 60000,
             "last_message_id": "m2"},
        ]
        self.messages = {
            "100094063_2_1011822749_1_103": [
                {"message_id": "m2", "session_id": "100094063_2_1011822749_1_103", "from_account_type": 1,
                 "to_account_type": 2, "from_account_id": "1011822749", "to_account_id": "100094063", "template_id": 1,
                 "type": 1, "content": '{"txt":"Áo sơ mi trắng còn size M không shop?"}',
                 "send_time": int(now * 1000) - 60000, "auto_reply": False, "site_id": "VN", "status": 0},
                {"message_id": "m1", "session_id": "100094063_2_1011822749_1_103", "from_account_type": 1,
                 "to_account_type": 2, "from_account_id": "1011822749", "to_account_id": "100094063", "template_id": 1,
                 "type": 1, "content": '{"txt":"Chào shop"}', "send_time": int(now * 1000) - 120000,
                 "auto_reply": False, "site_id": "VN", "status": 0},
            ]
        }

    # ---- fixtures -------------------------------------------------------------------
    def _order(self, oid: str, statuses: list[str], updated: float, units: int = 1, masked: bool = False) -> dict[str, Any]:
        addr = ({"first_name": "N***", "last_name": "", "phone": "******12", "address1": "******", "address3": "",
                 "address4": "", "address5": "", "city": ""} if masked else
                {"first_name": "Trần", "last_name": "Thị Bình", "phone": "0987654321", "address1": "45 Nguyễn Huệ",
                 "address3": "Hồ Chí Minh", "address4": "Hồ Chí Minh", "address5": "Phường Bến Nghé", "city": "Hồ Chí Minh",
                 "country": "VN"})
        return {"order_id": int(oid), "order_number": int(oid), "statuses": statuses, "created_at": _lz_time(updated - 3600),
                "updated_at": _lz_time(updated), "price": "199000.00", "shipping_fee": "20000.00", "voucher": "0.00",
                "payment_method": "COD", "items_count": units, "buyer_note": "Gọi trước khi giao",
                "address_shipping": addr, "address_billing": addr, "customer_first_name": addr["first_name"],
                "customer_last_name": addr["last_name"]}

    def _item(self, oid: str, sku: str, name: str, paid: int) -> dict[str, Any]:
        return {"order_id": int(oid), "order_item_id": 1, "sku": sku, "shop_sku": sku + "_VN", "name": name,
                "item_price": str(paid), "paid_price": f"{paid}.00", "product_id": "5001", "status": "ok",
                "currency": "VND", "variation": ""}

    def expire_access_token(self) -> None:
        self._access = "revoked-" + self._access

    def set_status(self, oid: str, statuses: list[str]) -> None:
        self.orders[oid]["statuses"] = statuses
        self.orders[oid]["updated_at"] = _lz_time(self._clock())

    # ---- plumbing -----------------------------------------------------------------------
    def _log(self, name: str, region: str = "", **kw: Any) -> None:
        self.calls.append((name, kw))
        if region:
            self.regions_seen.append(region)

    def _issue(self) -> dict[str, Any]:
        self._n += 1
        self._access, self._refresh = f"mock-lz-access-{self._n}", f"mock-lz-refresh-{self._n}"
        return {
            "code": "0", "access_token": self._access, "refresh_token": self._refresh, "expires_in": 604800,
            "refresh_expires_in": 2592000, "country": "vn", "account_platform": "seller_center", "account": "seller@example.com",
            "country_user_info": [{"country": "vn", "seller_id": MOCK_SELLER_ID, "user_id": "7001", "short_code": "VN2BXYZ"}],
        }

    def _auth(self, access_token: str) -> None:
        if self.fail_next_with is not None:
            e, self.fail_next_with = self.fail_next_with, None
            raise e
        if not access_token or access_token != self._access:
            raise MarketplaceError("Lazada rejected the access token: IllegalAccessToken", "token_invalid", 401)

    # ---- authorization --------------------------------------------------------------------
    def authorize_url(self, redirect_uri: str, state: str) -> str:
        return f"{redirect_uri}?{urlencode({'code': MOCK_CODE, 'state': state})}"

    def create_token(self, code: str) -> dict[str, Any]:
        self._log("create_token", code=code)
        if code != MOCK_CODE:
            raise MarketplaceError("Lazada InvalidCode: code expired or used", "lazada_InvalidCode", 502)
        return self._issue()

    def refresh_token(self, refresh_token: str) -> dict[str, Any]:
        self._log("refresh_token", refresh_token=refresh_token)
        if refresh_token != self._refresh:
            raise ReauthRequired("Lazada refused the refresh token; the seller must authorize again")
        return self._issue()

    # ---- data ------------------------------------------------------------------------------
    def get_seller(self, access_token: str, region: str) -> dict[str, Any]:
        self._auth(access_token)
        self._log("get_seller", region)
        return {"code": "0", "data": {"name": "Mock Lazada Shop VN", "seller_id": int(MOCK_SELLER_ID), "short_code": "VN2BXYZ",
                                       "location": "Ho Chi Minh", "status": "ACTIVE", "cb": False}}

    def get_orders(self, access_token: str, region: str, *, update_after: str, update_before: str,
                   offset: int = 0, limit: int = 100) -> dict[str, Any]:
        self._auth(access_token)
        self._log("get_orders", region, update_after=update_after, offset=offset)
        after = datetime.fromisoformat(update_after)
        before = datetime.fromisoformat(update_before)
        rows = []
        for o in self.orders.values():
            ts = datetime.strptime(o["updated_at"], "%Y-%m-%d %H:%M:%S %z")
            if after <= ts <= before:
                rows.append(o)
        page = rows[offset:offset + limit]
        return {"code": "0", "data": {"countTotal": len(rows), "count": len(page), "orders": page}}

    def get_order(self, access_token: str, region: str, order_id: str) -> dict[str, Any]:
        self._auth(access_token)
        self._log("get_order", region, order_id=order_id)
        return {"code": "0", "data": self.orders.get(str(order_id))}

    def get_orders_items(self, access_token: str, region: str, order_ids: list[str]) -> dict[str, Any]:
        self._auth(access_token)
        self._log("get_orders_items", region, order_ids=list(order_ids))
        if len(order_ids) > 50:
            raise MarketplaceError("Lazada: order_ids limit is 50", "lazada_E019", 502)
        return {"code": "0", "data": [
            {"order_id": int(i), "order_number": int(i), "order_items": self.items.get(str(i), [])} for i in order_ids]}

    def get_products(self, access_token: str, region: str, *, offset: int = 0, limit: int = 50) -> dict[str, Any]:
        self._auth(access_token)
        self._log("get_products", region, offset=offset)
        page = self.products[offset:offset + limit]
        return {"code": "0", "data": {"total_products": len(self.products), "products": page}}

    # ---- IM ----------------------------------------------------------------------------------
    def im_sessions(self, access_token: str, region: str, start_time: int, page_size: int = 20,
                    last_session_id: str | None = None) -> dict[str, Any]:
        self._auth(access_token)
        self._log("im_sessions", region)
        return {"success": True, "err_code": "0", "err_message": "SUCCESS", "data": {
            "has_more": False, "next_start_time": 0, "last_session_id": None, "session_list": self.sessions}}

    def im_messages(self, access_token: str, region: str, session_id: str, start_time: int, page_size: int = 20,
                    last_message_id: str | None = None) -> dict[str, Any]:
        self._auth(access_token)
        self._log("im_messages", region, session_id=session_id)
        return {"success": True, "err_code": "0", "err_message": "SUCCESS", "data": {
            "has_more": False, "next_start_time": 0, "message_list": self.messages.get(session_id, [])}}

    def im_send_text(self, access_token: str, region: str, session_id: str, text: str) -> dict[str, Any]:
        self._auth(access_token)
        self._log("im_send_text", region, session_id=session_id)
        mid = f"out-{len(self.sent) + 1}"
        self.sent.append({"session_id": session_id, "text": text, "message_id": mid})
        return {"success": True, "err_code": "0", "err_message": "SUCCESS",
                "data": {"message_id": mid, "template_id": 1, "current_time": int(self._clock() * 1000)}}
