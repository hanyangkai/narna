"""When the tool-calling agent may answer a shop's customers.

Default OFF. Turn on per shop in care settings (`agent_mode`) or via env:
  NANA_AGENT_MODE=1 / true / yes  → all shops
  NANA_AGENT_MODE=12,34           → only those shop ids
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from .. import config
from ..care import settings as care_settings
from ..models import Shop


def env_allows(shop_id: int) -> bool | None:
    """True = force on, False = force off via empty list, None = env does not decide."""
    raw = config.env("NANA_AGENT_MODE").lower()
    if not raw:
        return None
    if raw in ("1", "true", "yes", "on", "all"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    try:
        ids = {int(x) for x in raw.split(",") if x.strip()}
    except ValueError:
        return None
    return shop_id in ids


def agent_mode_enabled(db: Session, shop: Shop) -> bool:
    forced = env_allows(shop.id)
    if forced is True:
        return True
    if forced is False:
        return False
    return bool(care_settings.load(db, shop.id).get("agent_mode"))
