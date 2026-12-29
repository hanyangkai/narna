"""Owner notice channels for a workspace: email, Telegram, WhatsApp, and Zalo OA."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from .shop.models import Shop, ShopChannelAccount


def _zalo_account(db: Session, org_id: int) -> ShopChannelAccount | None:
    shops = db.query(Shop).filter(Shop.org_id == int(org_id)).all()
    for shop in shops:
        row = (
            db.query(ShopChannelAccount)
            .filter(
                ShopChannelAccount.shop_id == shop.id,
                ShopChannelAccount.channel == "zalo",
                ShopChannelAccount.status == "connected",
            )
            .first()
        )
        if row is not None:
            return row
    return None


def channel_status(db: Session, org_id: int) -> dict[str, Any]:
    import os

    from uap.telegram_gateway import telegram_enabled, telegram_missing
    from uap.whatsapp_gateway import whatsapp_enabled, whatsapp_missing

    zalo = _zalo_account(db, org_id)
    zalo_missing = [
        name
        for name in ("NANA_ZALO_APP_ID", "NANA_ZALO_OA_SECRET_KEY")
        if not os.environ.get(name, "").strip()
    ]
    return {
        "telegramConfigured": telegram_enabled(),
        "telegramMissing": telegram_missing(),
        "whatsappConfigured": whatsapp_enabled(),
        "whatsappMissing": whatsapp_missing(),
        "zaloConnected": zalo is not None,
        "zaloName": zalo.name if zalo is not None else "",
        "zaloMissing": zalo_missing,
        "channels": ["email", "telegram", "whatsapp", "zalo"],
    }


def deliver_zalo(org_id: int, user_id: str, text: str) -> dict[str, Any]:
    from .database import SessionLocal
    from .shop.channels.zalo import get_zalo_client, with_token

    db = SessionLocal()
    try:
        row = _zalo_account(db, org_id)
        if row is None:
            return {"ok": False, "delivered": False, "error": "Connect a Zalo Official Account in Sales first."}
        with_token(db, row, lambda token: get_zalo_client().send_cs_text(token, user_id, text[:1800]))
        return {"ok": True, "delivered": True, "channel": "zalo", "to": user_id}
    except Exception as exc:
        return {"ok": False, "delivered": False, "channel": "zalo", "error": str(exc)[:300]}
    finally:
        db.close()
