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


FORMAT_EN = {
    "bài viết": "post",
    "caption + hashtag": "caption + hashtag",
    "kịch bản video ngắn": "short video script",
    "mô tả sản phẩm sàn": "marketplace listing",
    "tiêu đề + mô tả sản phẩm": "title + product description",
    "bài ngắn": "short post",
    "tin OA": "OA message",
    "tiêu đề + mô tả": "title + description",
    "bài chuyên môn": "professional post",
    "bài đăng": "post",
}


def adapt_copy(platform: str, product: dict[str, Any], brief: str, brand: CommerceBrand, lang: str = "vi") -> dict[str, Any]:
    en = (lang or "vi").lower() == "en"
    rules = PLATFORM_RULES.get(platform, {"max_chars": 1000, "format": "bài đăng", "hashtags": 2})
    name = product.get("name") or ("product" if en else "sản phẩm")
    price = product.get("price")
    if isinstance(price, (int, float)):
        price_s = format_vnd(price)
    else:
        price_s = "message for the price" if en else "inbox để biết giá"
    tone = brand.tone or ("friendly" if en else "thân thiện")
    audience = brand.audience or ("online shoppers" if en else "khách mua online")
    tags = _hashtags(name, int(rules.get("hashtags") or 0))
    if platform in ("shopee", "lazada", "tiktok_shop"):
        title_max = int(rules.get("title_max") or 120)
        title = (f"{name}" if en else f"{name} chính hãng")[:title_max]
        body = (
            f"{title}\n\n{brief or name}. Price {price_s}. Fits {audience}. Tone {tone}.\nShop return policy applies."
            if en else
            f"{title}\n\n{brief or name}. Giá {price_s}. Phù hợp {audience}. Giọng {tone}.\nChính sách đổi trả theo shop."
        )
        kind = "listing"
    elif platform == "tiktok":
        body = (
            f"HOOK (0-3s): {name} — {brief or 'see now'}\nSCENE 1: product close-up\nSCENE 2: main benefit, price {price_s}\nCTA: add to cart or message the shop.\n{' '.join(tags)}"
            if en else
            f"HOOK (0-3s): {name} — {brief or 'xem ngay'}\nCẢNH 1: cận sản phẩm\nCẢNH 2: lợi ích chính, giá {price_s}\nCTA: vào giỏ / inbox shop.\n{' '.join(tags)}"
        )
        kind = "script"
        title = f"{name} | short video" if en else f"{name} | video ngắn"
    elif platform == "instagram":
        body = (
            f"{name}\n{brief or 'New item in the shop.'}\nPrice {price_s}.\n{' '.join(tags)}"
            if en else
            f"{name}\n{brief or 'Mẫu mới về shop.'}\nGiá {price_s}.\n{' '.join(tags)}"
        )
        kind = "caption"
        title = name
    elif platform == "youtube":
        body = f"{name} — {brief}\n{'Price' if en else 'Giá'} {price_s}. {' '.join(tags)}"
        kind = "video_meta"
        title = (f"{name} | quick review" if en else f"{name} | đánh giá nhanh")[:100]
    else:
        body = (
            f"{brief or name}\n\n{name} — {price_s}. Message the shop to order.\n{' '.join(tags)}"
            if en else
            f"{brief or name}\n\n{name} — {price_s}. Inbox shop để đặt.\n{' '.join(tags)}"
        )
        kind = "post"
        title = name
    body = body[: int(rules["max_chars"])]
    connector_key = "tiktok_shop" if platform == "tiktok_shop" else platform
    publish_status = "unsupported"
    publish_reason = "No connector yet." if en else "Chưa có connector."
    try:
        caps = registry.get(connector_key).capabilities()
        if platform in ("shopee", "lazada", "tiktok_shop"):
            pub = caps.get("products")
            if pub:
                publish_status = "prepare_only" if pub.status == AVAILABLE else pub.status
                publish_reason = (
                    "This is a draft listing description. Nana does not publish products to the marketplace."
                    if en else "Đây là mô tả listing nháp. Nana không tự đăng sản phẩm lên sàn."
                )
        else:
            pub = caps.get("publish_post")
            if pub:
                publish_status = pub.status
                publish_reason = pub.reason
    except Exception:
        pass
    if en and publish_reason and any(ord(ch) > 127 for ch in publish_reason):
        publish_reason = {
            "available": "This connector can publish after approval.",
            "prepare_only": "Nana can prepare the draft. It does not publish it.",
            "approval_required": "Publishing needs approval and a connected official connector.",
            "deferred": "Publishing is deferred until the official connector supports it.",
            "pending": "This platform is not available yet.",
            "unsupported": "No connector can publish this yet.",
            "permission_required": "Publishing needs an additional official permission.",
        }.get(publish_status, "Publishing stays unavailable until the official connector supports it.")
    fmt = rules["format"]
    return {
        "platform": platform, "kind": kind, "title": title, "body": body, "hashtags": tags,
        "format": FORMAT_EN.get(fmt, fmt) if en else fmt, "max_chars": rules["max_chars"],
        "publish": {"status": publish_status, "reason": publish_reason,
                    "allowed_now": publish_status == AVAILABLE},
    }


