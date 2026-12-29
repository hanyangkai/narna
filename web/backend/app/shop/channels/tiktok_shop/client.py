"""TikTok Shop Open API client.

Two implementations share one interface:

* `MockTikTokClient` - default. Serves Vietnam fixtures, records every call, never opens a socket.
* `LiveTikTokClient` - signed HTTPS calls, only constructed when NANA_SHOP_MODE=live and the
  NANA_TIKTOK_APP_KEY / NANA_TIKTOK_APP_SECRET are present. Its transport is injectable so tests
  can assert the exact request shape without network access.

Endpoints / versions (all verified against Partner Center docs, see docs/channels/TIKTOK-SHOP.md):

* auth host   https://auth.tiktok-shops.com   GET /api/v2/token/get, /api/v2/token/refresh
* API host    https://open-api.tiktokglobalshop.com
  GET  /authorization/202309/shops                                  (Get Authorized Shops)
  POST /order/202309/orders/search   GET /order/202309/orders       (Get Order List / Detail)
  POST /product/202312/products/search                              (Search Products)
  GET  /customer_service/202309/conversations[/{id}/messages]       (seller.customer_service)
  POST /customer_service/202606/conversations/{id}/messages         (Send Message)
  PUT  /event/202309/webhooks                                       (Update Shop Webhook)
"""

from __future__ import annotations

import itertools
import json
import logging
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urlencode

from . import config, fixtures
from .errors import TikTokApiError, TikTokAuthError, TikTokNotConfigured, TikTokTransportError
from .signing import sign_request

logger = logging.getLogger("nana-shop.tiktok")

BytesTransport = Callable[[str, str, "bytes | None", dict[str, str]], dict[str, Any]]


def _parse_tiktok_json(raw: str, *, http_status: int | None = None) -> dict[str, Any]:
    """Parse a TikTok JSON envelope. Empty body → `{}`; invalid JSON → transport error."""
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        detail = f" (HTTP {http_status})" if http_status is not None else ""
        raise TikTokTransportError(f"TikTok Shop returned non-JSON{detail}") from e
    return data if isinstance(data, dict) else {}


def urllib_bytes_transport(method: str, url: str, body: bytes | None, headers: dict[str, str]) -> dict[str, Any]:
    """JSON-over-HTTPS transport that sends exactly the bytes that were signed.

    TikTok often returns business errors as HTTP 4xx/5xx *with* a JSON body
    (`code`, `message`, `request_id`). Those must surface as `TikTokApiError` via
    `_unwrap`, not as opaque `tiktok_unreachable`.
    """
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 - fixed https hosts
            return _parse_tiktok_json(resp.read().decode())
    except urllib.error.HTTPError as e:
        try:
            raw = e.read().decode(errors="replace")
        finally:
            e.close()
        data = _parse_tiktok_json(raw, http_status=e.code)
        # TikTok JSON envelope on an HTTP error: return it so `_unwrap` raises TikTokApiError
        # with the real `code` / `message` / `request_id` (never treat as unreachable).
        if "code" in data:
            logger.warning(
                "tiktok http_error status=%s api_code=%s message=%s request_id=%s path_hint=%s",
                e.code,
                data.get("code"),
                str(data.get("message") or "")[:200],
                str(data.get("request_id") or ""),
                "/".join(url.split("?", 1)[0].rstrip("/").rsplit("/", 2)[-2:]),  # path tail only; no query/secrets
            )
            return data
        raise TikTokTransportError(f"HTTP {e.code} from TikTok Shop") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise TikTokTransportError(f"cannot reach TikTok Shop: {type(e).__name__}") from e


@dataclass
class TokenSet:
    access_token: str
    access_expires_at: int
    refresh_token: str
    refresh_expires_at: int
    open_id: str = ""
    seller_name: str = ""
    region: str = ""
    granted_scopes: list[str] | None = None

    def __repr__(self) -> str:  # never leak credentials into logs / tracebacks
        return f"TokenSet(seller={self.seller_name!r}, region={self.region!r}, tokens=<redacted>)"


def token_set_from_response(data: dict[str, Any]) -> TokenSet:
    scopes = data.get("granted_scopes")
    return TokenSet(
        access_token=str(data["access_token"]),
        access_expires_at=int(data["access_token_expire_in"]),
        refresh_token=str(data["refresh_token"]),
        refresh_expires_at=int(data["refresh_token_expire_in"]),
        open_id=str(data.get("open_id") or ""),
        seller_name=str(data.get("seller_name") or ""),
        region=str(data.get("seller_base_region") or ""),
        granted_scopes=[str(s) for s in scopes] if isinstance(scopes, list) else None,
    )


