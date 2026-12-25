"""Affiliate workflow: product -> one draft and link per channel -> approval -> posting -> commission."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from .. import security
from ..commerce.governance import audit
from ..commerce.locale import shop_locale, zone_for
from ..commerce.util import dumps, iso, loads
from ..models import Shop, ShopPage, ShopPost
from ..plans import aware
from ..services.facebook import pages
from ..services.facebook.graph import get_graph
from . import accesstrade, drafting, links, report
from .accesstrade import AccesstradeError
from .models import AffiliateAccount, AffiliateConversion, AffiliateItem, AffiliatePost

ITEMS_PER_DAY = 40
SYNC_DAYS = 90
CAMPAIGN_TTL = timedelta(minutes=30)
EDITABLE = ("draft", "failed", "waiting")


class AffiliateError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _lang(shop: Shop) -> str:
    return drafting.lang_of(shop_locale(shop)["language"])


# --------------------------------------------------------------------------- accounts
def account(db: Session, shop: Shop, provider: str = "accesstrade") -> AffiliateAccount | None:
    return (db.query(AffiliateAccount)
            .filter(AffiliateAccount.shop_id == shop.id, AffiliateAccount.provider == provider,
                    AffiliateAccount.status == "connected").first())


def _account_row(db: Session, shop: Shop, provider: str) -> AffiliateAccount:
    row = (db.query(AffiliateAccount)
           .filter(AffiliateAccount.shop_id == shop.id, AffiliateAccount.provider == provider).first())
    if row is None:
        row = AffiliateAccount(shop_id=shop.id, provider=provider)
        db.add(row)
    row.status = "connected"
    return row


def connect_accesstrade(db: Session, shop: Shop, key: str) -> dict[str, Any]:
    key = key.strip()
    if not 16 <= len(key) <= 200 or not key.isascii() or any(c.isspace() for c in key):
        raise AffiliateError("bad_key", "Khóa API không đúng dạng")
    try:
        found = accesstrade.get_client().campaigns(key)  # proves the key works before it is stored
    except AccesstradeError as e:
        raise AffiliateError(e.code, str(e), 400 if e.code == "bad_key" else 502) from e
    row = _account_row(db, shop, "accesstrade")
    row.token_enc, row.token_last4 = security.encrypt(key), key[-4:]
    row.campaigns_json, row.campaigns_at, row.last_error = dumps(found), _now(), ""
    audit(db, shop, "affiliate_connect", "accesstrade")
    db.commit()
    return connections(db, shop)


def disconnect_accesstrade(db: Session, shop: Shop) -> dict[str, Any]:
    row = account(db, shop)
    if row is not None:
        row.status, row.token_enc, row.token_last4, row.campaigns_json = "disabled", "", "", "[]"
        audit(db, shop, "affiliate_disconnect", "accesstrade")
        db.commit()
    return connections(db, shop)


def connections(db: Session, shop: Shop) -> dict[str, Any]:
    at, sp = account(db, shop), account(db, shop, "shopee_report")
    page = (db.query(ShopPage).filter(ShopPage.shop_id == shop.id, ShopPage.status == "connected")
            .order_by(ShopPage.id).first())
    return {
        "accesstrade": {
            "connected": at is not None, "key_last4": at.token_last4 if at else "",
            "campaigns": loads(at.campaigns_json, []) if at else [],
            "last_sync_at": iso(at.last_sync_at) if at else None, "last_error": at.last_error if at else "",
        },
        "shopee_report": {"last_import_at": iso(sp.last_sync_at) if sp else None},
        "facebook_page": page.name if page else None,
    }


# --------------------------------------------------------------------------- links
def _campaign_for(db: Session, acc: AffiliateAccount, token: str, marketplace: str) -> str:
    fresh = aware(acc.campaigns_at)
    if fresh is None or fresh < _now() - CAMPAIGN_TTL:
        acc.campaigns_json, acc.campaigns_at = dumps(accesstrade.get_client().campaigns(token)), _now()
        db.commit()
    for c in loads(acc.campaigns_json, []):
        if marketplace in (links.marketplace_from_name(c["merchant"]), links.marketplace_from_name(c["name"])):
            return c["id"]
    raise AccesstradeError("no_campaign", "Accesstrade chưa duyệt bạn vào chiến dịch của sàn này")


def make_links(db: Session, shop: Shop, item: AffiliateItem, posts: list[AffiliatePost]) -> None:
    """Fill in missing links. A failure is stored on the post, so the user can paste a link instead."""
    todo = [p for p in posts if not p.tracking_url and p.status in EDITABLE]
    acc = account(db, shop)
    if acc is None or not todo:
        return
    token = security.decrypt(acc.token_enc)
    try:
        if item.marketplace == "other":
            raise AccesstradeError("no_campaign", "Chưa hỗ trợ tạo link tự động cho trang này")
        campaign = None if item.marketplace == "tiktok_shop" else _campaign_for(db, acc, token, item.marketplace)
        for p in todo:
            p.tracking_url = accesstrade.get_client().create_link(token, item.url, p.code, p.channel, campaign)
            p.link_error = ""
    except AccesstradeError as e:
        for p in todo:
            if not p.tracking_url:
                p.link_error = str(e)[:300]
    db.commit()


# --------------------------------------------------------------------------- items and posts
def _refresh(db: Session, shop: Shop, rows: list[AffiliatePost]) -> None:
    """Copy Facebook's own state onto our posts."""
    ids = [p.shop_post_id for p in rows if p.shop_post_id and p.status == "scheduled"]
    if not ids:
        return
    pages.sync_scheduled(db, shop, get_graph())
    fb = {r.id: r for r in db.query(ShopPost).filter(ShopPost.id.in_(ids))}
    for p in rows:
        src = fb.get(p.shop_post_id) if p.status == "scheduled" else None
        if src is not None and src.status in ("published", "failed"):
            p.status, p.published_at, p.error = src.status, src.published_at, (src.error or "")[:300]
    db.commit()


