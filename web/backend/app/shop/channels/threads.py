"""Threads adapter (Threads API, host graph.threads.com).

Threads has NO direct messages in its API: the channel covers publishing, reading and answering replies
to the shop's own posts (webhook `replies` or polling), and basic insights. Facts: docs/CHANNELS-RD.md.
"""

from __future__ import annotations

import logging
import re
import time
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Mapping
from urllib.parse import urlencode

from sqlalchemy.orm import Session, object_session

from .. import config, security
from ..http import Transport, urllib_transport
from ..models import Shop, ShopChannelAccount
from .base import (
    ChannelAccountRef, ChannelAdapter, ChannelCapabilities, ChannelError, EnvVar, InboundEvent, PublishRequest,
    PublishResult, Unsupported,
)
from .facebook import check_meta_signature, meta_challenge
from .registry import register
from .store import ChannelStoreError, consume_state, create_state, find_account, load_meta, ref_from_row, upsert_account
from .transport import FormTransport, urllib_form_transport

logger = logging.getLogger("nana-shop")

AUTHORIZE_URL = "https://threads.com/oauth/authorize"
SCOPES = ("threads_basic", "threads_content_publish", "threads_read_replies", "threads_manage_replies",
          "threads_manage_insights")
POST_MAX = 500
POLL_ATTEMPTS = 3
POLL_SECONDS = 2.0
REFRESH_WITHIN = timedelta(days=10)
_sleep: Callable[[float], None] = time.sleep
INSIGHT_USER_METRICS = ("views", "likes", "replies", "reposts", "quotes", "followers_count")


def set_sleep(fn: Callable[[float], None] | None) -> None:
    global _sleep
    _sleep = fn or time.sleep


def _is_emoji(ch: str) -> bool:
    o = ord(ch)
    return o >= 0x1F000 or 0x2190 <= o <= 0x2BFF or o in (0x200D, 0xFE0F, 0x00A9, 0x00AE, 0x203C, 0x2049, 0x3030, 0x303D)


def threads_text_len(text: str) -> int:
    """Threads counts emoji as their UTF-8 byte length; other characters (incl. Vietnamese) count once."""
    return sum(len(ch.encode()) if _is_emoji(ch) else 1 for ch in text)


# --------------------------------------------------------------------------- clients
class ThreadsClient(ABC):
    @abstractmethod
    def exchange_code(self, code: str) -> dict[str, Any]: ...

    @abstractmethod
    def long_lived(self, token: str) -> dict[str, Any]: ...

    @abstractmethod
    def refresh(self, token: str) -> dict[str, Any]: ...

    @abstractmethod
    def profile(self, token: str) -> dict[str, Any]: ...

    @abstractmethod
    def create_container(self, token: str, user_id: str, params: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    def container_status(self, token: str, container_id: str) -> dict[str, Any]: ...

    @abstractmethod
    def publish(self, token: str, user_id: str, creation_id: str) -> dict[str, Any]: ...

    @abstractmethod
    def permalink(self, token: str, media_id: str) -> str: ...

    @abstractmethod
    def list_posts(self, token: str, user_id: str, limit: int) -> list[dict[str, Any]]: ...

    @abstractmethod
    def list_replies(self, token: str, media_id: str) -> list[dict[str, Any]]: ...

    @abstractmethod
    def user_insights(self, token: str, user_id: str, metrics: tuple[str, ...]) -> list[dict[str, Any]]: ...


class MockThreadsClient(ThreadsClient):
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail_next: str | None = None
        self.statuses: list[str] = []
        self.posts: list[dict[str, Any]] = []
        self.replies: dict[str, list[dict[str, Any]]] = {}
        self._seq = 0

    def _rec(self, op: str, **kw: Any) -> None:
        if self.fail_next == op:
            self.fail_next = None
            raise ChannelError(f"mock failure for {op}")
        self.calls.append({"op": op, **kw})

    def _id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}{self._seq}"

    def of(self, op: str) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["op"] == op]

    def exchange_code(self, code):
        self._rec("exchange_code", code=code)
        # `mock-<n>` (sent by the web UI in mock mode) gives each shop its own Threads user; anything else is user 1
        m = re.fullmatch(r"mock-(\d+)", code)
        self._user = 17841400000000000 + (int(m.group(1)) if m else 1)
        return {"access_token": "mock_threads_short", "user_id": self._user}

    def long_lived(self, token):
        self._rec("long_lived")
        return {"access_token": "mock_threads_long_lived", "expires_in": 5183944}

    def refresh(self, token):
        self._rec("refresh")
        return {"access_token": "mock_threads_long_lived_refreshed", "expires_in": 5183944}

    def profile(self, token):
        self._rec("profile")
        return {"id": str(getattr(self, "_user", 17841400000000001)), "username": "mock_shop"}

    def create_container(self, token, user_id, params):
        self._rec("create_container", user_id=user_id, params=params)
        return {"id": self._id("thc")}

    def container_status(self, token, container_id):
        self._rec("container_status", container_id=container_id)
        return {"status": self.statuses.pop(0) if self.statuses else "FINISHED"}

    def publish(self, token, user_id, creation_id):
        self._rec("publish", user_id=user_id, creation_id=creation_id)
        return {"id": self._id("thm")}

    def permalink(self, token, media_id):
        self._rec("permalink", media_id=media_id)
        return f"https://www.threads.com/@mock_shop/post/{media_id}"

    def list_posts(self, token, user_id, limit):
        self._rec("list_posts", user_id=user_id)
        return list(self.posts)[:limit]

    def list_replies(self, token, media_id):
        self._rec("list_replies", media_id=media_id)
        return list(self.replies.get(media_id, []))

    def user_insights(self, token, user_id, metrics):
        self._rec("user_insights", user_id=user_id, metrics=metrics)
        vals = {"views": 1200, "likes": 85, "replies": 12, "reposts": 4, "quotes": 1, "followers_count": 340}
        return [{"name": m, "total_value": {"value": vals.get(m, 0)}} for m in metrics]


