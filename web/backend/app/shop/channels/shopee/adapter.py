"""Shopee Open Platform v2 -> Nana marketplace adapter (orders, products, review replies, push).

Deliberately absent: buyer chat. Shopee closed third-party Chat API / Customer Service app applications on
2024-11-18 and its Chat API conditions prohibit chatbot replies - see `capabilities()` and docs/channels/SHOPEE.md.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator, Mapping

from ... import config as core
from ..marketplace.base import (
    AVAILABLE, DEFERRED, NOT_POSSIBLE, Capability, MarketplaceAdapter, MarketplaceError, NormalizedOrder,
    NormalizedProduct, ReviewItem, TokenSet, WebhookEvent,
)
from . import config

DOC = "https://open.shopee.com/documents/v2"
CHAT_BLOCKED = (
    "Shopee đã ngừng nhận đăng ký Chat API / Customer Service app của bên thứ ba từ 18/11/2024 và chính sách Chat API "
    "cấm chatbot trả lời tự động. Nana không đọc hay trả lời chat Shopee: hãy trả lời trong Shopee Seller Centre.")

# Developer Guide "V2.0 Data Definition": order_status values -> Nana status.
STATUS_MAP = {
    "PENDING": "new", "READY_TO_SHIP": "confirmed", "PROCESSED": "confirmed", "RETRY_SHIP": "confirmed",
    "IN_CANCEL": "confirmed", "SHIPPED": "shipping", "TO_CONFIRM_RECEIVE": "shipping", "COMPLETED": "completed",
    "CANCELLED": "canceled", "TO_RETURN": "canceled",
}
ORDER_WINDOW = timedelta(days=15)   # get_order_list: time_from..time_to at most 15 days apart
PUSH_ORDER_CODES = {3, 4}            # 3 order status update, 4 tracking number update
PUSH_AUTH_CANCELED, PUSH_AUTH_EXPIRY, PUSH_AUTH_GRANTED = 2, 12, 1


def _ts(v: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(v), tz=timezone.utc) if v else None
    except (TypeError, ValueError, OverflowError):
        return None


def _money(v: Any) -> int:
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return 0


def _masked(*vals: Any) -> bool:
    return any("*" in str(v) for v in vals if v)


def _clean_phone(raw: Any) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    if digits.startswith("84") and len(digits) == 11:
        digits = "0" + digits[2:]
    return digits


def map_order(d: dict[str, Any]) -> NormalizedOrder:
    sn = str(d.get("order_sn") or "")
    raw = str(d.get("order_status") or "")
    addr = d.get("recipient_address") or {}
    name, phone, full = addr.get("name", ""), addr.get("phone", ""), addr.get("full_address", "")
    masked = _masked(name, phone, full)
    items = []
    for it in d.get("item_list") or []:
        label = it.get("item_name", "")
        if it.get("model_name"):
            label = f"{label} - {it['model_name']}"
        items.append({
            "name": label, "qty": int(it.get("model_quantity_purchased") or 1),
            "unit_price": _money(it.get("model_discounted_price") or it.get("model_original_price")),
            "sku": it.get("model_sku") or it.get("item_sku") or "", "external_item_id": str(it.get("item_id") or ""),
        })
    total = _money(d.get("total_amount")) or sum(i["unit_price"] * i["qty"] for i in items)
    notes = []
    if d.get("cod"):
        notes.append("COD")
    elif d.get("payment_method"):
        notes.append(str(d["payment_method"]))
    if d.get("message_to_seller") and d["message_to_seller"] != "-":
        notes.append(f"khách nhắn: {str(d['message_to_seller'])[:200]}")
    return NormalizedOrder(
        external_id=sn, status=STATUS_MAP.get(raw, "new"), raw_status=raw,
        customer_name="" if masked else str(name), phone="" if masked else _clean_phone(phone),
        address="" if masked else str(full), items=items, total_amount=total, currency=str(d.get("currency") or "VND"),
        notes=" · ".join(notes), created_at=_ts(d.get("create_time")), updated_at=_ts(d.get("update_time")),
        pii_masked=masked, skip=raw == "UNPAID")


class ShopeeAdapter(MarketplaceAdapter):
    channel = "shopee"
    display_name = "Shopee"

    def __init__(self, client: Any, live: bool):
        self.client = client
        self.live = live

    # ---- meta ----------------------------------------------------------------------
    def capabilities(self) -> dict[str, Capability]:
        return {
            "orders": Capability(AVAILABLE, "Đồng bộ đơn Shopee vào đơn hàng Nana (source='shopee').", f"{DOC}/?module=94&type=1"),
            "products": Capability(AVAILABLE, "Đồng bộ sản phẩm/giá/tồn kho vào Kiến thức Shop (không xoá, không ghi đè giá thủ công).",
                                   f"{DOC}/?module=89&type=1"),
            "reviews": Capability(AVAILABLE, "AI soạn nháp trả lời đánh giá; chủ shop duyệt mới gửi (v2.product.reply_comment).",
                                  f"{DOC}/?module=89&type=1"),
            "webhooks": Capability(AVAILABLE, "Push Mechanism (code 1/2/3/4/12), xác thực HMAC-SHA256.", "https://open.shopee.com/developer-guide/18"),
            "chat": Capability(NOT_POSSIBLE, CHAT_BLOCKED, "https://open.shopee.com/faq/56"),
            "video": Capability(DEFERRED, "Shopee Video API có (v2.video.*, app category 'Shopee Video Management', xác thực kiểu User) "
                                          "nhưng chưa làm trong bản này.", "https://open.shopee.com/developer-guide/706"),
        }

    def is_configured(self) -> bool:
        return not self.live or not config.missing_live_config()

    def missing_config(self) -> list[str]:
        return config.missing_live_config() if self.live else []

    def push_url(self) -> str:
        return config.push_url()

    # ---- authorization ---------------------------------------------------------------
    def authorize_url(self, state: str, redirect_uri: str) -> str:
        return self.client.authorize_url(redirect_uri, state)

    def exchange_callback(self, params: Mapping[str, str]) -> list[TokenSet]:
        code = params.get("code", "")
        if not code:
            raise MarketplaceError("missing authorization code", "bad_callback", 400)
        shop_id, main_id = params.get("shop_id"), params.get("main_account_id")
        if not shop_id and not main_id:
            raise MarketplaceError("callback carries neither shop_id nor main_account_id", "bad_callback", 400)
        d = self.client.get_token(code, shop_id=shop_id, main_account_id=None if shop_id else main_id)
        shop_ids = [str(shop_id)] if shop_id else [str(s) for s in d.get("shop_id_list") or []]
        if not shop_ids:
            raise MarketplaceError("Shopee returned no authorized shop", "bad_callback", 400)
        return [self._tokens(d, sid) for sid in shop_ids]

    def _tokens(self, d: dict[str, Any], shop_id: str) -> TokenSet:
        now = datetime.now(timezone.utc)
        return TokenSet(
            access_token=d["access_token"], refresh_token=d["refresh_token"], external_shop_id=str(shop_id),
            access_expires_at=now + timedelta(seconds=int(d.get("expire_in") or 14400)),
            refresh_expires_at=now + timedelta(days=30))  # refresh_token: valid 30 days, single use

    def refresh(self, tokens: TokenSet) -> TokenSet:
        d = self.client.refresh_token(tokens.refresh_token, tokens.external_shop_id)
        new = self._tokens(d, tokens.external_shop_id)
        new.authorized_until, new.region, new.shop_name = tokens.authorized_until, tokens.region, tokens.shop_name
        return new

    def describe_shop(self, tokens: TokenSet) -> dict[str, Any]:
        d = self.client.get_shop_info(tokens.access_token, tokens.external_shop_id)
        return {"name": d.get("shop_name", ""), "region": d.get("region", ""), "authorized_until": _ts(d.get("expire_time"))}

    # ---- orders ------------------------------------------------------------------------
    def iter_orders(self, tokens: TokenSet, since: datetime, until: datetime) -> Iterator[NormalizedOrder]:
        start = since
        while start < until:
            end = min(start + ORDER_WINDOW, until)
            sns: list[str] = []
            cursor = ""
            while True:
                d = self.client.get_order_list(tokens.access_token, tokens.external_shop_id, int(start.timestamp()),
                                               int(end.timestamp()), cursor=cursor, page_size=100)
                r = d.get("response") or {}
                sns += [str(o["order_sn"]) for o in r.get("order_list") or []]
                if not r.get("more"):
                    break
                cursor = str(r.get("next_cursor") or "")
            yield from self.get_orders(tokens, sns)
            start = end

    def get_orders(self, tokens: TokenSet, external_ids: list[str]) -> list[NormalizedOrder]:
        out: list[NormalizedOrder] = []
        for i in range(0, len(external_ids), 50):  # order_sn_list limit [1,50]
            d = self.client.get_order_detail(tokens.access_token, tokens.external_shop_id, external_ids[i:i + 50])
            out += [map_order(o) for o in (d.get("response") or {}).get("order_list") or []]
        return out

    # ---- products ---------------------------------------------------------------------
    def iter_products(self, tokens: TokenSet) -> Iterator[NormalizedProduct]:
        ids: list[int] = []
        offset = 0
        while True:
            d = self.client.get_item_list(tokens.access_token, tokens.external_shop_id, offset=offset, page_size=100)
            r = d.get("response") or {}
            ids += [int(i["item_id"]) for i in r.get("item") or []]
            if not r.get("has_next_page"):
                break
            offset = int(r.get("next_offset") or 0)
        for i in range(0, len(ids), 50):  # get_item_base_info limit 50
            d = self.client.get_item_base_info(tokens.access_token, tokens.external_shop_id, ids[i:i + 50])
            for it in (d.get("response") or {}).get("item_list") or []:
                yield self._product(tokens, it)

    @staticmethod
    def _stock(obj: dict[str, Any]) -> int | None:
        try:
            return int(obj["stock_info_v2"]["summary_info"]["total_available_stock"])
        except (KeyError, TypeError, ValueError):
            return None

    def _product(self, tokens: TokenSet, it: dict[str, Any]) -> NormalizedProduct:
        item_id = it["item_id"]
        base = NormalizedProduct(external_id=str(item_id), name=str(it.get("item_name") or ""), sku=str(it.get("item_sku") or ""))
        if not it.get("has_model"):
            pi = (it.get("price_info") or [{}])[0]
            base.price, base.old_price = _money(pi.get("current_price")) or None, _money(pi.get("original_price")) or None
            base.currency = str(pi.get("currency") or "VND")
            base.stock = self._stock(it)
            return base
        d = (self.client.get_model_list(tokens.access_token, tokens.external_shop_id, int(item_id)).get("response") or {})
        tiers = d.get("tier_variation") or []
        prices: list[int] = []
        stock = 0
        for m in d.get("model") or []:
            if m.get("model_status") == "MODEL_UNAVAILABLE":
                continue
            pi = (m.get("price_info") or [{}])[0]
            price = _money(pi.get("current_price"))
            labels = []
            for t_i, opt_i in enumerate(m.get("tier_index") or []):
                try:
                    labels.append(tiers[t_i]["option_list"][opt_i]["option"])
                except (IndexError, KeyError, TypeError):
                    pass
            if price:
                prices.append(price)
                base.variants.append({"label": " / ".join(labels) or str(m.get("model_sku") or m.get("model_id")), "price": price})
            stock += self._stock(m) or 0
        base.price = min(prices) if prices else None
        base.stock = stock
        base.sellable = bool(prices)
        return base

    # ---- reviews ----------------------------------------------------------------------
    def iter_reviews(self, tokens: TokenSet, since: datetime | None) -> Iterator[ReviewItem]:
        cursor = ""
        for _ in range(10):  # get_comment returns at most ~500 recent comments per shop
            d = self.client.get_comment(tokens.access_token, tokens.external_shop_id, cursor=cursor, page_size=100)
            r = d.get("response") or {}
            for c in r.get("item_comment_list") or []:
                reply = c.get("comment_reply") or c.get("cmt_reply") or {}
                yield ReviewItem(
                    external_id=str(c["comment_id"]), rating=int(c.get("rating_star") or 0), text=str(c.get("comment") or ""),
                    buyer=str(c.get("buyer_username") or ""), item_id=str(c.get("item_id") or ""),
                    order_id=str(c.get("order_sn") or ""), created_at=_ts(c.get("create_time")),
                    already_replied=bool(reply.get("reply")), hidden=bool(c.get("hidden")))
            if not r.get("more"):
                return
            cursor = str(r.get("next_cursor") or "")

    def reply_review(self, tokens: TokenSet, review_id: str, text: str) -> None:
        d = self.client.reply_comment(tokens.access_token, tokens.external_shop_id,
                                      [{"comment_id": int(review_id), "comment": text}])
        for res in (d.get("response") or {}).get("result_list") or []:
            if res.get("fail_error"):
                raise MarketplaceError(
                    f"Shopee refused the reply: {res.get('fail_error')} {res.get('fail_message', '')}".strip(),
                    "reply_failed", 502)

    # ---- push ---------------------------------------------------------------------------
    def verify_webhook(self, *, url: str, headers: Mapping[str, str], body: bytes) -> bool:
        keys = [k for k in (config.push_key(), config.push_key_previous()) if k]
        if not keys:
            raise MarketplaceError("NANA_SHOPEE_PUSH_KEY not configured", "push_key_not_configured", 503)
        got = (headers.get("authorization") or "").strip().lower()
        if not got:
            raise MarketplaceError("missing Authorization header", "missing_signature", 401)
        signed = url.encode() + b"|" + body
        return any(hmac.compare_digest(hmac.new(k.encode(), signed, hashlib.sha256).hexdigest(), got) for k in keys)

    def parse_webhook(self, body: bytes) -> list[WebhookEvent]:
        try:
            d = json.loads(body.decode() or "{}")
        except ValueError:
            return [WebhookEvent("ignored", payload={"reason": "bad_json"})]
        if not isinstance(d, dict):
            return [WebhookEvent("ignored", payload={"reason": "bad_json"})]
        data = d.get("data") if isinstance(d.get("data"), dict) else {}
        shop = str(d.get("shop_id") or data.get("shop_id") or "")
        code = d.get("code")
        if code in PUSH_ORDER_CODES and data.get("ordersn"):
            return [WebhookEvent("order", shop, str(data["ordersn"]), {"status": data.get("status")})]
        if code == PUSH_AUTH_CANCELED:
            return [WebhookEvent("authorization_revoked", shop)]
        if code == PUSH_AUTH_EXPIRY:
            return [WebhookEvent("authorization_expiring", shop)]
        return [WebhookEvent("ignored", shop, payload={"reason": f"push_code_{code}"})]

    def webhook_ack(self) -> tuple[int, str]:
        return 204, ""  # Shopee: 2xx with an empty body within 3 seconds, otherwise it retries
