"""Live Shopee Open Platform v2 client: request signing + the handful of endpoints Nana uses.

Only reachable when NANA_SHOP_MODE=live (the adapter factory picks `MockShopeeClient` otherwise).
Every endpoint below was checked against the official API reference JSON service
(open.shopee.com/opservice/api/v1/doc/api/?api_name=<name>&version=2) - see docs/channels/SHOPEE.md.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from typing import Any, Callable
from urllib.parse import urlencode

from ...http import HttpError, Transport, urllib_transport
from ..marketplace.base import MarketplaceError, ReauthRequired
from . import config

_TOKEN_ERRORS = {"error_auth", "invalid_acceess_token", "invalid_access_token", "error_invalid_access_token"}
_STATUS_BY_ERROR = {
    "error_param": 422, "error_sign": 502, "error_rate_limit": 429, "error_limit": 429,
    "source_ip_undeclared": 403, "error_permission": 403, "error_api_permission": 403,
    "error_api_call_restricted": 403, "shop_banned": 403, "shop_no_linked": 403, "partner_shop_no_link": 403,
    "error_partner_key_expired": 503, "error_kyc_auth": 403, "error_server": 502, "error_inner": 502,
    "error_network": 502, "error_system_busy": 503,
}


class ShopeeClient:
    def __init__(self, partner_id: int, partner_key: str, host: str, auth_url: str,
                 transport: Transport = urllib_transport, clock: Callable[[], float] = time.time):
        self.partner_id = partner_id
        self._key = partner_key
        self.host = host.rstrip("/")
        self._auth_url = auth_url
        self._transport = transport
        self._clock = clock

    # ---- signing ---------------------------------------------------------------
    def sign(self, path: str, timestamp: int, access_token: str = "", shop_id: str | int = "") -> str:
        """HMAC-SHA256(partner_key, partner_id + path + timestamp [+ access_token + shop_id]) as lowercase hex."""
        base = f"{self.partner_id}{path}{timestamp}{access_token}{shop_id}"
        return hmac.new(self._key.encode(), base.encode(), hashlib.sha256).hexdigest()

    # ---- transport -------------------------------------------------------------
    def _call(self, method: str, path: str, *, access_token: str = "", shop_id: str | int = "",
              params: dict[str, Any] | None = None, body: dict[str, Any] | None = None) -> dict[str, Any]:
        ts = int(self._clock())
        query: dict[str, Any] = {"partner_id": self.partner_id, "timestamp": ts,
                                 "sign": self.sign(path, ts, access_token, shop_id)}
        if access_token:
            query["access_token"] = access_token
            query["shop_id"] = shop_id
        query.update(params or {})
        url = f"{self.host}{path}?{urlencode(query, doseq=True)}"
        try:
            data = self._transport(method, url, body, {})
        except HttpError as e:
            try:
                import json

                data = json.loads(e.body)
            except ValueError:
                raise MarketplaceError(f"Shopee HTTP {e.status}", "upstream_unavailable", 502) from e
        except OSError as e:  # URLError, timeouts
            raise MarketplaceError(f"Shopee unreachable: {e}", "upstream_unavailable", 502) from e
        return self._check(data)

    @staticmethod
    def _check(data: dict[str, Any]) -> dict[str, Any]:
        err = str(data.get("error") or "")
        if not err:
            return data
        msg = str(data.get("message") or err)
        if err in _TOKEN_ERRORS or "access_token" in msg.lower():
            raise MarketplaceError(f"Shopee rejected the access token: {msg}", "token_invalid", 401)
        raise MarketplaceError(f"Shopee {err}: {msg}", f"shopee_{err}", _STATUS_BY_ERROR.get(err, 502))

    # ---- authorization -----------------------------------------------------------
    def authorize_url(self, redirect_uri: str, state: str) -> str:
        q = {"auth_type": "seller", "partner_id": self.partner_id, "redirect_uri": redirect_uri,
             "response_type": "code", "state": state}
        return f"{self._auth_url}?{urlencode(q)}"

    def get_token(self, code: str, shop_id: str | None = None, main_account_id: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"code": code, "partner_id": self.partner_id}
        if shop_id:
            body["shop_id"] = int(shop_id)
        elif main_account_id:
            body["main_account_id"] = int(main_account_id)
        return self._call("POST", "/api/v2/auth/token/get", body=body)

    def refresh_token(self, refresh_token: str, shop_id: str) -> dict[str, Any]:
        body = {"refresh_token": refresh_token, "partner_id": self.partner_id, "shop_id": int(shop_id)}
        try:
            return self._call("POST", "/api/v2/auth/access_token/get", body=body)
        except MarketplaceError as e:
            if e.code in ("token_invalid", "shopee_error_auth", "shopee_error_param"):
                raise ReauthRequired("Shopee refused the refresh token; the seller must authorize again") from e
            raise

    # ---- shop APIs ---------------------------------------------------------------
    def get_shop_info(self, access_token: str, shop_id: str) -> dict[str, Any]:
        return self._call("GET", "/api/v2/shop/get_shop_info", access_token=access_token, shop_id=shop_id)

    def get_order_list(self, access_token: str, shop_id: str, time_from: int, time_to: int,
                       cursor: str = "", page_size: int = 100) -> dict[str, Any]:
        params = {"time_range_field": "update_time", "time_from": time_from, "time_to": time_to,
                  "page_size": page_size, "cursor": cursor}
        return self._call("GET", "/api/v2/order/get_order_list", access_token=access_token, shop_id=shop_id, params=params)

    ORDER_FIELDS = ("buyer_username,recipient_address,item_list,total_amount,payment_method,note,"
                    "package_list,shipping_carrier,pay_time")

    def get_order_detail(self, access_token: str, shop_id: str, order_sns: list[str]) -> dict[str, Any]:
        params = {"order_sn_list": ",".join(order_sns), "response_optional_fields": self.ORDER_FIELDS}
        return self._call("GET", "/api/v2/order/get_order_detail", access_token=access_token, shop_id=shop_id, params=params)

    def get_item_list(self, access_token: str, shop_id: str, offset: int = 0, page_size: int = 100) -> dict[str, Any]:
        params = {"offset": offset, "page_size": page_size, "item_status": ["NORMAL"]}
        return self._call("GET", "/api/v2/product/get_item_list", access_token=access_token, shop_id=shop_id, params=params)

    def get_item_base_info(self, access_token: str, shop_id: str, item_ids: list[int]) -> dict[str, Any]:
        params = {"item_id_list": ",".join(str(i) for i in item_ids)}
        return self._call("GET", "/api/v2/product/get_item_base_info", access_token=access_token, shop_id=shop_id, params=params)

    def get_model_list(self, access_token: str, shop_id: str, item_id: int) -> dict[str, Any]:
        return self._call("GET", "/api/v2/product/get_model_list", access_token=access_token, shop_id=shop_id,
                          params={"item_id": item_id})

    def get_comment(self, access_token: str, shop_id: str, cursor: str = "", page_size: int = 100) -> dict[str, Any]:
        return self._call("GET", "/api/v2/product/get_comment", access_token=access_token, shop_id=shop_id,
                          params={"cursor": cursor, "page_size": page_size})

    def reply_comment(self, access_token: str, shop_id: str, comment_list: list[dict[str, Any]]) -> dict[str, Any]:
        return self._call("POST", "/api/v2/product/reply_comment", access_token=access_token, shop_id=shop_id,
                          body={"comment_list": comment_list})