class LiveThreadsClient(ThreadsClient):
    """Tokens go in the form body (POST) or query (GET) exactly as the Threads docs show."""

    def __init__(self, transport: Transport | None = None, form: FormTransport | None = None) -> None:
        self._t = transport or urllib_transport
        self._f = form or urllib_form_transport

    base = "https://graph.threads.com"

    def _get(self, path: str, token: str, query: dict[str, Any] | None = None) -> dict[str, Any]:
        q = {**(query or {}), "access_token": token}
        try:
            return self._t("GET", f"{self.base}/v1.0/{path.lstrip('/')}?{urlencode(q)}", None, {})
        except Exception as e:  # noqa: BLE001
            raise ChannelError(str(e)) from e

    def _post(self, path: str, token: str, fields: dict[str, Any]) -> dict[str, Any]:
        try:
            return self._f("POST", f"{self.base}/v1.0/{path.lstrip('/')}", {**fields, "access_token": token}, {})
        except Exception as e:  # noqa: BLE001
            raise ChannelError(str(e)) from e

    def exchange_code(self, code):
        try:
            return self._f("POST", f"{self.base}/oauth/access_token", {
                "client_id": config.threads_app_id(), "client_secret": config.threads_app_secret(),
                "grant_type": "authorization_code", "redirect_uri": config.threads_redirect_uri(), "code": code}, {})
        except Exception as e:  # noqa: BLE001
            raise ChannelError(f"Threads OAuth: {e}") from e

    def long_lived(self, token):
        q = urlencode({"grant_type": "th_exchange_token", "client_secret": config.threads_app_secret(), "access_token": token})
        try:
            return self._t("GET", f"{self.base}/access_token?{q}", None, {})
        except Exception as e:  # noqa: BLE001
            raise ChannelError(str(e)) from e

    def refresh(self, token):
        q = urlencode({"grant_type": "th_refresh_token", "access_token": token})
        try:
            return self._t("GET", f"{self.base}/refresh_access_token?{q}", None, {})
        except Exception as e:  # noqa: BLE001
            raise ChannelError(str(e)) from e

    def profile(self, token):
        return self._get("me", token, {"fields": "id,username"})

    def create_container(self, token, user_id, params):
        return self._post(f"{user_id}/threads", token, params)

    def container_status(self, token, container_id):
        return self._get(container_id, token, {"fields": "status,error_message"})

    def publish(self, token, user_id, creation_id):
        return self._post(f"{user_id}/threads_publish", token, {"creation_id": creation_id})

    def permalink(self, token, media_id):
        return str(self._get(media_id, token, {"fields": "permalink"}).get("permalink") or "")

    def list_posts(self, token, user_id, limit):
        out = self._get(f"{user_id}/threads", token, {"fields": "id,text,timestamp,permalink,has_replies", "limit": limit})
        return list(out.get("data") or [])

    def list_replies(self, token, media_id):
        out = self._get(f"{media_id}/replies", token, {
            "fields": "id,text,username,timestamp,permalink,replied_to,root_post,is_reply,has_replies,hide_status",
            "reverse": "false"})
        return list(out.get("data") or [])

    def user_insights(self, token, user_id, metrics):
        out = self._get(f"{user_id}/threads_insights", token, {"metric": ",".join(metrics)})
        return list(out.get("data") or [])


