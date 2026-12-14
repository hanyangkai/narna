"""Live Lazada Open Platform (LAZOP) client: signing + the endpoints Nana uses.

Only reachable when NANA_SHOP_MODE=live. Sign algorithm per the official "Signature algorithm" page:
sort params by name, concatenate `name+value`, prefix the API path, HMAC-SHA256 with the app secret, upper-case hex.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from ...http import HttpError, Transport
from ..marketplace.base import MarketplaceError, ReauthRequired
from . import config


def form_transport(method: str, url: str, payload: dict[str, Any] | None, headers: dict[str, str]) -> dict[str, Any]:
    """POST bodies are form-encoded (how the official LAZOP SDKs send API params); GET carries everything in the URL."""
    data = urllib.parse.urlencode(payload).encode() if payload else None
    hdrs = dict(headers)
    if data is not None:
        hdrs["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 - fixed https hosts
            raw = resp.read().decode()
    except urllib.error.HTTPError as e:
        raise HttpError(e.code, e.read().decode(errors="replace")) from e
    return json.loads(raw) if raw else {}


class LazadaClient:
    def __init__(self, app_key: str, app_secret: str, transport: Transport = form_transport,
                 clock: Callable[[], float] = time.time):
        self.app_key = app_key
        self._secret = app_secret
        self._transport = transport
        self._clock = clock

    def sign(self, path: str, params: dict[str, Any]) -> str:
        base = path + "".join(f"{k}{params[k]}" for k in sorted(params))
        return hmac.new(self._secret.encode(), base.encode(), hashlib.sha256).hexdigest().upper()

    def _call(self, method: str, host: str, path: str, params: dict[str, Any] | None = None,
              access_token: str = "") -> dict[str, Any]:
        sys_params: dict[str, Any] = {"app_key": self.app_key, "timestamp": str(int(self._clock() * 1000)),
                                      "sign_method": "sha256"}
        if access_token:
            sys_params["access_token"] = access_token
        api_params = {k: v for k, v in (params or {}).items() if v is not None}
        sys_params["sign"] = self.sign(path, {**{k: v for k, v in sys_params.items() if k != "sign"}, **api_params})
        if method == "GET":
            url = f"{host}{path}?{urllib.parse.urlencode({**sys_params, **api_params})}"
            body = None
        else:
            url = f"{host}{path}?{urllib.parse.urlencode(sys_params)}"
            body = api_params
        try:
            data = self._transport(method, url, body, {})
        except HttpError as e:
            try:
                data = json.loads(e.body)
            except ValueError:
                raise MarketplaceError(f"Lazada HTTP {e.status}", "upstream_unavailable", 502) from e
        except OSError as e:
            raise MarketplaceError(f"Lazada unreachable: {e}", "upstream_unavailable", 502) from e
        return self._check(data)

    @staticmethod
    def _check(data: dict[str, Any]) -> dict[str, Any]:
        code = str(data.get("code", "0"))
        if code not in ("0", ""):
            msg = str(data.get("message") or code)
            if "AccessToken" in code or "access_token" in msg.lower():
                raise MarketplaceError(f"Lazada rejected the access token: {msg}", "token_invalid", 401)
            if code in ("ApiCallLimit", "AppCallLimit", "901") or "CallLimit" in code:
                raise MarketplaceError(f"Lazada rate limit: {msg}", "rate_limited", 429)
            if code in ("InsufficientPermission", "ISV_NO_PERMISSION") or "Permission" in code:
                raise MarketplaceError(f"Lazada permission denied: {msg}", "permission_denied", 403)
            raise MarketplaceError(f"Lazada {code}: {msg}", f"lazada_{code}", 502)
        if data.get("success") is False:  # IM APIs answer success/err_code/err_message
            raise MarketplaceError(f"Lazada IM error {data.get('err_code')}: {data.get('err_message')}", "lazada_im_error", 502)
        return data

    # ---- authorization -------------------------------------------------------------
    def authorize_url(self, redirect_uri: str, state: str) -> str:
        q = {"response_type": "code", "force_auth": "true", "redirect_uri": redirect_uri,
             "client_id": self.app_key, "state": state}
        return f"{config.AUTHORIZE_URL}?{urllib.parse.urlencode(q)}"

    def create_token(self, code: str) -> dict[str, Any]:
        return self._call("POST", config.AUTH_REST, "/auth/token/create", {"code": code})

    def refresh_token(self, refresh_token: str) -> dict[str, Any]:
        try:
            return self._call("POST", config.AUTH_REST, "/auth/token/refresh", {"refresh_token": refresh_token})
        except MarketplaceError as e:
            if e.code == "token_invalid" or any(w in e.code for w in ("Refresh", "Illegal", "Invalid")):
                raise ReauthRequired("Lazada refused the refresh token; the seller must authorize again") from e
            raise

    # ---- seller / orders / products -------------------------------------------------------
    def get_seller(self, access_token: str, region: str) -> dict[str, Any]:
        return self._call("GET", config.api_host(region), "/seller/get", access_token=access_token)

    def get_orders(self, access_token: str, region: str, *, update_after: str, update_before: str,
                   offset: int = 0, limit: int = 100) -> dict[str, Any]:
        params = {"update_after": update_after, "update_before": update_before, "offset": offset, "limit": limit,
                  "sort_by": "updated_at", "sort_direction": "ASC"}
        return self._call("GET", config.api_host(region), "/orders/get", params, access_token)

    def get_orders_items(self, access_token: str, region: str, order_ids: list[str]) -> dict[str, Any]:
        params = {"order_ids": "[" + ",".join(str(int(i)) for i in order_ids) + "]"}  # max 50 per call
        return self._call("GET", config.api_host(region), "/orders/items/get", params, access_token)

    def get_order(self, access_token: str, region: str, order_id: str) -> dict[str, Any]:
        return self._call("GET", config.api_host(region), "/order/get", {"order_id": int(order_id)}, access_token)

    def get_products(self, access_token: str, region: str, *, offset: int = 0, limit: int = 50) -> dict[str, Any]:
        params = {"filter": "live", "offset": offset, "limit": limit, "options": 1}
        return self._call("GET", config.api_host(region), "/products/get", params, access_token)

    # ---- IM (ERP IM Chat category only) --------------------------------------------------------
    def im_sessions(self, access_token: str, region: str, start_time: int, page_size: int = 20,
                    last_session_id: str | None = None) -> dict[str, Any]:
        params = {"start_time": start_time, "page_size": page_size, "last_session_id": last_session_id}
        return self._call("GET", config.api_host(region), "/im/session/list", params, access_token)

    def im_messages(self, access_token: str, region: str, session_id: str, start_time: int, page_size: int = 20,
                    last_message_id: str | None = None) -> dict[str, Any]:
        params = {"session_id": session_id, "start_time": start_time, "page_size": page_size,
                  "last_message_id": last_message_id}
        return self._call("GET", config.api_host(region), "/im/message/list", params, access_token)

    def im_send_text(self, access_token: str, region: str, session_id: str, text: str) -> dict[str, Any]:
        params = {"session_id": session_id, "template_id": "1", "txt": text}
        return self._call("POST", config.api_host(region), "/im/message/send", params, access_token)
