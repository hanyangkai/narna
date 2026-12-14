"""Which sales channels this shop has switched on.

Skills read that list so an agent can speak on every connected channel. They do not
import channel adapters or send messages themselves.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...database import Base
from ..models import Shop, ShopChannelAccount, ShopPage


def enabled_connectors(db: Session, shop: Shop) -> list[str]:
    found: list[str] = []
    page = db.query(ShopPage.id).filter(ShopPage.shop_id == shop.id, ShopPage.status == "connected").first()
    if page is not None:
        found.append("facebook")
    rows = (
        db.query(ShopChannelAccount.channel)
        .filter(ShopChannelAccount.shop_id == shop.id, ShopChannelAccount.status == "connected")
        .all()
    )
    for (channel,) in rows:
        if channel and channel not in found:
            found.append(channel)
    for channel in _column_values(db, "shop_mp_accounts", shop.id, "channel"):
        if channel not in found:
            found.append(channel)
    if _has_connected(db, "tiktok_connections", shop.id):
        found.append("tiktok_shop")
    return found


def _connected_rows(db: Session, table_name: str, shop_id: int):
    table = Base.metadata.tables.get(table_name)
    if table is None or "shop_id" not in table.c or "status" not in table.c:
        return None
    stmt = select(table).where(table.c.shop_id == shop_id, table.c.status == "connected")
    return db.execute(stmt)


def _has_connected(db: Session, table_name: str, shop_id: int) -> bool:
    rows = _connected_rows(db, table_name, shop_id)
    return rows is not None and rows.first() is not None


def _column_values(db: Session, table_name: str, shop_id: int, column: str) -> list[str]:
    rows = _connected_rows(db, table_name, shop_id)
    if rows is None:
        return []
    values: list[str] = []
    for row in rows:
        value = str(row._mapping.get(column) or "")
        if value and value not in values:
            values.append(value)
    return values