_client: ThreadsClient | None = None


def get_threads_client() -> ThreadsClient:
    global _client
    if _client is None:
        _client = LiveThreadsClient() if config.is_live() else MockThreadsClient()
    return _client


def set_threads_client(c: ThreadsClient | None) -> None:
    global _client
    _client = c


# --------------------------------------------------------------------------- tokens
def _now() -> datetime:
    return datetime.now(timezone.utc)


def refresh_account_token(db: Session, row: ShopChannelAccount) -> str:
    token = security.decrypt(row.token_enc)
    try:
        out = get_threads_client().refresh(token)
    except ChannelError as e:
        row.status, row.last_error = "needs_reauth", str(e)[:250]
        db.commit()
        raise
    row.token_enc = security.encrypt(out["access_token"])
    row.token_last4 = str(out["access_token"])[-4:]
    row.token_expires_at = _now() + timedelta(seconds=int(out.get("expires_in") or 5183944))
    row.status, row.last_error = "connected", ""
    db.commit()
    return str(out["access_token"])


def fresh_token(db: Session, row: ShopChannelAccount) -> str:
    exp = row.token_expires_at
    if exp is not None:
        exp = exp if exp.tzinfo else exp.replace(tzinfo=timezone.utc)
        if exp - _now() <= REFRESH_WITHIN:
            try:
                return refresh_account_token(db, row)
            except ChannelError:
                if exp > _now():  # refresh failed but the token is still valid: keep going
                    return security.decrypt(row.token_enc)
                raise
    return security.decrypt(row.token_enc)


