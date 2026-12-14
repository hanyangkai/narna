"""Lazada Open Platform -> Nana marketplace adapter (orders, products, IM chat behind a feature flag, push)."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator, Mapping

from ..marketplace.base import (
    AVAILABLE, DEFERRED, FLAGGED, Capability, ChatMessageItem, ChatSessionItem, MarketplaceAdapter,
    MarketplaceError, NormalizedOrder, NormalizedProduct, TokenSet, WebhookEvent,
)
from ..marketplace.drafting import chat_text_from_content
from . import config

DOC = "https://open.lazada.com/apps/doc/api"
IM_REQUIREMENTS = (
    "Cần app category 'ERP IM Chat' (hoặc 'In-house IM Chat' cho shop tự dùng), vai trò Service Provider (không thể đổi lại), "
    "và Lazada duyệt quyền IM API. Bật bằng NANA_LAZADA_IM_ENABLED=1. Nana chỉ soạn nháp; chủ shop bấm gửi.")

PUSH_ORDER, PUSH_IM_MESSAGE, PUSH_TOKEN_EXPIRY, PUSH_IM_SESSION = 0, 2, 8, 19

_CANCELLED = {"canceled", "cancelled", "failed", "returned", "lost", "lost_by_3pl", "damaged_by_3pl", "shipped_back",
              "shipped_back_success", "shipped_back_failed", "failed_delivery", "package_scrapped", "return_to_seller"}
_PENDING = {"pending"}
_CONFIRMED = {"packed", "ready_to_ship", "topack", "toship", "repacked"}
_SHIPPING = {"shipped", "shipping"}
_DONE = {"delivered"}


def derive_status(statuses: list[str]) -> tuple[str, str]:
    """(Nana status, raw summary) for a Lazada order, whose `statuses` lists the distinct item statuses."""
    st = {s.lower() for s in statuses if s}
    raw = ",".join(sorted(st))
    live = st - _CANCELLED
    if not st:
        return "new", raw
    if not live:
        return "canceled", raw
    if live & {"unpaid"} and live <= {"unpaid"}:
        return "new", raw
    if live & _PENDING:
        return "new", raw
    if live & _CONFIRMED:
        return "confirmed", raw
    if live & _SHIPPING:
        return "shipping", raw
    if live <= _DONE:
        return "completed", raw
    return "confirmed", raw


def parse_time(v: Any) -> datetime | None:
    if not v:
        return None
    s = str(v).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return datetime.strptime(s, fmt).astimezone(timezone.utc)
        except ValueError:
            pass
    try:
        d = datetime.fromisoformat(s)
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    except ValueError:
        return None


def _ms(v: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(v) / 1000, tz=timezone.utc) if v else None
    except (TypeError, ValueError, OverflowError):
        return None


def _money(v: Any) -> int:
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return 0


def _clean_phone(raw: Any) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    if digits.startswith("84") and len(digits) == 11:
        digits = "0" + digits[2:]
    return digits


def _address(a: dict[str, Any]) -> str:
    seen: list[str] = []
    for k in ("address1", "address5", "address4", "address3", "city"):
        v = str(a.get(k) or "").strip()
        if v and v.lower() not in (x.lower() for x in seen):
            seen.append(v)
    return ", ".join(seen)


def map_order(o: dict[str, Any], items: list[dict[str, Any]]) -> NormalizedOrder:
    oid = str(o.get("order_id") or o.get("order_number") or "")
    status, raw = derive_status(list(o.get("statuses") or []))
    a = o.get("address_shipping") or {}
    name = " ".join(x for x in (a.get("first_name"), a.get("last_name")) if x).strip()
    full = _address(a)
    masked = any("*" in str(v) for v in (name, a.get("phone"), full) if v)
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for it in items:
        # Lazada returns one order-item row per unit; identical rows are one line with a quantity.
        key = (str(it.get("sku") or it.get("shop_sku") or ""), str(it.get("name") or ""))
        g = grouped.setdefault(key, {"name": key[1], "qty": 0, "unit_price": _money(it.get("paid_price") or it.get("item_price")),
                                      "sku": key[0], "external_item_id": str(it.get("product_id") or "")})
        g["qty"] += 1
    lines = list(grouped.values())
    shipping = _money(o.get("shipping_fee"))
    total = (sum(l["unit_price"] * l["qty"] for l in lines) + shipping) if lines else \
        max(_money(o.get("price")) + shipping - _money(o.get("voucher")), 0)
    notes = [str(o["payment_method"])] if o.get("payment_method") else []
    if o.get("buyer_note"):
        notes.append(f"khách nhắn: {str(o['buyer_note'])[:200]}")
    return NormalizedOrder(
        external_id=oid, status=status, raw_status=raw, customer_name="" if masked else name,
        phone="" if masked else _clean_phone(a.get("phone")), address="" if masked else full, items=lines,
        total_amount=total, currency="VND", notes=" · ".join(notes), created_at=parse_time(o.get("created_at")),
        updated_at=parse_time(o.get("updated_at")), pii_masked=masked, skip=status == "new" and raw == "unpaid")


class LazadaAdapter(MarketplaceAdapter):
    channel = "lazada"
    display_name = "Lazada"

    def __init__(self, client: Any, live: bool):
        self.client = client
        self.live = live

    def capabilities(self) -> dict[str, Capability]:
        im_on = config.im_enabled()
        return {
            "orders": Capability(AVAILABLE, "Đồng bộ đơn Lazada vào đơn hàng Nana (source='lazada').", f"{DOC}?path=%2Forders%2Fget"),
            "products": Capability(AVAILABLE, "Đồng bộ sản phẩm/giá/tồn kho vào Kiến thức Shop.", f"{DOC}?path=%2Fproducts%2Fget"),
            "chat": Capability(AVAILABLE if im_on else FLAGGED, IM_REQUIREMENTS, f"{DOC}?path=%2Fim%2Fmessage%2Fsend"),
            "webhooks": Capability(AVAILABLE, "Push (LPM): message_type 0 đơn hàng, 2/19 IM, 8 sắp hết hạn token.",
                                   "https://open.lazada.com/apps/doc/doc?nodeId=29537&docId=120196"),
            "reviews": Capability(DEFERRED, "Lazada có API đánh giá nhưng chưa làm trong bản này.", ""),
            "video": Capability(DEFERRED, "Chưa làm.", ""),
        }

    def is_configured(self) -> bool:
        return not self.live or not config.missing_live_config()

    def missing_config(self) -> list[str]:
        return config.missing_live_config() if self.live else []

    # ---- authorization --------------------------------------------------------------------
    def authorize_url(self, state: str, redirect_uri: str) -> str:
        return self.client.authorize_url(config.callback_url() if self.live else redirect_uri, state)

    def _tokens(self, d: dict[str, Any], seller_id: str, region: str) -> TokenSet:
        now = datetime.now(timezone.utc)
        refresh_exp = now + timedelta(seconds=int(d.get("refresh_expires_in") or 0)) if d.get("refresh_expires_in") else None
        return TokenSet(
            access_token=d["access_token"], refresh_token=d.get("refresh_token", ""), external_shop_id=str(seller_id),
            access_expires_at=now + timedelta(seconds=int(d.get("expires_in") or 0)) if d.get("expires_in") else None,
            refresh_expires_at=refresh_exp, authorized_until=refresh_exp, region=region)

    def exchange_callback(self, params: Mapping[str, str]) -> list[TokenSet]:
        code = params.get("code", "")
        if not code:
            raise MarketplaceError("missing authorization code", "bad_callback", 400)
        d = self.client.create_token(code)
        infos = d.get("country_user_info") or d.get("country_user_info_list") or []
        if not infos:
            raise MarketplaceError("Lazada returned no seller for this authorization", "bad_callback", 400)
        # A refresh token is account-wide and rotates; keep exactly one Nana account per authorization
        # (the configured region when a cross-border seller authorized several countries).
        pick = next((i for i in infos if str(i.get("country", "")).lower() == config.default_region()), infos[0])
        return [self._tokens(d, str(pick["seller_id"]), str(pick.get("country") or d.get("country") or "vn").lower())]

    def refresh(self, tokens: TokenSet) -> TokenSet:
        d = self.client.refresh_token(tokens.refresh_token)
        new = self._tokens(d, tokens.external_shop_id, tokens.region or config.default_region())
        new.shop_name = tokens.shop_name
        return new

    def describe_shop(self, tokens: TokenSet) -> dict[str, Any]:
        d = (self.client.get_seller(tokens.access_token, tokens.region or config.default_region()).get("data") or {})
        return {"name": d.get("name", ""), "region": tokens.region}

    # ---- orders --------------------------------------------------------------------------------
    def _region(self, tokens: TokenSet) -> str:
        return tokens.region or config.default_region()

    def iter_orders(self, tokens: TokenSet, since: datetime, until: datetime) -> Iterator[NormalizedOrder]:
        region, offset = self._region(tokens), 0
        orders: list[dict[str, Any]] = []
        while True:
            d = (self.client.get_orders(tokens.access_token, region, update_after=since.isoformat(timespec="seconds"),
                                        update_before=until.isoformat(timespec="seconds"), offset=offset, limit=100)
                 .get("data") or {})
            page = d.get("orders") or []
            orders += page
            offset += len(page)
            if not page or offset >= int(d.get("countTotal") or 0):
                break
        yield from self._with_items(tokens, orders)

    def _with_items(self, tokens: TokenSet, orders: list[dict[str, Any]]) -> Iterator[NormalizedOrder]:
        region = self._region(tokens)
        for i in range(0, len(orders), 50):  # /orders/items/get: at most 50 order ids per call
            chunk = orders[i:i + 50]
            rows = self.client.get_orders_items(tokens.access_token, region, [str(o["order_id"]) for o in chunk]).get("data") or []
            by_id = {str(r.get("order_id")): r.get("order_items") or [] for r in rows}
            for o in chunk:
                yield map_order(o, by_id.get(str(o["order_id"]), []))

    def get_orders(self, tokens: TokenSet, external_ids: list[str]) -> list[NormalizedOrder]:
        region = self._region(tokens)
        orders = []
        for oid in external_ids:
            d = self.client.get_order(tokens.access_token, region, oid).get("data")
            if d:
                orders.append(d)
        return list(self._with_items(tokens, orders))

    # ---- products -------------------------------------------------------------------------------
    def iter_products(self, tokens: TokenSet) -> Iterator[NormalizedProduct]:
        region, offset = self._region(tokens), 0
        while True:
            d = (self.client.get_products(tokens.access_token, region, offset=offset, limit=50).get("data") or {})
            page = d.get("products") or []
            for p in page:
                prod = self._product(p)
                if prod is not None:
                    yield prod
            offset += len(page)
            if not page or offset >= int(d.get("total_products") or 0):
                return

    @staticmethod
    def _active_price(sku: dict[str, Any], now: datetime) -> tuple[int, int | None]:
        price, special = _money(sku.get("price")), _money(sku.get("special_price"))
        if special and special < price:
            lo, hi = parse_time(sku.get("special_from_date")), parse_time(sku.get("special_to_date"))
            if (lo is None or lo <= now) and (hi is None or now <= hi):
                return special, price
        return price, None

    def _product(self, p: dict[str, Any]) -> NormalizedProduct | None:
        name = str((p.get("attributes") or {}).get("name") or "").strip()
        skus = [s for s in p.get("skus") or [] if str(s.get("Status", "")).lower() == "active"]
        if not name or not skus:
            return None
        now = datetime.now(timezone.utc)
        priced = [(self._active_price(s, now), s) for s in skus]
        prod = NormalizedProduct(external_id=str(p.get("item_id") or ""), name=name,
                                 sku=str(skus[0].get("SellerSku") or ""))
        prod.price = min(pr[0][0] for pr in priced) or None
        olds = [pr[0][1] for pr in priced if pr[0][1] and pr[0][0] == prod.price]
        prod.old_price = olds[0] if olds else None
        prod.stock = sum(int(s.get("quantity") or s.get("Available") or 0) for s in skus)
        if len(skus) > 1:
            for (price, _), s in priced:
                label = " / ".join(str(v) for v in (s.get("saleProp") or {}).values()) or str(s.get("SellerSku") or s.get("SkuId"))
                if price:
                    prod.variants.append({"label": label, "price": price})
        return prod

    # ---- IM (feature flag) ---------------------------------------------------------------------------
    def iter_chat_sessions(self, tokens: TokenSet) -> Iterator[ChatSessionItem]:
        region = self._region(tokens)
        start, last = int(time.time() * 1000), None
        for _ in range(10):  # docs: sessions of the last month, at most 3000 -> bounded paging
            d = (self.client.im_sessions(tokens.access_token, region, start, 20, last).get("data") or {})
            for s in d.get("session_list") or []:
                yield ChatSessionItem(
                    session_id=str(s["session_id"]), buyer_id=str(s.get("buyer_id") or ""), title=str(s.get("title") or ""),
                    summary=str(s.get("summary") or ""), unread=int(s.get("unread_count") or 0),
                    last_message_at=_ms(s.get("last_message_time")))
            if not d.get("has_more"):
                return
            start, last = int(d.get("next_start_time") or start), d.get("last_session_id")

    def iter_chat_messages(self, tokens: TokenSet, session_id: str) -> Iterator[ChatMessageItem]:
        region = self._region(tokens)
        start, last = int(time.time() * 1000), None
        for _ in range(3):  # recent history only; real-time messages arrive by push
            d = (self.client.im_messages(tokens.access_token, region, session_id, start, 20, last).get("data") or {})
            for m in d.get("message_list") or []:
                yield self._message(m)
            if not d.get("has_more"):
                return
            start, last = int(d.get("next_start_time") or start), d.get("last_message_id")

    @staticmethod
    def _message(m: dict[str, Any]) -> ChatMessageItem:
        tpl = int(m.get("template_id") or 1)
        return ChatMessageItem(
            message_id=str(m["message_id"]), session_id=str(m.get("session_id") or ""),
            from_buyer=int(m.get("from_account_type") or 0) == 1 and int(m.get("type") or 1) == 1,
            text=chat_text_from_content(m.get("content") or "", tpl), template_id=tpl, sent_at=_ms(m.get("send_time")),
            auto_reply=bool(m.get("auto_reply")))

    def send_chat_message(self, tokens: TokenSet, session_id: str, text: str) -> str:
        d = self.client.im_send_text(tokens.access_token, self._region(tokens), session_id, text)
        return str((d.get("data") or {}).get("message_id") or "")

    # ---- push -------------------------------------------------------------------------------------------
    def verify_webhook(self, *, url: str, headers: Mapping[str, str], body: bytes) -> bool:
        secret, key = config.app_secret(), config.app_key()
        if not secret or not key:
            raise MarketplaceError("NANA_LAZADA_APP_KEY / NANA_LAZADA_APP_SECRET not configured", "push_key_not_configured", 503)
        got = (headers.get("authorization") or "").strip().lower()
        if not got:
            raise MarketplaceError("missing Authorization header", "missing_signature", 401)
        want = hmac.new(secret.encode(), key.encode() + body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(want, got)

    def parse_webhook(self, body: bytes) -> list[WebhookEvent]:
        try:
            d = json.loads(body.decode() or "{}")
        except ValueError:
            return [WebhookEvent("ignored", payload={"reason": "bad_json"})]
        if not isinstance(d, dict):
            return [WebhookEvent("ignored", payload={"reason": "bad_json"})]
        data = d.get("data") if isinstance(d.get("data"), dict) else {}
        shop = str(d.get("seller_id") or data.get("seller_id") or "")
        mt = d.get("message_type")
        if mt == PUSH_ORDER and data.get("trade_order_id"):
            return [WebhookEvent("order", shop, str(data["trade_order_id"]), {"status": data.get("order_status")})]
        if mt == PUSH_TOKEN_EXPIRY:
            return [WebhookEvent("authorization_expiring", shop)]
        if mt == PUSH_IM_MESSAGE and data.get("session_id"):
            msg = self._message(data)
            sess = ChatSessionItem(session_id=str(data["session_id"]), last_message_at=msg.sent_at, unread=None)  # type: ignore[arg-type]
            return [WebhookEvent("chat_message", shop, msg.message_id, {"session": sess, "message": msg})]
        if mt == PUSH_IM_SESSION and data.get("session_id"):
            sess = ChatSessionItem(session_id=str(data["session_id"]), unread=int(data.get("unread_count") or 0))
            return [WebhookEvent("chat_session", shop, sess.session_id, {"session": sess})]
        return [WebhookEvent("ignored", shop, payload={"reason": f"message_type_{mt}"})]