def post_dict(p: AffiliatePost) -> dict[str, Any]:
    return {
        "id": p.id, "channel": p.channel, "code": p.code, "body": p.body, "generation": p.generation,
        "tracking_url": p.tracking_url, "link_error": p.link_error, "status": p.status, "error": p.error,
        "scheduled_at": iso(aware(p.scheduled_at)), "published_at": iso(aware(p.published_at)),
    }


def item_dict(item: AffiliateItem, posts: list[AffiliatePost]) -> dict[str, Any]:
    per_order = None
    if item.price and item.commission_rate:
        per_order = round(item.price * item.commission_rate / 100)
    return {
        "id": item.id, "url": item.url, "marketplace": item.marketplace, "name": item.name, "price": item.price,
        "commission_rate": item.commission_rate, "commission_per_order": per_order, "notes": item.notes,
        "created_at": iso(aware(item.created_at)), "posts": [post_dict(p) for p in posts],
    }


def _posts(db: Session, item: AffiliateItem) -> list[AffiliatePost]:
    return db.query(AffiliatePost).filter(AffiliatePost.item_id == item.id).order_by(AffiliatePost.id).all()


def get_item(db: Session, shop: Shop, item_id: int) -> AffiliateItem:
    row = db.get(AffiliateItem, item_id)
    if row is None or row.shop_id != shop.id:
        raise AffiliateError("not_found", "Không tìm thấy sản phẩm", 404)
    return row


def get_post(db: Session, shop: Shop, post_id: int) -> AffiliatePost:
    row = db.get(AffiliatePost, post_id)
    if row is None or row.shop_id != shop.id:
        raise AffiliateError("not_found", "Không tìm thấy bài", 404)
    return row


def _url(raw: str) -> str:
    try:
        return links.clean_url(raw)
    except ValueError as e:
        raise AffiliateError("bad_url", "Link phải bắt đầu bằng https://") from e


def create_item(db: Session, shop: Shop, data: dict[str, Any]) -> dict[str, Any]:
    url = _url(data["url"])
    name = (data.get("name") or "").strip()[:255] or links.name_from_url(url)
    if not name:
        raise AffiliateError("need_name", "Nhập tên sản phẩm, link này không có sẵn tên")
    since = _now() - timedelta(days=1)
    if db.query(AffiliateItem).filter(AffiliateItem.shop_id == shop.id,
                                      AffiliateItem.created_at >= since).count() >= ITEMS_PER_DAY:
        raise AffiliateError("daily_limit", f"Mỗi ngày tạo tối đa {ITEMS_PER_DAY} sản phẩm", 429)
    item = AffiliateItem(
        shop_id=shop.id, url=url, marketplace=links.marketplace_of(url), name=name, price=data.get("price"),
        commission_rate=data.get("commission_rate"), notes=(data.get("notes") or "").strip(),
    )
    drafts = {c: drafting.write(c, name, item.price, item.notes, _lang(shop)) for c in drafting.CHANNELS}
    db.add(item)
    db.flush()
    posts = []
    for channel, (body, source) in drafts.items():
        posts.append(AffiliatePost(
            shop_id=shop.id, item_id=item.id, channel=channel, code="nr" + secrets.token_hex(5), body=body,
            generation=source, tracking_url=url if data.get("own_link") else "",
        ))
    db.add_all(posts)
    db.commit()
    make_links(db, shop, item, posts)
    return item_dict(item, posts)


