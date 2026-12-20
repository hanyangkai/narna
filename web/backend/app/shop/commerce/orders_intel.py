"""Central order view, lifecycle monitoring and exception detection.

Refunds, cancellations and other consequential operations are never executed here.
They create an approval request.
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from ..models import Shop, ShopOrder
from ..orders import order_dict
from .canonical import backfill_legacy_orders, index_records
from .catalog import catalog_products
from .governance import request_approval
from .models import CommerceListing
from .util import iso, loads, utcnow


def list_orders(db: Session, shop: Shop, platform: str | None = None) -> list[dict[str, Any]]:
    backfill_legacy_orders(db, shop)
    q = db.query(ShopOrder).filter(ShopOrder.shop_id == shop.id, ShopOrder.source != "playground")
    if platform:
        q = q.filter(ShopOrder.source == platform)
    rows = q.order_by(ShopOrder.id.desc()).limit(200).all()
    links = _order_links(db, shop, [o.id for o in rows])
    canonical = index_records(db, shop, "order")
    out = []
    linked_external: set[str] = set()
    for o in rows:
        d = order_dict(o)
        d["platform"] = d.get("channel") or o.source
        d["order_number"] = str(o.id)
        d["payment_status"] = "unknown"
        d["fulfillment_status"] = o.status
        d["refund_status"] = "none"
        d["order_value"] = o.total_amount
        d["order_date"] = iso(o.created_at)
        external_id = links.get(o.id) or f"shop-{o.id}"
        record = canonical.get((o.source, external_id)) or canonical.get((d["platform"], external_id))
        if record is None:
            record = next((row for (_platform, ext), row in canonical.items() if ext == external_id), None)
        d["external_id"] = external_id
        d["canonical_id"] = None if record is None else record.id
        d["sync_status"] = None if record is None else record.sync_status
        if record is not None:
            fields = loads(record.fields_json, {})
            if fields.get("total_amount") is not None:
                d["order_value"] = int(fields["total_amount"])
            if fields.get("status"):
                d["fulfillment_status"] = str(fields["status"])
            if isinstance(fields.get("items"), list):
                d["items"] = fields["items"]
        out.append(d)
        if external_id:
            linked_external.add(external_id)
    for (_platform, external_id), record in canonical.items():
        if external_id in linked_external:
            continue
        if platform and record.platform != platform:
            continue
        fields = loads(record.fields_json, {})
        if fields.get("total_amount") is None and not fields.get("status"):
            continue
        out.append({
            "id": f"canonical-{record.id}",
            "customer_name": fields.get("customer_name") or "",
            "phone": "",
            "address": "",
            "items": fields.get("items") if isinstance(fields.get("items"), list) else [],
            "total_amount": int(fields["total_amount"]) if fields.get("total_amount") is not None else None,
            "notes": "",
            "status": str(fields.get("status") or ""),
            "source": record.platform,
            "channel": record.platform,
            "conversation_id": None,
            "created_at": iso(record.source_timestamp),
            "platform": record.platform,
            "order_number": external_id,
            "payment_status": "unknown",
            "fulfillment_status": str(fields.get("status") or ""),
            "refund_status": "none",
            "order_value": int(fields["total_amount"]) if fields.get("total_amount") is not None else None,
            "order_date": iso(record.source_timestamp),
            "external_id": external_id,
            "canonical_id": record.id,
            "sync_status": record.sync_status,
        })
    return out


def _order_links(db: Session, shop: Shop, order_ids: list[int]) -> dict[int, str]:
    if not order_ids:
        return {}
    found: dict[int, str] = {}
    try:
        from ..channels.marketplace.models import ShopMpOrderLink
        for row in db.query(ShopMpOrderLink).filter(
            ShopMpOrderLink.shop_id == shop.id, ShopMpOrderLink.order_id.in_(order_ids),
        ):
            found[row.order_id] = row.external_order_id
    except Exception:  # noqa: BLE001 — marketplace tables may be absent in a partial install
        pass
    try:
        from ..channels.tiktok_shop.models import TikTokConnection, TikTokOrderLink
        connection_ids = [row.id for row in db.query(TikTokConnection.id).filter(TikTokConnection.shop_id == shop.id)]
        if connection_ids:
            for row in db.query(TikTokOrderLink).filter(
                TikTokOrderLink.connection_id.in_(connection_ids), TikTokOrderLink.order_id.in_(order_ids),
            ):
                found[row.order_id] = row.external_order_id
    except Exception:  # noqa: BLE001
        pass
    return found


def exceptions(db: Session, shop: Shop) -> list[dict[str, Any]]:
    now = utcnow()
    orders = (db.query(ShopOrder)
              .filter(ShopOrder.shop_id == shop.id, ShopOrder.source != "playground")
              .order_by(ShopOrder.id.desc()).limit(300).all())
    catalog = {p["name"]: p for p in catalog_products(db, shop)}
    found: list[dict[str, Any]] = []
    for o in orders:
        created = o.created_at
        if created and created.tzinfo is None:
            created = created.replace(tzinfo=now.tzinfo)
        if o.status == "new" and created and now - created > timedelta(days=2):
            found.append({"order_id": o.id, "kind": "delayed_fulfillment", "platform": o.source,
                          "detail": "Đơn mới quá 2 ngày chưa xác nhận."})
        if o.status == "canceled":
            found.append({"order_id": o.id, "kind": "cancellation", "platform": o.source,
                          "detail": "Đơn đã hủy — kiểm tra hoàn tiền trên sàn nếu có."})
        try:
            items = json.loads(o.items_json or "[]")
        except json.JSONDecodeError:
            items = []
        for it in items:
            name = it.get("name") or ""
            prod = catalog.get(name)
            if prod and prod.get("stock") is not None and prod["stock"] < int(it.get("qty") or 0) and o.status in ("new", "confirmed"):
                found.append({"order_id": o.id, "kind": "stock_conflict", "platform": o.source,
                              "detail": f"Tồn {prod['sku']} không đủ cho đơn."})
    stale = (db.query(CommerceListing)
             .filter(CommerceListing.shop_id == shop.id, CommerceListing.platform != "catalog").all())
    for row in stale:
        if row.synced_at and (now - (row.synced_at if row.synced_at.tzinfo else row.synced_at.replace(tzinfo=now.tzinfo))) > timedelta(hours=24):
            found.append({"order_id": None, "kind": "failed_sync", "platform": row.platform,
                          "detail": f"Listing {row.sku} chưa đồng bộ lại trong 24 giờ."})
            break
    return found


def request_consequential(db: Session, shop: Shop, order_id: int, action: str) -> dict[str, Any]:
    order = db.get(ShopOrder, order_id)
    if order is None or order.shop_id != shop.id:
        raise LookupError("order")
    if action not in ("refund", "cancel_order"):
        raise ValueError("unsupported_action")
    approval = request_approval(db, shop, action, "order", order.id, {"order_id": order.id, "action": action})
    db.commit()
    return {"approval_required": True, "approval_id": approval.id, "executed": False,
            "reason": "Hoàn tiền / hủy đơn không được thực hiện khi chưa có phê duyệt."}
