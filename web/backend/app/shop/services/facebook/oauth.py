"""Facebook Login for connecting a shop Page.

The owner is sent to Meta, the returned code becomes a long-lived user token,
and /me/accounts lists Pages (paginated). The chosen Page token is stored through
``connect_page``, the same path as the developer paste form.
"""

from __future__ import annotations

import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

logger = logging.getLogger("nana-shop")

from sqlalchemy.orm import Session

from ... import config, security
from ...channels.facebook import FacebookAdapter
from ...channels.store import consume_state, create_state
from ...http import HttpError, urllib_transport
from ...models import Shop, ShopFacebookOAuthPending, ShopPage
from ...plans import aware
from .graph_errors import log_graph_failure

PENDING_TTL = timedelta(minutes=15)
MOCK_CODE = "mock-facebook-code"
PERMISSIONS = FacebookAdapter.permissions
# Safe reason codes surfaced on the browser redirect (`?fb_oauth=error&reason=`).
REASON_CODES = frozenset({
    "denied",
    "missing_code",
    "bad_state",
    "state_expired",
    "not_configured",
    "token_exchange_failed",
    "oauth_failed",
    "no_pages",
    "no_page_tokens",
    "unknown_page",
})


class FacebookOAuthError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code if code in REASON_CODES or code in {"not_configured"} else "oauth_failed"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def start_login(db: Session, shop: Shop) -> dict[str, str]:
    if config.is_live() and (not config.fb_app_id() or not config.fb_app_secret()):
        raise FacebookOAuthError(
            "not_configured",
            "Đăng nhập bằng Facebook chưa mở trên máy chủ này. Tạm thời dùng mục «Cho nhà phát triển» để nối Page bằng token.",
        )
    state = create_state(db, shop, "facebook")
    if not config.is_live():
        url = "/v1/shop/facebook/oauth/callback?" + urlencode({"code": MOCK_CODE, "state": state})
        return {"authorize_url": url, "state": state, "mode": "mock"}
    url = f"https://www.facebook.com/{config.graph_version()}/dialog/oauth?" + urlencode({
        "client_id": config.fb_app_id(),
        "redirect_uri": config.fb_oauth_redirect_uri(),
        "state": state,
        "scope": ",".join(PERMISSIONS),
        "response_type": "code",
        # Facebook reuses the Pages ticked last time. Ask it to show the Page choice and declined permissions again.
        "auth_type": "rerequest",
        "enable_profile_selector": "true",
    })
    return {"authorize_url": url, "state": state, "mode": "live"}


def finish_login(db: Session, state: str, code: str) -> str:
    from ...channels.store import ChannelStoreError

    try:
        shop_id, _verifier = consume_state(db, state, "facebook")
    except ChannelStoreError as e:
        raise FacebookOAuthError(e.code if e.code in REASON_CODES else "bad_state", str(e)) from e
    shop = db.get(Shop, shop_id)
    if shop is None:
        raise FacebookOAuthError("bad_state", "Shop không tồn tại")
    if not code:
        raise FacebookOAuthError("missing_code", "Facebook không trả mã đăng nhập")
    pages = _pages_for_code(code)
    if not pages:
        raise FacebookOAuthError("no_pages", "Tài khoản Facebook này chưa quản lý Page nào")
    pick = secrets.token_urlsafe(24)
    db.add(ShopFacebookOAuthPending(
        pick_token=pick,
        shop_id=shop.id,
        pages_enc=security.encrypt(json.dumps(pages, ensure_ascii=False)),
        expires_at=_now() + PENDING_TTL,
    ))
    db.commit()
    return pick


def list_pending_pages(db: Session, shop: Shop, pick_token: str) -> list[dict[str, str]]:
    row = _pending(db, shop, pick_token)
    listed = _pages(row)
    known = {page.page_id: page for page in db.query(ShopPage).filter(
        ShopPage.page_id.in_([page["page_id"] for page in listed]))}
    return [{"page_id": page["page_id"], "name": page["name"], "state": _state(shop, known.get(page["page_id"]))}
            for page in listed]


def _state(shop: Shop, page: ShopPage | None) -> str:
    """What the picker shows: new, connected, reconnect (token expired or revoked) or taken by another shop."""
    if page is None:
        return "new"
    if page.shop_id != shop.id:
        return "taken"
    if page.status == "connected":
        return "connected"
    return "new" if page.status == "disabled" else "reconnect"