class TikTokClient(ABC):
    """The slice of the Open API the Nana channel needs."""

    # ---- authorization ----------------------------------------------------
    @abstractmethod
    def exchange_code(self, auth_code: str) -> TokenSet: ...

    @abstractmethod
    def refresh(self, refresh_token: str) -> TokenSet: ...

    @abstractmethod
    def authorized_shops(self, access_token: str) -> list[dict[str, Any]]: ...

    # ---- orders -----------------------------------------------------------
    @abstractmethod
    def search_orders(
        self, access_token: str, cipher: str, *, update_time_ge: int, update_time_lt: int | None = None,
        page_token: str = "", page_size: int = 50,
    ) -> dict[str, Any]:
        """`{"orders": [...], "next_page_token": str}`. Items carry at least `id` and `status`."""

    @abstractmethod
    def get_orders(self, access_token: str, cipher: str, ids: list[str]) -> list[dict[str, Any]]:
        """Order details for up to 50 ids."""

    # ---- products ---------------------------------------------------------
    @abstractmethod
    def search_products(
        self, access_token: str, cipher: str, *, status: str = "ACTIVATE", page_token: str = "", page_size: int = 50,
    ) -> dict[str, Any]:
        """`{"products": [...], "next_page_token": str}` with `skus[].price` and `skus[].inventory`."""

    # ---- customer service (needs the seller.customer_service scope) ----------
    @abstractmethod
    def list_conversations(
        self, access_token: str, cipher: str, *, page_token: str = "", page_size: int = 20,
    ) -> dict[str, Any]: ...

    @abstractmethod
    def get_messages(
        self, access_token: str, cipher: str, conversation_id: str, *, page_token: str = "", page_size: int = 10,
    ) -> dict[str, Any]: ...

    @abstractmethod
    def send_message(
        self, access_token: str, cipher: str, conversation_id: str, text: str, sender_role: str = "ROBOT",
    ) -> dict[str, Any]:
        """Returns `{"message_id": str}`."""

    # ---- webhooks -----------------------------------------------------------
    @abstractmethod
    def subscribe_webhook(self, access_token: str, cipher: str, event_type: str, address: str) -> dict[str, Any]: ...


# --------------------------------------------------------------------------- mock
@dataclass
class MockTikTokClient(TikTokClient):
    """Fixture-backed client. Mutate `orders`, `products`, `messages` in tests to simulate TikTok state."""

    now_fn: Callable[[], float] = time.time
    calls: list[dict[str, Any]] = field(default_factory=list)
    fail_refresh: bool = False
    granted_scopes: list[str] | None = field(default_factory=lambda: list(fixtures.MOCK_GRANTED_SCOPES))
    orders: list[dict[str, Any]] = field(default_factory=list)
    products: list[dict[str, Any]] = field(default_factory=list)
    conversations: list[dict[str, Any]] = field(default_factory=list)
    messages: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    send_error: Exception | None = None

    def __post_init__(self) -> None:
        self._seq = itertools.count(1)
        if not self.orders:
            self.orders = fixtures.orders(int(self.now_fn()))
        if not self.products:
            self.products = fixtures.products()
        if not self.conversations:
            self.conversations = fixtures.conversations()
        if not self.messages:
            self.messages = fixtures.initial_messages()

    def _rec(self, name: str, **kw: Any) -> None:
        self.calls.append({"call": name, **kw})

    def of(self, name: str) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["call"] == name]

    def _tokens(self, kind: str) -> TokenSet:
        n = next(self._seq)
        now = int(self.now_fn())
        return TokenSet(
            access_token=f"mock-access-{kind}-{n}", access_expires_at=now + 7 * 86_400,
            refresh_token=f"mock-refresh-{kind}-{n}", refresh_expires_at=now + 365 * 86_400,
            open_id="mock-open-id", seller_name=fixtures.MOCK_SHOP["name"], region="VN",
            granted_scopes=list(self.granted_scopes) if self.granted_scopes is not None else None,
        )

    def exchange_code(self, auth_code: str) -> TokenSet:
        self._rec("exchange_code", auth_code=auth_code)
        if auth_code != fixtures.MOCK_AUTH_CODE:
            raise TikTokAuthError("authorization code is invalid or expired")
        return self._tokens("get")

    def refresh(self, refresh_token: str) -> TokenSet:
        self._rec("refresh", refresh_token=refresh_token)
        if self.fail_refresh:
            raise TikTokAuthError("refresh token expired or revoked")
        return self._tokens("refresh")

    def authorized_shops(self, access_token: str) -> list[dict[str, Any]]:
        self._rec("authorized_shops")
        return [dict(fixtures.MOCK_SHOP)]

    def search_orders(self, access_token, cipher, *, update_time_ge, update_time_lt=None, page_token="",
                      page_size=50):
        self._rec("search_orders", update_time_ge=update_time_ge, page_token=page_token)
        rows = [o for o in self.orders
                if o["update_time"] >= update_time_ge and (update_time_lt is None or o["update_time"] < update_time_lt)]
        rows.sort(key=lambda o: o["update_time"])
        start = int(page_token or 0)
        page = rows[start:start + page_size]
        nxt = str(start + page_size) if start + page_size < len(rows) else ""
        return {"orders": [{"id": o["id"], "status": o["status"], "update_time": o["update_time"]} for o in page],
                "next_page_token": nxt}

    def get_orders(self, access_token, cipher, ids):
        self._rec("get_orders", ids=list(ids))
        by_id = {o["id"]: o for o in self.orders}
        return [fixtures.copy_of(by_id[i]) for i in ids if i in by_id]

    def search_products(self, access_token, cipher, *, status="ACTIVATE", page_token="", page_size=50):
        self._rec("search_products", status=status, page_token=page_token)
        rows = [p for p in self.products if status in ("ALL", p["status"])]
        start = int(page_token or 0)
        page = rows[start:start + page_size]
        nxt = str(start + page_size) if start + page_size < len(rows) else ""
        return {"products": fixtures.copy_of(page), "next_page_token": nxt}

    def list_conversations(self, access_token, cipher, *, page_token="", page_size=20):
        self._rec("list_conversations")
        return {"conversations": fixtures.copy_of(self.conversations), "next_page_token": ""}

    def get_messages(self, access_token, cipher, conversation_id, *, page_token="", page_size=10):
        self._rec("get_messages", conversation_id=conversation_id)
        return {"messages": fixtures.copy_of(self.messages.get(conversation_id, [])), "next_page_token": ""}

    def send_message(self, access_token, cipher, conversation_id, text, sender_role="ROBOT"):
        if self.send_error is not None:
            raise self.send_error
        mid = f"mock-msg-{next(self._seq)}"
        self._rec("send_message", cipher=cipher, conversation_id=conversation_id, text=text, sender_role=sender_role,
                  message_id=mid)
        self.messages.setdefault(conversation_id, []).append({
            "id": mid, "type": "TEXT", "content": json.dumps({"content": text}, ensure_ascii=False),
            "sender": {"role": sender_role}, "create_time": int(self.now_fn()),
        })
        return {"message_id": mid}

    def subscribe_webhook(self, access_token, cipher, event_type, address):
        self._rec("subscribe_webhook", event_type=event_type, address=address)
        return {}


