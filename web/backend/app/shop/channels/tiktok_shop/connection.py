"""Seller authorization, token storage / refresh and connection lifecycle."""

from __future__ import annotations

import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Callable, TypeVar
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from ... import security
from ...models import Shop, ShopConversation
from ..store import MAX_ACCOUNTS
from . import config
from .client import TikTokClient, TokenSet
from .errors import TikTokApiError, TikTokAuthError, TikTokError, TikTokNotConfigured
from .models import (
    CONNECTED, DEAUTHORIZED, DISCONNECTED, REAUTH_REQUIRED, TikTokAuthState, TikTokConnection,
)

logger = logging.getLogger("nana-shop.tiktok")

T = TypeVar("T")

STATE_TTL_MINUTES = 30
# Access tokens live 7 days; refresh well before expiry so an in-flight job never hits a dead token.
REFRESH_SKEW_SECONDS = 600
SUPPORTED_REGION = "VN"

# Subscribed on connect (Update Shop Webhook). Lifecycle events are required to keep access long-lived.
WEBHOOK_TOPICS = (
    "ORDER_STATUS_CHANGE", "NEW_MESSAGE", "SELLER_DEAUTHORIZATION", "UPCOMING_AUTHORIZATION_EXPIRATION",
)


def _now_ts(now: datetime | None) -> int:
    return int((now or datetime.now(timezone.utc)).timestamp())


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# --------------------------------------------------------------------------- authorize
def begin_authorization(db: Session, shop: Shop, now: datetime | None = None) -> dict[str, str]:
    """Create a single-use `state` and return the seller authorization URL.

    Live: `https://services.tiktokshop.com/open/authorize?service_id=..&state=..` (non-US sellers).
    Mock: points straight at our own callback with the fixture auth code, so the whole flow runs offline.
    """
    now = now or datetime.now(timezone.utc)
    state = secrets.token_urlsafe(24)
    db.add(TikTokAuthState(shop_id=shop.id, state=state, created_at=now,
                           expires_at=now + timedelta(minutes=STATE_TTL_MINUTES)))
    db.commit()
    if config.is_live():
        if not config.service_id():
            config.report_missing("tiktok_shop", config.missing_config())
            raise TikTokNotConfigured(config.CHANNEL_SOON)
        url = f"{config.authorize_url()}?{urlencode({'service_id': config.service_id(), 'state': state})}"
    else:
        from .fixtures import MOCK_AUTH_CODE

        url = f"/v1/shop/tiktok-shop/oauth/callback?{urlencode({'code': MOCK_AUTH_CODE, 'state': state})}"
    return {"authorize_url": url, "state": state, "mode": config.shop_mode()}


def consume_state(db: Session, state: str, now: datetime | None = None) -> Shop:
    """Validate and burn a `state`; returns the Nana shop that started the flow."""
    now = now or datetime.now(timezone.utc)
    row = db.query(TikTokAuthState).filter(TikTokAuthState.state == state).first() if state else None
    if row is None or row.used or _aware(row.expires_at) < now:
        raise TikTokAuthError("invalid or expired authorization state", code="invalid_state")
    row.used = True
    shop = db.get(Shop, row.shop_id)
    if shop is None:
        raise TikTokAuthError("shop no longer exists", code="invalid_state")
    db.commit()
    return shop


def _store_tokens(conn: TikTokConnection, ts: TokenSet) -> None:
    conn.access_token_enc = security.encrypt(ts.access_token)
    conn.refresh_token_enc = security.encrypt(ts.refresh_token)
    conn.access_expires_at = ts.access_expires_at
    conn.refresh_expires_at = ts.refresh_expires_at
    if ts.granted_scopes is not None:
        conn.granted_scopes = json.dumps(ts.granted_scopes)
    if ts.open_id:
        conn.open_id = ts.open_id


