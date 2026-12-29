"""TikTok Shop channel: signing, webhook verification and the live client's request shapes.

No network: the live client gets a recording transport.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from urllib.parse import parse_qsl, urlsplit

import pytest

from app.shop.channels.tiktok_shop import client as tt_client
from app.shop.channels.tiktok_shop import signing
from app.shop.channels.tiktok_shop.client import LiveTikTokClient, MockTikTokClient, TokenSet, get_client, set_client
from app.shop.channels.tiktok_shop.errors import (
    TikTokApiError,
    TikTokAuthError,
    TikTokNotConfigured,
    TikTokTransportError,
    oauth_redirect_reason,
)

# Published reproducible example ("Webhooks overview" -> Header and signature verification).
DOC_BODY = (
    b'{"type":1,"tts_notification_id":"7380066284010030890","shop_id":"7495540735365777507",'
    b'"timestamp":1718305585,"data":{"is_on_hold_order":true,"order_id":"576653688135258178",'
    b'"order_status":"UNPAID","update_time":1718305585}}'
)
DOC_SIGNATURE = "5dec0f11ec2f6783b8deee53c9ffbf8d024302f7c7e7fa55a35d17629031ac05"


@pytest.fixture(autouse=True)
def _reset_client():
    set_client(None)
    yield
    set_client(None)


# --------------------------------------------------------------------------- webhook signature
def test_webhook_signature_matches_published_test_vector():
    assert signing.webhook_signature("abcdef", "123", DOC_BODY) == DOC_SIGNATURE
    assert signing.verify_webhook_signature("abcdef", "123", DOC_BODY, DOC_SIGNATURE)


def test_webhook_verification_is_strict_and_fails_closed():
    ok = signing.verify_webhook_signature
    assert not ok("abcdef", "123", DOC_BODY, None)
    assert not ok("abcdef", "123", DOC_BODY, "")
    assert not ok("abcdef", "123", DOC_BODY, "0" * 64)
    assert not ok("abcdef", "wrong", DOC_BODY, DOC_SIGNATURE)
    assert not ok("other-key", "123", DOC_BODY, DOC_SIGNATURE)
    assert not ok("", "123", DOC_BODY, DOC_SIGNATURE)
    assert not ok("abcdef", "", DOC_BODY, DOC_SIGNATURE)
    # any change to the raw bytes (even whitespace) invalidates the signature
    assert not ok("abcdef", "123", DOC_BODY.replace(b'"type":1', b'"type": 1'), DOC_SIGNATURE)
    # the header is a bare digest, never "Bearer <digest>"
    assert not ok("abcdef", "123", DOC_BODY, f"Bearer {DOC_SIGNATURE}")
    # hex case does not matter
    assert ok("abcdef", "123", DOC_BODY, DOC_SIGNATURE.upper())


# --------------------------------------------------------------------------- request signature
def test_request_signature_follows_documented_algorithm():
    secret, path = "e59af819cc", "/authorization/202309/shops"
    query = {"timestamp": "1623812664", "app_key": "29a39d", "sign": "ignored", "access_token": "ignored"}
    base = signing.signature_base_string(path, query, None, app_secret=secret)
    # documented example: secret + path + app_key29a39dtimestamp1623812664 + secret
    assert base == "e59af819cc/authorization/202309/shopsapp_key29a39dtimestamp1623812664e59af819cc"
    expected = hmac.new(secret.encode(), base.encode(), hashlib.sha256).hexdigest()
    assert signing.sign_request(secret, path, query) == expected


def test_request_signature_includes_exact_body_except_multipart():
    secret, path = "s3cret", "/order/202309/orders/search"
    query = {"app_key": "k", "timestamp": "1", "shop_cipher": "c", "page_size": "50"}
    body = b'{"update_time_ge":1700000000}'
    with_body = signing.signature_base_string(path, query, body, app_secret=secret)
    assert with_body.endswith('{"update_time_ge":1700000000}s3cret')
    assert with_body.startswith("s3cret/order/202309/orders/searchapp_keykpage_size50shop_cipherctimestamp1")
    multipart = signing.signature_base_string(path, query, body, "multipart/form-data; boundary=x", secret)
    assert "update_time_ge" not in multipart


# --------------------------------------------------------------------------- live client request shape
class Recorder:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def __call__(self, method, url, body, headers):
        parts = urlsplit(url)
        self.calls.append({"method": method, "host": f"{parts.scheme}://{parts.netloc}", "path": parts.path,
                           "query": dict(parse_qsl(parts.query)), "body": body, "headers": headers})
        return self.responses.pop(0) if self.responses else {"code": 0, "data": {}}


def _live(rec, now=1_800_000_000):
    return LiveTikTokClient("APPKEY", "APPSECRET", transport=rec, now_fn=lambda: now,
                            api_base="https://open-api.tiktokglobalshop.com", auth_base="https://auth.tiktok-shops.com")


def _verify_sign(call, secret="APPSECRET"):
    q = dict(call["query"])
    sent = q.pop("sign")
    assert signing.sign_request(secret, call["path"], q, call["body"]) == sent
    assert "access_token" not in call["query"]  # 202309+ sends the token in a header, not the query


def test_token_exchange_uses_authorized_code_grant_on_auth_host():
    rec = Recorder({"code": 0, "data": {
        "access_token": "AT", "access_token_expire_in": 111, "refresh_token": "RT", "refresh_token_expire_in": 222,
        "open_id": "oid", "seller_name": "S", "seller_base_region": "VN", "granted_scopes": ["seller.order.info"]}})
    ts = _live(rec).exchange_code("the-code")
    call = rec.calls[0]
    assert call["host"] == "https://auth.tiktok-shops.com" and call["path"] == "/api/v2/token/get"
    assert call["query"] == {"app_key": "APPKEY", "app_secret": "APPSECRET", "auth_code": "the-code",
                             "grant_type": "authorized_code"}
    assert (ts.access_token, ts.access_expires_at, ts.refresh_token, ts.refresh_expires_at) == ("AT", 111, "RT", 222)
    assert ts.region == "VN" and ts.granted_scopes == ["seller.order.info"]
    assert "AT" not in repr(ts) and "RT" not in repr(ts)


def test_token_refresh_request_and_auth_failure_mapping():
    rec = Recorder({"code": 0, "data": {"access_token": "A2", "access_token_expire_in": 5,
                                        "refresh_token": "R2", "refresh_token_expire_in": 6}},
                   {"code": 105002, "message": "expired"})
    c = _live(rec)
    ts = c.refresh("old-refresh")
    assert rec.calls[0]["path"] == "/api/v2/token/refresh"
    assert rec.calls[0]["query"]["grant_type"] == "refresh_token" and rec.calls[0]["query"]["refresh_token"] == "old-refresh"
    assert ts.access_token == "A2" and ts.granted_scopes is None
    with pytest.raises(TikTokAuthError):
        c.refresh("dead")


def test_signed_api_calls_carry_header_token_cipher_and_valid_signature():
    rec = Recorder(
        {"code": 0, "data": {"shops": [{"id": "1", "region": "VN", "cipher": "CIPH"}]}},
        {"code": 0, "data": {"orders": [{"id": "9", "status": "COMPLETED"}], "next_page_token": "nx"}},
        {"code": 0, "data": {"orders": [{"id": "9"}]}},
        {"code": 0, "data": {"products": [], "next_page_token": ""}},
    )
    c = _live(rec)
    assert c.authorized_shops("TOK")[0]["cipher"] == "CIPH"
    page = c.search_orders("TOK", "CIPH", update_time_ge=1700000000, page_token="p1")
    assert page == {"orders": [{"id": "9", "status": "COMPLETED"}], "next_page_token": "nx"}
    c.get_orders("TOK", "CIPH", ["9", "10"])
    c.search_products("TOK", "CIPH", status="ACTIVATE")

    shops, search, detail, prods = rec.calls
    assert shops["method"] == "GET" and shops["path"] == "/authorization/202309/shops"
    assert search["method"] == "POST" and search["path"] == "/order/202309/orders/search"
    assert json.loads(search["body"]) == {"update_time_ge": 1700000000}
    assert search["query"]["shop_cipher"] == "CIPH" and search["query"]["page_token"] == "p1"
    assert detail["method"] == "GET" and detail["query"]["ids"] == "9,10" and detail["body"] is None
    assert prods["path"] == "/product/202312/products/search"
    for call in rec.calls:
        assert call["host"] == "https://open-api.tiktokglobalshop.com"
        assert call["headers"]["x-tts-access-token"] == "TOK"
        assert call["query"]["app_key"] == "APPKEY" and call["query"]["timestamp"] == "1800000000"
        assert "app_secret" not in call["query"]
        _verify_sign(call)


def test_send_message_body_and_sender_role(monkeypatch):
    rec = Recorder({"code": 0, "data": {"message_id": "m1"}}, {"code": 0, "data": {"message_id": "m2"}})
    c = _live(rec)
    assert c.send_message("TOK", "CIPH", "CONV1", "Xin chào bạn", "ROBOT") == {"message_id": "m1"}
    call = rec.calls[0]
    assert call["method"] == "POST" and call["path"] == "/customer_service/202606/conversations/CONV1/messages"
    body = json.loads(call["body"])
    assert body["type"] == "TEXT" and body["sender_role"] == "ROBOT"
    assert json.loads(body["content"]) == {"content": "Xin chào bạn"}  # content is a JSON *string*
    assert "Xin chào".encode() in call["body"]  # sent (and signed) as raw UTF-8
    _verify_sign(call)

    monkeypatch.setenv("NANA_TIKTOK_CS_SEND_VERSION", "202309")
    c.send_message("TOK", "CIPH", "CONV1", "x", "ROBOT")
    assert rec.calls[1]["path"].startswith("/customer_service/202309/")
    assert "sender_role" not in json.loads(rec.calls[1]["body"])


def test_send_message_truncates_to_2000_chars():
    rec = Recorder()
    _live(rec).send_message("T", "C", "1", "a" * 5000)
    assert len(json.loads(json.loads(rec.calls[0]["body"])["content"])["content"]) == 2000


def test_api_error_envelope_raises_with_code():
    rec = Recorder({"code": 45109001, "message": "Unable to send messages due to conversation rules",
                    "request_id": "r1"})
    with pytest.raises(TikTokApiError) as ei:
        _live(rec).send_message("T", "C", "1", "hi")
    assert ei.value.api_code == 45109001 and ei.value.request_id == "r1"


def test_http_4xx_json_envelope_is_tiktok_api_error_not_unreachable(monkeypatch):
    """Production bug: HTTP 4xx from TikTok was swallowed as tiktok_unreachable."""
    import io
    import urllib.error

    body = json.dumps({
        "code": 36009003,
        "message": "Invalid signature",
        "request_id": "20261228001",
        "data": None,
    }).encode()

    class FakeHTTPError(urllib.error.HTTPError):
        def __init__(self):
            # urllib.error.HTTPError requires fp; body is read via .read()
            super().__init__(
                url="https://open-api.tiktokglobalshop.com/authorization/202309/shops",
                code=401,
                msg="Unauthorized",
                hdrs={},
                fp=io.BytesIO(body),
            )

    def boom(*_a, **_k):
        raise FakeHTTPError()

    monkeypatch.setattr(tt_client.urllib.request, "urlopen", boom)
    with pytest.raises(TikTokApiError) as ei:
        _live(tt_client.urllib_bytes_transport).authorized_shops("TOK")
    assert ei.value.api_code == 36009003
    assert ei.value.api_message == "Invalid signature"
    assert ei.value.request_id == "20261228001"
    assert ei.value.code == "tiktok_api_error"


def test_http_4xx_non_json_stays_transport_error(monkeypatch):
    import io
    import urllib.error

    class FakeHTTPError(urllib.error.HTTPError):
        def __init__(self):
            super().__init__(
                url="https://open-api.tiktokglobalshop.com/authorization/202309/shops",
                code=502,
                msg="Bad Gateway",
                hdrs={},
                fp=io.BytesIO(b"<html>gateway</html>"),
            )

    def boom(*_a, **_k):
        raise FakeHTTPError()

    monkeypatch.setattr(tt_client.urllib.request, "urlopen", boom)
    with pytest.raises(TikTokTransportError) as ei:
        _live(tt_client.urllib_bytes_transport).authorized_shops("TOK")
    assert ei.value.code == "tiktok_unreachable"


def test_authorized_shops_get_has_no_body_and_valid_v2_signature():
    rec = Recorder({"code": 0, "data": {"shops": [{"id": "1", "region": "VN", "cipher": "C"}]}})
    shops = _live(rec).authorized_shops("ACCESS")
    assert shops[0]["cipher"] == "C"
    call = rec.calls[0]
    assert call["method"] == "GET" and call["body"] is None
    assert call["path"] == "/authorization/202309/shops"
    assert call["host"] == "https://open-api.tiktokglobalshop.com"
    assert call["headers"]["content-type"] == "application/json"
    assert call["headers"]["x-tts-access-token"] == "ACCESS"
    assert set(call["query"]) >= {"app_key", "timestamp", "sign"}
    assert "access_token" not in call["query"] and "app_secret" not in call["query"]
    _verify_sign(call)


def test_oauth_redirect_reason_whitelist():
    assert oauth_redirect_reason(TikTokApiError(1, "x")) == "tiktok_api_error"
    assert oauth_redirect_reason(TikTokAuthError("nope", code="token_exchange_failed")) == "token_exchange_failed"
    assert oauth_redirect_reason(TikTokTransportError("down")) == "tiktok_unreachable"
    assert oauth_redirect_reason(RuntimeError("x")) == "tiktok_error"


def test_get_orders_rejects_more_than_50_ids():
    with pytest.raises(ValueError):
        _live(Recorder()).get_orders("T", "C", [str(i) for i in range(51)])


def test_webhook_subscription_call():
    rec = Recorder()
    _live(rec).subscribe_webhook("TOK", "CIPH", "ORDER_STATUS_CHANGE", "https://api.example/hook")
    call = rec.calls[0]
    assert call["method"] == "PUT" and call["path"] == "/event/202309/webhooks"
    assert json.loads(call["body"]) == {"address": "https://api.example/hook", "event_type": "ORDER_STATUS_CHANGE"}


# --------------------------------------------------------------------------- mode selection
def test_default_is_mock_and_live_needs_mode_and_credentials(monkeypatch):
    assert isinstance(get_client(), MockTikTokClient)
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.delenv("NANA_TIKTOK_APP_KEY", raising=False)
    monkeypatch.delenv("NANA_TIKTOK_APP_SECRET", raising=False)
    with pytest.raises(TikTokNotConfigured):
        get_client()
    monkeypatch.setenv("NANA_TIKTOK_APP_KEY", "k")
    monkeypatch.setenv("NANA_TIKTOK_APP_SECRET", "s")
    assert isinstance(get_client(), LiveTikTokClient)
    monkeypatch.setenv("NANA_SHOP_MODE", "mock")
    assert isinstance(get_client(), MockTikTokClient)


def test_mock_client_never_touches_the_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network used in mock mode")

    monkeypatch.setattr(tt_client.urllib.request, "urlopen", boom)
    c = MockTikTokClient()
    ts = c.exchange_code("mock-auth-code")
    assert isinstance(ts, TokenSet) and ts.region == "VN"
    assert c.authorized_shops(ts.access_token)[0]["region"] == "VN"
    assert c.search_products(ts.access_token, "c")["products"]
    with pytest.raises(TikTokAuthError):
        c.exchange_code("bad-code")