def connect_pending_page(db: Session, shop: Shop, pick_token: str, page_id: str, graph: Any):
    from . import pages as pages_service

    row = _pending(db, shop, pick_token)
    listed = _pages(row)
    chosen = next((page for page in listed if page["page_id"] == page_id.strip()), None)
    if chosen is None:
        raise FacebookOAuthError("unknown_page", "Page này không nằm trong danh sách vừa đăng nhập")
    page = pages_service.connect_page(db, shop, graph, chosen["page_id"], chosen["access_token"], name=chosen["name"])
    # The other Pages stay available until the list expires, so one login can connect several.
    rest = [item for item in listed if item["page_id"] != chosen["page_id"]]
    row.pages_enc = security.encrypt(json.dumps(rest, ensure_ascii=False)) if rest else ""
    row.used_at = None if rest else _now()
    db.commit()
    return page


def _pending(db: Session, shop: Shop, pick_token: str) -> ShopFacebookOAuthPending:
    row = db.query(ShopFacebookOAuthPending).filter(ShopFacebookOAuthPending.pick_token == pick_token).first()
    if row is None or row.shop_id != shop.id or row.used_at is not None:
        raise FacebookOAuthError("bad_state", "Phiên chọn Page đã xong hoặc không hợp lệ. Bấm Kết nối bằng Facebook để thêm Page")
    expires = aware(row.expires_at)
    if expires is None or expires < _now():
        raise FacebookOAuthError("state_expired", "Phiên chọn Page đã hết hạn, vui lòng kết nối lại")
    return row


def _pages(row: ShopFacebookOAuthPending) -> list[dict[str, str]]:
    try:
        data = json.loads(security.decrypt(row.pages_enc) or "[]")
    except Exception as e:  # noqa: BLE001
        raise FacebookOAuthError("bad_state", "Không đọc được danh sách Page") from e
    return [page for page in data if isinstance(page, dict) and page.get("page_id") and page.get("access_token")]


def _pages_for_code(code: str) -> list[dict[str, str]]:
    if not config.is_live():
        if code != MOCK_CODE:
            raise FacebookOAuthError("oauth_failed", "Mã đăng nhập thử không hợp lệ")
        return [
            {"page_id": "111111111111111", "name": "Page Cửa hàng Một", "access_token": "mock-page-token-1111"},
            {"page_id": "222222222222222", "name": "Page Cửa hàng Hai", "access_token": "mock-page-token-2222"},
        ]
    short = _token_request({
        "client_id": config.fb_app_id(),
        "client_secret": config.fb_app_secret(),
        "redirect_uri": config.fb_oauth_redirect_uri(),
        "code": code,
    }, stage="token_exchange")
    long_lived = _token_request({
        "grant_type": "fb_exchange_token",
        "client_id": config.fb_app_id(),
        "client_secret": config.fb_app_secret(),
        "fb_exchange_token": short,
    }, stage="token_exchange")
    pages, bare = _list_managed_pages(long_lived)
    target_ids = _granular_page_ids(long_lived)
    known = {page["page_id"] for page in pages}
    missing_targets = [tid for tid in target_ids if tid not in known]
    recovered = 0
    for page_id in missing_targets:
        page = _page_from_user_token(long_lived, page_id)
        if page is None:
            continue
        pages.append(page)
        recovered += 1
    logger.warning(
        "facebook oauth pages accounts=%s bare_no_token=%s granular_targets=%s recovered_from_targets=%s",
        len(known),
        bare,
        len(target_ids),
        recovered,
    )
    if pages:
        return pages
    if bare or missing_targets:
        raise FacebookOAuthError(
            "no_page_tokens",
            "Facebook trả Page nhưng không có quyền lấy Page token. Hãy chọn đủ quyền Page rồi thử lại.",
        )
    raise FacebookOAuthError("no_pages", "Tài khoản Facebook này chưa quản lý Page nào")