def complete_authorization(db: Session, shop: Shop, client: TikTokClient, auth_code: str) -> tuple[list[TikTokConnection], int]:
    """Exchange the redirect `code` and connect every Vietnam shop it covers.

    Returns the connections and how many shops were left out (held by another Nana shop, or over the limit).
    """
    try:
        ts = client.exchange_code(auth_code)
    except TikTokAuthError as e:
        # OAuth callback: clearer than generic reauth_required for a failed first exchange.
        logger.warning("tiktok token exchange failed shop_id=%s detail=%s", shop.id, str(e)[:200])
        raise TikTokAuthError(str(e), code="token_exchange_failed") from e
    except TikTokApiError as e:
        logger.warning(
            "tiktok token exchange api_error shop_id=%s api_code=%s message=%s request_id=%s",
            shop.id, e.api_code, (e.api_message or "")[:200], e.request_id or "",
        )
        raise TikTokAuthError(
            f"TikTok token exchange failed ({e.api_code})", code="token_exchange_failed",
        ) from e

    try:
        shops = client.authorized_shops(ts.access_token)
    except TikTokApiError as e:
        logger.warning(
            "tiktok authorized_shops failed shop_id=%s api_code=%s message=%s request_id=%s",
            shop.id, e.api_code, (e.api_message or "")[:200], e.request_id or "",
        )
        raise TikTokError(
            f"TikTok authorized_shops failed ({e.api_code}): {e.api_message}",
            code="shops_fetch_failed",
        ) from e
    except TikTokError as e:
        # Transport / other: keep the original stable code (e.g. tiktok_unreachable).
        logger.warning(
            "tiktok authorized_shops error shop_id=%s code=%s detail=%s",
            shop.id, getattr(e, "code", type(e).__name__), str(e)[:200],
        )
        raise

    vn_shops = [s for s in shops if str(s.get("region", "")).upper() == SUPPORTED_REGION]
    if not vn_shops:
        raise TikTokAuthError("no Vietnam (VN) TikTok Shop was authorized", code="no_vn_shop")

    # One seller login can own several shops. A shop that cannot be added must not block the others.
    linked: list[TikTokConnection] = []
    refused: list[TikTokError] = []
    active = {c.tiktok_shop_id for c in connected_shops(db, shop)}
    for item in vn_shops:
        tiktok_id = str(item["id"])
        conn = db.query(TikTokConnection).filter(TikTokConnection.tiktok_shop_id == tiktok_id).first()
        if conn is not None and conn.shop_id != shop.id and conn.status != DISCONNECTED:
            refused.append(TikTokError("this TikTok Shop is already connected to another Nana shop", code="shop_taken"))
            continue
        if tiktok_id not in active and len(active) >= MAX_ACCOUNTS:
            refused.append(TikTokError(
                f"this Nana shop already has {MAX_ACCOUNTS} TikTok Shops connected", code="channel_limit"))
            continue
        if conn is None:
            conn = TikTokConnection(tiktok_shop_id=tiktok_id, shop_id=shop.id)
            db.add(conn)
        conn.shop_id = shop.id
        conn.shop_cipher = str(item.get("cipher") or "")
        conn.shop_name = str(item.get("name") or "")
        conn.region = str(item.get("region") or "")
        conn.seller_name = ts.seller_name
        conn.status = CONNECTED
        conn.authorization_expires_at = None
        conn.last_error = ""
        _store_tokens(conn, ts)
        active.add(tiktok_id)
        linked.append(conn)
    if not linked:
        raise refused[0]
    db.commit()
    return linked, len(refused)


# --------------------------------------------------------------------------- tokens
def scopes_of(conn: TikTokConnection) -> list[str] | None:
    """Granted scopes, or None when TikTok did not report them."""
    if not conn.granted_scopes:
        return None
    try:
        data = json.loads(conn.granted_scopes)
    except json.JSONDecodeError:
        return None
    return [str(s) for s in data] if isinstance(data, list) else None


def cs_available(conn: TikTokConnection) -> bool:
    """Buyer chat needs the (separately approved) `seller.customer_service` scope."""
    scopes = scopes_of(conn)
    if scopes is not None:
        return config.CS_SCOPE in scopes
    return config.cs_flag_enabled()


def _mark(conn: TikTokConnection, status: str, error: str = "") -> None:
    conn.status = status
    conn.last_error = error[:255]


def ensure_fresh_token(
    db: Session, conn: TikTokConnection, client: TikTokClient, now: datetime | None = None, *, force: bool = False,
) -> str:
    """Return a valid access token, refreshing it when it is about to expire.

    A refresh *rejected by TikTok* flips the connection to `reauth_required` (the seller must
    authorize again); a transient network failure leaves it untouched.
    """
    ts_now = _now_ts(now)
    if conn.status != CONNECTED:
        raise TikTokAuthError(f"connection is {conn.status}", code=conn.status)
    if not force and conn.access_expires_at - REFRESH_SKEW_SECONDS > ts_now and conn.access_token_enc:
        return security.decrypt(conn.access_token_enc)
    refresh_token = security.decrypt(conn.refresh_token_enc)
    if not refresh_token or conn.refresh_expires_at <= ts_now:
        _mark(conn, REAUTH_REQUIRED, "refresh token expired")
        db.commit()
        raise TikTokAuthError("refresh token expired; seller must re-authorize")
    try:
        ts = client.refresh(refresh_token)
    except (TikTokAuthError, TikTokApiError) as e:
        _mark(conn, REAUTH_REQUIRED, str(e))
        db.commit()
        raise TikTokAuthError("TikTok rejected the refresh token; seller must re-authorize") from e
    # Shops connected by the same login share one token pair; TikTok may retire the old refresh token.
    for other in db.query(TikTokConnection).filter(
            TikTokConnection.shop_id == conn.shop_id, TikTokConnection.status == CONNECTED,
            TikTokConnection.id != conn.id).all():
        if security.decrypt(other.refresh_token_enc) == refresh_token:
            _store_tokens(other, ts)
    _store_tokens(conn, ts)
    conn.last_error = ""
    db.commit()
    return ts.access_token


