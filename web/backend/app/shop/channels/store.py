"""Persistence helpers for connected channel accounts, OAuth handshakes and channel posts."""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from .. import security
from ..models import Shop, ShopChannelAccount, ShopChannelOAuthState, ShopChannelPost
from ..plans import aware
from .base import ChannelAccountRef

MAX_ACCOUNTS = 50  # per channel; only stops abuse, shops pay for AI messages
STATE_TTL = timedelta(minutes=10)  # Zalo authorization codes live 10 minutes


class ChannelStoreError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _now() -> datetime:
    return datetime.now(timezone.utc)


def load_meta(row: ShopChannelAccount) -> dict[str, Any]:
    try:
        d = json.loads(row.metadata_json or "{}")
        return d if isinstance(d, dict) else {}
    except json.JSONDecodeError:
        return {}


def save_meta(row: ShopChannelAccount, meta: dict[str, Any]) -> None:
    row.metadata_json = json.dumps(meta, ensure_ascii=False)


def upsert_account(
    db: Session, shop: Shop, channel: str, external_id: str, *, name: str = "", token: str = "",
    refresh_token: str = "", expires_at: datetime | None = None, refresh_expires_at: datetime | None = None,
    meta: dict[str, Any] | None = None,
) -> ShopChannelAccount:
    external_id = str(external_id).strip()
    if not external_id:
        raise ChannelStoreError("invalid_account", "Thiếu mã tài khoản")
    row = db.query(ShopChannelAccount).filter(
        ShopChannelAccount.channel == channel, ShopChannelAccount.external_id == external_id).first()
    if row is not None and row.shop_id != shop.id:
        raise ChannelStoreError("account_taken", "Tài khoản này đã được kết nối với shop khác")
    if (row is None or row.status == "disabled") and len(accounts_of(db, shop.id, channel)) >= MAX_ACCOUNTS:
        raise ChannelStoreError("channel_limit", f"Mỗi kênh nối được tối đa {MAX_ACCOUNTS} tài khoản. Hãy ngắt bớt một tài khoản trước.")
    if row is None:
        row = ShopChannelAccount(shop_id=shop.id, channel=channel, external_id=external_id)
        db.add(row)
    row.name = name or row.name
    if token:
        row.token_enc = security.encrypt(token)
        row.token_last4 = token[-4:]
    if refresh_token:
        row.refresh_token_enc = security.encrypt(refresh_token)
    row.token_expires_at = expires_at
    row.refresh_expires_at = refresh_expires_at
    if meta is not None:
        merged = {**load_meta(row), **meta}
        save_meta(row, merged)
    row.status = "connected"
    row.last_error = ""
    row.connected_at = _now()
    db.commit()
    return row


def accounts_of(db: Session, shop_id: int, channel: str, include_disabled: bool = False) -> list[ShopChannelAccount]:
    q = db.query(ShopChannelAccount).filter(
        ShopChannelAccount.shop_id == shop_id, ShopChannelAccount.channel == channel)
    if not include_disabled:
        q = q.filter(ShopChannelAccount.status != "disabled")
    return q.order_by(ShopChannelAccount.id).all()


def find_account(db: Session, channel: str, external_id: str) -> ShopChannelAccount | None:
    return db.query(ShopChannelAccount).filter(
        ShopChannelAccount.channel == channel, ShopChannelAccount.external_id == str(external_id),
        ShopChannelAccount.status != "disabled").first()


def disconnect(db: Session, shop: Shop, channel: str, account_pk: int | None = None) -> int:
    """Disconnect one account of the channel, or all of them."""
    n = 0
    for row in accounts_of(db, shop.id, channel):
        if account_pk is not None and row.id != account_pk:
            continue
        row.status, row.token_enc, row.refresh_token_enc, row.token_last4 = "disabled", "", "", ""
        n += 1
    db.commit()
    return n


def ref_from_row(row: ShopChannelAccount, page: Any = None) -> ChannelAccountRef:
    return ChannelAccountRef(
        channel=row.channel, shop_id=row.shop_id, external_id=row.external_id, name=row.name,
        token=security.decrypt(row.token_enc), page=page, account=row, meta=load_meta(row))


def account_dict(row: ShopChannelAccount) -> dict[str, Any]:
    meta = load_meta(row)
    return {
        "id": row.id, "channel": row.channel, "external_id": row.external_id, "name": row.name,
        "status": row.status, "token_last4": row.token_last4,
        "token_expires_at": row.token_expires_at.isoformat() if row.token_expires_at else None,
        "connected_at": row.connected_at.isoformat() if row.connected_at else None,
        "last_error": row.last_error,
        "page_pk": meta.get("page_pk"), "username": meta.get("username", ""),
        "zns": {"enabled": bool((meta.get("zns") or {}).get("enabled")),
                "template_id": (meta.get("zns") or {}).get("template_id", "")} if row.channel == "zalo" else None,
    }


# ---------------------------------------------------------------------------- OAuth state
def create_state(db: Session, shop: Shop, channel: str, verifier: str = "") -> str:
    state = secrets.token_urlsafe(24)
    db.add(ShopChannelOAuthState(
        state=state, shop_id=shop.id, channel=channel, verifier_enc=security.encrypt(verifier),
        expires_at=_now() + STATE_TTL))
    db.commit()
    return state


def consume_state(db: Session, state: str, channel: str) -> tuple[int, str]:
    row = db.query(ShopChannelOAuthState).filter(
        ShopChannelOAuthState.state == state, ShopChannelOAuthState.channel == channel).first()
    if row is None or row.used_at is not None:
        raise ChannelStoreError("bad_state", "Phiên kết nối không hợp lệ hoặc đã được dùng")
    exp = aware(row.expires_at)
    if exp is None or exp < _now():
        raise ChannelStoreError("state_expired", "Phiên kết nối đã hết hạn, vui lòng thử lại")
    row.used_at = _now()
    db.commit()
    return row.shop_id, security.decrypt(row.verifier_enc)


# ---------------------------------------------------------------------------- channel posts
def post_dict(p: ShopChannelPost) -> dict[str, Any]:
    return {
        "id": p.id, "channel": p.channel, "account_id": p.account_id, "kind": p.kind, "text": p.text,
        "media_url": p.media_url, "status": p.status, "external_id": p.external_id, "permalink": p.permalink,
        "error": p.error, "created_at": p.created_at.isoformat() if p.created_at else None,
        "published_at": p.published_at.isoformat() if p.published_at else None,
    }


def posts_in_last_day(db: Session, shop_id: int, channel: str, account_id: str, now: datetime | None = None) -> int:
    since = (now or _now()) - timedelta(hours=24)
    return db.query(ShopChannelPost).filter(
        ShopChannelPost.shop_id == shop_id, ShopChannelPost.channel == channel,
        ShopChannelPost.account_id == account_id, ShopChannelPost.created_at >= since,
        ShopChannelPost.status != "failed").count()
