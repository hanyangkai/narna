"""Offline Shopee stand-in used when NANA_SHOP_MODE=mock. Mirrors the *real* response shapes of the
v2 endpoints Nana calls (field names taken from the official API reference) and enforces the rules that
matter for correctness: single-use rotating refresh tokens and 4-hour access tokens."""

from __future__ import annotations

import time
from typing import Any, Callable
from urllib.parse import urlencode

from ..marketplace.base import MarketplaceError, ReauthRequired

MOCK_CODE = "mock-code"
MOCK_SHOP_ID = "20001001"


class MockShopeeClient:
    def __init__(self, clock: Callable[[], float] = time.time):
        self._clock = clock
        self.reset()

    # ---- test hooks ----------------------------------------------------------------
    def reset(self) -> None:
        now = int(self._clock())
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.replies: list[dict[str, Any]] = []
        self._n = 0
        self._access = ""
        self._refresh = ""
        self.fail_next_with: MarketplaceError | None = None
        self.auth_expire_time = now + 90 * 86400
        self.orders: dict[str, dict[str, Any]] = {
            "2612140AAA111": self._order("2612140AAA111", "READY_TO_SHIP", now - 3600, 2, cod=True),
            "2612130BBB222": self._order("2612130BBB222", "COMPLETED", now - 86400 * 2, 1),
            "2612120CCC333": self._order("2612120CCC333", "CANCELLED", now - 86400 * 3, 1),
            "2612140DDD444": self._order("2612140DDD444", "UNPAID", now - 600, 1),
            "2612140EEE555": self._order("2612140EEE555", "SHIPPED", now - 7200, 1, masked=True),
        }
        self.items: dict[int, dict[str, Any]] = {
            9001: {"item_id": 9001, "item_name": "Áo thun cotton basic", "item_sku": "AT-01", "item_status": "NORMAL",
                   "has_model": False, "price_info": [{"currency": "VND", "original_price": 199000, "current_price": 149000}],
                   "stock_info_v2": {"summary_info": {"total_available_stock": 42}}},
            9002: {"item_id": 9002, "item_name": "Túi vải canvas", "item_sku": "TV-02", "item_status": "NORMAL",
                   "has_model": False, "price_info": [{"currency": "VND", "original_price": 89000, "current_price": 89000}],
                   "stock_info_v2": {"summary_info": {"total_available_stock": 0}}},
            9003: {"item_id": 9003, "item_name": "Bình giữ nhiệt 500ml", "item_sku": "BG-03", "item_status": "NORMAL",
                   "has_model": True, "stock_info_v2": {"summary_info": {"total_available_stock": 30}}},
        }
        self.models: dict[int, dict[str, Any]] = {
            9003: {
                "tier_variation": [{"name": "Màu", "option_list": [{"option": "Đen"}, {"option": "Trắng"}]}],
                "model": [
                    {"model_id": 93001, "tier_index": [0], "model_sku": "BG-03-D", "model_status": "MODEL_NORMAL",
                     "price_info": [{"currency": "VND", "original_price": 259000, "current_price": 239000}],
                     "stock_info_v2": {"summary_info": {"total_available_stock": 20}}},
                    {"model_id": 93002, "tier_index": [1], "model_sku": "BG-03-T", "model_status": "MODEL_NORMAL",
                     "price_info": [{"currency": "VND", "original_price": 259000, "current_price": 259000}],
                     "stock_info_v2": {"summary_info": {"total_available_stock": 10}}},
                    {"model_id": 93003, "tier_index": [1], "model_sku": "BG-03-X", "model_status": "MODEL_UNAVAILABLE",
                     "price_info": [{"currency": "VND", "original_price": 1, "current_price": 1}],
                     "stock_info_v2": {"summary_info": {"total_available_stock": 5}}},
                ],
            }
        }
        self.comments: list[dict[str, Any]] = [
            {"comment_id": 7001, "comment": "Áo mặc rất thoải mái, giao nhanh!", "buyer_username": "khach_a",
             "order_sn": "2612130BBB222", "item_id": 9001, "model_id": 0, "create_time": now - 3600, "rating_star": 5,
             "editable": "EDITABLE", "hidden": False},
            {"comment_id": 7002, "comment": "Hàng giao chậm và đóng gói sơ sài. Liên hệ 0909 999 999 để đền bù.",
             "buyer_username": "khach_b", "order_sn": "2612120CCC333", "item_id": 9002, "model_id": 0,
             "create_time": now - 7200, "rating_star": 2, "editable": "EDITABLE", "hidden": False},
            {"comment_id": 7003, "comment": "Ok", "buyer_username": "khach_c", "order_sn": "2612110FFF666",
             "item_id": 9001, "model_id": 0, "create_time": now - 86400, "rating_star": 4, "editable": "EXPIRED",
             "hidden": False, "comment_reply": {"reply": "Cảm ơn bạn!", "hidden": False, "create_time": now - 80000}},
        ]

    def expire_access_token(self) -> None:
        """Simulate Shopee rejecting the current access token (forces the refresh-and-retry path)."""
        self._access = "revoked-" + self._access

    def set_order_status(self, sn: str, status: str) -> None:
        self.orders[sn]["order_status"] = status
        self.orders[sn]["update_time"] = int(self._clock())

    def _order(self, sn: str, status: str, updated: int, n_items: int, cod: bool = False, masked: bool = False) -> dict[str, Any]:
        items = [
            {"item_id": 9001, "item_name": "Áo thun cotton basic", "item_sku": "AT-01", "model_id": 0, "model_name": "Size M",
             "model_sku": "AT-01-M", "model_quantity_purchased": 2, "model_original_price": 199000,
             "model_discounted_price": 149000},
            {"item_id": 9002, "item_name": "Túi vải canvas", "item_sku": "TV-02", "model_id": 0, "model_name": "",
             "model_sku": "", "model_quantity_purchased": 1, "model_original_price": 89000, "model_discounted_price": 89000},
        ][:n_items]
        total = sum(i["model_discounted_price"] * i["model_quantity_purchased"] for i in items) + 20000
        return {
            "order_sn": sn, "region": "VN", "currency": "VND", "cod": cod, "total_amount": total, "order_status": status,
            "payment_method": "COD" if cod else "Bank Transfer", "message_to_seller": "Giao giờ hành chính nhé",
            "create_time": updated - 3600, "update_time": updated, "buyer_user_id": 5551, "buyer_username": "khach_a",
            "recipient_address": (
                {"name": "T***", "phone": "******99", "full_address": "******", "region": "VN"} if masked else
                {"name": "Nguyễn Văn An", "phone": "84912345678", "town": "Phường Bến Nghé", "district": "Quận 1",
                 "city": "TP. Hồ Chí Minh", "state": "TP. Hồ Chí Minh", "region": "VN", "zipcode": "700000",
                 "full_address": "12 Lê Lợi, Phường Bến Nghé, Quận 1, TP. Hồ Chí Minh"}),
            "note": "", "item_list": items, "package_list": [{"package_number": "P1", "shipping_carrier": "SPX Express"}],
        }

    # ---- helpers ----------------------------------------------------------------------
    def _log(self, name: str, **kw: Any) -> None:
        self.calls.append((name, kw))

    def _issue(self) -> dict[str, Any]:
        self._n += 1
        self._access, self._refresh = f"mock-access-{self._n}", f"mock-refresh-{self._n}"
        return {"error": "", "message": "", "request_id": f"mock-{self._n}", "access_token": self._access,
                "refresh_token": self._refresh, "expire_in": 14400}

    def _auth(self, access_token: str) -> None:
        if self.fail_next_with is not None:
            e, self.fail_next_with = self.fail_next_with, None
            raise e
        if not access_token or access_token != self._access:
            raise MarketplaceError("Shopee rejected the access token: Invalid access_token.", "token_invalid", 401)

    # ---- authorization ------------------------------------------------------------------
    def authorize_url(self, redirect_uri: str, state: str) -> str:
        return f"{redirect_uri}?{urlencode({'code': MOCK_CODE, 'shop_id': MOCK_SHOP_ID, 'state': state})}"

    def get_token(self, code: str, shop_id: str | None = None, main_account_id: str | None = None) -> dict[str, Any]:
        self._log("get_token", code=code, shop_id=shop_id, main_account_id=main_account_id)
        if code != MOCK_CODE:
            raise MarketplaceError("Shopee error_param: invalid code", "shopee_error_param", 422)
        out = self._issue()
        out["shop_id_list"] = [int(shop_id or MOCK_SHOP_ID)]
        if main_account_id:
            out["shop_id_list"] = [int(MOCK_SHOP_ID), 20001002]
        return out

    def refresh_token(self, refresh_token: str, shop_id: str) -> dict[str, Any]:
        self._log("refresh_token", refresh_token=refresh_token, shop_id=shop_id)
        if refresh_token != self._refresh:  # single-use + rotating, like the real API
            raise ReauthRequired("Shopee refused the refresh token; the seller must authorize again")
        out = self._issue()
        out["shop_id"] = int(shop_id)
        out["partner_id"] = 1
        return out

    # ---- shop ----------------------------------------------------------------------------
    def get_shop_info(self, access_token: str, shop_id: str) -> dict[str, Any]:
        self._auth(access_token)
        return {"error": "", "message": "", "shop_name": "Mock Shop VN", "region": "VN", "status": "NORMAL",
                "auth_time": int(self._clock()), "expire_time": self.auth_expire_time, "is_cb": False}

    def get_order_list(self, access_token: str, shop_id: str, time_from: int, time_to: int,
                       cursor: str = "", page_size: int = 100) -> dict[str, Any]:
        self._auth(access_token)
        self._log("get_order_list", time_from=time_from, time_to=time_to, cursor=cursor)
        if time_to - time_from > 15 * 86400:
            raise MarketplaceError("Shopee error_param: time range exceeds 15 days", "shopee_error_param", 422)
        rows = [o for o in self.orders.values() if time_from <= o["update_time"] <= time_to]
        start = int(cursor or 0)
        page = rows[start:start + page_size]
        more = start + page_size < len(rows)
        return {"error": "", "message": "", "response": {
            "more": more, "next_cursor": str(start + page_size) if more else "",
            "order_list": [{"order_sn": o["order_sn"], "order_status": o["order_status"]} for o in page]}}

    def get_order_detail(self, access_token: str, shop_id: str, order_sns: list[str]) -> dict[str, Any]:
        self._auth(access_token)
        self._log("get_order_detail", order_sns=list(order_sns))
        if len(order_sns) > 50:
            raise MarketplaceError("Shopee error_param: order_sn_list limit is [1,50]", "shopee_error_param", 422)
        return {"error": "", "message": "", "response": {
            "order_list": [self.orders[s] for s in order_sns if s in self.orders]}}

    def get_item_list(self, access_token: str, shop_id: str, offset: int = 0, page_size: int = 100) -> dict[str, Any]:
        self._auth(access_token)
        ids = [i for i, it in self.items.items() if it["item_status"] == "NORMAL"]
        page = ids[offset:offset + page_size]
        more = offset + page_size < len(ids)
        return {"error": "", "message": "", "response": {
            "item": [{"item_id": i, "item_status": "NORMAL", "update_time": 1} for i in page],
            "total_count": len(ids), "has_next_page": more, "next_offset": offset + page_size if more else 0}}

    def get_item_base_info(self, access_token: str, shop_id: str, item_ids: list[int]) -> dict[str, Any]:
        self._auth(access_token)
        if len(item_ids) > 50:
            raise MarketplaceError("Shopee error_param: item_id_list limit is 50", "shopee_error_param", 422)
        return {"error": "", "message": "", "response": {"item_list": [self.items[i] for i in item_ids if i in self.items]}}

    def get_model_list(self, access_token: str, shop_id: str, item_id: int) -> dict[str, Any]:
        self._auth(access_token)
        return {"error": "", "message": "", "response": self.models.get(item_id, {"model": [], "tier_variation": []})}

    def get_comment(self, access_token: str, shop_id: str, cursor: str = "", page_size: int = 100) -> dict[str, Any]:
        self._auth(access_token)
        start = int(cursor or 0)
        page = self.comments[start:start + page_size]
        more = start + page_size < len(self.comments)
        return {"error": "", "message": "", "response": {
            "item_comment_list": page, "more": more, "next_cursor": str(start + page_size) if more else ""}}

    def reply_comment(self, access_token: str, shop_id: str, comment_list: list[dict[str, Any]]) -> dict[str, Any]:
        self._auth(access_token)
        results = []
        for c in comment_list:
            row = next((x for x in self.comments if x["comment_id"] == c["comment_id"]), None)
            if row is None:
                results.append({"comment_id": c["comment_id"], "fail_error": "product.cmt_not_exist",
                                "fail_message": "The comment is not exist."})
                continue
            row["comment_reply"] = {"reply": c["comment"], "hidden": False, "create_time": int(self._clock())}
            self.replies.append(c)
            results.append({"comment_id": c["comment_id"]})
        return {"error": "", "message": "", "response": {"result_list": results}}
