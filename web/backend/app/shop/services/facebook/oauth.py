"""Facebook Login for connecting a shop Page.

The owner is sent to Meta, the returned code becomes a long-lived user token,
and /me/accounts lists Pages. The chosen Page token is stored through
``connect_page``, the same path as the developer paste form.
"""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from ... import config, security
from ...channels.facebook import FacebookAdapter
from ...channels.store import consume_state, create_state
from ...http import urllib_transport
from ...models import Shop, ShopFacebookOAuthPending
from ...plans import aware

PENDING_TTL = timedelta(minutes=15)
MOCK_CODE = "mock-facebook-code"
PERMISSIONS = FacebookAdapter.permissions


class FacebookOAuthError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _now() -> datetime:
    return datetime.now(timezone.utc)


def start_login(db: Session, shop: Shop) -> dict[str, str]:
    if config.is_live() and (not config.fb_app_id() or not config.fb_app_secret()):
        raise FacebookOAuthError("not_configured", "Đăng nhập bằng Facebook chưa mở trên máy chủ này. Tạm thời dùng mục «Cho nhà phát triển» để nối Page bằng token.")
    state = create_state(db, shop, "facebook")
    if not config.is_live():
        url = "/v1/shop/facebook/oauth/callback?" + urlencode({"code": MOCK_CODE, "state": state})
        return {"authorize_url": url, "state": state, "mode": "mock"}
    query = {
        "client_id": config.fb_app_id(),
        "redirect_uri": config.fb_oauth_redirect_uri(),
        "state": state,
        "response_type": "code",
    }
    # Facebook Login for Business reads the permissions from a configuration made in the Meta app, not from scope.
    # The configuration must issue a user access token: finish_login lists Pages with /me/accounts.
    if config.fb_login_config_id():
        query["config_id"] = config.fb_login_config_id()
    else:
        query["scope"] = ",".join(PERMISSIONS)
    url = f"https://www.facebook.com/{config.graph_version()}/dialog/oauth?" + urlencode(query)
    return {"authorize_url": url, "state": state, "mode": "live"}


def finish_login(db: Session, state: str, code: str) -> str:
    shop_id, _verifier = consume_state(db, state, "facebook")
    shop = db.get(Shop, shop_id)
    if shop is None:
        raise FacebookOAuthError("bad_state", "Shop không tồn tại")
    if not code:
        raise FacebookOAuthError("oauth_failed", "Facebook không trả mã đăng nhập")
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
    return [{"page_id": page["page_id"], "name": page["name"]} for page in _pages(row)]


def connect_pending_page(db: Session, shop: Shop, pick_token: str, page_id: str, graph: Any):
    from . import pages as pages_service

    row = _pending(db, shop, pick_token)
    chosen = next((page for page in _pages(row) if page["page_id"] == page_id.strip()), None)
    if chosen is None:
        raise FacebookOAuthError("unknown_page", "Page này không nằm trong danh sách vừa đăng nhập")
    page = pages_service.connect_page(db, shop, graph, chosen["page_id"], chosen["access_token"], name=chosen["name"])
    row.used_at = _now()
    row.pages_enc = ""
    db.commit()
    return page


def _pending(db: Session, shop: Shop, pick_token: str) -> ShopFacebookOAuthPending:
    row = db.query(ShopFacebookOAuthPending).filter(ShopFacebookOAuthPending.pick_token == pick_token).first()
    if row is None or row.shop_id != shop.id or row.used_at is not None:
        raise FacebookOAuthError("bad_state", "Phiên chọn Page không hợp lệ hoặc đã được dùng")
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
    })
    long_lived = _token_request({
        "grant_type": "fb_exchange_token",
        "client_id": config.fb_app_id(),
        "client_secret": config.fb_app_secret(),
        "fb_exchange_token": short,
    })
    payload = _graph_get("me/accounts", long_lived, {"fields": "id,name,access_token", "limit": "100"})
    pages = []
    for item in payload.get("data") or []:
        page_id = str(item.get("id") or "").strip()
        token = str(item.get("access_token") or "").strip()
        if page_id and token:
            pages.append({"page_id": page_id, "name": str(item.get("name") or page_id), "access_token": token})
    return pages


def _token_request(query: dict[str, str]) -> str:
    payload = _graph_get("oauth/access_token", "", query)
    token = str(payload.get("access_token") or "").strip()
    if not token:
        raise FacebookOAuthError("oauth_failed", "Facebook không trả access token")
    return token


def _graph_get(path: str, token: str, query: dict[str, str]) -> dict[str, Any]:
    url = f"https://graph.facebook.com/{config.graph_version()}/{path}?{urlencode(query)}"
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        return urllib_transport("GET", url, None, headers)
    except Exception as e:  # noqa: BLE001
        raise FacebookOAuthError("oauth_failed", f"Không gọi được Facebook: {e}") from e