def writing_provider():
    """The model that writes drafts, or None in trial mode and when no model is set up."""
    import os

    from .. import config

    if not config.is_live():
        return None
    if (os.environ.get("UAP_ROUTER_PROVIDER") or "mock").lower() not in ("", "mock"):
        from ..llm.router_provider import RouterProvider

        return RouterProvider()
    from ..llm.http_providers import get_provider

    provider = get_provider()
    return None if getattr(provider, "name", "") == "mock" else provider


def _model_variants(shop: Shop, brief: str, product: dict[str, Any], brand: CommerceBrand,
                    platforms: list[str], fallback: dict[str, Any]) -> dict[str, Any] | None:
    """Rewrite template drafts with the shared model when Shop is live. Mock stays a labeled template."""
    try:
        provider = writing_provider()
        if provider is None:
            return None
        payload = provider.complete_json(
            "Return JSON {\"variants\": {platform: {\"title\": string, \"body\": string}}}. "
            "Use only the product facts given. Do not invent price, stock, reviews, or a live connection.",
            (
                f"Shop: {shop.name}\nTone: {brand.tone}\nAudience: {brand.audience}\n"
                f"Product: {product.get('name')} price={product.get('price')}\n"
                f"Brief: {brief}\nPlatforms: {', '.join(platforms)}"
            ),
        )
    except Exception:  # noqa: BLE001 — keep the template draft if the model call fails
        return None
    raw = (payload or {}).get("variants") if isinstance(payload, dict) else None
    if not isinstance(raw, dict):
        return None
    out = {}
    for platform in platforms:
        base = dict(fallback[platform])
        item = raw.get(platform)
        if isinstance(item, dict) and str(item.get("body") or "").strip():
            base["body"] = str(item.get("body"))[: int(PLATFORM_RULES.get(platform, {}).get("max_chars") or 2000)]
            if item.get("title"):
                base["title"] = str(item.get("title"))[:255]
        out[platform] = base
    return out if any(out[p]["body"] != fallback[p]["body"] for p in platforms) else None