def _list_managed_pages(user_token: str) -> tuple[list[dict[str, str]], int]:
    """Return (pages_with_token, count_of_pages_without_token). Follows /me/accounts pagination."""
    pages: list[dict[str, str]] = []
    bare = 0
    path = "me/accounts"
    query: dict[str, str] = {"fields": "id,name,access_token", "limit": "100"}
    seen_cursors: set[str] = set()
    while path:
        payload = _graph_get(path, user_token, query, stage="list_pages")
        for item in payload.get("data") or []:
            if not isinstance(item, dict):
                continue
            page_id = str(item.get("id") or "").strip()
            token = str(item.get("access_token") or "").strip()
            if not page_id:
                continue
            if token:
                pages.append({
                    "page_id": page_id,
                    "name": str(item.get("name") or page_id),
                    "access_token": token,
                })
            else:
                bare += 1
        next_url = str((payload.get("paging") or {}).get("next") or "").strip()
        if not next_url:
            break
        parsed = urlparse(next_url)
        q = {k: v[-1] for k, v in parse_qs(parsed.query).items()}
        cursor = q.get("after") or q.get("until") or next_url
        if cursor in seen_cursors:
            break
        seen_cursors.add(cursor)
        # Keep relative path; next URLs from Graph already include versioned host.
        path = parsed.path.lstrip("/")
        if path.startswith(f"{config.graph_version()}/"):
            path = path[len(config.graph_version()) + 1 :]
        query = {k: v for k, v in q.items() if k not in {"access_token"}}
    return pages, bare


def _granular_page_ids(user_token: str) -> list[str]:
    """Page IDs the user picked in Facebook Login (`debug_token` → `granular_scopes.target_ids`).

    Business-portfolio Pages often appear here even when `/me/accounts` is empty.
    """
    app_id, app_secret = config.fb_app_id(), config.fb_app_secret()
    if not app_id or not app_secret:
        return []
    try:
        payload = _graph_get(
            "debug_token",
            "",
            {"input_token": user_token, "access_token": f"{app_id}|{app_secret}"},
            stage="debug_token",
        )
    except FacebookOAuthError:
        return []
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    found: list[str] = []
    seen: set[str] = set()
    for entry in data.get("granular_scopes") or []:
        if not isinstance(entry, dict):
            continue
        for raw in entry.get("target_ids") or []:
            page_id = str(raw or "").strip()
            if page_id.isdigit() and page_id not in seen:
                seen.add(page_id)
                found.append(page_id)
    return found


def _page_from_user_token(user_token: str, page_id: str) -> dict[str, str] | None:
    """Fetch one Page (id, name, access_token) with the user token when /me/accounts omitted it."""
    try:
        payload = _graph_get(page_id, user_token, {"fields": "id,name,access_token"}, stage="page_token")
    except FacebookOAuthError:
        return None
    token = str(payload.get("access_token") or "").strip()
    pid = str(payload.get("id") or page_id).strip()
    if not pid or not token:
        return None
    return {"page_id": pid, "name": str(payload.get("name") or pid), "access_token": token}


def _token_request(query: dict[str, str], *, stage: str) -> str:
    payload = _graph_get("oauth/access_token", "", query, stage=stage)
    token = str(payload.get("access_token") or "").strip()
    if not token:
        raise FacebookOAuthError("token_exchange_failed", "Facebook không trả access token")
    return token


def _graph_get(path: str, token: str, query: dict[str, str], *, stage: str) -> dict[str, Any]:
    url = f"https://graph.facebook.com/{config.graph_version()}/{path}?{urlencode(query)}"
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        return urllib_transport("GET", url, None, headers)
    except HttpError as e:
        info = log_graph_failure(f"oauth.{stage}", e, extra={"path": path.split("?")[0]})
        reason = "token_exchange_failed" if stage == "token_exchange" else "oauth_failed"
        # Prefer a stable user-facing message; never echo the Graph body (may include URLs).
        if info.get("code") == 100 and "redirect_uri" in (info.get("message") or "").lower():
            msg = "Redirect URI không khớp cấu hình Facebook App. Liên hệ hỗ trợ Nana."
        elif info.get("code") == 190:
            msg = "Mã đăng nhập Facebook đã hết hạn hoặc không hợp lệ. Bấm Kết nối bằng Facebook để thử lại."
        else:
            msg = "Không hoàn tất được đăng nhập Facebook. Bấm Kết nối bằng Facebook để thử lại."
        raise FacebookOAuthError(reason, msg) from e
    except Exception as e:  # noqa: BLE001
        log_graph_failure(f"oauth.{stage}", e, extra={"path": path.split("?")[0]})
        reason = "token_exchange_failed" if stage == "token_exchange" else "oauth_failed"
        raise FacebookOAuthError(reason, "Không gọi được Facebook. Thử lại sau.") from e
