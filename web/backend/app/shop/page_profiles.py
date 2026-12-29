"""One business profile per connected Page.

Which profile a Page answers from (`load_for_page`):

1. the Page's own profile, once the owner has confirmed it;
2. else the profile of the shop the Page belongs to, unless that shop is a demo or has nothing filled in;
3. else nothing but the Page's name, marked `unconfirmed`: Nana asks for details and calls a person.

A draft is written for every newly connected Page from its own words. It is shown to the owner and never used in a
reply before the owner saves it.

    python -m app.shop.page_profiles status
    python -m app.shop.page_profiles copy-from-shop --page-id 1425226490677560
    python -m app.shop.page_profiles mark-demo --shop-id 2 [--off]
    python -m app.shop.page_profiles restore-demo --shop-id 2 (--file demo.json | --preset bebe)
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from .knowledge import _keep_costs, empty_knowledge, load_knowledge, normalize_knowledge, save_knowledge
from .models import Shop, ShopConversation, ShopPage, ShopPageProfile
from .presets import PRESETS
from .textutil import first_phrase, normalize

logger = logging.getLogger("nana-shop")

OWN, SHOP, NONE = "own", "shop", "none"
MIGRATION = "2026-12-29-page-profiles"
DEMO_SHOP_NAMES = {"nana demo store"}  # the Shopee / TikTok reviewer shop, created by hand
LIVE = ("connected", "needs_reauth")
BUILDING, READY, FAILED = "building", "ready", "failed"

_CONTENT = ("description", "website", "address", "hotline", "opening_hours", "shipping_policy", "payment_policy",
            "return_policy", "buyback_policy", "consignment_policy", "greeting", "products", "promos", "faq",
            "redirect_rules")
_CREATOR = ["creator", "blogger", "artist", "public figure", "video creator", "musician", "nha sang tao", "nghe si",
            "nhan vat cua cong chung", "blog"]
_RETAIL = ["shop", "store", "retail", "clothing", "product", "e commerce", "cua hang", "ban le", "quan ao", "thoi trang",
           "san pham", "sieu thi", "my pham"]


def has_content(k: dict[str, Any]) -> bool:
    return any(k.get(key) for key in _CONTENT)


def get(db: Session, page: ShopPage) -> ShopPageProfile | None:
    """The Page's row. The shop is matched too, so a row can never serve another tenant's Page."""
    return (db.query(ShopPageProfile)
            .filter(ShopPageProfile.page_pk == page.id, ShopPageProfile.shop_id == page.shop_id).first())


def _loads(raw: str | None) -> dict[str, Any] | None:
    try:
        data = json.loads(raw or "")
    except json.JSONDecodeError:
        return None
    return normalize_knowledge(data) if isinstance(data, dict) else None


def own(db: Session, page: ShopPage) -> dict[str, Any] | None:
    """The confirmed profile of this Page."""
    row = get(db, page)
    k = _loads(row.data_json) if row is not None and row.confirmed_at is not None else None
    if k is not None:
        k["shop_name"] = k["shop_name"] or page.name
    return k


def draft(db: Session, page: ShopPage) -> dict[str, Any] | None:
    row = get(db, page)
    return _loads(row.draft_json) if row is not None else None


def resolve(db: Session, page: ShopPage) -> tuple[dict[str, Any], str]:
    """(knowledge Nana answers this Page from, where it came from)."""
    k = own(db, page)
    if k is not None:
        return k, OWN
    shop = db.get(Shop, page.shop_id)
    if shop is not None and not shop.is_demo:
        k = load_knowledge(db, shop.id)
        if has_content(k):
            k["shop_name"] = k["shop_name"] or page.name
            return k, SHOP
    return {**empty_knowledge(), "shop_name": page.name, "unconfirmed": True}, NONE


def load_for_page(db: Session, shop: Shop, page: ShopPage | None) -> dict[str, Any]:
    """Knowledge for a customer of `page`. Channels without a Page (Zalo, Threads, TikTok Shop) use the shop's."""
    if page is None:
        return load_knowledge(db, shop.id)
    if page.shop_id != shop.id:
        raise ValueError("page does not belong to this shop")
    return resolve(db, page)[0]