# --------------------------------------------------------------------------- live
class LiveTikTokClient(TikTokClient):
    def __init__(
        self, app_key: str, app_secret: str, *, transport: BytesTransport | None = None,
        now_fn: Callable[[], float] = time.time, api_base: str | None = None, auth_base: str | None = None,
    ) -> None:
        if not app_key or not app_secret:
            config.report_missing("tiktok_shop", config.missing_config())
            raise TikTokNotConfigured(config.CHANNEL_SOON)
        self._key, self._secret = app_key, app_secret
        self._transport = transport or urllib_bytes_transport
        self._now = now_fn
        self._api = (api_base or config.api_base()).rstrip("/")
        self._auth = (auth_base or config.auth_base()).rstrip("/")

    # -- plumbing --------------------------------------------------------------
    @staticmethod
    def _unwrap(data: dict[str, Any], *, auth: bool = False) -> dict[str, Any]:
        code = data.get("code", 0)
        if code not in (0, "0"):
            msg, rid = str(data.get("message") or ""), str(data.get("request_id") or "")
            # Never log secrets; api_code / message / request_id are safe diagnostics.
            logger.warning(
                "tiktok api_error auth=%s api_code=%s message=%s request_id=%s",
                auth, code, msg[:200], rid,
            )
            if auth:
                raise TikTokAuthError(f"TikTok authorization failed ({code}): {msg}")
            raise TikTokApiError(code, msg, rid)
        out = data.get("data")
        return out if isinstance(out, dict) else {}

    def _token_call(self, path: str, extra: dict[str, str]) -> TokenSet:
        # Auth host: app_secret is a query param (TikTok's token API). Not signed.
        query = {"app_key": self._key, "app_secret": self._secret, **extra}
        data = self._transport("GET", f"{self._auth}{path}?{urlencode(query)}", None, {})
        return token_set_from_response(self._unwrap(data, auth=True))

    def _call(
        self, method: str, path: str, access_token: str, *, cipher: str = "", query: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Signed Open API call (v2 / 202309+).

        Query: `app_key`, `timestamp`, optional `shop_cipher` + endpoint params, `sign`.
        Header: `x-tts-access-token` (not signed), `content-type: application/json`.
        GET bodies are omitted from both the wire request and the HMAC base string.
        """
        q: dict[str, str] = {"app_key": self._key, "timestamp": str(int(self._now()))}
        if cipher:
            q["shop_cipher"] = cipher
        for k, v in (query or {}).items():
            if v not in (None, ""):
                q[k] = str(v)
        # Sign the exact UTF-8 body bytes we will send (None for GET / no-body calls).
        raw = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8") if body is not None else None
        q["sign"] = sign_request(self._secret, path, q, raw)
        headers = {"content-type": "application/json", "x-tts-access-token": access_token}
        data = self._transport(method, f"{self._api}{path}?{urlencode(q)}", raw, headers)
        return self._unwrap(data)

    # -- authorization -----------------------------------------------------------
    def exchange_code(self, auth_code: str) -> TokenSet:
        # TikTok's grant_type is `authorized_code`, not the OAuth-standard `authorization_code`.
        return self._token_call("/api/v2/token/get", {"auth_code": auth_code, "grant_type": "authorized_code"})

    def refresh(self, refresh_token: str) -> TokenSet:
        return self._token_call("/api/v2/token/refresh",
                                {"refresh_token": refresh_token, "grant_type": "refresh_token"})

    def authorized_shops(self, access_token: str) -> list[dict[str, Any]]:
        return list(self._call("GET", "/authorization/202309/shops", access_token).get("shops") or [])

    # -- orders --------------------------------------------------------------------
    def search_orders(self, access_token, cipher, *, update_time_ge, update_time_lt=None, page_token="",
                      page_size=50):
        body: dict[str, Any] = {"update_time_ge": int(update_time_ge)}
        if update_time_lt is not None:
            body["update_time_lt"] = int(update_time_lt)
        data = self._call(
            "POST", "/order/202309/orders/search", access_token, cipher=cipher, body=body,
            query={"page_size": page_size, "page_token": page_token, "sort_field": "update_time",
                   "sort_order": "ASC"},
        )
        return {"orders": data.get("orders") or [], "next_page_token": data.get("next_page_token") or ""}

    def get_orders(self, access_token, cipher, ids):
        if not 1 <= len(ids) <= 50:
            raise ValueError("Get Order Detail accepts 1-50 ids")
        data = self._call("GET", "/order/202309/orders", access_token, cipher=cipher, query={"ids": ",".join(ids)})
        return list(data.get("orders") or [])

    # -- products ------------------------------------------------------------------
    def search_products(self, access_token, cipher, *, status="ACTIVATE", page_token="", page_size=50):
        data = self._call(
            "POST", "/product/202312/products/search", access_token, cipher=cipher, body={"status": status},
            query={"page_size": page_size, "page_token": page_token},
        )
        return {"products": data.get("products") or [], "next_page_token": data.get("next_page_token") or ""}

    # -- customer service ----------------------------------------------------------
    def list_conversations(self, access_token, cipher, *, page_token="", page_size=20):
        data = self._call("GET", "/customer_service/202309/conversations", access_token, cipher=cipher,
                          query={"page_size": min(max(page_size, 1), 20), "page_token": page_token})
        return {"conversations": data.get("conversations") or [], "next_page_token": data.get("next_page_token") or ""}

    def get_messages(self, access_token, cipher, conversation_id, *, page_token="", page_size=10):
        data = self._call("GET", f"/customer_service/202309/conversations/{conversation_id}/messages", access_token,
                          cipher=cipher, query={"page_size": min(max(page_size, 1), 10), "page_token": page_token})
        return {"messages": data.get("messages") or [], "next_page_token": data.get("next_page_token") or ""}

    def send_message(self, access_token, cipher, conversation_id, text, sender_role="ROBOT"):
        version = config.cs_send_version()
        body: dict[str, Any] = {"type": "TEXT", "content": json.dumps({"content": text[:2000]}, ensure_ascii=False)}
        if version >= "202606":
            body["sender_role"] = sender_role
        return self._call("POST", f"/customer_service/{version}/conversations/{conversation_id}/messages",
                          access_token, cipher=cipher, body=body)

    # -- webhooks ------------------------------------------------------------------
    def subscribe_webhook(self, access_token, cipher, event_type, address):
        return self._call("PUT", "/event/202309/webhooks", access_token, cipher=cipher,
                          body={"address": address, "event_type": event_type})


# --------------------------------------------------------------------------- selection
_override: TikTokClient | None = None
_default_mock: MockTikTokClient | None = None


def get_client() -> TikTokClient:
    """Mock by default. Live only with NANA_SHOP_MODE=live and credentials configured."""
    global _default_mock
    if _override is not None:
        return _override
    if config.is_live():
        return LiveTikTokClient(config.app_key(), config.app_secret())
    if _default_mock is None:
        _default_mock = MockTikTokClient()
    return _default_mock


def set_client(client: TikTokClient | None) -> None:
    """Install an explicit client (tests, tooling). `None` restores mode-based selection."""
    global _override, _default_mock
    _override = client
    if client is None:
        _default_mock = None
