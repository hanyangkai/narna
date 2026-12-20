"""Product sync: TikTok Shop catalogue -> the shop's knowledge base (`knowledge.products`).

The knowledge base is also hand-edited by the owner. TikTok-sourced entries are tracked in
`tiktok_product_links`, so a re-sync updates / removes only what it created and never touches
a manually entered product (a name clash is reported as `skipped_manual`).
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ...knowledge import load_knowledge, save_knowledge
from ...models import Shop
from ...textutil import normalize
from .client import TikTokClient
from .connection import call_with_token
from .mapping import product_to_knowledge
from .models import TikTokConnection, TikTokProductLink

logger = logging.getLogger("nana-shop.tiktok")


def fetch_active_products(db: Session, conn: TikTokConnection, client: TikTokClient,
                          now: datetime | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    token = ""
    while True:
        page = call_with_token(
            db, conn, client,
            lambda tok, t=token: client.search_products(tok, conn.shop_cipher, status="ACTIVATE", page_token=t), now)
        out += page.get("products") or []
        token = page.get("next_page_token") or ""
        if not token:
            return out


def sync_products(db: Session, shop: Shop, conn: TikTokConnection, client: TikTokClient,
                  now: datetime | None = None) -> dict[str, int]:
    products = fetch_active_products(db, conn, client, now)
    k = load_knowledge(db, shop.id)
    links = {row.external_product_id: row for row in
             db.query(TikTokProductLink).filter(TikTokProductLink.connection_id == conn.id).all()}
    by_name = {normalize(p["name"]): p for p in k["products"]}
    counts = {"added": 0, "updated": 0, "removed": 0, "skipped_manual": 0, "total": len(products)}

    seen_ids: set[str] = set()
    used_names: set[str] = set()
    for raw in products:
        entry = product_to_knowledge(raw)
        ext_id = str(raw.get("id") or "")
        if entry is None or not ext_id:
            continue
        link = links.get(ext_id)
        existing = by_name.get(normalize(link.knowledge_name)) if link else None
        if existing is None:
            norm = normalize(entry["name"])
            if norm in by_name:
                if norm not in used_names:
                    counts["skipped_manual"] += 1
                    continue
                # two TikTok listings with the same title: keep them distinguishable
                entry["name"] = f"{entry['name']} (#{ext_id[-4:]})"
            k["products"].append(entry)
            by_name[normalize(entry["name"])] = entry
            if link is None:
                link = TikTokProductLink(connection_id=conn.id, external_product_id=ext_id,
                                         knowledge_name=entry["name"])
                db.add(link)
                links[ext_id] = link
            else:
                link.knowledge_name = entry["name"]
            counts["added"] += 1
        else:
            before = dict(existing)
            by_name.pop(normalize(existing["name"]), None)
            existing.update({key: val for key, val in entry.items() if key != "combos"})
            existing["combos"] = entry.get("combos", [])
            by_name[normalize(existing["name"])] = existing
            link.knowledge_name = existing["name"]
            if existing != before:
                counts["updated"] += 1
        used_names.add(normalize(entry["name"]))
        seen_ids.add(ext_id)
        from ...commerce.canonical import safe_product
        safe_product(
            db, shop.id, platform="tiktok_shop", external_id=ext_id, channel_id=str(conn.id),
            fields={"name": entry.get("name"), "sku": (entry.get("aliases") or [""])[0] if entry.get("aliases") else "",
                    "price": entry.get("price"), "stock": entry.get("stock"), "currency": "VND"},
            raw=raw, payload_kind="platform_raw",
        )

    # Listings that are gone / deactivated must disappear: a stale price is worse than "ask the owner".
    for ext_id, link in list(links.items()):
        if ext_id in seen_ids:
            continue
        gone = by_name.get(normalize(link.knowledge_name))
        if gone is not None and gone in k["products"]:
            k["products"].remove(gone)
            counts["removed"] += 1
        db.delete(link)

    save_knowledge(db, shop.id, k)
    conn.last_product_sync_at = int((now or datetime.now(timezone.utc)).timestamp())
    db.commit()
    return counts