def generate_campaign(db: Session, shop: Shop, brief: str, platforms: list[str],
                      product_name: str = "", lang: str | None = None) -> dict[str, Any]:
    from .locale import shop_locale

    brand = ensure_brand(db, shop)
    language = (lang or shop_locale(shop)["language"] or "vi").lower()
    knowledge = load_knowledge(db, shop.id)
    products = knowledge.get("products") or []
    product = next((p for p in products if product_name and product_name.lower() in (p.get("name") or "").lower()), None)
    if product is None and products:
        product = products[0]
    product = product or {"name": product_name or shop.name, "price": None}
    platforms = platforms or ["facebook", "instagram"]
    variants = {p: adapt_copy(p, product, brief, brand, language) for p in platforms}
    generation = "template"
    modeled = _model_variants(shop, brief, product, brand, platforms, variants)
    if modeled:
        variants = modeled
        generation = "model"
    constraints = {p: PLATFORM_RULES.get(p, {}) for p in platforms}
    constraints["generation"] = generation
    row = CommerceContent(
        shop_id=shop.id, brand_id=brand.id, title=(f"Campaign {product.get('name')}" if language == "en" else f"Chiến dịch {product.get('name')}"),
        brief=brief, product_name=product.get("name") or "", platforms_json=dumps(platforms),
        variants_json=dumps(variants), constraints_json=dumps(constraints), status="draft",
    )
    db.add(row)
    db.flush()
    asset = CommerceAsset(
        shop_id=shop.id, content_id=row.id, kind="brief", title="Creative brief",
        body=(
            f"Product: {product.get('name')}\nAudience: {brand.audience or 'shop customers'}\n"
            f"Message: {brief}\nSuggested format: product photo + 9:16 short video."
            if language == "en" else
            f"Sản phẩm: {product.get('name')}\nĐối tượng: {brand.audience or 'khách shop'}\n"
            f"Thông điệp: {brief}\nĐịnh dạng đề xuất: ảnh sản phẩm + video ngắn 9:16."
        ),
        approval="draft",
    )
    db.add(asset)
    db.commit()
    from .canonical import safe_content
    safe_content(db, shop, row)
    out = content_dict(row, [asset])
    from .canonical import index_records
    record = index_records(db, shop, "content").get(("narna", f"content-{row.id}"))
    out["canonical_id"] = None if record is None else record.id
    return out


def content_dict(row: CommerceContent, assets: list[CommerceAsset] | None = None) -> dict[str, Any]:
    return {
        "id": row.id, "title": row.title, "brief": row.brief, "product_name": row.product_name,
        "platforms": loads(row.platforms_json, []), "variants": loads(row.variants_json, {}),
        "constraints": loads(row.constraints_json, {}),
        "generation": loads(row.constraints_json, {}).get("generation") or "template",
        "status": row.status,
        "scheduled_at": iso(row.scheduled_at), "error": row.error, "created_at": iso(row.created_at),
        "assets": [{"id": a.id, "kind": a.kind, "title": a.title, "body": a.body, "version": a.version,
                    "approval": a.approval} for a in (assets or [])],
        "identical_cross_post": False,
    }


def list_content(db: Session, shop: Shop) -> list[dict[str, Any]]:
    from .canonical import backfill_legacy_content, index_records
    from .util import loads

    backfill_legacy_content(db, shop)
    canonical = index_records(db, shop, "content")
    rows = db.query(CommerceContent).filter(CommerceContent.shop_id == shop.id).order_by(CommerceContent.id.desc()).all()
    assets = db.query(CommerceAsset).filter(CommerceAsset.shop_id == shop.id).all()
    by_c: dict[int, list[CommerceAsset]] = {}
    for a in assets:
        if a.content_id:
            by_c.setdefault(a.content_id, []).append(a)
    out = []
    for row in rows:
        item = content_dict(row, by_c.get(row.id, []))
        record = canonical.get(("narna", f"content-{row.id}"))
        item["canonical_id"] = None if record is None else record.id
        if record is not None:
            fields = loads(record.fields_json, {})
            if fields.get("title"):
                item["title"] = fields["title"]
            if fields.get("status"):
                item["status"] = fields["status"]
            if isinstance(fields.get("variants"), dict) and fields["variants"]:
                item["variants"] = fields["variants"]
            if fields.get("generation"):
                item["generation"] = fields["generation"]
        out.append(item)
    return out


def submit_for_approval(db: Session, shop: Shop, content_id: int) -> dict[str, Any]:
    row = db.get(CommerceContent, content_id)
    if row is None or row.shop_id != shop.id:
        raise LookupError("content")
    row.status = "approval_required"
    approval = request_approval(db, shop, "publish", "content", row.id, {"content_id": row.id})
    db.commit()
    from .canonical import safe_content
    safe_content(db, shop, row)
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
    from .canonical import safe_content
    safe_content(db, shop, row)
    return content_dict(row)
