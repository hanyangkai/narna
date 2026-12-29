"""Pages service: connect Pages and manage Page posts (draft / schedule / publish)."""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from ... import security
from ...models import Shop, ShopPage, ShopPost
from ...plans import aware, plan_spec
from .graph import FacebookGraph, GraphError
from .registry import AVAILABLE, FacebookService, ServiceSpec, registry

MIN_SCHEDULE = timedelta(minutes=10)  # Meta: scheduled_publish_time must be 10 min .. 30 days ahead
MAX_SCHEDULE = timedelta(days=30)


class PagesService(FacebookService):
    spec = ServiceSpec(
        key="pages",
        title="Page & Bài đăng",
        description="Kết nối Page, soạn nháp, lên lịch và đăng bài lên Page.",
        status=AVAILABLE,
        permissions=("pages_show_list", "pages_manage_posts", "pages_read_engagement"),
        requires="page",
    )


registry.register(PagesService())


class PageError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


ACTIVE_PAGE_STATUSES = ("connected", "needs_reauth")


def page_dict(p: ShopPage) -> dict[str, Any]:
    return {
        "id": p.id, "page_id": p.page_id, "name": p.name, "category": p.category, "status": p.status,
        "token_last4": p.token_last4,
        "last_error": getattr(p, "last_error", "") or "",
        "connected_at": p.connected_at.isoformat() if p.connected_at else None,
        "webhook_fields": json.loads(p.metadata_json or "{}").get("subscribed_fields", []),
    }


def mark_needs_reauth(db: Session, page: ShopPage, message: str = "") -> None:
    """Record that the Page access token is invalid/expired/revoked (Meta code 190)."""
    page.status = "needs_reauth"
    page.last_error = (message or "Page access token hết hạn hoặc bị thu hồi. Kết nối lại bằng Facebook.")[:255]
    db.commit()


def note_graph_error(db: Session, page: ShopPage | None, err: BaseException) -> bool:
    """If ``err`` is a Meta token failure, mark the Page and return True."""
    from .graph import GraphError
    from .graph_errors import is_token_invalid

    if page is None:
        return False
    code = getattr(err, "code", None) if isinstance(err, GraphError) else None
    msg = str(err)
    if isinstance(err, GraphError) and (err.is_token_invalid or is_token_invalid(code, msg)):
        mark_needs_reauth(db, page, "Token Page không còn hợp lệ (Meta 190). Bấm Kết nối bằng Facebook để cấp lại quyền.")
        return True
    if is_token_invalid(code if isinstance(code, int) else None, msg):
        mark_needs_reauth(db, page, "Token Page không còn hợp lệ. Bấm Kết nối bằng Facebook để cấp lại quyền.")
        return True
    return False


def connect_page(db: Session, shop: Shop, graph: FacebookGraph, page_id: str, access_token: str,
                 name: str = "") -> ShopPage:
    page_id, access_token = page_id.strip(), access_token.strip()
    if not page_id.isdigit():
        raise PageError("invalid_page_id", "Page ID phải là dãy số")
    if not access_token:
        raise PageError("invalid_token", "Thiếu Page access token")
    existing = db.query(ShopPage).filter(ShopPage.page_id == page_id).first()
    if existing is not None and existing.shop_id != shop.id:
        raise PageError("page_taken", "Page này đã được kết nối với shop khác")
    if existing is None:
        # Cap applies only when *adding* a new Page. Existing connections are grandfathered:
        # over-limit shops keep every connected Page and keep receiving replies.
        limit = plan_spec(shop)["max_pages"]
        # Page seats are account-wide (every shop of the org shares the plan cap).
        from ...models import Shop as ShopModel

        shop_ids = [r[0] for r in db.query(ShopModel.id).filter(ShopModel.org_id == shop.org_id).all()]
        count = db.query(ShopPage).filter(
            ShopPage.shop_id.in_(shop_ids), ShopPage.status == "connected"
        ).count()
        if count >= limit:
            raise PageError("plan_limit", f"Gói hiện tại cho phép tối đa {limit} Page")
    try:
        meta = graph.get_page(access_token, page_id)
    except GraphError as e:
        raise PageError("graph_error", f"Không xác minh được token: {e}") from e
    from .registry import registry as reg

    fields = reg.subscribed_fields()
    try:
        graph.subscribe_page(access_token, page_id, fields)
    except GraphError as e:
        raise PageError("subscribe_failed", f"Không đăng ký được webhook: {e}") from e
    page = existing or ShopPage(shop_id=shop.id, page_id=page_id)
    page.name = str(meta.get("name") or name or page.name or page_id)
    page.category = str(meta.get("category") or "")
    page.token_enc = security.encrypt(access_token)
    page.token_last4 = access_token[-4:]
    page.status = "connected"
    page.last_error = ""
    page.connected_at = datetime.now(timezone.utc)
    page.metadata_json = json.dumps({"subscribed_fields": fields})
    db.add(page)
    db.commit()
    return page


