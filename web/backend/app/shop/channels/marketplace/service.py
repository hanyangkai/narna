"""Channel-agnostic marketplace logic: accounts, token lifecycle, order + product sync."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, TypeVar

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ... import security
from ...knowledge import load_knowledge, save_knowledge
from ...models import Shop, ShopOrder
from ...plans import aware
from ...textutil import normalize
from . import state as oauth_state
from .base import (
    MarketplaceAdapter, MarketplaceError, NormalizedOrder, NormalizedProduct, ReauthRequired, TokenSet,
)
from .models import ShopMpAccount, ShopMpOrderLink

logger = logging.getLogger("nana-shop")
T = TypeVar("T")

REFRESH_SKEW = timedelta(minutes=5)
EXPIRY_WARN = timedelta(days=14)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- accounts
def _meta(acc: ShopMpAccount) -> dict[str, Any]:
    try:
        d = json.loads(acc.meta_json or "{}")
        return d if isinstance(d, dict) else {}
    except json.JSONDecodeError:
        return {}


def set_meta(acc: ShopMpAccount, **kv: Any) -> None:
    m = _meta(acc)
    for k, v in kv.items():
        if v is None:
            m.pop(k, None)
        else:
            m[k] = v
    acc.meta_json = json.dumps(m, ensure_ascii=False, default=str)


def _iso(dt: datetime | None) -> str | None:
    dt = aware(dt)
    return dt.isoformat() if dt else None


def account_dict(acc: ShopMpAccount, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    until = aware(acc.authorized_until)
    warnings: list[str] = []
    if acc.status == "reauth_required":
        warnings.append("reauth_required")
    if acc.status == "revoked":
        warnings.append("revoked")
    if until and until - now < EXPIRY_WARN and acc.status == "connected":
        warnings.append("authorization_expiring")
    if _meta(acc).get("expiring"):
        warnings.append("authorization_expiring")
    return {
        "id": acc.id, "channel": acc.channel, "external_shop_id": acc.external_shop_id, "name": acc.name,
        "region": acc.region, "status": acc.status, "authorized_until": _iso(acc.authorized_until),
        "access_expires_at": _iso(acc.access_expires_at), "refresh_expires_at": _iso(acc.refresh_expires_at),
        "last_order_sync_at": _iso(acc.last_order_sync_at), "last_product_sync_at": _iso(acc.last_product_sync_at),
        "last_review_sync_at": _iso(acc.last_review_sync_at), "last_chat_sync_at": _iso(acc.last_chat_sync_at),
        "last_error": acc.last_error, "warnings": sorted(set(warnings)),
    }


def tokens_of(acc: ShopMpAccount) -> TokenSet:
    return TokenSet(
        access_token=security.decrypt(acc.access_token_enc), refresh_token=security.decrypt(acc.refresh_token_enc),
        external_shop_id=acc.external_shop_id, access_expires_at=aware(acc.access_expires_at),
        refresh_expires_at=aware(acc.refresh_expires_at), authorized_until=aware(acc.authorized_until),
        region=acc.region, shop_name=acc.name, extra=_meta(acc),
    )


def store_tokens(acc: ShopMpAccount, t: TokenSet) -> None:
    acc.access_token_enc = security.encrypt(t.access_token)
    acc.refresh_token_enc = security.encrypt(t.refresh_token)
    acc.access_expires_at = t.access_expires_at
    acc.refresh_expires_at = t.refresh_expires_at
    if t.authorized_until:
        acc.authorized_until = t.authorized_until
    if t.region:
        acc.region = t.region
    if t.shop_name:
        acc.name = t.shop_name
    acc.status = "connected"
    acc.last_error = ""
    set_meta(acc, expiring=None)


def begin_authorization(shop: Shop, adapter: MarketplaceAdapter, redirect_uri: str) -> dict[str, str]:
    if not adapter.is_configured():
        raise MarketplaceError(
            f"{adapter.display_name} is not configured on this server (missing: {', '.join(adapter.missing_config())})",
            "not_configured", 503)
    st = oauth_state.make_state(shop.id, adapter.channel)
    return {"authorize_url": adapter.authorize_url(st, redirect_uri), "state": st}


def complete_authorization(db: Session, adapter: MarketplaceAdapter, params: dict[str, str]) -> tuple[list[ShopMpAccount], int]:
    """Connect every shop of this authorization. Returns them, and how many another Nana shop already holds."""
    shop_id = oauth_state.read_state(params.get("state", ""), adapter.channel)
    if shop_id is None:
        raise MarketplaceError("invalid or expired authorization state", "bad_state", 400)
    shop = db.get(Shop, shop_id)
    if shop is None:
        raise MarketplaceError("shop not found", "shop_not_found", 404)
    out: list[ShopMpAccount] = []
    skipped = 0
    try:
        token_sets = adapter.exchange_callback(params)
    except (KeyError, TypeError, ValueError) as e:  # provider answered with an unexpected shape
        raise MarketplaceError(f"unexpected {adapter.display_name} token response: {e}", "bad_response", 502) from e
    for t in token_sets:
        acc = db.query(ShopMpAccount).filter(
            ShopMpAccount.channel == adapter.channel, ShopMpAccount.external_shop_id == t.external_shop_id).first()
        if acc is not None and acc.shop_id != shop.id:
            skipped += 1
            continue
        if acc is None:
            acc = ShopMpAccount(shop_id=shop.id, channel=adapter.channel, external_shop_id=t.external_shop_id)
            db.add(acc)
        try:
            info = adapter.describe_shop(t)
        except MarketplaceError as e:  # shop info is best effort; tokens are what matters
            logger.warning("%s describe_shop failed: %s", adapter.channel, e)
            info = {}
        if info.get("name") and not t.shop_name:
            t.shop_name = info["name"]
        if info.get("region") and not t.region:
            t.region = info["region"]
        if info.get("authorized_until"):
            t.authorized_until = info["authorized_until"]
        store_tokens(acc, t)
        out.append(acc)
    if skipped and not out:
        raise MarketplaceError(
            f"this {adapter.display_name} shop is already connected to another Nana shop", "account_taken", 409)
    db.commit()
    return out, skipped


def fresh_tokens(db: Session, acc: ShopMpAccount, adapter: MarketplaceAdapter, force: bool = False,
                 now: datetime | None = None) -> TokenSet:
    """Tokens that are valid for at least a few minutes, refreshing (and persisting) when needed.

    Refresh tokens can be single-use and rotating (Shopee), so the new pair is committed before the
    caller continues, under a row lock where the database supports it.
    """
    now = now or utcnow()
    if acc.status == "revoked":
        raise ReauthRequired("authorization was cancelled by the seller")
    locked = (db.query(ShopMpAccount).filter(ShopMpAccount.id == acc.id).with_for_update()
              .populate_existing().one())
    t = tokens_of(locked)
    needs = force or t.access_expires_at is None or t.access_expires_at - now < REFRESH_SKEW
    if not needs:
        return t
    if t.refresh_expires_at is not None and t.refresh_expires_at < now:
        locked.status = "reauth_required"
        locked.last_error = "refresh token expired"
        db.commit()
        raise ReauthRequired("refresh token expired; the seller must authorize again")
    try:
        new = adapter.refresh(t)
    except ReauthRequired:
        locked.status = "reauth_required"
        locked.last_error = "refresh rejected"
        db.commit()
        raise
    store_tokens(locked, new)
    db.commit()
    return tokens_of(locked)


def call_with_tokens(db: Session, acc: ShopMpAccount, adapter: MarketplaceAdapter, fn: Callable[[TokenSet], T]) -> T:
    """Run `fn(tokens)`; on a rejected access token refresh once and retry."""
    tokens = fresh_tokens(db, acc, adapter)
    try:
        return fn(tokens)
    except MarketplaceError as e:
        if e.code != "token_invalid":
            raise
    return fn(fresh_tokens(db, acc, adapter, force=True))


# --------------------------------------------------------------------------- orders
# Extension point for other modules (shipping GHN/GHTK, CRM, ...): called after a marketplace order is created or
# updated, inside the sync transaction, as listener(db, account, order, "created" | "updated"). Listener errors
# are logged and never break the sync.
OrderListener = Callable[[Session, ShopMpAccount, ShopOrder, str], None]
_ORDER_LISTENERS: list[OrderListener] = []


def add_order_listener(fn: OrderListener) -> None:
    if fn not in _ORDER_LISTENERS:
        _ORDER_LISTENERS.append(fn)


def remove_order_listener(fn: OrderListener) -> None:
    if fn in _ORDER_LISTENERS:
        _ORDER_LISTENERS.remove(fn)


def _notify(db: Session, acc: ShopMpAccount, order: ShopOrder, change: str) -> None:
    for fn in list(_ORDER_LISTENERS):
        try:
            fn(db, acc, order, change)
        except Exception:  # noqa: BLE001 - a CRM/shipping hook must not break order sync
            logger.exception("marketplace order listener failed")


def _fingerprint(no: NormalizedOrder) -> str:
    blob = json.dumps(
        [no.raw_status, no.items, no.total_amount, no.address, no.phone, no.customer_name, no.notes],
        ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


def _order_notes(channel: str, no: NormalizedOrder) -> str:
    parts = [f"[{channel} #{no.external_id}] {no.raw_status}"]
    if no.currency and no.currency != "VND":
        parts.append(f"tiền tệ {no.currency}")
    if no.pii_masked:
        parts.append("thông tin người mua bị sàn che (cần quyền xem dữ liệu nhạy cảm)")
    if no.notes:
        parts.append(no.notes)
    return " · ".join(parts)


def _canonical_order(db: Session, acc: ShopMpAccount, no: NormalizedOrder) -> None:
    from ...commerce.canonical import safe_order
    safe_order(
        db, acc.shop_id, platform=acc.channel, external_id=no.external_id, channel_id=str(acc.id),
        fields={
            "status": no.status, "raw_status": no.raw_status, "total_amount": int(no.total_amount),
            "currency": no.currency, "customer_name": no.customer_name, "items": no.items,
        },
        raw={
            "external_id": no.external_id, "status": no.status, "raw_status": no.raw_status,
            "items": no.items, "total_amount": no.total_amount, "currency": no.currency,
            "customer_name": no.customer_name, "notes": no.notes,
        },
        payload_kind="normalized",
        source_timestamp=no.updated_at or no.created_at,
    )


def upsert_order(db: Session, acc: ShopMpAccount, no: NormalizedOrder) -> str:
    """Insert or update the Nana order for a marketplace order. Returns created|updated|unchanged|skipped."""
    if no.skip:
        return "skipped"
    fp = _fingerprint(no)
    link = db.query(ShopMpOrderLink).filter(
        ShopMpOrderLink.account_id == acc.id, ShopMpOrderLink.external_order_id == no.external_id).first()
    order = db.get(ShopOrder, link.order_id) if link else None
    fields = {
        "customer_name": no.customer_name, "phone": no.phone, "address": no.address,
        "items_json": json.dumps(no.items, ensure_ascii=False), "total_amount": int(no.total_amount),
        "notes": _order_notes(acc.channel, no), "status": no.status,
    }
    if link is not None and order is not None:
        if link.fingerprint == fp:
            return "unchanged"
        for k, v in fields.items():
            setattr(order, k, v)
        link.raw_status, link.fingerprint = no.raw_status, fp
        _canonical_order(db, acc, no)
        _notify(db, acc, order, "updated")
        return "updated"
    order = ShopOrder(shop_id=acc.shop_id, conversation_id=None, source=acc.channel, **fields)
    if no.created_at:
        order.created_at = aware(no.created_at)
    db.add(order)
    db.flush()
    if link is None:
        db.add(ShopMpOrderLink(
            account_id=acc.id, shop_id=acc.shop_id, external_order_id=no.external_id, order_id=order.id,
            raw_status=no.raw_status, fingerprint=fp))
    else:
        link.order_id, link.raw_status, link.fingerprint = order.id, no.raw_status, fp
    _canonical_order(db, acc, no)
    _notify(db, acc, order, "created")
    return "created"


def sync_orders(db: Session, acc: ShopMpAccount, adapter: MarketplaceAdapter, days: int = 15,
                now: datetime | None = None) -> dict[str, int]:
    now = now or utcnow()
    since = now - timedelta(days=max(1, min(days, 90)))
    last = aware(acc.last_order_sync_at)
    if last is not None:
        since = max(since, last - timedelta(minutes=10))
    counts = {"created": 0, "updated": 0, "unchanged": 0, "skipped": 0}

    def run(t: TokenSet) -> None:
        for no in adapter.iter_orders(t, since, now):
            counts[upsert_order(db, acc, no)] += 1

    call_with_tokens(db, acc, adapter, run)
    acc.last_order_sync_at = now
    db.commit()
    return counts


def sync_orders_by_id(db: Session, acc: ShopMpAccount, adapter: MarketplaceAdapter, ids: list[str]) -> dict[str, int]:
    counts = {"created": 0, "updated": 0, "unchanged": 0, "skipped": 0}
    orders = call_with_tokens(db, acc, adapter, lambda t: adapter.get_orders(t, ids))
    for no in orders:
        counts[upsert_order(db, acc, no)] += 1
    db.commit()
    return counts


# --------------------------------------------------------------------------- products -> knowledge
def merge_products_into_knowledge(
    k: dict[str, Any], products: list[NormalizedProduct], channel_label: str, overwrite_prices: bool = False,
) -> tuple[dict[str, Any], dict[str, int]]:
    """Add marketplace products to the shop knowledge base without clobbering owner-edited data.

    * new product name  -> appended (price, stock, SKU alias, note naming the channel)
    * existing name     -> only fills missing stock/price; price is replaced only if `overwrite_prices`
    * nothing is ever deleted, so owner edits and manual products survive every sync
    """
    existing = {normalize(p["name"]): p for p in k.get("products", [])}
    counts = {"added": 0, "updated": 0, "skipped": 0}
    for mp in products:
        if not mp.sellable or not mp.name.strip():
            counts["skipped"] += 1
            continue
        key = normalize(mp.name)
        cur = existing.get(key)
        if cur is None:
            entry = {
                "name": mp.name.strip(), "price": mp.price, "old_price": mp.old_price if mp.old_price != mp.price else None,
                "unit": "", "note": f"Có bán trên {channel_label}", "aliases": [mp.sku] if mp.sku else [],
                "combos": [{"label": v["label"], "price": v["price"]} for v in mp.variants if v.get("price") is not None],
                "stock": mp.stock,
            }
            k.setdefault("products", []).append(entry)
            existing[key] = entry
            counts["added"] += 1
            continue
        changed = False
        if cur.get("stock") is None and mp.stock is not None:
            cur["stock"], changed = mp.stock, True
        if mp.price is not None and (overwrite_prices or cur.get("price") is None) and cur.get("price") != mp.price:
            cur["price"], changed = mp.price, True
        if mp.sku and mp.sku not in cur.get("aliases", []):
            cur.setdefault("aliases", []).append(mp.sku)
            changed = True
        counts["updated" if changed else "skipped"] += 1
    return k, counts


def sync_products(db: Session, acc: ShopMpAccount, adapter: MarketplaceAdapter,
                  overwrite_prices: bool = False, now: datetime | None = None) -> dict[str, int]:
    products = call_with_tokens(db, acc, adapter, lambda t: list(adapter.iter_products(t)))
    k = load_knowledge(db, acc.shop_id)
    k, counts = merge_products_into_knowledge(k, products, adapter.display_name, overwrite_prices)
    save_knowledge(db, acc.shop_id, k)
    from ...commerce.canonical import safe_product
    for mp in products:
        if not mp.external_id:
            continue
        safe_product(
            db, acc.shop_id, platform=acc.channel, external_id=mp.external_id, channel_id=str(acc.id),
            fields={"name": mp.name, "sku": mp.sku, "price": mp.price, "stock": mp.stock, "currency": mp.currency},
            raw={"external_id": mp.external_id, "name": mp.name, "sku": mp.sku, "price": mp.price,
                 "stock": mp.stock, "currency": mp.currency, "variants": mp.variants},
            payload_kind="normalized",
        )
    acc.last_product_sync_at = now or utcnow()
    db.commit()
    counts["fetched"] = len(products)
    return counts


# --------------------------------------------------------------------------- misc
def get_account(db: Session, shop: Shop, channel: str, account_id: int) -> ShopMpAccount:
    acc = db.get(ShopMpAccount, account_id)
    if acc is None or acc.shop_id != shop.id or acc.channel != channel:
        raise MarketplaceError("marketplace account not found", "account_not_found", 404)
    return acc


def disconnect(db: Session, acc: ShopMpAccount) -> None:
    acc.status = "revoked"
    acc.access_token_enc = acc.refresh_token_enc = ""
    acc.access_expires_at = acc.refresh_expires_at = None
    db.commit()


def safe_commit(db: Session) -> bool:
    try:
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False
