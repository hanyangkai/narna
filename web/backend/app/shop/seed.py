"""Idempotent pilot seeding.

    python -m app.shop.seed --preset huyenco --org-email owner@example.com
    python -m app.shop.seed --preset bebe --org-id 1 [--reset]

Never contacts Facebook. Page access tokens are connected separately (owner UI or
POST /v1/shop/shops/{id}/pages) and are never accepted on the command line.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..models import Organization
from . import page_profiles
from .knowledge import normalize_knowledge, save_knowledge
from .models import Shop, ShopKnowledge, ShopPage
from .presets import PRESETS


def seed_preset(db: Session, org_id: int, preset_key: str, reset: bool = False) -> tuple[Shop, bool]:
    """Create (or fetch) the preset shop for an org. Returns (shop, created)."""
    preset = PRESETS[preset_key]
    shop = db.query(Shop).filter(Shop.org_id == org_id, Shop.preset == preset_key).first()
    created = shop is None
    if shop is None:
        # Pilot shops are comped on Pro (no expiry) so add-ons/ads can be exercised.
        shop = Shop(org_id=org_id, name=preset["shop_name"], preset=preset_key, plan="pro",
                    is_demo=bool(preset.get("demo")),
                    created_at=datetime.now(timezone.utc))
        db.add(shop)
        db.flush()
    has_kb = db.query(ShopKnowledge.id).filter(ShopKnowledge.shop_id == shop.id).first() is not None
    if created or reset or not has_kb:
        save_knowledge(db, shop.id, preset["knowledge"])
    page_id = preset["page_id"]
    page = db.query(ShopPage).filter(ShopPage.page_id == page_id).first()
    if page is None:
        page = ShopPage(shop_id=shop.id, page_id=page_id, name=preset["shop_name"], status="awaiting_token",
                        metadata_json=json.dumps({"url": preset["page_url"]}))
        db.add(page)
        db.flush()
    if shop.is_demo and page.shop_id == shop.id and (reset or page_profiles.own(db, page) is None):
        page_profiles.save(db, page, preset["knowledge"])
    db.commit()
    return shop, created


def preset_catalog() -> list[dict[str, Any]]:
    return [
        {"key": k, "title": v["title"], "subtitle": v["subtitle"], "page_id": v["page_id"],
         "page_url": v["page_url"], "primary": i == 0,
         "knowledge": normalize_knowledge(v["knowledge"])}
        for i, (k, v) in enumerate(PRESETS.items())
    ]


def main() -> None:
    from ..database import SessionLocal, init_db

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--preset", choices=list(PRESETS), default="huyenco")
    ap.add_argument("--org-id", type=int)
    ap.add_argument("--org-email")
    ap.add_argument("--reset", action="store_true", help="overwrite knowledge with the preset defaults")
    args = ap.parse_args()
    init_db()
    db = SessionLocal()
    try:
        org = (db.get(Organization, args.org_id) if args.org_id
               else db.query(Organization).filter(Organization.email == (args.org_email or "").lower()).first())
        if org is None:
            raise SystemExit("organization not found (use --org-id or --org-email)")
        shop, created = seed_preset(db, org.id, args.preset, reset=args.reset)
        print(json.dumps({"shop_id": shop.id, "preset": args.preset, "created": created}))
    finally:
        db.close()


if __name__ == "__main__":
    main()