def post_dict(p: ShopPost) -> dict[str, Any]:
    return {
        "id": p.id, "message": p.message, "status": p.status, "page_pk": p.page_pk, "fb_post_id": p.fb_post_id,
        "scheduled_at": p.scheduled_at.isoformat() if p.scheduled_at else None,
        "published_at": p.published_at.isoformat() if p.published_at else None,
        "error": p.error, "created_at": p.created_at.isoformat() if p.created_at else None,
    }


def page_for(db: Session, shop: Shop, page_pk: int | None) -> ShopPage:
    q = db.query(ShopPage).filter(ShopPage.shop_id == shop.id, ShopPage.status == "connected")
    if page_pk is not None:
        q = q.filter(ShopPage.id == page_pk)
    page = q.order_by(ShopPage.id).first()
    if page is None:
        raise PageError("no_page", "Chưa kết nối Page nào")
    return page


def create_draft(db: Session, shop: Shop, message: str, page_pk: int | None = None) -> ShopPost:
    if not message.strip():
        raise PageError("empty", "Nội dung bài viết trống")
    post = ShopPost(shop_id=shop.id, page_pk=page_pk, message=message.strip(), status="draft")
    db.add(post)
    db.commit()
    return post


_BLANK = re.compile(r"\[\s*(?:chờ )?chủ\b[^\]\n]*\]|\[link của bài\]", re.I)


def has_blank(text: str) -> bool:
    """The text still has a place such as "[chủ điền trải nghiệm thật]" for the owner to fill in."""
    return bool(_BLANK.search(unicodedata.normalize("NFC", text or "")))


def check_blanks(text: str) -> None:
    if has_blank(text):
        raise PageError("has_blank", "Bài còn chỗ trống trong ngoặc vuông. Điền hoặc xóa chỗ đó trước khi duyệt.")


def _editable(post: ShopPost) -> None:
    if post.status in ("published",):
        raise PageError("already_published", "Bài đã được đăng")


def edit_draft(db: Session, post: ShopPost, message: str) -> ShopPost:
    if post.status not in ("draft", "failed"):
        raise PageError("locked", "Bài đã lên lịch hoặc đã đăng, không sửa ở đây được")
    if not message.strip():
        raise PageError("empty", "Nội dung bài viết trống")
    if message.strip() != post.message:
        post.message = message.strip()
        db.commit()
    return post


def publish_now(db: Session, shop: Shop, graph: FacebookGraph, post: ShopPost) -> ShopPost:
    _editable(post)
    check_blanks(post.message)
    page = page_for(db, shop, post.page_pk)
    try:
        out = graph.publish_post(security.decrypt(page.token_enc), page.page_id, post.message)
    except GraphError as e:
        note_graph_error(db, page, e)
        post.status, post.error = "failed", str(e)[:300]
        db.commit()
        raise PageError("graph_error", f"Đăng bài thất bại: {e}") from e
    post.page_pk, post.fb_post_id = page.id, str(out.get("id") or "")
    post.status, post.error, post.scheduled_at = "published", "", None
    post.published_at = datetime.now(timezone.utc)
    db.commit()
    return post


def schedule(db: Session, shop: Shop, graph: FacebookGraph, post: ShopPost, when: datetime,
             now: datetime | None = None) -> ShopPost:
    _editable(post)
    check_blanks(post.message)
    now = now or datetime.now(timezone.utc)
    when = aware(when)
    assert when is not None
    if when < now + MIN_SCHEDULE or when > now + MAX_SCHEDULE:
        raise PageError("bad_schedule_time", "Thời gian đăng phải từ 10 phút đến 30 ngày kể từ bây giờ")
    page = page_for(db, shop, post.page_pk)
    try:
        out = graph.publish_post(security.decrypt(page.token_enc), page.page_id, post.message,
                                 scheduled_unix=int(when.timestamp()))
    except GraphError as e:
        note_graph_error(db, page, e)
        post.status, post.error = "failed", str(e)[:300]
        db.commit()
        raise PageError("graph_error", f"Lên lịch thất bại: {e}") from e
    post.page_pk, post.fb_post_id = page.id, str(out.get("id") or "")
    post.status, post.scheduled_at, post.error = "scheduled", when, ""
    db.commit()
    return post


def sync_scheduled(db: Session, shop: Shop, graph: FacebookGraph, now: datetime | None = None) -> int:
    """Promote scheduled posts whose time has passed once Facebook confirms they are live."""
    now = now or datetime.now(timezone.utc)
    changed = 0
    for post in db.query(ShopPost).filter(ShopPost.shop_id == shop.id, ShopPost.status == "scheduled"):
        due = aware(post.scheduled_at)
        if due is None or due > now or not post.page_pk:
            continue
        page = db.get(ShopPage, post.page_pk)
        if page is None:
            continue
        try:
            live = graph.is_post_published(security.decrypt(page.token_enc), post.fb_post_id)
        except GraphError:
            continue
        if live:
            post.status, post.published_at = "published", due
            changed += 1
    if changed:
        db.commit()
    return changed
