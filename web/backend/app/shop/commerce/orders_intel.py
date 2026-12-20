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
from .catalog import catalog_products
from .governance import request_approval
from .models import CommerceListing
from .util import iso, utcnow


def list_orders(db: Session, shop: Shop, platform: str | None = None) -> list[dict[str, Any]]:
    q = db.query(ShopOrder).filter(ShopOrder.shop_id == shop.id, ShopOrder.source != "playground")
    if platform:
        q = q.filter(ShopOrder.source == platform)
    rows = q.order_by(ShopOrder.id.desc()).limit(200).all()
    out = []
    for o in rows:
        d = order_dict(o)
        d["platform"] = d.get("channel") or o.source
        d["order_number"] = str(o.id)
        d["payment_status"] = "unknown"
        d["fulfillment_status"] = o.status
        d["refund_status"] = "none"
        d["order_value"] = o.total_amount
        d["order_date"] = iso(o.created_at)
        out.append(d)
    return out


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
