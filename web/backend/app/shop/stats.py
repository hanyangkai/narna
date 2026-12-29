"""Read-only business numbers for the founder's Agent OS (963x.xyz/OS).

No shared secret: the OS signs each request with its own Ed25519 key (same key it uses for HUYENCO.NET)
and this module checks the signature against the public key committed in keys/agent-os.pub.pem.
Signed string: ts, nonce, METHOD, path (with query), sha256(body), joined by newlines. ±120 s, no replays.
Only counts leave the server, never customer data.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from ..database import get_db
from .models import Shop, ShopConversation, ShopMessage, ShopOrder, ShopPage

logger = logging.getLogger("nana-shop")
router = APIRouter(prefix="/v1/shop", tags=["shop-stats"])

_KEY_PATH = Path(os.getenv("NANA_OS_PUBKEY_PATH", str(Path(__file__).parent / "keys" / "agent-os.pub.pem")))
_seen: dict[str, float] = {}
_cached_key = None
_cached_key_mtime: float | None = None


def _public_key():
    """Load the Agent OS public key. Raises HTTPException (never FileNotFoundError) when missing."""
    global _cached_key, _cached_key_mtime
    path = _KEY_PATH
    try:
        mtime = path.stat().st_mtime
    except FileNotFoundError as e:
        logger.error("agent-os public key missing at %s", path)
        raise HTTPException(
            status_code=503,
            detail="Agent OS public key not configured (keys/agent-os.pub.pem)",
        ) from e
    except OSError as e:
        logger.error("agent-os public key unreadable at %s: %s", path, type(e).__name__)
        raise HTTPException(status_code=503, detail="Agent OS public key unreadable") from e
    if _cached_key is not None and _cached_key_mtime == mtime:
        return _cached_key
    try:
        key = load_pem_public_key(path.read_bytes())
    except ValueError as e:
        logger.error("agent-os public key invalid at %s", path)
        raise HTTPException(status_code=503, detail="Agent OS public key invalid") from e
    _cached_key = key
    _cached_key_mtime = mtime
    return key


def verify_os_signature(method: str, path: str, body: bytes, headers: dict[str, str], now: float | None = None) -> None:
    now = time.time() if now is None else now
    ts, nonce, sig = headers.get("x-os-ts", ""), headers.get("x-os-nonce", ""), headers.get("x-os-sig", "")
    if not (ts.isdigit() and nonce and sig):
        raise HTTPException(status_code=401, detail="signature required")
    if abs(now * 1000 - int(ts)) > 120_000:
        raise HTTPException(status_code=401, detail="stale request")
    for k, exp in list(_seen.items()):
        if exp < now:
            _seen.pop(k, None)
    if nonce in _seen:
        raise HTTPException(status_code=401, detail="replayed request")
    payload = "\n".join([ts, nonce, method.upper(), path, hashlib.sha256(body).hexdigest()]).encode()
    try:
        _public_key().verify(base64.b64decode(sig), payload)
    except HTTPException:
        raise
    except (InvalidSignature, ValueError):
        raise HTTPException(status_code=401, detail="bad signature") from None
    _seen[nonce] = now + 240


def summary(db: Session, now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(timezone.utc)
    week = now - timedelta(days=7)
    real = ShopConversation.channel != "playground"
    active = db.scalar(
        select(func.count(distinct(ShopConversation.shop_id)))
        .join(ShopMessage, ShopMessage.conversation_id == ShopConversation.id)
        .where(real, ShopMessage.role == "bot", ShopMessage.created_at >= week)
    )
    customers = db.scalar(
        select(func.count(distinct(ShopConversation.id))).where(real, ShopConversation.last_customer_at >= week)
    )
    replies = db.scalar(
        select(func.count(ShopMessage.id))
        .join(ShopConversation, ShopMessage.conversation_id == ShopConversation.id)
        .where(real, ShopMessage.role == "bot", ShopMessage.created_at >= week)
    )
    return {
        "shops_total": db.scalar(select(func.count(Shop.id))) or 0,
        "signups_7d": db.scalar(select(func.count(Shop.id)).where(Shop.created_at >= week)) or 0,
        "shops_connected": db.scalar(select(func.count(distinct(ShopPage.shop_id))).where(ShopPage.status == "connected")) or 0,
        "active_shops_7d": active or 0,
        "customer_conversations_7d": customers or 0,
        "ai_replies_7d": replies or 0,
        "orders_7d": db.scalar(select(func.count(ShopOrder.id)).where(ShopOrder.created_at >= week)) or 0,
        "paying_shops": db.scalar(
            select(func.count(Shop.id)).where(Shop.plan != "free", Shop.plan_expires_at.is_not(None), Shop.plan_expires_at > now)
        )
        or 0,
    }


@router.get("/stats/summary")
async def stats_summary(request: Request, db: Session = Depends(get_db)) -> dict[str, int]:
    path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    verify_os_signature("GET", path, await request.body(), {k.lower(): v for k, v in request.headers.items()})
    return summary(db)