# Codes TikTok uses for an invalid / expired access token. Treated as "refresh once and retry".
# Unverified against live traffic: the refresh itself is authoritative either way.
AUTH_EXPIRED_API_CODES = {"105001", "105002"}


def call_with_token(db: Session, conn: TikTokConnection, client: TikTokClient, fn: Callable[[str], T],
                    now: datetime | None = None) -> T:
    """Run `fn(access_token)`; on an auth-expired API error refresh once and retry."""
    token = ensure_fresh_token(db, conn, client, now)
    try:
        return fn(token)
    except TikTokApiError as e:
        if str(e.api_code) not in AUTH_EXPIRED_API_CODES:
            raise
        return fn(ensure_fresh_token(db, conn, client, now, force=True))


def refresh_expiring(db: Session, client: TikTokClient, now: datetime | None = None,
                     within_seconds: int = 2 * 86_400) -> list[int]:
    """Cron helper: refresh every connection whose access token expires within `within_seconds`."""
    ts_now = _now_ts(now)
    refreshed: list[int] = []
    for conn in db.query(TikTokConnection).filter(TikTokConnection.status == CONNECTED).all():
        if conn.access_expires_at - within_seconds <= ts_now:
            try:
                ensure_fresh_token(db, conn, client, now, force=True)
                refreshed.append(conn.id)
            except TikTokError as e:
                logger.warning("token refresh failed for connection %s: %s", conn.id, e)
    return refreshed


# --------------------------------------------------------------------------- lifecycle
def subscribe_webhooks(db: Session, conn: TikTokConnection, client: TikTokClient,
                       now: datetime | None = None) -> list[str]:
    token = ensure_fresh_token(db, conn, client, now)
    topics = [t for t in WEBHOOK_TOPICS if t != "NEW_MESSAGE" or cs_available(conn)]
    for topic in topics:
        client.subscribe_webhook(token, conn.shop_cipher, topic, config.webhook_address())
    return topics


def disconnect(db: Session, conn: TikTokConnection) -> None:
    """Owner-initiated: forget the tokens locally. (The seller revokes app access in Seller Center.)"""
    _mark(conn, DISCONNECTED)
    conn.access_token_enc = conn.refresh_token_enc = ""
    db.commit()


def mark_deauthorized(db: Session, conn: TikTokConnection) -> None:
    """SELLER_DEAUTHORIZATION webhook: stop calling TikTok for this shop and drop its credentials."""
    _mark(conn, DEAUTHORIZED, "seller deauthorized the app")
    conn.access_token_enc = conn.refresh_token_enc = ""
    db.commit()


def connections_for_shop(db: Session, shop: Shop) -> list[TikTokConnection]:
    return db.query(TikTokConnection).filter(TikTokConnection.shop_id == shop.id).order_by(TikTokConnection.id).all()


def connected_shops(db: Session, shop: Shop) -> list[TikTokConnection]:
    return [c for c in connections_for_shop(db, shop) if c.status == CONNECTED]


def active_connection(db: Session, shop: Shop, connection_id: int | None = None) -> TikTokConnection | None:
    """The connection asked for, or the shop's first one."""
    return next((c for c in connected_shops(db, shop) if connection_id is None or c.id == connection_id), None)


def connection_for_conversation(db: Session, shop: Shop, conv: ShopConversation) -> TikTokConnection | None:
    """The TikTok Shop the buyer wrote to. Chats from before accounts were recorded use the first one."""
    return next((c for c in connected_shops(db, shop) if not conv.account_id or c.tiktok_shop_id == conv.account_id), None)


def connection_for_tiktok_shop(db: Session, tiktok_shop_id: str) -> TikTokConnection | None:
    return db.query(TikTokConnection).filter(TikTokConnection.tiktok_shop_id == str(tiktok_shop_id)).first()


def _ts_iso(ts: int | None) -> str | None:
    if not ts:
        return None
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()


def connection_dict(conn: TikTokConnection) -> dict:
    return {
        "id": conn.id, "tiktok_shop_id": conn.tiktok_shop_id, "shop_name": conn.shop_name, "region": conn.region,
        "status": conn.status, "customer_service_enabled": cs_available(conn),
        "granted_scopes": scopes_of(conn),
        "access_expires_at": conn.access_expires_at,
        "access_expires_at_iso": _ts_iso(conn.access_expires_at),
        "authorization_expires_at": conn.authorization_expires_at,
        "authorization_expires_at_iso": _ts_iso(conn.authorization_expires_at),
        "last_order_sync_at": conn.last_order_sync_at,
        "last_order_sync_at_iso": _ts_iso(conn.last_order_sync_at),
        "last_product_sync_at": conn.last_product_sync_at,
        "last_product_sync_at_iso": _ts_iso(conn.last_product_sync_at),
        "last_error": conn.last_error,
    }

