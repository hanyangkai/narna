"""Unified product catalog, SKU reconciliation and inventory intelligence.

Source of truth: the shop knowledge catalog (owner-edited). Marketplace snapshots live in
`shop_ci_listings` and never overwrite catalog stock when the snapshot is stale.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from ..knowledge import load_knowledge, save_knowledge
from ..models import Shop
from ..textutil import normalize
from .governance import audit, request_approval
from .canonical import index_records
from .models import CommerceInventoryEvent, CommerceListing
from .util import iso, loads, slug_sku, utcnow

LOW_STOCK = 5
STALE_AFTER = timedelta(hours=24)


def _stock_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    return None


def catalog_products(db: Session, shop: Shop) -> list[dict[str, Any]]:
    knowledge = load_knowledge(db, shop.id)
    listings = db.query(CommerceListing).filter(CommerceListing.shop_id == shop.id).all()
    by_sku: dict[str, list[CommerceListing]] = {}
    for row in listings:
        by_sku.setdefault(row.sku, []).append(row)
    canonical = index_records(db, shop, "product")
    out = []
    for p in knowledge.get("products") or []:
        sku = slug_sku(p.get("name") or "", p.get("aliases") or [])
        stock = _stock_int(p.get("stock"))
        mapped = []
        for r in by_sku.get(sku, []):
            record = canonical.get((r.platform, r.external_id))
            mapped.append({
                "platform": r.platform, "external_id": r.external_id, "name": r.name,
                "price": r.price, "stock": r.stock, "synced_at": iso(r.synced_at),
                "canonical_id": None if record is None else record.id,
                "sync_status": None if record is None else record.sync_status,
            })
        out.append({
            "sku": sku, "name": p.get("name"), "price": p.get("price"), "old_price": p.get("old_price"),
            "cost": p.get("cost"), "stock": stock, "unit": p.get("unit") or "", "note": p.get("note") or "",
            "aliases": p.get("aliases") or [], "variants": p.get("combos") or [],
            "listings": mapped, "source": "knowledge",
        })
    seen = {row["sku"] for row in out}
    for row in listings:
        if row.sku in seen or row.platform == "catalog":
            continue
        record = canonical.get((row.platform, row.external_id))
        fields = loads(record.fields_json, {}) if record is not None else {}
        out.append({
            "sku": row.sku,
            "name": fields.get("name") or row.name,
            "price": fields.get("price") if fields.get("price") is not None else row.price,
            "old_price": None,
            "cost": None,
            "stock": fields.get("stock") if fields.get("stock") is not None else row.stock,
            "unit": "", "note": "",
            "aliases": [], "variants": [],
            "listings": [{
                "platform": row.platform, "external_id": row.external_id, "name": row.name,
                "price": row.price, "stock": row.stock, "synced_at": iso(row.synced_at),
                "canonical_id": None if record is None else record.id,
                "sync_status": None if record is None else record.sync_status,
            }],
            "source": "canonical" if record is not None else "listing",
            "canonical_id": None if record is None else record.id,
        })
        seen.add(row.sku)
    for (platform, external_id), record in canonical.items():
        fields = loads(record.fields_json, {})
        sku = str(fields.get("sku") or slug_sku(str(fields.get("name") or external_id)))
        if sku in seen or platform == "catalog":
            continue
        out.append({
            "sku": sku, "name": fields.get("name") or external_id,
            "price": fields.get("price"), "old_price": None, "cost": None,
            "stock": fields.get("stock"), "unit": "", "note": "",
            "aliases": [], "variants": [],
            "listings": [{
                "platform": platform, "external_id": external_id, "name": fields.get("name") or external_id,
                "price": fields.get("price"), "stock": fields.get("stock"), "synced_at": iso(record.last_sync_at),
                "canonical_id": record.id, "sync_status": record.sync_status,
            }],
            "source": "canonical", "canonical_id": record.id,
        })
        seen.add(sku)
    return out


def reconcile_from_knowledge(db: Session, shop: Shop) -> dict[str, int]:
    """Upsert catalog SKUs as first-party listings. Does not delete owner products."""
    products = catalog_products(db, shop)
    added = updated = 0
    now = utcnow()
    for p in products:
        row = (db.query(CommerceListing)
               .filter(CommerceListing.shop_id == shop.id, CommerceListing.platform == "catalog",
                       CommerceListing.external_id == p["sku"]).first())
        if row is None:
            db.add(CommerceListing(
                shop_id=shop.id, sku=p["sku"], platform="catalog", external_id=p["sku"],
                name=p["name"] or "", price=p["price"], stock=p["stock"], synced_at=now,
            ))
            added += 1
        else:
            row.name, row.price, row.stock, row.synced_at = p["name"] or "", p["price"], p["stock"], now
            updated += 1
    db.flush()
    return {"added": added, "updated": updated, "skus": len(products)}


def snapshot_marketplace_listing(db: Session, shop: Shop, platform: str, external_id: str, name: str,
                                 sku: str, price: int | None, stock: int | None) -> CommerceListing:
    sku = sku or slug_sku(name)
    row = (db.query(CommerceListing)
           .filter(CommerceListing.shop_id == shop.id, CommerceListing.platform == platform,
                   CommerceListing.external_id == external_id).first())
    now = utcnow()
    if row is None:
        row = CommerceListing(shop_id=shop.id, sku=sku, platform=platform, external_id=external_id)
        db.add(row)
    row.sku, row.name, row.price, row.stock, row.synced_at = sku, name, price, stock, now
    db.flush()
    return row


def inventory_view(db: Session, shop: Shop) -> dict[str, Any]:
    products = catalog_products(db, shop)
    now = utcnow()
    alerts = []
    conflicts = []
    rows = []
    for p in products:
        stock = p["stock"]
        if stock is not None and stock <= LOW_STOCK:
            alerts.append({"sku": p["sku"], "name": p["name"], "stock": stock, "kind": "low_stock"})
        for listing in p["listings"]:
            if listing["stock"] is None or stock is None:
                continue
            synced = listing.get("synced_at")
            stale = False
            if synced:
                from datetime import datetime
                try:
                    ts = datetime.fromisoformat(synced)
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=now.tzinfo)
                    stale = now - ts > STALE_AFTER
                except ValueError:
                    stale = True
            if listing["stock"] != stock:
                conflicts.append({
                    "sku": p["sku"], "catalog_stock": stock, "platform": listing["platform"],
                    "platform_stock": listing["stock"], "stale": stale,
                    "resolution": "keep_catalog" if stale else "needs_review",
                })
        rows.append({"sku": p["sku"], "name": p["name"], "stock": stock, "listings": p["listings"]})
    history = (db.query(CommerceInventoryEvent).filter(CommerceInventoryEvent.shop_id == shop.id)
               .order_by(CommerceInventoryEvent.id.desc()).limit(50).all())
    return {
        "source_of_truth": "canonical" if any(p.get("source") == "canonical" for p in products) else "catalog",
        "policy": "Không ghi đè tồn kho catalog bằng snapshot sàn khi dữ liệu đồng bộ đã cũ.",
        "items": rows, "alerts": alerts, "conflicts": conflicts,
        "history": [{"sku": h.sku, "delta": h.delta, "stock_after": h.stock_after, "source": h.source,
                     "reason": h.reason, "created_at": iso(h.created_at)} for h in history],
        "reorder": [{"sku": a["sku"], "name": a["name"], "suggested_qty": max(LOW_STOCK * 2 - (a["stock"] or 0), 1)}
                    for a in alerts],
    }


def propose_stock_change(db: Session, shop: Shop, sku: str, new_stock: int, reason: str = "") -> dict[str, Any]:
    products = catalog_products(db, shop)
    match = next((p for p in products if p["sku"] == sku), None)
    if match is None:
        raise LookupError("sku")
    approval = request_approval(db, shop, "modify_inventory", "sku", 0,
                                {"sku": sku, "from": match["stock"], "to": new_stock, "reason": reason})
    db.commit()
    return {"approval_required": True, "approval_id": approval.id, "sku": sku, "proposed_stock": new_stock}


def apply_approved_stock(db: Session, shop: Shop, sku: str, new_stock: int, reason: str = "") -> dict[str, Any]:
    knowledge = load_knowledge(db, shop.id)
    found = None
    for p in knowledge.get("products") or []:
        if slug_sku(p.get("name") or "", p.get("aliases") or []) == sku or normalize(p.get("name") or "") == normalize(sku):
            found = p
            break
    if found is None:
        raise LookupError("sku")
    before = _stock_int(found.get("stock"))
    found["stock"] = int(new_stock)
    save_knowledge(db, shop.id, knowledge)
    delta = (int(new_stock) - before) if before is not None else int(new_stock)
    db.add(CommerceInventoryEvent(shop_id=shop.id, sku=sku, delta=delta, stock_after=int(new_stock),
                                  source="catalog", reason=reason or "approved_adjustment"))
    audit(db, shop, "modify_inventory", sku, {"from": before, "to": new_stock})
    db.commit()
    return {"sku": sku, "stock": int(new_stock)}


def propose_price_change(db: Session, shop: Shop, sku: str, new_price: int) -> dict[str, Any]:
    products = catalog_products(db, shop)
    match = next((p for p in products if p["sku"] == sku), None)
    if match is None:
        raise LookupError("sku")
    approval = request_approval(db, shop, "change_price", "sku", 0,
                                {"sku": sku, "from": match["price"], "to": new_price})
    db.commit()
    return {"approval_required": True, "approval_id": approval.id, "sku": sku,
            "current_price": match["price"], "proposed_price": new_price}


def pricing_view(db: Session, shop: Shop) -> dict[str, Any]:
    products = catalog_products(db, shop)
    rows = []
    missing_cost = 0
    for p in products:
        cost = p.get("cost")
        price = p.get("price")
        margin = None
        if isinstance(cost, (int, float)) and isinstance(price, (int, float)) and price:
            margin = round((price - cost) / price, 4)
        else:
            missing_cost += 1
        platform_prices = [{"platform": l["platform"], "price": l["price"]} for l in p["listings"] if l["price"] is not None]
        rows.append({
            "sku": p["sku"], "name": p["name"], "price": price, "cost": cost, "margin": margin,
            "platform_prices": platform_prices,
            "note": None if margin is not None else "Thiếu giá vốn — không tính biên lợi nhuận.",
        })
    return {
        "items": rows,
        "missing_cost_count": missing_cost,
        "methodology": "Biên = (giá bán - giá vốn) / giá bán. Không bịa giá vốn khi catalog chưa có.",
        "competitor_prices": {"status": "unavailable", "reason": "Chưa có nguồn giá đối thủ được ủy quyền."},
    }