def list_items(db: Session, shop: Shop) -> list[dict[str, Any]]:
    items = (db.query(AffiliateItem).filter(AffiliateItem.shop_id == shop.id)
             .order_by(AffiliateItem.id.desc()).limit(50).all())
    rows = (db.query(AffiliatePost).filter(AffiliatePost.item_id.in_([i.id for i in items]))
            .order_by(AffiliatePost.id).all())
    _refresh(db, shop, rows)
    return [item_dict(i, [p for p in rows if p.item_id == i.id]) for i in items]


def read_item(db: Session, shop: Shop, item_id: int) -> dict[str, Any]:
    item = get_item(db, shop, item_id)
    posts = _posts(db, item)
    _refresh(db, shop, posts)
    return item_dict(item, posts)


def delete_item(db: Session, shop: Shop, item_id: int) -> None:
    item = get_item(db, shop, item_id)
    posts = _posts(db, item)
    if any(p.status not in ("draft", "failed") for p in posts):
        raise AffiliateError("already_used", "Sản phẩm này đã có bài được duyệt, không xóa được", 409)
    for p in posts:
        db.delete(p)
    db.flush()
    db.delete(item)
    db.commit()


def edit_post(db: Session, shop: Shop, post_id: int, body: str | None, tracking_url: str | None) -> dict[str, Any]:
    p = get_post(db, shop, post_id)
    if p.status not in EDITABLE:
        raise AffiliateError("locked", "Bài đã lên lịch hoặc đã đăng, không sửa ở đây được", 409)
    if body is not None:
        body = body.strip()
        if not body:
            raise AffiliateError("empty", "Nội dung bài đang trống")
        if len(body) > drafting.MAX_CHARS[p.channel]:
            raise AffiliateError("too_long", f"Bài tối đa {drafting.MAX_CHARS[p.channel]} ký tự")
        # A waiting post is already approved, so it keeps its disclosure line whatever is edited.
        p.body = drafting.with_disclosure(body, _lang(shop)) if p.status == "waiting" else body
    if tracking_url is not None:
        p.tracking_url, p.link_error = (_url(tracking_url) if tracking_url.strip() else ""), ""
    db.commit()
    return post_dict(p)


def _publish_facebook(db: Session, shop: Shop, p: AffiliatePost, text: str, when: datetime | None) -> None:
    from ..workspace.models import ShopApproval
    from ..workspace.spec_ops import post_needs_approval

    draft = db.get(ShopPost, p.shop_post_id) if p.shop_post_id else None
    if draft is None or draft.status not in ("draft", "failed"):
        draft = pages.create_draft(db, shop, text)
        p.shop_post_id = draft.id
    draft.message = text
    db.commit()
    if post_needs_approval(db, shop, draft.id):  # this click, by an owner or admin, is that approval
        db.add(ShopApproval(shop_id=shop.id, subject_type="post", subject_id=draft.id, title=text[:120],
                            status="approved", note="affiliate", decided_at=_now()))
        db.commit()
    if when is None:
        pages.publish_now(db, shop, get_graph(), draft)
        p.status, p.published_at = "published", _now()
    else:
        pages.schedule(db, shop, get_graph(), draft, when)
        p.status = "scheduled"


