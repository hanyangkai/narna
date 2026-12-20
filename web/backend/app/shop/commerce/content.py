"""Content studio, platform adaptation, calendar and creative briefs.

Generation creates drafts. Publishing is a separate approval-gated step and only runs
when the target connector actually supports publish.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..knowledge import load_knowledge
from ..models import Shop, ShopChannelPost, ShopPost
from ..textutil import format_vnd
from . import registry
from .governance import request_approval
from .models import CommerceAsset, CommerceBrand, CommerceContent
from .sdk import AVAILABLE
from .util import dumps, iso, loads, utcnow

PLATFORM_RULES = {
    "facebook": {"max_chars": 2000, "format": "bài viết", "hashtags": 3},
    "instagram": {"max_chars": 2200, "format": "caption + hashtag", "hashtags": 8},
    "tiktok": {"max_chars": 2200, "format": "kịch bản video ngắn", "hashtags": 5},
    "tiktok_shop": {"max_chars": 500, "format": "mô tả sản phẩm sàn", "hashtags": 0},
    "shopee": {"max_chars": 3000, "format": "tiêu đề + mô tả sản phẩm", "hashtags": 0, "title_max": 120},
    "lazada": {"max_chars": 3000, "format": "tiêu đề + mô tả sản phẩm", "hashtags": 0, "title_max": 255},
    "threads": {"max_chars": 500, "format": "bài ngắn", "hashtags": 2},
    "zalo": {"max_chars": 2000, "format": "tin OA", "hashtags": 0},
    "youtube": {"max_chars": 5000, "format": "tiêu đề + mô tả", "hashtags": 3},
    "linkedin": {"max_chars": 3000, "format": "bài chuyên môn", "hashtags": 3},
}


def ensure_brand(db: Session, shop: Shop) -> CommerceBrand:
    row = db.query(CommerceBrand).filter(CommerceBrand.shop_id == shop.id).first()
    if row:
        return row
    k = load_knowledge(db, shop.id)
    row = CommerceBrand(
        shop_id=shop.id, name=k.get("shop_name") or shop.name, tone=k.get("tone") or "thân thiện",
        audience="", positioning=k.get("description") or "", language="vi",
        guidelines="", restrictions="\n".join(k.get("never_do") or []),
    )
    db.add(row)
    db.flush()
    return row


def brand_dict(row: CommerceBrand) -> dict[str, Any]:
    return {
        "id": row.id, "name": row.name, "tone": row.tone, "audience": row.audience,
        "positioning": row.positioning, "language": row.language, "guidelines": row.guidelines,
        "restrictions": row.restrictions,
    }


def save_brand(db: Session, shop: Shop, data: dict[str, Any]) -> dict[str, Any]:
    row = ensure_brand(db, shop)
    for field in ("name", "tone", "audience", "positioning", "language", "guidelines", "restrictions"):
        if field in data and data[field] is not None:
            setattr(row, field, str(data[field]))
    db.commit()
    return brand_dict(row)


def _hashtags(product: str, n: int) -> list[str]:
    tokens = [t for t in "".join(ch if ch.isalnum() else " " for ch in product).split() if len(t) > 2]
    tags = [f"#{t}" for t in tokens[:n]]
    if n and "#shoponline" not in tags:
        tags.append("#shoponline")
    return tags[:n]


def adapt_copy(platform: str, product: dict[str, Any], brief: str, brand: CommerceBrand) -> dict[str, Any]:
    rules = PLATFORM_RULES.get(platform, {"max_chars": 1000, "format": "bài đăng", "hashtags": 2})
    name = product.get("name") or "sản phẩm"
    price = product.get("price")
    price_s = format_vnd(price) if isinstance(price, (int, float)) else "inbox để biết giá"
    tone = brand.tone or "thân thiện"
    audience = brand.audience or "khách mua online"
    tags = _hashtags(name, int(rules.get("hashtags") or 0))
    if platform in ("shopee", "lazada", "tiktok_shop"):
        title_max = int(rules.get("title_max") or 120)
        title = f"{name} chính hãng"[:title_max]
        body = (f"{title}\n\n{brief or name}. Giá {price_s}. "
                f"Phù hợp {audience}. Giọng {tone}.\nChính sách đổi trả theo shop.")
        kind = "listing"
    elif platform == "tiktok":
        body = (f"HOOK (0-3s): {name} — {brief or 'xem ngay'}\n"
                f"CẢNH 1: cận sản phẩm\nCẢNH 2: lợi ích chính, giá {price_s}\n"
                f"CTA: vào giỏ / inbox shop.\n{' '.join(tags)}")
        kind = "script"
        title = f"{name} | video ngắn"
    elif platform == "instagram":
        body = f"{name}\n{brief or 'Mẫu mới về shop.'}\nGiá {price_s}.\n{' '.join(tags)}"
        kind = "caption"
        title = name
    elif platform == "youtube":
        body = f"{name} — {brief}\nGiá {price_s}. {' '.join(tags)}"
        kind = "video_meta"
        title = f"{name} | đánh giá nhanh"[:100]
    else:
        body = f"{brief or name}\n\n{name} — {price_s}. Inbox shop để đặt.\n{' '.join(tags)}"
        kind = "post"
        title = name
    body = body[: int(rules["max_chars"])]
    connector_key = "tiktok_shop" if platform == "tiktok_shop" else platform
    publish_status = "unsupported"
    publish_reason = "Chưa có connector."
    try:
        caps = registry.get(connector_key).capabilities()
        if platform in ("shopee", "lazada", "tiktok_shop"):
            pub = caps.get("products")
            if pub:
                publish_status = "prepare_only" if pub.status == AVAILABLE else pub.status
                publish_reason = "Đây là mô tả listing nháp. Nana không tự đăng sản phẩm lên sàn."
        else:
            pub = caps.get("publish_post")
            if pub:
                publish_status = pub.status
                publish_reason = pub.reason
    except Exception:
        pass
    return {
        "platform": platform, "kind": kind, "title": title, "body": body, "hashtags": tags,
        "format": rules["format"], "max_chars": rules["max_chars"],
        "publish": {"status": publish_status, "reason": publish_reason,
                    "allowed_now": publish_status == AVAILABLE},
    }


def generate_campaign(db: Session, shop: Shop, brief: str, platforms: list[str],
                      product_name: str = "") -> dict[str, Any]:
    brand = ensure_brand(db, shop)
    knowledge = load_knowledge(db, shop.id)
    products = knowledge.get("products") or []
    product = next((p for p in products if product_name and product_name.lower() in (p.get("name") or "").lower()), None)
    if product is None and products:
        product = products[0]
    product = product or {"name": product_name or shop.name, "price": None}
    platforms = platforms or ["facebook", "instagram"]
    variants = {p: adapt_copy(p, product, brief, brand) for p in platforms}
    constraints = {p: PLATFORM_RULES.get(p, {}) for p in platforms}
    row = CommerceContent(
        shop_id=shop.id, brand_id=brand.id, title=f"Chiến dịch {product.get('name')}",
        brief=brief, product_name=product.get("name") or "", platforms_json=dumps(platforms),
        variants_json=dumps(variants), constraints_json=dumps(constraints), status="draft",
    )
    db.add(row)
    db.flush()
    asset = CommerceAsset(
        shop_id=shop.id, content_id=row.id, kind="brief", title="Creative brief",
        body=(f"Sản phẩm: {product.get('name')}\nĐối tượng: {brand.audience or 'khách shop'}\n"
              f"Thông điệp: {brief}\nĐịnh dạng đề xuất: ảnh sản phẩm + video ngắn 9:16."),
        approval="draft",
    )
    db.add(asset)
    db.commit()
    return content_dict(row, [asset])


def content_dict(row: CommerceContent, assets: list[CommerceAsset] | None = None) -> dict[str, Any]:
    return {
        "id": row.id, "title": row.title, "brief": row.brief, "product_name": row.product_name,
        "platforms": loads(row.platforms_json, []), "variants": loads(row.variants_json, {}),
        "constraints": loads(row.constraints_json, {}), "status": row.status,
        "scheduled_at": iso(row.scheduled_at), "error": row.error, "created_at": iso(row.created_at),
        "assets": [{"id": a.id, "kind": a.kind, "title": a.title, "body": a.body, "version": a.version,
                    "approval": a.approval} for a in (assets or [])],
        "identical_cross_post": False,
    }


def list_content(db: Session, shop: Shop) -> list[dict[str, Any]]:
    rows = db.query(CommerceContent).filter(CommerceContent.shop_id == shop.id).order_by(CommerceContent.id.desc()).all()
    assets = db.query(CommerceAsset).filter(CommerceAsset.shop_id == shop.id).all()
    by_c: dict[int, list[CommerceAsset]] = {}
    for a in assets:
        if a.content_id:
            by_c.setdefault(a.content_id, []).append(a)
    return [content_dict(r, by_c.get(r.id, [])) for r in rows]


def submit_for_approval(db: Session, shop: Shop, content_id: int) -> dict[str, Any]:
    row = db.get(CommerceContent, content_id)
    if row is None or row.shop_id != shop.id:
        raise LookupError("content")
    row.status = "approval_required"
    approval = request_approval(db, shop, "publish", "content", row.id, {"content_id": row.id})
    db.commit()
    return {"content": content_dict(row), "approval_id": approval.id, "published": False}


def calendar(db: Session, shop: Shop, view: str = "week") -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for p in db.query(ShopPost).filter(ShopPost.shop_id == shop.id).all():
        when = p.scheduled_at or p.published_at or p.created_at
        items.append({"id": f"fb-{p.id}", "source": "facebook", "title": (p.message or "")[:80],
                      "status": p.status, "at": iso(when), "kind": "post"})
    for p in db.query(ShopChannelPost).filter(ShopChannelPost.shop_id == shop.id).all():
        items.append({"id": f"ch-{p.id}", "source": p.channel, "title": (p.text or "")[:80],
                      "status": p.status, "at": iso(p.published_at or p.created_at), "kind": p.kind})
    for c in db.query(CommerceContent).filter(CommerceContent.shop_id == shop.id).all():
        items.append({"id": f"ci-{c.id}", "source": "studio", "title": c.title, "status": c.status,
                      "at": iso(c.scheduled_at or c.created_at), "kind": "campaign",
                      "platforms": loads(c.platforms_json, [])})
    items.sort(key=lambda x: x.get("at") or "", reverse=True)
    return {"view": view if view in ("day", "week", "month") else "week", "items": items}


def schedule_content(db: Session, shop: Shop, content_id: int, when: datetime) -> dict[str, Any]:
    row = db.get(CommerceContent, content_id)
    if row is None or row.shop_id != shop.id:
        raise LookupError("content")
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    row.scheduled_at = when
    if row.status == "draft":
        row.status = "approval_required"
        request_approval(db, shop, "publish", "content", row.id, {"content_id": row.id, "scheduled_at": iso(when)})
    db.commit()
    return content_dict(row)