def load_for_conversation(db: Session, shop: Shop, conv: ShopConversation | None) -> dict[str, Any]:
    page = db.get(ShopPage, conv.page_pk) if conv is not None and conv.page_pk else None
    return load_for_page(db, shop, page)


def name_for(db: Session, shop: Shop, conv: ShopConversation | None) -> str:
    """The name customers of this chat know the business by."""
    return load_for_conversation(db, shop, conv).get("shop_name") or shop.name


def _row(db: Session, page: ShopPage) -> ShopPageProfile:
    row = get(db, page)
    if row is None:
        row = ShopPageProfile(page_pk=page.id, shop_id=page.shop_id)
        db.add(row)
    return row


def save(db: Session, page: ShopPage, data: dict[str, Any]) -> dict[str, Any]:
    """The owner confirmed this text: Nana answers from it at once, and the draft is done with."""
    norm = normalize_knowledge(_keep_costs(data or {}, own(db, page) or empty_knowledge()))
    norm["shop_name"] = norm["shop_name"] or page.name
    row = _row(db, page)
    row.data_json = json.dumps(norm, ensure_ascii=False)
    row.confirmed_at = datetime.now(timezone.utc)
    row.draft_json, row.draft_status, row.draft_note = "", "", ""
    db.commit()
    return norm


def sync_products(db: Session, shop_id: int, before: dict[str, Any], after: dict[str, Any]) -> int:
    """A price or stock change made on the shop reaches its Pages that sell the same item.

    Only a changed field moves, and only where the Page still had the shop's old value: a Page's own price stays.
    """
    old = {p["name"]: p for p in before["products"]}
    changed = {p["name"]: {f: v for f, v in p.items() if old[p["name"]].get(f) != v}
               for p in after["products"] if p["name"] in old}
    changed = {name: fields for name, fields in changed.items() if fields}
    if not changed:
        return 0
    n = 0
    for row in db.query(ShopPageProfile).filter(ShopPageProfile.shop_id == shop_id, ShopPageProfile.confirmed_at.isnot(None)):
        k = _loads(row.data_json)
        if k is None:
            continue
        touched = False
        for p in k["products"]:
            for field, value in changed.get(p["name"], {}).items():
                if p.get(field) == old[p["name"]].get(field):
                    p[field] = value
                    touched = True
        if touched:
            row.data_json = json.dumps(normalize_knowledge(k), ensure_ascii=False)
            n += 1
    db.commit()
    return n


def add_faq(db: Session, shop: Shop, q: str, a: str) -> list[str]:
    """Teach an answer given for the whole shop to its only Page. With several Pages the owner picks: names returned."""
    live = db.query(ShopPage).filter(ShopPage.shop_id == shop.id, ShopPage.status.in_(LIVE)).all()
    pages = [p for p in live if own(db, p) is not None]
    if len(live) != 1 or not pages:
        return [p.name for p in pages]
    k, row = own(db, pages[0]), get(db, pages[0])
    k["faq"].append({"q": q, "a": a})
    row.data_json = json.dumps(normalize_knowledge(k), ensure_ascii=False)
    db.commit()
    return []


def clear(db: Session, page: ShopPage) -> None:
    """Drop the Page's own profile, so it answers from the shop's again (never from a demo's)."""
    row = get(db, page)
    if row is not None:
        db.delete(row)
        db.commit()


def guess_type(category: str) -> str:
    if first_phrase(category, _CREATOR):
        return "creator"
    return "retail" if first_phrase(category, _RETAIL) else "service"


def request_draft(db: Session, page: ShopPage) -> bool:
    """Mark a draft as being written for a newly connected Page. False when the Page already has a profile or draft."""
    row = get(db, page)
    if row is not None and (row.confirmed_at is not None or row.draft_status == READY):
        return False
    _row(db, page).draft_status = BUILDING
    db.commit()
    return True


