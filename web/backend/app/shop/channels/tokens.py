"""Token upkeep for channels with expiring OAuth tokens (Zalo OA: 25h, Threads: 60 days).

Tokens are also refreshed lazily on use; this job (admin endpoint, call it from cron every few hours)
rotates accounts that have not been used recently so a refresh token never lapses unnoticed.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..models import ShopChannelAccount
from . import threads, zalo
from .base import ChannelError

logger = logging.getLogger("nana-shop")

DEFAULT_WITHIN = {"zalo": timedelta(hours=6), "threads": timedelta(days=14)}


def refresh_expiring(db: Session, now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or datetime.now(timezone.utc)
    out: list[dict[str, Any]] = []
    rows = db.query(ShopChannelAccount).filter(
        ShopChannelAccount.channel.in_(tuple(DEFAULT_WITHIN)), ShopChannelAccount.status == "connected").all()
    for row in rows:
        exp = row.token_expires_at
        if exp is None:
            continue
        exp = exp if exp.tzinfo else exp.replace(tzinfo=timezone.utc)
        if exp - now > DEFAULT_WITHIN[row.channel]:
            continue
        try:
            (zalo if row.channel == "zalo" else threads).refresh_account_token(db, row)
            out.append({"channel": row.channel, "account": row.external_id, "ok": True})
        except ChannelError as e:
            out.append({"channel": row.channel, "account": row.external_id, "ok": False, "error": str(e)[:160]})
    return out
