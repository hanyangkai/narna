"""Shop locale. Existing shops default to Vietnam; analytics reads these values."""

from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from ..models import Shop

DEFAULT_LANGUAGE = "vi"
DEFAULT_CURRENCY = "VND"
DEFAULT_TIMEZONE = "Asia/Ho_Chi_Minh"
ALLOWED_LANGUAGES = {"vi", "en"}


def shop_locale(shop: Shop) -> dict[str, str]:
    return {
        "language": getattr(shop, "language", None) or DEFAULT_LANGUAGE,
        "currency": getattr(shop, "currency", None) or DEFAULT_CURRENCY,
        "timezone": getattr(shop, "timezone", None) or DEFAULT_TIMEZONE,
    }


def zone_for(shop: Shop) -> ZoneInfo:
    name = shop_locale(shop)["timezone"]
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        return ZoneInfo(DEFAULT_TIMEZONE)


def save_locale(db: Session, shop: Shop, data: dict[str, Any]) -> dict[str, str]:
    language = str(data.get("language") or shop_locale(shop)["language"]).lower()
    if language not in ALLOWED_LANGUAGES:
        raise ValueError("language")
    currency = str(data.get("currency") or shop_locale(shop)["currency"]).upper()
    if len(currency) != 3 or not currency.isalpha():
        raise ValueError("currency")
    timezone = str(data.get("timezone") or shop_locale(shop)["timezone"])
    try:
        ZoneInfo(timezone)
    except ZoneInfoNotFoundError as exc:
        raise ValueError("timezone") from exc
    shop.language = language
    shop.currency = currency
    shop.timezone = timezone
    db.flush()
    return shop_locale(shop)
