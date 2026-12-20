"""Order sync: TikTok Shop orders -> Nana `shop_orders` (source='tiktok_shop')."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ...addons import emit
from ...models import Shop, ShopOrder
from ...orders import order_dict
from . import config
from .client import TikTokClient
from .connection import call_with_token
from .mapping import OPEN_STATUSES, map_order
from .models import CHANNEL, TikTokConnection, TikTokOrderLink

logger = logging.getLogger("nana-shop.tiktok")

DETAIL_BATCH = 50  # Get Order Detail accepts 1-50 ids
OVERLAP_SECONDS = 300  # re-read a little before the last sync so a slow write is never missed


def _ts(now: datetime | None) -> int:
    return int((now or datetime.now(timezone.utc)).timestamp())


def _apply(order: ShopOrder, m: dict[str, Any]) -> None:
    order.items_json = json.dumps(m["items"], ensure_ascii=False)
    order.total_amount = m["total_amount"]
    order.status = m["status"]
    order.notes = m["notes"]
    # recipient details are absent while UNPAID / ON_HOLD: never blank out what we already know
    for attr, key in (("customer_name", "customer_name"), ("phone", "phone"), ("address", "address")):
        if m[key]:
            setattr(order, attr, m[key])


def _canonical(db: Session, shop: Shop, conn: TikTokConnection, raw: dict[str, Any], mapped: dict[str, Any]) -> None:
    from ...commerce.canonical import safe_order
    created = None
    if mapped.get("create_time"):
        created = datetime.fromtimestamp(mapped["create_time"], tz=timezone.utc)
    safe_order(
        db, shop.id, platform=CHANNEL, external_id=str(raw.get("id") or ""), channel_id=str(conn.id),
        fields={
            "status": mapped.get("status"), "total_amount": mapped.get("total_amount"),
            "currency": mapped.get("currency") or "VND", "items": mapped.get("items"),
        },
        raw=raw, payload_kind="platform_raw", source_timestamp=created,
    )


def upsert_order(db: Session, shop: Shop, conn: TikTokConnection, raw: dict[str, Any]) -> tuple[str, ShopOrder]:
    """Insert or update one order. Returns (`created` | `updated` | `unchanged`, order)."""
    m = map_order(raw)
    ext_id = str(raw["id"])
    link = (db.query(TikTokOrderLink)
            .filter(TikTokOrderLink.connection_id == conn.id, TikTokOrderLink.external_order_id == ext_id).first())
    if link is None:
        order = ShopOrder(shop_id=shop.id, source=CHANNEL)
        if m["create_time"]:
            order.created_at = datetime.fromtimestamp(m["create_time"], tz=timezone.utc)
        _apply(order, m)
        db.add(order)
        db.flush()
        db.add(TikTokOrderLink(connection_id=conn.id, external_order_id=ext_id, order_id=order.id,
                               ext_status=m["ext_status"], ext_update_time=m["update_time"]))
        _canonical(db, shop, conn, raw, m)
        return "created", order
    order = db.get(ShopOrder, link.order_id)
    if order is None:  # row deleted by the owner / GDPR erasure: leave it deleted
        return "unchanged", ShopOrder(id=link.order_id)
    if m["update_time"] and m["update_time"] <= link.ext_update_time and m["ext_status"] == link.ext_status:
        return "unchanged", order
    _apply(order, m)
    link.ext_status = m["ext_status"]
    link.ext_update_time = max(link.ext_update_time, m["update_time"])
    _canonical(db, shop, conn, raw, m)
    return "updated", order


def sync_order_ids(db: Session, shop: Shop, conn: TikTokConnection, client: TikTokClient, ids: list[str],
                   now: datetime | None = None) -> dict[str, int]:
    counts = {"created": 0, "updated": 0, "unchanged": 0}
    new_orders: list[ShopOrder] = []
    for i in range(0, len(ids), DETAIL_BATCH):
        batch = ids[i:i + DETAIL_BATCH]
        details = call_with_token(
            db, conn, client, lambda tok, b=batch: client.get_orders(tok, conn.shop_cipher, b), now)
        for raw in details:
            outcome, order = upsert_order(db, shop, conn, raw)
            counts[outcome] += 1
            if outcome == "created" and order.status in OPEN_STATUSES:
                new_orders.append(order)
    db.commit()
    for order in new_orders:
        emit(db, shop, "new_order", {"order_id": order.id, "channel": CHANNEL, **order_dict(order)})
    return counts


def sync_orders(db: Session, shop: Shop, conn: TikTokConnection, client: TikTokClient, now: datetime | None = None,
                since: int | None = None) -> dict[str, Any]:
    """Pull orders updated since the last sync (default: lookback window) and upsert them."""
    ts_now = _ts(now)
    if since is None:
        since = (conn.last_order_sync_at - OVERLAP_SECONDS) if conn.last_order_sync_at else \
            ts_now - config.order_lookback_days() * 86_400
    ids: list[str] = []
    token = ""
    while True:
        page = call_with_token(
            db, conn, client,
            lambda tok, t=token: client.search_orders(tok, conn.shop_cipher, update_time_ge=since, page_token=t),
            now,
        )
        ids += [str(o["id"]) for o in page.get("orders") or []]
        token = page.get("next_page_token") or ""
        if not token:
            break
    counts = sync_order_ids(db, shop, conn, client, ids, now) if ids else {"created": 0, "updated": 0, "unchanged": 0}
    conn.last_order_sync_at = ts_now
    db.commit()
    return {"found": len(ids), **counts, "since": since}