# --------------------------------------------------------------------------- adapter
class ThreadsAdapter(ChannelAdapter):
    key = "threads"
    title = "Threads"
    description = "Đăng bài Threads, đọc và trả lời bình luận (replies) dưới bài của shop, xem thống kê cơ bản."
    conversation_channel = "threads"
    id_prefix = "threads:"
    connect_mode = "oauth"
    capabilities = ChannelCapabilities(
        inbound_messages=False, reply_messages=False, inbound_comments=True, reply_comments=True, private_reply=False,
        publish_post=True, publish_kinds=("post",), schedule_post=False, poll_replies=True, insights=True,
        max_text_chars=POST_MAX,
    )
    unsupported = (
        Unsupported("direct_messages", "Threads API không có tin nhắn trực tiếp (DM) — không thể nhận hay gửi inbox."),
        Unsupported("private_reply", "Không có private reply: mọi phản hồi trên Threads đều công khai."),
        Unsupported("schedule_post", "Threads API không có hẹn giờ đăng; Nana đăng ngay khi bạn bấm."),
        Unsupported("reply_to_others_posts", "Chỉ trả lời được bài của chính shop (hoặc cần quyền threads_keyword_search / threads_manage_mentions)."),
    )
    permissions = SCOPES
    webhook_fields = ("replies", "mentions", "publish")
    webhook_path = "/v1/shop/channels/threads/webhook"
    env_vars = (
        EnvVar("NANA_THREADS_APP_ID", "Threads App ID (App settings → Basic → Threads App ID)"),
        EnvVar("NANA_THREADS_APP_SECRET", "Threads App secret (đổi token + ký webhook)", secret=True),
        EnvVar("NANA_THREADS_VERIFY_TOKEN", "Chuỗi verify webhook Threads (tự đặt)"),
        EnvVar("NANA_THREADS_REDIRECT_URI", "Callback OAuth (mặc định {NANA_SHOP_API_URL}/v1/shop/channels/threads/oauth/callback)", required_live=False),
    )
    review_requirements = (
        "Use case «Access the Threads API» trong Meta app; App Review cho threads_content_publish, threads_read_replies, threads_manage_replies, threads_manage_insights",
        "Trước khi được duyệt chỉ Threads testers (App roles) mới kết nối được",
        "Webhook replies cần Advanced Access + Business Verification và tài khoản Threads công khai — nếu chưa có, dùng nút «Đồng bộ bình luận» (polling)",
    )
    connect_steps = (
        "Tạo Meta app, thêm use case «Access the Threads API», khai Redirect URI OAuth bên dưới.",
        "Thêm tài khoản Threads của shop làm Threads tester (khi app chưa được duyệt).",
        "Bấm «Kết nối Threads» và cho phép các quyền đăng bài, đọc/trả lời bình luận, thống kê.",
        "Tùy chọn: bật sub-use case Webhooks (replies) với callback URL bên dưới; nếu không, bấm «Đồng bộ bình luận».",
    )

    def verify_subscription(self, query: Mapping[str, str]) -> str | None:
        return meta_challenge(query, config.threads_verify_token())

    def check_webhook(self, headers: Mapping[str, str], body: bytes) -> None:
        # Signature scheme assumed identical to other Meta webhooks (X-Hub-Signature-256, Threads app secret).
        check_meta_signature(config.threads_app_secret(), headers, body, "NANA_THREADS_APP_SECRET")

    def parse_inbound(self, payload: Any) -> list[InboundEvent]:
        if not isinstance(payload, dict):
            return []
        values = payload.get("values") or {}
        field = str(values.get("field") or "")
        v = values.get("value") or {}
        if field != "replies":
            return [InboundEvent("ignored", "", reason=f"field:{field or 'unknown'}", raw=payload)]
        root = v.get("root_post") or {}
        return [self._reply_event(str(root.get("owner_id") or ""), v)]

    @staticmethod
    def _reply_event(owner_id: str, v: dict[str, Any]) -> InboundEvent:
        root = v.get("root_post") or {}
        parent = v.get("replied_to") or {}
        username = str(v.get("username") or "")
        return InboundEvent(
            "comment", owner_id, username, username, text=str(v.get("text") or ""), comment_id=str(v.get("id") or ""),
            media_id=str(root.get("id") or ""), parent_id=str(parent.get("id") or ""), raw=v)

    def resolve_account(self, db: Session, event: InboundEvent) -> ChannelAccountRef | None:
        row = find_account(db, "threads", event.account_id)
        return ref_from_row(row) if row is not None and row.status == "connected" else None

    def accounts(self, db: Session, shop_id: int) -> list[ChannelAccountRef]:
        rows = db.query(ShopChannelAccount).filter(
            ShopChannelAccount.shop_id == shop_id, ShopChannelAccount.channel == "threads",
            ShopChannelAccount.status == "connected").order_by(ShopChannelAccount.id).all()
        return [ref_from_row(r) for r in rows]

    def _token(self, ref: ChannelAccountRef) -> str:
        row = ref.account
        db = object_session(row) if row is not None else None
        return fresh_token(db, row) if row is not None and db is not None else ref.token

    def reply_comment(self, ref: ChannelAccountRef, comment_id: str, text: str) -> dict[str, Any]:
        text = _check_text(text)
        res = self._create_and_publish(ref, {"media_type": "TEXT", "text": text, "reply_to_id": comment_id})
        if res.status != "published":
            raise ChannelError("Threads chưa xử lý xong câu trả lời, sẽ thử lại sau", code="processing", retriable=True)
        return {"id": res.external_id}

    def publish(self, ref: ChannelAccountRef, req: PublishRequest) -> PublishResult:
        text = _check_text(req.text) if req.text else ""
        params: dict[str, Any] = {}
        if req.video_url:
            params = {"media_type": "VIDEO", "video_url": req.video_url}
        elif req.image_url:
            params = {"media_type": "IMAGE", "image_url": req.image_url}
        else:
            if not text:
                raise ChannelError("Bài Threads cần nội dung văn bản hoặc ảnh/video", code="bad_request")
            params = {"media_type": "TEXT"}
        if text:
            params["text"] = text
        if req.reply_to_id:
            params["reply_to_id"] = req.reply_to_id
        for key in ("image_url", "video_url"):
            if key in params and not str(params[key]).startswith("https://"):
                raise ChannelError("Media phải là URL https công khai", code="bad_request")
        return self._create_and_publish(ref, params)

    def refresh_publish(self, ref: ChannelAccountRef, container_id: str) -> PublishResult:
        return self._finish(ref, container_id, attempts=1)

    def _create_and_publish(self, ref: ChannelAccountRef, params: dict[str, Any]) -> PublishResult:
        token = self._token(ref)
        container = str(get_threads_client().create_container(token, ref.external_id, params).get("id") or "")
        return self._finish(ref, container, token=token)

    def _finish(self, ref: ChannelAccountRef, container: str, attempts: int = POLL_ATTEMPTS,
                token: str | None = None) -> PublishResult:
        client = get_threads_client()
        token = token or self._token(ref)
        for i in range(attempts):
            status = str(client.container_status(token, container).get("status") or "")
            if status == "FINISHED":
                media_id = str(client.publish(token, ref.external_id, container).get("id") or "")
                permalink = ""
                try:
                    permalink = client.permalink(token, media_id)
                except ChannelError:
                    pass
                return PublishResult("published", media_id, container, permalink)
            if status in ("ERROR", "EXPIRED"):
                raise ChannelError(f"Threads xử lý bài thất bại ({status})", code=status.lower())
            if status == "PUBLISHED":
                return PublishResult("published", "", container)
            if i < attempts - 1:
                _sleep(POLL_SECONDS)
        return PublishResult("processing", "", container)

    # ---- reads -----------------------------------------------------------------------
    def replies_as_events(self, ref: ChannelAccountRef, posts: int = 10) -> list[InboundEvent]:
        """Polling fallback for the `replies` webhook: top-level replies under the latest posts."""
        client, token = get_threads_client(), self._token(ref)
        events: list[InboundEvent] = []
        for post in client.list_posts(token, ref.external_id, posts):
            pid = str(post.get("id") or "")
            if not pid or post.get("has_replies") is False:
                continue
            for r in client.list_replies(token, pid):
                r = {**r, "root_post": r.get("root_post") or {"id": pid}, "replied_to": r.get("replied_to") or {"id": pid}}
                events.append(self._reply_event(ref.external_id, r))
        return events

    def insights(self, ref: ChannelAccountRef) -> dict[str, int]:
        rows = get_threads_client().user_insights(self._token(ref), ref.external_id, INSIGHT_USER_METRICS)
        return normalize_insights(rows)


