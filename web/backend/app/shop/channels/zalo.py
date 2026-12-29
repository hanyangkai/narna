"""Zalo Official Account adapter (Zalo OA Open API v3.0, OAuth v4 with PKCE).

Business use only: the Zalo OA of the shop, authorized by its admin through OAuth. There is NO
personal-Zalo automation anywhere in Nana (no user-account login, no QR/cookie/unofficial clients).

Facts and doc links: docs/CHANNELS-RD.md.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
import string
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping
from urllib.parse import quote, urlencode

from sqlalchemy.orm import Session, object_session

from .. import config, security
from ..http import Transport, urllib_transport
from ..models import ShopChannelAccount
from .base import (
    ChannelAccountRef, ChannelAdapter, ChannelCapabilities, ChannelError, EnvVar, InboundEvent, Unsupported,
    WebhookAuthError,
)
from .registry import register
from .store import ChannelStoreError, consume_state, create_state, find_account, load_meta, ref_from_row, upsert_account
from .transport import FormTransport, urllib_form_transport
from .windows import ZALO_FREE_WINDOW_H

logger = logging.getLogger("nana-shop")

OAUTH_PERMISSION_URL = "https://oauth.zaloapp.com/v4/oa/permission"
OAUTH_TOKEN_URL = "https://oauth.zaloapp.com/v4/oa/access_token"
OPENAPI = "https://openapi.zalo.me/v3.0/oa"
ZNS_URL = "https://business.openapi.zalo.me/message/template"
TEXT_LIMIT = 2000  # characters per consulting (CS) text message
TOKEN_ERROR_CODES = {-216, -220, -124}  # invalid / expired / (ZNS) invalid access token
REFRESH_MARGIN = timedelta(hours=1)  # access tokens live 25h
USER_EVENTS_WITH_ATTACHMENT = {
    "user_send_image", "user_send_link", "user_send_audio", "user_send_video", "user_send_sticker",
    "user_send_location", "user_send_business_card", "user_send_file",
}


class ZaloApiError(ChannelError):
    """Zalo answers HTTP 200 with `error != 0` for business errors."""

    def __init__(self, zalo_code: int, message: str):
        super().__init__(f"Zalo error {zalo_code}: {message}", code=f"zalo_{zalo_code}")
        self.zalo_code = zalo_code


# --------------------------------------------------------------------------- PKCE
def new_code_verifier() -> str:
    """43 chars with upper, lower and digits (Zalo requirement)."""
    alpha = string.ascii_letters + string.digits
    while True:
        v = "".join(secrets.choice(alpha) for _ in range(43))
        if any(c.islower() for c in v) and any(c.isupper() for c in v) and any(c.isdigit() for c in v):
            return v


def code_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


# --------------------------------------------------------------------------- clients
class ZaloClient(ABC):
    @abstractmethod
    def exchange_code(self, code: str, verifier: str) -> dict[str, Any]: ...

    @abstractmethod
    def refresh(self, refresh_token: str) -> dict[str, Any]: ...

    @abstractmethod
    def send_cs_text(self, token: str, user_id: str, text: str) -> dict[str, Any]: ...

    @abstractmethod
    def user_detail(self, token: str, user_id: str) -> dict[str, Any]: ...

    @abstractmethod
    def send_zns(self, token: str, phone: str, template_id: str, template_data: dict[str, str],
                 tracking_id: str, mode: str) -> dict[str, Any]: ...

    def oa_name(self, token: str) -> str:
        """Name of the Official Account behind the token; blank when Zalo does not say."""
        return ""

    def list_recent_chats(self, token: str, offset: int = 0, count: int = 10) -> list[dict[str, Any]]:
        return []

    def list_conversation(self, token: str, user_id: str, offset: int = 0, count: int = 10) -> list[dict[str, Any]]:
        return []


class MockZaloClient(ZaloClient):
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail_next: str | None = None
        self.fail_with_code: int | None = None
        self.recent_chats: list[dict[str, Any]] = []
        self.conversations: dict[str, list[dict[str, Any]]] = {}
        self._seq = 0

    def _rec(self, op: str, **kw: Any) -> None:
        if self.fail_next == op:
            self.fail_next = None
            if self.fail_with_code is not None:
                code, self.fail_with_code = self.fail_with_code, None
                raise ZaloApiError(code, f"mock zalo failure for {op}")
            raise ChannelError(f"mock failure for {op}")
        self.calls.append({"op": op, **kw})

    def of(self, op: str) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["op"] == op]

    def _next(self) -> int:
        self._seq += 1
        return self._seq

    def exchange_code(self, code, verifier):
        self._rec("exchange_code", code=code, verifier=verifier)
        return {"access_token": f"mock_zalo_access_{self._next()}", "refresh_token": f"mock_zalo_refresh_{self._next()}",
                "expires_in": "90000"}

    def refresh(self, refresh_token):
        self._rec("refresh", refresh_token=refresh_token)
        return {"access_token": f"mock_zalo_access_{self._next()}", "refresh_token": f"mock_zalo_refresh_{self._next()}",
                "expires_in": "90000"}

    def send_cs_text(self, token, user_id, text):
        self._rec("send_cs_text", user_id=user_id, text=text, token=token)
        return {"message_id": f"zmsg_{self._next()}", "user_id": user_id}

    def user_detail(self, token, user_id):
        self._rec("user_detail", user_id=user_id)
        return {"user_id": user_id, "display_name": f"Khách Zalo {user_id[-4:]}", "user_is_follower": True}

    def send_zns(self, token, phone, template_id, template_data, tracking_id, mode):
        self._rec("send_zns", phone=phone, template_id=template_id, template_data=template_data,
                  tracking_id=tracking_id, mode=mode)
        return {"msg_id": f"zns_{self._next()}", "sent_time": "0"}

    def list_recent_chats(self, token, offset=0, count=10):
        self._rec("list_recent_chats", offset=offset, count=count)
        return list(self.recent_chats)

    def list_conversation(self, token, user_id, offset=0, count=10):
        self._rec("list_conversation", user_id=user_id, offset=offset, count=count)
        return list(self.conversations.get(str(user_id)) or [])


class LiveZaloClient(ZaloClient):
    def __init__(self, transport: Transport | None = None, form: FormTransport | None = None) -> None:
        self._t = transport or urllib_transport
        self._f = form or urllib_form_transport

    @staticmethod
    def _check(out: dict[str, Any]) -> dict[str, Any]:
        err = out.get("error")
        if err not in (None, 0, "0"):
            raise ZaloApiError(int(err), str(out.get("message") or out.get("error_description") or "error"))
        return out

    def _oauth(self, fields: dict[str, Any]) -> dict[str, Any]:
        try:
            out = self._f("POST", OAUTH_TOKEN_URL, {**fields, "app_id": config.zalo_app_id()},
                          {"secret_key": config.zalo_app_secret()})
        except Exception as e:  # noqa: BLE001
            raise ChannelError(f"Zalo OAuth: {e}") from e
        if out.get("error") not in (None, 0, "0") or not out.get("access_token"):
            raise ChannelError(f"Zalo OAuth từ chối: {out.get('error_name') or out.get('error_description') or out}",
                               code="oauth_rejected")
        return out

    def exchange_code(self, code, verifier):
        return self._oauth({"code": code, "grant_type": "authorization_code", "code_verifier": verifier})

    def refresh(self, refresh_token):
        return self._oauth({"refresh_token": refresh_token, "grant_type": "refresh_token"})

    def _call(self, method: str, url: str, token: str, payload: dict | None = None) -> dict[str, Any]:
        try:
            out = self._t(method, url, payload, {"access_token": token})
        except Exception as e:  # noqa: BLE001
            raise ChannelError(str(e)) from e
        return self._check(out)

    def send_cs_text(self, token, user_id, text):
        out = self._call("POST", f"{OPENAPI}/message/cs", token,
                         {"recipient": {"user_id": user_id}, "message": {"text": text[:TEXT_LIMIT]}})
        return out.get("data") or {}

    def user_detail(self, token, user_id):
        q = quote(json.dumps({"user_id": user_id}, separators=(",", ":")))
        return (self._call("GET", f"{OPENAPI}/user/detail?data={q}", token).get("data")) or {}

    def send_zns(self, token, phone, template_id, template_data, tracking_id, mode):
        body: dict[str, Any] = {"phone": phone, "template_id": template_id, "template_data": template_data,
                                "tracking_id": tracking_id}
        if mode == "development":
            body["mode"] = "development"
        return self._call("POST", ZNS_URL, token, body).get("data") or {}

    def oa_name(self, token):
        data = self._call("GET", "https://openapi.zalo.me/v2.0/oa/getoa", token).get("data")
        return str((data or {}).get("name") or "").strip()

    def list_recent_chats(self, token, offset=0, count=10):
        # Official OA history API. Each request returns at most 10 messages.
        q = quote(json.dumps({"offset": int(offset), "count": min(int(count), 10)}, separators=(",", ":")))
        data = self._call("GET", f"https://openapi.zalo.me/v2.0/oa/listrecentchat?data={q}", token).get("data")
        return list(data or [])

    def list_conversation(self, token, user_id, offset=0, count=10):
        q = quote(json.dumps({"user_id": user_id, "offset": int(offset), "count": min(int(count), 10)},
                             separators=(",", ":")))
        data = self._call("GET", f"https://openapi.zalo.me/v2.0/oa/conversation?data={q}", token).get("data")
        return list(data or [])


_client: ZaloClient | None = None


def get_zalo_client() -> ZaloClient:
    global _client
    if _client is None:
        _client = LiveZaloClient() if config.is_live() else MockZaloClient()
    return _client


def set_zalo_client(c: ZaloClient | None) -> None:
    global _client
    _client = c


# --------------------------------------------------------------------------- tokens
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _expiry(out: dict[str, Any]) -> datetime:
    try:
        secs = int(out.get("expires_in") or 90000)
    except (TypeError, ValueError):
        secs = 90000
    return _now() + timedelta(seconds=secs)


def refresh_account_token(db: Session, row: ShopChannelAccount) -> str:
    """Rotate the OA token pair. Zalo refresh tokens are single-use, so the new pair is committed at once."""
    refresh = security.decrypt(row.refresh_token_enc)
    if not refresh:
        row.status, row.last_error = "needs_reauth", "Thiếu refresh token — cần kết nối lại Zalo OA"
        db.commit()
        raise ChannelError(row.last_error, code="needs_reauth")
    try:
        out = get_zalo_client().refresh(refresh)
    except ChannelError as e:
        db.rollback()
        db.refresh(row)
        # another worker may have rotated it just now (single-use refresh token): accept its result
        if security.decrypt(row.refresh_token_enc) != refresh:
            return security.decrypt(row.token_enc)
        row.status, row.last_error = "needs_reauth", str(e)[:250]
        db.commit()
        raise
    row.token_enc = security.encrypt(out["access_token"])
    row.token_last4 = str(out["access_token"])[-4:]
    if out.get("refresh_token"):
        row.refresh_token_enc = security.encrypt(out["refresh_token"])
        row.refresh_expires_at = _now() + timedelta(days=90)
    row.token_expires_at = _expiry(out)
    row.status, row.last_error = "connected", ""
    db.commit()
    return str(out["access_token"])


def fresh_token(db: Session, row: ShopChannelAccount) -> str:
    exp = row.token_expires_at
    if exp is not None:
        exp = exp if exp.tzinfo else exp.replace(tzinfo=timezone.utc)
        if exp - _now() <= REFRESH_MARGIN:
            return refresh_account_token(db, row)
    return security.decrypt(row.token_enc)


def with_token(db: Session, row: ShopChannelAccount, fn: Any) -> Any:
    """Run `fn(access_token)`; on an expired/invalid token rotate once and retry."""
    token = fresh_token(db, row)
    try:
        return fn(token)
    except ZaloApiError as e:
        if e.zalo_code not in TOKEN_ERROR_CODES:
            raise
        return fn(refresh_account_token(db, row))


def _chunks(text: str, limit: int = TEXT_LIMIT) -> list[str]:
    text = text.strip()
    out: list[str] = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        cut = cut if cut > limit // 2 else limit
        out.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        out.append(text)
    return out


# --------------------------------------------------------------------------- adapter
class ZaloAdapter(ChannelAdapter):
    key = "zalo"
    title = "Zalo OA"
    description = "Trả lời tin nhắn khách nhắn tới Zalo Official Account của shop; thông báo đơn qua ZNS (trả phí, tùy chọn)."
    conversation_channel = "zalo"
    id_prefix = "zalo:"
    connect_mode = "oauth"
    capabilities = ChannelCapabilities(
        inbound_messages=True, reply_messages=True, inbound_comments=False, reply_comments=False,
        private_reply=False, publish_post=False, insights=False, message_window_hours=ZALO_FREE_WINDOW_H,
        human_agent_window_hours=24 * 7, max_text_chars=TEXT_LIMIT, paid_addons=("zns_order_notification",),
    )
    unsupported = (
        Unsupported("personal_zalo", "Nana KHÔNG tự động hóa Zalo cá nhân: chỉ Zalo Official Account qua API chính thức."),
        Unsupported("send_without_interaction", "OA chỉ nhắn được cho người đã tương tác (nhắn tin, quan tâm, bấm menu...); tin tư vấn cần tương tác trong 7 ngày."),
        Unsupported("comments", "Zalo OA không có bình luận bài viết qua API để tự động trả lời."),
    )
    permissions = (
        "Quyền gửi tin và thông báo qua OA", "Quyền quản lý tin nhắn người dùng", "Quyền quản lý thông tin người dùng",
        "Quyền nhận sự kiện quản lý tin nhắn", "Quyền nhận sự kiện quản lý người dùng",
        "Quyền gửi tin qua số điện thoại (ZNS, tùy chọn)",
    )
    webhook_fields = ("user_send_text", "user_send_image", "user_send_link", "user_send_audio", "user_send_video",
                      "user_send_sticker", "user_send_location", "user_send_business_card", "user_send_file",
                      "follow", "unfollow")
    webhook_path = "/v1/shop/channels/zalo/webhook"
    env_vars = (
        EnvVar("NANA_ZALO_APP_ID", "Zalo App ID (Zalo for Developers)"),
        EnvVar("NANA_ZALO_APP_SECRET", "Khóa bí mật của ứng dụng Zalo (dùng đổi/refresh token)", secret=True),
        EnvVar("NANA_ZALO_OA_SECRET_KEY", "OA Secret Key (mục Webhook) — ký mọi sự kiện webhook", secret=True),
        EnvVar("NANA_ZALO_REDIRECT_URI", "Callback OAuth (mặc định {NANA_SHOP_API_URL}/v1/shop/channels/zalo/oauth/callback)", required_live=False),
        EnvVar("NANA_ZALO_PAID_CS_ENABLED", "Đặt 1 để cho chủ shop trả lời trong 48h–7 ngày (Zalo tính phí)", required_live=False),
        EnvVar("NANA_ZALO_ZNS_ENABLED", "Đặt 1 để bật tiện ích ZNS thông báo đơn (trả phí theo tin)", required_live=False),
        EnvVar("NANA_ZALO_ZNS_MODE", "development (mặc định, chỉ gửi tới quản trị viên) hoặc production", required_live=False),
    )
    review_requirements = (
        "Tạo ứng dụng trên Zalo for Developers, kích hoạt ứng dụng và đăng ký Official Account API",
        "OA cần được xác thực (-221) và có gói dịch vụ phù hợp (-224) cho một số tính năng",
        "Xác minh tên miền webhook trên Zalo for Developers (thẻ meta/file xác minh)",
        "ZNS: đăng ký và được duyệt template (Zalo cấp template_id); thử bằng mode development trước",
    )
    connect_steps = (
        "Tạo ứng dụng tại developers.zalo.me, bật «Official Account API», khai Callback URL OAuth bên dưới.",
        "Mục Webhook: đặt Webhook URL bên dưới, tick các sự kiện tin nhắn/quan tâm, copy «OA Secret Key» vào máy chủ Nana.",
        "Bấm «Kết nối Zalo OA»: admin của OA đăng nhập Zalo và chọn «Cho phép» (OAuth v4 + PKCE).",
        "Nana tự gia hạn access token (25 giờ) bằng refresh token (3 tháng, dùng một lần).",
    )

    def check_webhook(self, headers: Mapping[str, str], body: bytes) -> None:
        secret, app_id = config.zalo_oa_secret(), config.zalo_app_id()
        # Zalo saves a Webhook URL only after a test POST gets 200, and that test can arrive before the OA Secret Key
        # is on the server or without a signature. Answer those with 200 but drop the event (status 200 = ack only).
        if not secret or not app_id:
            raise WebhookAuthError(200, "NANA_ZALO_APP_ID / NANA_ZALO_OA_SECRET_KEY not configured; event dropped")
        sig = next((v for k, v in headers.items() if k.lower() == "x-zevent-signature"), "")
        if not sig:
            raise WebhookAuthError(200, "unsigned request acknowledged; event dropped")
        try:
            event = json.loads(body)
            timestamp = str(event.get("timestamp") or "")
            event_app = str(event.get("app_id") or "")
        except (json.JSONDecodeError, AttributeError):
            raise WebhookAuthError(400, "invalid JSON") from None
        # mac = sha256(app_id + raw JSON body + timestamp + OA secret key): raw bytes, never re-serialized
        expected = "mac=" + hashlib.sha256(app_id.encode() + body + timestamp.encode() + secret.encode()).hexdigest()
        if not security.safe_equals(expected, sig.strip().lower()) or event_app != app_id:
            raise WebhookAuthError(403, "invalid signature")

    def parse_inbound(self, payload: Any) -> list[InboundEvent]:
        if not isinstance(payload, dict):
            return []
        name = str(payload.get("event_name") or "")
        ts = payload.get("timestamp")
        ts_i = int(ts) if str(ts or "").isdigit() else None
        if name in ("follow", "unfollow"):
            return [InboundEvent(name, str(payload.get("oa_id") or ""), str((payload.get("follower") or {}).get("id") or ""),
                                 timestamp=ts_i, raw=payload)]
        if not name.startswith("user_send_"):
            return [InboundEvent("ignored", str((payload.get("recipient") or {}).get("id") or payload.get("oa_id") or ""),
                                 reason=f"event:{name or 'unknown'}", raw=payload)]
        msg = payload.get("message") or {}
        return [InboundEvent(
            "message", str((payload.get("recipient") or {}).get("id") or ""), str((payload.get("sender") or {}).get("id") or ""),
            text=str(msg.get("text") or "") if name in ("user_send_text", "user_send_link") else "",
            message_id=msg.get("msg_id"), timestamp=ts_i,
            has_attachment=name in USER_EVENTS_WITH_ATTACHMENT and not (name == "user_send_link" and msg.get("text")),
            raw=payload)]

    def resolve_account(self, db: Session, event: InboundEvent) -> ChannelAccountRef | None:
        row = find_account(db, "zalo", event.account_id)
        return ref_from_row(row) if row is not None and row.status == "connected" else None

    def accounts(self, db: Session, shop_id: int) -> list[ChannelAccountRef]:
        rows = db.query(ShopChannelAccount).filter(
            ShopChannelAccount.shop_id == shop_id, ShopChannelAccount.channel == "zalo",
            ShopChannelAccount.status == "connected").order_by(ShopChannelAccount.id).all()
        return [ref_from_row(r) for r in rows]

    def _call_with_token(self, ref: ChannelAccountRef, fn: Any) -> Any:
        row = ref.account
        db = object_session(row) if row is not None else None
        if row is None or db is None:
            return fn(ref.token)
        return with_token(db, row, fn)

    def send_text(self, ref: ChannelAccountRef, recipient_id: str, text: str, tag: str | None = None) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for chunk in _chunks(text):
            out = self._call_with_token(ref, lambda tok, c=chunk: get_zalo_client().send_cs_text(tok, recipient_id, c))
        return out

    def sender_name(self, ref: ChannelAccountRef, sender_id: str) -> str:
        try:
            d = self._call_with_token(ref, lambda tok: get_zalo_client().user_detail(tok, sender_id))
            return str(d.get("display_name") or "")
        except ChannelError:
            return ""


register(ZaloAdapter())


# --------------------------------------------------------------------------- OAuth flow
def start_oauth(db: Session, shop: Any) -> dict[str, str]:
    if config.is_live() and not config.zalo_app_id():
        config.report_missing("zalo", ["NANA_ZALO_APP_ID"])
        raise ChannelStoreError("not_configured", config.CHANNEL_SOON)
    verifier = new_code_verifier()
    state = create_state(db, shop, "zalo", verifier)
    app_id = config.zalo_app_id() or "mock-app"
    url = OAUTH_PERMISSION_URL + "?" + urlencode({
        "app_id": app_id, "redirect_uri": config.zalo_redirect_uri(), "code_challenge": code_challenge(verifier),
        "state": state})
    return {"authorize_url": url, "state": state}


def complete_oauth(db: Session, state: str, code: str, oa_id: str) -> ShopChannelAccount:
    from ..models import Shop

    shop_id, verifier = consume_state(db, state, "zalo")
    shop = db.get(Shop, shop_id)
    if shop is None:
        raise ChannelStoreError("bad_state", "Shop không tồn tại")
    if not code or not oa_id:
        raise ChannelStoreError("bad_request", "Thiếu code hoặc oa_id từ Zalo")
    try:
        out = get_zalo_client().exchange_code(code, verifier)
    except ChannelError as e:
        raise ChannelStoreError("oauth_failed", f"Không đổi được mã ủy quyền Zalo: {e}") from e
    try:
        name = get_zalo_client().oa_name(out["access_token"])
    except Exception as e:  # noqa: BLE001 - the name is a label, connecting must not fail on it
        logger.warning("could not read the Zalo OA name: %s", e)
        name = ""
    return upsert_account(
        db, shop, "zalo", oa_id, name=(name or f"Zalo OA {oa_id}")[:255], token=out["access_token"],
        refresh_token=out.get("refresh_token", ""), expires_at=_expiry(out),
        refresh_expires_at=_now() + timedelta(days=90))


def zns_settings(row: ShopChannelAccount) -> dict[str, Any]:
    return dict(load_meta(row).get("zns") or {})