def build_draft(db: Session, page: ShopPage) -> dict[str, Any]:
    """Write a draft from the Page's own text and its website. Facts neither source states are left blank."""
    from . import setup
    from .llm import get_provider
    from .services.facebook.graph import get_graph
    from .services.facebook.pages import PageError

    notes: list[str] = []
    texts: list[str] = []
    facts: dict[str, str] = {}
    try:
        text, facts = setup.page_source(get_graph(), page)
        texts.append(text[:setup.MAX_SOURCE_CHARS // 2])
    except PageError as e:
        notes.append(str(e))
    site = (facts.get("website") or "").replace(",", " ").split()
    if site:
        facts["website"] = site[0]
        try:
            texts.append(setup.website_source(site[0])[:setup.MAX_SOURCE_CHARS // 2])
        except PageError:
            notes.append(f"Không đọc được trang web {site[0]}.")
    found: dict[str, Any] = {}
    source = "\n\n".join(t for t in texts if t.strip())
    if source:
        try:
            found = setup.extract(get_provider(), source)
        except PageError as e:
            notes.append(str(e))
    else:
        notes.append("Page chưa có phần giới thiệu hay bài viết nào để đọc.")
    base = {**empty_knowledge(), "shop_name": page.name, "business_type": guess_type(page.category)}
    merged, _ = setup.merge(base, {**found, **facts})
    row = _row(db, page)
    row.draft_json = json.dumps(merged, ensure_ascii=False)
    row.draft_status, row.draft_note = READY, " ".join(notes)[:500]
    db.commit()
    return merged


def build_draft_job(page_pk: int) -> None:
    """Background entry after a Page is connected: own session, never raises."""
    from ..database import SessionLocal

    db = SessionLocal()
    try:
        page = db.get(ShopPage, page_pk)
        row = get(db, page) if page is not None else None
        if page is not None and row is not None and row.confirmed_at is None:
            build_draft(db, page)
    except Exception:  # noqa: BLE001
        logger.exception("profile draft for page %s failed", page_pk)
        db.rollback()
        row = db.query(ShopPageProfile).filter(ShopPageProfile.page_pk == page_pk).first()
        if row is not None and row.confirmed_at is None:
            row.draft_status, row.draft_note = FAILED, "Chưa soạn được bản nháp. Bấm soạn lại, hoặc tự điền."
            db.commit()
    finally:
        db.close()


def profile_dict(db: Session, page: ShopPage) -> dict[str, Any]:
    row = get(db, page)
    _, source = resolve(db, page)
    return {
        "page_pk": page.id, "page_id": page.page_id, "name": page.name, "status": page.status,
        "source": source,  # own | shop | none
        "has_draft": bool(row and row.draft_json),
        "draft_status": row.draft_status if row else "",
        "draft_note": row.draft_note if row else "",
        "confirmed_at": row.confirmed_at.isoformat() if row and row.confirmed_at else None,
    }


# --------------------------------------------------------------------------- migration
def _is_sample(shop: Shop, k: dict[str, Any]) -> bool:
    """The text is still the demo's own, not a business the owner wrote in."""
    names = {normalize(p["shop_name"]) for p in PRESETS.values() if p.get("demo")} | DEMO_SHOP_NAMES | {normalize(shop.name)}
    return not k["shop_name"] or normalize(k["shop_name"]) in names


def backfill(db: Session) -> list[dict[str, Any]]:
    """Mark the demo shops, and keep what their Pages answer from now that a demo is no longer a fallback.

    Pages of real shops need nothing: they go on reading the shop's profile. `shop_knowledge` is never written.
    Text that still looks like the sample, or fits only one of several Pages, becomes a draft for the owner instead.
    """
    done: list[dict[str, Any]] = []
    for shop in db.query(Shop).order_by(Shop.id):
        preset = PRESETS.get(shop.preset or "") or {}
        if preset.get("demo") or normalize(shop.name) in DEMO_SHOP_NAMES:
            shop.is_demo = True
        if not shop.is_demo:
            continue
        k = load_knowledge(db, shop.id)
        pages = db.query(ShopPage).filter(ShopPage.shop_id == shop.id).order_by(ShopPage.id).all()
        active = [p for p in pages if p.status in LIVE]
        for page in pages:
            if get(db, page) is not None or not has_content(k):
                continue
            its_own = page.page_id == preset.get("page_id")
            named = normalize(page.name) == normalize(k["shop_name"])
            if page not in active and not its_own:
                continue
            confirmed = its_own or named or (len(active) == 1 and not _is_sample(shop, k))
            text = json.dumps(k, ensure_ascii=False)
            db.add(ShopPageProfile(
                page_pk=page.id, shop_id=shop.id, data_json=text if confirmed else "",
                confirmed_at=datetime.now(timezone.utc) if confirmed else None,
                draft_json="" if confirmed else text, draft_status="" if confirmed else READY,
                draft_note="" if confirmed else "Chép từ hồ sơ của shop mẫu. Kiểm tra kỹ trước khi dùng."))
            done.append({"shop_id": shop.id, "page_id": page.page_id, "page": page.name, "profile": k["shop_name"],
                         "result": "confirmed" if confirmed else "draft"})
    db.flush()
    return done


def status(db: Session) -> list[dict[str, Any]]:
    out = []
    for page in db.query(ShopPage).order_by(ShopPage.id):
        shop = db.get(Shop, page.shop_id)
        k, _ = resolve(db, page)
        out.append({"shop_id": page.shop_id, "demo_shop": bool(shop and shop.is_demo), **profile_dict(db, page),
                    "answers_as": k["shop_name"], "products": len(k["products"]), "faq": len(k["faq"])})
    return out


def copy_from_shop(db: Session, page: ShopPage) -> dict[str, Any]:
    """Give the Page its own copy of what it answers from today, so the shop's form can change without it."""
    k, source = resolve(db, page)
    if source != SHOP:
        raise ValueError(f"page {page.page_id} does not answer from its shop's profile (source: {source})")
    return save(db, page, k)


def restore_demo(db: Session, shop: Shop, data: dict[str, Any]) -> dict[str, Any]:
    """Give a demo shop its sample profile back. Refused while one of its Pages still has no profile of its own."""
    if not shop.is_demo:
        raise ValueError("not a demo shop")
    for page in db.query(ShopPage).filter(ShopPage.shop_id == shop.id, ShopPage.status.in_(LIVE)):
        if own(db, page) is None:
            raise ValueError(f"page {page.page_id} ({page.name}) has no confirmed profile yet")
    return save_knowledge(db, shop.id, data, sync_pages=False)


def main() -> None:
    from ..database import SessionLocal, init_db

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    copy = sub.add_parser("copy-from-shop")
    copy.add_argument("--page-id", required=True)
    mark = sub.add_parser("mark-demo")
    mark.add_argument("--shop-id", type=int, required=True)
    mark.add_argument("--off", action="store_true")
    restore = sub.add_parser("restore-demo")
    restore.add_argument("--shop-id", type=int, required=True)
    which = restore.add_mutually_exclusive_group(required=True)
    which.add_argument("--file")
    which.add_argument("--preset", choices=[k for k, p in PRESETS.items() if p.get("demo")])
    args = ap.parse_args()
    init_db()
    db = SessionLocal()
    try:
        if args.cmd == "status":
            print(json.dumps(status(db), ensure_ascii=False, indent=2))
            return
        if args.cmd == "copy-from-shop":
            page = db.query(ShopPage).filter(ShopPage.page_id == args.page_id).first()
            if page is None:
                raise SystemExit("page not found")
            try:
                k = copy_from_shop(db, page)
            except ValueError as e:
                raise SystemExit(str(e)) from e
            print(json.dumps({"page_id": page.page_id, "answers_as": k["shop_name"]}, ensure_ascii=False))
            return
        shop = db.get(Shop, args.shop_id)
        if shop is None:
            raise SystemExit("shop not found")
        if args.cmd == "mark-demo":
            shop.is_demo = not args.off
            db.commit()
            print(json.dumps({"shop_id": shop.id, "is_demo": shop.is_demo}))
            return
        if args.preset:
            data = PRESETS[args.preset]["knowledge"]
        else:
            with open(args.file, encoding="utf-8") as f:
                data = json.load(f)
            data = data.get("knowledge", data)
        try:
            k = restore_demo(db, shop, data)
        except ValueError as e:
            raise SystemExit(str(e)) from e
        print(json.dumps({"shop_id": shop.id, "shop_name": k["shop_name"], "products": len(k["products"])}, ensure_ascii=False))
    finally:
        db.close()


if __name__ == "__main__":
    main()
