"""Canonical business records and retained payloads.

Shop tables stay the operational source during migration. Each sync also writes a canonical
row so analytics and agents can read one shape across platforms. The payload store keeps the
best available source body: the platform JSON when the adapter still has it, otherwise the
normalized snapshot, marked as such.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from ..models import Shop
from .models import CanonicalPayload, CanonicalRecord
from .util import dumps, iso, utcnow

logger = logging.getLogger("nana-shop.commerce")


def _hash(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()


def store_payload(db: Session, shop: Shop, *, connector: str, entity_type: str, external_id: str,
                  body: Any, payload_kind: str) -> CanonicalPayload:
    raw = body if isinstance(body, str) else dumps(body)
    digest = _hash(raw)
    row = (db.query(CanonicalPayload)
           .filter(CanonicalPayload.shop_id == shop.id, CanonicalPayload.connector == connector,
                   CanonicalPayload.entity_type == entity_type, CanonicalPayload.external_id == external_id,
                   CanonicalPayload.payload_hash == digest).first())
    if row is None:
        row = CanonicalPayload(
            shop_id=shop.id, org_id=shop.org_id, connector=connector, entity_type=entity_type,
            external_id=external_id, payload_hash=digest, payload_kind=payload_kind, body_json=raw,
        )
        db.add(row)
        db.flush()
    return row


def upsert_record(db: Session, shop: Shop, *, entity_type: str, platform: str, external_id: str,
                  channel_id: str, fields: dict[str, Any], payload_id: int | None,
                  source_timestamp: datetime | None, permission_scope: str, sync_status: str = "synced",
                  provenance: str | None = None) -> CanonicalRecord:
    row = (db.query(CanonicalRecord)
           .filter(CanonicalRecord.shop_id == shop.id, CanonicalRecord.entity_type == entity_type,
                   CanonicalRecord.platform == platform, CanonicalRecord.external_id == external_id).first())
    now = utcnow()
    if row is None:
        row = CanonicalRecord(
            shop_id=shop.id, org_id=shop.org_id, entity_type=entity_type, platform=platform,
            external_id=external_id, channel_id=channel_id, revision=1,
        )
        db.add(row)
    else:
        row.revision = (row.revision or 1) + 1
    row.channel_id = channel_id
    row.fields_json = dumps(fields)
    row.payload_id = payload_id
    row.source_timestamp = source_timestamp
    row.last_sync_at = now
    row.provenance = provenance or f"{platform}:{payload_id or 'none'}"
    row.permission_scope = permission_scope
    row.sync_status = sync_status
    db.flush()
    return row


def record_order(db: Session, shop: Shop, *, platform: str, external_id: str, channel_id: str,
                 fields: dict[str, Any], raw: Any, payload_kind: str,
                 source_timestamp: datetime | None = None) -> None:
    payload = store_payload(db, shop, connector=platform, entity_type="order", external_id=external_id,
                            body=raw, payload_kind=payload_kind)
    upsert_record(
        db, shop, entity_type="order", platform=platform, external_id=external_id, channel_id=channel_id,
        fields=fields, payload_id=payload.id, source_timestamp=source_timestamp,
        permission_scope="orders.read",
    )


def record_product(db: Session, shop: Shop, *, platform: str, external_id: str, channel_id: str,
                   fields: dict[str, Any], raw: Any, payload_kind: str) -> None:
    payload = store_payload(db, shop, connector=platform, entity_type="product", external_id=str(external_id),
                            body=raw, payload_kind=payload_kind)
    upsert_record(
        db, shop, entity_type="product", platform=platform, external_id=str(external_id), channel_id=channel_id,
        fields=fields, payload_id=payload.id, source_timestamp=None, permission_scope="products.read",
    )
    from .catalog import snapshot_marketplace_listing
    snapshot_marketplace_listing(
        db, shop, platform, str(external_id), str(fields.get("name") or ""),
        str(fields.get("sku") or ""), fields.get("price"), fields.get("stock"),
    )


def safe_order(db: Session, shop_id: int, **kwargs: Any) -> None:
    shop = db.get(Shop, shop_id)
    if shop is None:
        return
    try:
        record_order(db, shop, **kwargs)
    except Exception:  # noqa: BLE001 — canonical write must not roll back the shop order
        logger.exception("canonical order write failed")


def safe_product(db: Session, shop_id: int, **kwargs: Any) -> None:
    shop = db.get(Shop, shop_id)
    if shop is None:
        return
    try:
        record_product(db, shop, **kwargs)
    except Exception:  # noqa: BLE001
        logger.exception("canonical product write failed")


def record_content(db: Session, shop: Shop, row: Any) -> None:
    from .util import loads

    fields = {
        "title": row.title,
        "brief": row.brief,
        "product_name": row.product_name,
        "platforms": loads(row.platforms_json, []),
        "variants": loads(row.variants_json, {}),
        "status": row.status,
        "generation": loads(row.constraints_json, {}).get("generation") or "template",
    }
    external_id = f"content-{row.id}"
    payload = store_payload(
        db, shop, connector="narna", entity_type="content", external_id=external_id,
        body={"content_id": row.id, "fields": fields}, payload_kind="shop_snapshot",
    )
    upsert_record(
        db, shop, entity_type="content", platform="narna", external_id=external_id,
        channel_id="", fields=fields, payload_id=payload.id, source_timestamp=row.created_at,
        permission_scope="content.read", provenance="narna:content",
    )


def safe_content(db: Session, shop: Shop, row: Any) -> None:
    try:
        record_content(db, shop, row)
        db.commit()
    except Exception:  # noqa: BLE001
        logger.exception("canonical content write failed")
        db.rollback()


def record_interaction(db: Session, shop: Shop, *, platform: str, external_id: str, fields: dict[str, Any],
                       source_timestamp: datetime | None = None, provenance: str | None = None) -> None:
    payload = store_payload(
        db, shop, connector=platform or "shop", entity_type="interaction", external_id=external_id,
        body={"fields": fields}, payload_kind="shop_snapshot" if provenance == "legacy_shop" else "normalized",
    )
    upsert_record(
        db, shop, entity_type="interaction", platform=platform or "shop", external_id=external_id,
        channel_id="", fields=fields, payload_id=payload.id, source_timestamp=source_timestamp,
        permission_scope="inbox.read", provenance=provenance or f"{platform}:interaction",
    )


def backfill_legacy_content(db: Session, shop: Shop) -> int:
    from .models import CommerceContent

    rows = db.query(CommerceContent).filter(CommerceContent.shop_id == shop.id).all()
    existing = index_records(db, shop, "content")
    written = 0
    for row in rows:
        if ("narna", f"content-{row.id}") in existing:
            continue
        record_content(db, shop, row)
        written += 1
    if written:
        db.commit()
    return written


def backfill_legacy_interactions(db: Session, shop: Shop) -> int:
    from ..models import ShopComment, ShopConversation, ShopMessage

    existing = index_records(db, shop, "interaction")
    written = 0
    conversations = (db.query(ShopConversation)
                     .filter(ShopConversation.shop_id == shop.id, ShopConversation.channel != "playground").all())
    for conv in conversations:
        platform = conv.channel or "messenger"
        external_id = f"conv-{conv.id}"
        if (platform, external_id) in existing:
            continue
        last = (db.query(ShopMessage).filter(ShopMessage.conversation_id == conv.id)
                .order_by(ShopMessage.id.desc()).first())
        record_interaction(
            db, shop, platform=platform, external_id=external_id,
            fields={
                "kind": "conversation",
                "conversation_id": conv.id,
                "customer": conv.customer_name or conv.psid,
                "preview": last.text if last else "",
                "status": conv.status,
            },
            source_timestamp=conv.last_message_at if hasattr(conv, "last_message_at") else None,
            provenance="legacy_shop",
        )
        written += 1
    comments = db.query(ShopComment).filter(ShopComment.shop_id == shop.id).all()
    for comment in comments:
        external_id = f"comment-{comment.id}"
        if ("facebook", external_id) in existing:
            continue
        record_interaction(
            db, shop, platform="facebook", external_id=external_id,
            fields={
                "kind": "comment",
                "comment_id": comment.id,
                "customer": comment.from_name,
                "preview": comment.message,
                "status": comment.status,
            },
            source_timestamp=comment.created_at,
            provenance="legacy_shop",
        )
        written += 1
    if written:
        db.commit()
    return written


def backfill_legacy_orders(db: Session, shop: Shop) -> int:
    """Write canonical rows for shop orders that never received a platform payload.

    Existing canonical rows are left unchanged. The stored body is the shop snapshot
    and is marked `legacy_shop`, because the original platform payload was not kept.
    """
    import json

    from ..models import ShopOrder
    from .locale import shop_locale
    from .orders_intel import _order_links

    rows = (db.query(ShopOrder)
            .filter(ShopOrder.shop_id == shop.id, ShopOrder.source != "playground").all())
    if not rows:
        return 0
    links = _order_links(db, shop, [row.id for row in rows])
    existing = index_records(db, shop, "order")
    known_external = {external_id for (_platform, external_id) in existing}
    currency = shop_locale(shop)["currency"]
    written = 0
    for order in rows:
        external_id = links.get(order.id) or f"shop-{order.id}"
        if external_id in known_external:
            continue
        try:
            items = json.loads(order.items_json or "[]")
        except json.JSONDecodeError:
            items = []
        fields = {
            "status": order.status,
            "total_amount": order.total_amount,
            "currency": currency,
            "items": items,
            "customer_name": order.customer_name,
        }
        payload = store_payload(
            db, shop, connector=order.source or "shop", entity_type="order", external_id=external_id,
            body={"legacy_shop": True, "order_id": order.id, "fields": fields},
            payload_kind="legacy_shop",
        )
        upsert_record(
            db, shop, entity_type="order", platform=order.source or "shop", external_id=external_id,
            channel_id="", fields=fields, payload_id=payload.id, source_timestamp=order.created_at,
            permission_scope="orders.read", provenance="legacy_shop",
        )
        known_external.add(external_id)
        written += 1
    if written:
        db.commit()
    return written


def index_records(db: Session, shop: Shop, entity_type: str) -> dict[tuple[str, str], CanonicalRecord]:
    rows = (
        db.query(CanonicalRecord)
        .filter(CanonicalRecord.shop_id == shop.id, CanonicalRecord.entity_type == entity_type)
        .all()
    )
    return {(row.platform, row.external_id): row for row in rows}


def list_records(db: Session, shop: Shop, entity_type: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    q = db.query(CanonicalRecord).filter(CanonicalRecord.shop_id == shop.id)
    if entity_type:
        q = q.filter(CanonicalRecord.entity_type == entity_type)
    rows = q.order_by(CanonicalRecord.id.desc()).limit(limit).all()
    out = []
    for r in rows:
        payload = db.get(CanonicalPayload, r.payload_id) if r.payload_id else None
        out.append({
            "id": r.id, "entity_type": r.entity_type, "platform": r.platform, "external_id": r.external_id,
            "org_id": r.org_id, "channel_id": r.channel_id, "fields": __import__("json").loads(r.fields_json or "{}"),
            "source_timestamp": iso(r.source_timestamp), "last_sync_at": iso(r.last_sync_at),
            "provenance": r.provenance, "permission_scope": r.permission_scope, "revision": r.revision,
            "sync_status": r.sync_status,
            "payload": None if payload is None else {
                "id": payload.id, "kind": payload.payload_kind, "hash": payload.payload_hash,
            },
        })
    return out