def approve(db: Session, shop: Shop, item_id: int, post_ids: list[int], when: datetime | None) -> dict[str, Any]:
    """Approve drafts. Facebook posts go out by themselves; the rest wait for the user to post them."""
    item = get_item(db, shop, item_id)
    chosen = [p for p in _posts(db, item) if p.id in set(post_ids)]
    if not chosen or len(chosen) != len(set(post_ids)):
        raise AffiliateError("not_found", "Không tìm thấy bài", 404)
    if any(not p.tracking_url for p in chosen):
        raise AffiliateError("no_link", "Có bài chưa có link kiếm tiền", 409)
    if when is not None:
        when = aware(when)
        if not _now() + pages.MIN_SCHEDULE <= when <= _now() + pages.MAX_SCHEDULE:
            raise AffiliateError("bad_time", "Giờ đăng phải sau ít nhất 10 phút và trong vòng 30 ngày")
    lang = _lang(shop)
    texts = {p.id: drafting.final_text(p.body, p.tracking_url, lang) for p in chosen}
    if any(len(texts[p.id]) > drafting.MAX_CHARS[p.channel] for p in chosen):
        raise AffiliateError("too_long", "Có bài quá dài sau khi thêm link và dòng ghi chú tiếp thị")
    if any(pages.has_blank(texts[p.id]) for p in chosen):
        raise AffiliateError("has_blank", "Bài còn chỗ trống trong ngoặc vuông. Điền hoặc xóa chỗ đó trước khi duyệt.")
    has_page = db.query(ShopPage).filter(ShopPage.shop_id == shop.id, ShopPage.status == "connected").count() > 0
    # Claim the rows in one statement, so a double click cannot post twice.
    claimed = (db.query(AffiliatePost)
               .filter(AffiliatePost.id.in_(texts), AffiliatePost.status.in_(("draft", "failed")))
               .update({"status": "approving"}, synchronize_session=False))
    if claimed != len(chosen):
        db.rollback()
        raise AffiliateError("already_approved", "Bài đã được duyệt rồi", 409)
    audit(db, shop, "publish", f"affiliate_item:{item.id}", {"posts": sorted(texts), "at": iso(when)})
    db.commit()
    for p in chosen:
        db.refresh(p)
        p.error, p.scheduled_at = "", when
        if p.channel == "facebook" and has_page:
            try:
                _publish_facebook(db, shop, p, texts[p.id], when)
            except Exception as e:  # noqa: BLE001 - one failed post must not strand the others
                db.rollback()
                p.status = "failed"
                p.error = str(e)[:300] if isinstance(e, pages.PageError) else "Không rõ Facebook đã nhận bài chưa, xem lại Page trước khi thử lại"
        else:
            p.body, p.status = drafting.with_disclosure(p.body, lang), "waiting"
        db.commit()
    return item_dict(item, _posts(db, item))


def mark_posted(db: Session, shop: Shop, post_id: int) -> dict[str, Any]:
    p = get_post(db, shop, post_id)
    if p.status != "waiting":
        raise AffiliateError("not_waiting", "Bài này không chờ bạn đăng", 409)
    p.status, p.published_at = "published", _now()
    db.commit()
    return post_dict(p)


# --------------------------------------------------------------------------- commission
def _store(db: Session, shop: Shop, provider: str, rows: list[dict[str, Any]]) -> dict[str, int]:
    codes = {code: pid for pid, code in
             db.query(AffiliatePost.id, AffiliatePost.code).filter(AffiliatePost.shop_id == shop.id)}
    known = {c.external_id: c for c in db.query(AffiliateConversion).filter(
        AffiliateConversion.shop_id == shop.id, AffiliateConversion.provider == provider)}
    new = 0
    for r in rows:
        c = known.get(r["external_id"])
        if c is None:
            c = AffiliateConversion(shop_id=shop.id, provider=provider, external_id=r["external_id"])
            db.add(c)
            known[r["external_id"]] = c
            new += 1
        c.order_id, c.status, c.commission = r["order_id"], r["status"], r["commission"]
        c.ordered_at = r["ordered_at"].astimezone(timezone.utc)
        c.marketplace = links.marketplace_from_name(r["marketplace"])
        c.post_id = next((codes[x] for x in r["codes"] if x in codes), c.post_id)
    return {"new": new, "updated": len(rows) - new, "matched": sum(1 for r in rows if any(x in codes for x in r["codes"]))}