def normalize_insights(rows: list[dict[str, Any]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rows:
        name = str(r.get("name") or "")
        if not name:
            continue
        if isinstance(r.get("total_value"), dict):
            out[name] = int(r["total_value"].get("value") or 0)
        else:  # time series (views): sum the returned values
            out[name] = sum(int(v.get("value") or 0) for v in r.get("values") or [])
    return out


def _check_text(text: str) -> str:
    text = text.strip()
    if threads_text_len(text) > POST_MAX:
        raise ChannelError(f"Bài Threads tối đa {POST_MAX} ký tự (emoji tính theo byte UTF-8)", code="bad_request")
    return text


register(ThreadsAdapter())


# --------------------------------------------------------------------------- OAuth flow
def start_oauth(db: Session, shop: Any) -> dict[str, str]:
    if config.is_live() and not config.threads_app_id():
        config.report_missing("threads", ["NANA_THREADS_APP_ID"])
        raise ChannelStoreError("not_configured", config.CHANNEL_SOON)
    state = create_state(db, shop, "threads")
    url = AUTHORIZE_URL + "?" + urlencode({
        "client_id": config.threads_app_id() or "mock-app", "redirect_uri": config.threads_redirect_uri(),
        "scope": ",".join(SCOPES), "response_type": "code", "state": state})
    return {"authorize_url": url, "state": state}


def complete_oauth(db: Session, state: str, code: str) -> ShopChannelAccount:
    shop_id, _ = consume_state(db, state, "threads")
    shop = db.get(Shop, shop_id)
    if shop is None:
        raise ChannelStoreError("bad_state", "Shop không tồn tại")
    code = (code or "").split("#", 1)[0]  # Threads appends '#_' to the redirect
    client = get_threads_client()
    try:
        short = client.exchange_code(code)
        long = client.long_lived(str(short["access_token"]))
        prof = client.profile(str(long["access_token"]))
    except ChannelError as e:
        raise ChannelStoreError("oauth_failed", f"Không kết nối được Threads: {e}") from e
    user_id = str(prof.get("id") or short.get("user_id") or "")
    expires = _now() + timedelta(seconds=int(long.get("expires_in") or 5183944))
    return upsert_account(
        db, shop, "threads", user_id, name=f"@{prof.get('username') or user_id}", token=str(long["access_token"]),
        expires_at=expires, meta={"username": str(prof.get("username") or "")})


def sync_replies(db: Session, shop: Any, now: datetime | None = None) -> list[dict[str, Any]]:
    from . import pipeline

    adapter = ThreadsAdapter()
    results: list[dict[str, Any]] = []
    for ref in adapter.accounts(db, shop.id):
        events = adapter.replies_as_events(ref)
        results.extend(pipeline.process_events(db, get_adapter(), events, now))
    return results


def get_adapter() -> ThreadsAdapter:
    from . import registry

    return registry.get("threads")  # type: ignore[return-value]


def load_username(row: ShopChannelAccount) -> str:
    return str(load_meta(row).get("username") or "")