def sync(db: Session, shop: Shop) -> dict[str, Any]:
    acc = account(db, shop)
    if acc is None:
        raise AffiliateError("not_connected", "Chưa nối Accesstrade", 409)
    last = aware(acc.last_sync_at)
    if last is not None and last > _now() - timedelta(minutes=1):
        raise AffiliateError("too_soon", "Vừa cập nhật xong, thử lại sau một phút", 429)
    acc.last_sync_at = _now()  # set first: two tabs must not both spend the call limit
    db.commit()
    try:
        raw, complete = accesstrade.get_client().transactions(
            security.decrypt(acc.token_enc), _now() - timedelta(days=SYNC_DAYS), _now())
    except AccesstradeError as e:
        acc.last_error = str(e)[:300]
        db.commit()
        raise AffiliateError(e.code, str(e), 502) from e
    rows = [r for r in map(accesstrade.parse_row, raw) if r]
    skipped = len(raw) - len(rows)
    out = _store(db, shop, "accesstrade", rows)
    problems = []
    if skipped:
        problems.append(f"{skipped} giao dịch thiếu mã, thời gian hoặc hoa hồng nên chưa tính")
    if not complete:
        problems.append("Nhiều giao dịch quá, phần cũ nhất chưa đọc hết")
    acc.last_error = ". ".join(problems)
    db.commit()
    return {**out, "skipped": skipped, "warning": acc.last_error}


def import_shopee(db: Session, shop: Shop, text: str) -> dict[str, Any]:
    try:
        rows = report.parse(text, zone_for(shop))
    except report.ReportError as e:
        raise AffiliateError("bad_report", str(e)) from e
    out = _store(db, shop, "shopee_report", rows)
    _account_row(db, shop, "shopee_report").last_sync_at = _now()
    db.commit()
    return out


def _month_bounds(shop: Shop, month: str | None) -> tuple[str, datetime, datetime]:
    zone = zone_for(shop)
    if month:
        try:
            start = datetime.strptime(month, "%Y-%m").replace(tzinfo=zone)
        except ValueError as e:
            raise AffiliateError("bad_month", "Tháng phải có dạng 2026-12") from e
    else:
        start = datetime.now(zone).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1)
    return start.strftime("%Y-%m"), start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def commission(db: Session, shop: Shop, month: str | None = None, marketplace: str | None = None) -> dict[str, Any]:
    """Commission per post. Sales with no code stay in their own row, so the rows always add up to the total."""
    label, start, end = _month_bounds(shop, month)
    q = db.query(AffiliateConversion).filter(
        AffiliateConversion.shop_id == shop.id, AffiliateConversion.ordered_at >= start,
        AffiliateConversion.ordered_at < end)
    if marketplace:
        q = q.filter(AffiliateConversion.marketplace == marketplace)
    groups: dict[int | None, dict[str, Any]] = {}
    for c in q:
        g = groups.setdefault(c.post_id, {"orders": set(), "waiting": 0, "approved": 0, "rejected": 0})
        if c.status != "rejected":
            g["orders"].add((c.provider, c.order_id))
        g[{"hold": "waiting"}.get(c.status, c.status)] += c.commission
    named = {p.id: (p, i) for p, i in db.query(AffiliatePost, AffiliateItem)
             .join(AffiliateItem, AffiliateItem.id == AffiliatePost.item_id)
             .filter(AffiliatePost.id.in_([k for k in groups if k is not None]))}
    rows = []
    for key, g in groups.items():
        post, item = named.get(key, (None, None))
        rows.append({
            "post_id": key, "title": item.name if item else None, "channel": post.channel if post else None,
            "marketplace": item.marketplace if item else None, "orders": len(g["orders"]),
            "waiting": g["waiting"], "approved": g["approved"], "rejected": g["rejected"],
        })
    rows.sort(key=lambda r: (r["post_id"] is None, -(r["waiting"] + r["approved"])))
    total = {k: sum(r[k] for r in rows) for k in ("orders", "waiting", "approved", "rejected")}
    return {"month": label, "rows": rows, "total": {**total, "commission": total["waiting"] + total["approved"]}}


def today(db: Session, shop: Shop) -> dict[str, Any]:
    items = list_items(db, shop)
    flat = [{**p, "item_id": i["id"], "title": i["name"]} for i in items for p in i["posts"]]
    review = [i for i in items if any(p["status"] == "draft" for p in i["posts"])]
    upcoming = [p for p in flat if p["status"] in ("scheduled", "waiting")]
    upcoming.sort(key=lambda p: p["scheduled_at"] or "")
    month = commission(db, shop)
    return {
        "review": [{"item_id": i["id"], "title": i["name"],
                    "channels": [p["channel"] for p in i["posts"] if p["status"] == "draft"]} for i in review],
        "failed": [p for p in flat if p["status"] == "failed"], "upcoming": upcoming, "month": month["month"],
        "total": month["total"], "best": next((r for r in month["rows"] if r["post_id"] is not None and r["orders"]), None),
    }
