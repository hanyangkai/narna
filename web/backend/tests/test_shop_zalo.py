"""Zalo OA adapter: OAuth v4 + PKCE, token rotation, signed webhooks, replies, windows, ZNS add-on."""

import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from channel_helpers import *  # noqa: F401,F403
from channel_helpers import ZALO_APP_ID, ZALO_OA_SECRET, connect_zalo, post_json

from app.shop import security
from app.shop.channels import fixtures, zalo
from app.shop.channels.base import ChannelError
from app.shop.channels.zalo import LiveZaloClient, ZaloApiError, code_challenge, new_code_verifier
from app.shop.models import ShopChannelAccount, ShopConversation, ShopMessage, ShopOrder

WEBHOOK = "/v1/shop/channels/zalo/webhook"
OA = "388613280878808645"


def zalo_hook(client, payload, secret=ZALO_OA_SECRET, app_id=ZALO_APP_ID, ensure_ascii=False, tamper=False):
    raw = json.dumps(payload, ensure_ascii=ensure_ascii).encode()
    headers = {"Content-Type": "application/json"}
    if secret is not None:
        headers["X-ZEvent-Signature"] = fixtures.zalo_signature(raw, app_id, secret, str(payload["timestamp"]))
    if tamper:
        raw = raw.replace("giá".encode(), b"gia")
    return client.post(WEBHOOK, content=raw, headers=headers)


def setup(client, make_shop, preset="bebe"):
    shop = make_shop(preset)
    connect_zalo(client, shop, OA)
    return shop


# ------------------------------------------------------------------ PKCE + OAuth
def test_pkce_matches_rfc7636_vector():
    assert code_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_code_verifier_has_zalo_required_shape():
    for _ in range(50):
        v = new_code_verifier()
        assert len(v) == 43 and any(c.islower() for c in v) and any(c.isupper() for c in v) and any(c.isdigit() for c in v)


def test_live_zalo_connect_reports_missing_shop_secret(client, make_shop, monkeypatch):
    shop = make_shop("bebe")
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.setenv("NANA_ZALO_APP_ID", "123456")
    monkeypatch.delenv("NANA_SHOP_SECRET_KEY", raising=False)
    started = shop.post("/channels/zalo/oauth/connect-url")
    assert started.status_code == 503
    assert started.json()["code"] == "not_configured"
    assert "NANA_SHOP_SECRET_KEY" in started.json()["detail"]


def test_oauth_flow_uses_pkce_and_stores_encrypted_tokens(client, make_shop, zl, db):
    shop = make_shop("bebe")
    out = shop.post("/channels/zalo/oauth/connect-url").json()
    url = urlparse(out["authorize_url"])
    q = parse_qs(url.query)
    assert url.netloc == "oauth.zaloapp.com" and url.path == "/v4/oa/permission"
    assert q["app_id"] == [ZALO_APP_ID] and q["state"] == [out["state"]]
    assert q["redirect_uri"][0].endswith("/v1/shop/channels/zalo/oauth/callback")
    cb = client.get(f"/v1/shop/channels/zalo/oauth/callback?code=AUTHCODE&oa_id={OA}&state={out['state']}", follow_redirects=False)
    assert cb.status_code == 302 and "tab=channels" in cb.headers["location"] and "oauth=ok" in cb.headers["location"]
    ex = zl.of("exchange_code")[-1]
    assert ex["code"] == "AUTHCODE" and code_challenge(ex["verifier"]) == q["code_challenge"][0]
    row = db.query(ShopChannelAccount).one()
    assert row.channel == "zalo" and row.external_id == OA and row.status == "connected"
    assert row.token_enc.startswith("enc:v1:") and row.refresh_token_enc.startswith("enc:v1:")
    assert security.decrypt(row.token_enc).startswith("mock_zalo_access")
    assert row.token_expires_at is not None
    body = json.dumps(shop.c.get(f"/v1/shop/shops/{shop.id}/channels", headers=shop.h).json())
    access, refresh = security.decrypt(row.token_enc), security.decrypt(row.refresh_token_enc)
    assert access not in body and refresh not in body  # tokens are never serialized


def test_oauth_state_is_single_use_and_expires(client, make_shop, zl, db):
    from app.shop.models import ShopChannelOAuthState

    shop = make_shop("bebe")
    state = shop.post("/channels/zalo/oauth/connect-url").json()["state"]
    url = f"/v1/shop/channels/zalo/oauth/callback?code=c&oa_id={OA}&state={state}"
    assert "oauth=ok" in client.get(url, follow_redirects=False).headers["location"]
    again = client.get(url, follow_redirects=False).headers["location"]
    assert "oauth=error" in again
    s2 = shop.post("/channels/zalo/oauth/connect-url").json()["state"]
    st = db.query(ShopChannelOAuthState).filter(ShopChannelOAuthState.state == s2).one()
    st.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    expired = client.get(f"/v1/shop/channels/zalo/oauth/callback?code=c&oa_id={OA}&state={s2}", follow_redirects=False)
    assert "oauth=error" in expired.headers["location"]
    bad = client.get(f"/v1/shop/channels/zalo/oauth/callback?code=c&oa_id={OA}&state=forged", follow_redirects=False)
    assert "oauth=error" in bad.headers["location"]
    denied = client.get("/v1/shop/channels/zalo/oauth/callback?error=access_denied", follow_redirects=False)
    assert "oauth=error" in denied.headers["location"]


def test_each_customer_is_answered_from_the_oa_they_wrote_to(client, make_shop, zl, db):
    shop = setup(client, make_shop)
    connect_zalo(client, shop, "999")
    tokens = {r.external_id: security.decrypt(r.token_enc) for r in db.query(ShopChannelAccount)}
    zalo_hook(client, fixtures.zalo_event("999", "u1", "Tã quần size XXL giá?"))
    zalo_hook(client, fixtures.zalo_event(OA, "u1", "Tã quần size XXL giá?"))
    convs = {c.account_id: c for c in db.query(ShopConversation)}
    assert set(convs) == {"999", OA}  # the same person on two OAs is two chats
    for oa, conv in convs.items():
        assert shop.post(f"/conversations/{conv.id}/reply", {"text": "Dạ em đây ạ"}).status_code == 200
        assert zl.of("send_cs_text")[-1]["token"] == tokens[oa]

    first, second = db.query(ShopChannelAccount).order_by(ShopChannelAccount.id).all()
    url = f"/v1/shop/shops/{shop.id}/channels/zalo"
    assert shop.c.delete(f"{url}?account_pk={second.id}", headers=shop.h).json() == {"disconnected": 1}
    assert shop.c.delete(f"{url}?account_pk={second.id}", headers=shop.h).status_code == 404
    assert shop.post(f"/conversations/{convs['999'].id}/reply", {"text": "x"}).status_code == 409
    assert shop.post(f"/conversations/{convs[OA].id}/reply", {"text": "x"}).status_code == 200


def test_chat_from_before_accounts_were_recorded_stays_one_chat(client, make_shop, zl, db):
    shop = setup(client, make_shop)
    zalo_hook(client, fixtures.zalo_event(OA, "u1", "Tã quần size XXL giá?"))
    conv = db.query(ShopConversation).one()
    conv.account_id = ""
    db.commit()
    assert shop.post(f"/conversations/{conv.id}/reply", {"text": "Dạ"}).status_code == 200
    zalo_hook(client, fixtures.zalo_event(OA, "u1", "Còn hàng không?"))
    db.expire_all()
    assert db.query(ShopConversation).one().account_id == OA


def test_account_cap_per_channel(client, make_shop, zl, monkeypatch):
    from app.shop.channels import store

    monkeypatch.setattr(store, "MAX_ACCOUNTS", 1)
    shop = setup(client, make_shop)
    state = shop.post("/channels/zalo/oauth/connect-url").json()["state"]
    r = client.get(f"/v1/shop/channels/zalo/oauth/callback?code=c&oa_id=999&state={state}", follow_redirects=False)
    assert "oauth=error" in r.headers["location"]
    connect_zalo(client, shop, OA)  # reconnecting the same one is fine


def test_order_notice_goes_out_from_one_oa_only(client, make_shop, zl, db, monkeypatch):
    monkeypatch.setenv("NANA_ZALO_ZNS_ENABLED", "1")
    shop = setup(client, make_shop)
    shop.set_plan(db, "pro")
    connect_zalo(client, shop, "999")
    for oa in (OA, "999"):
        r = shop.c.put(f"/v1/shop/shops/{shop.id}/channels/zalo/zns", headers=shop.h,
                       json={"enabled": True, "template_id": f"tpl_{oa}", "account_id": oa})
        assert r.status_code == 200
    zalo_hook(client, fixtures.zalo_event(OA, "u9", ORDER_MSG))
    assert [z["template_id"] for z in zl.of("send_zns")] == ["tpl_999"]


def test_oa_cannot_be_shared_between_shops(client, make_shop, other_owner, zl):
    setup(client, make_shop)
    other = make_shop("huyenco", headers=other_owner["headers"])
    st = other.post("/channels/zalo/oauth/connect-url").json()["state"]
    r = client.get(f"/v1/shop/channels/zalo/oauth/callback?code=c&oa_id={OA}&state={st}", follow_redirects=False)
    assert "oauth=error" in r.headers["location"]


def test_no_personal_zalo_automation_is_exposed(make_shop, client):
    shop = make_shop("bebe")
    z = next(c for c in shop.c.get(f"/v1/shop/shops/{shop.id}/channels", headers=shop.h).json()["channels"] if c["key"] == "zalo")
    assert any(u["capability"] == "personal_zalo" for u in z["unsupported"])
    assert z["connect_mode"] == "oauth"


# ------------------------------------------------------------------ webhook signature
def test_webhook_signature_variants(client, make_shop, zl):
    setup(client, make_shop)
    ev = fixtures.zalo_event(OA, "u1", "Tã quần XXL giá bao nhiêu?")
    assert zalo_hook(client, ev).status_code == 200
    unsigned = zalo_hook(client, ev, secret=None)  # Zalo's URL check may be unsigned: ack, process nothing
    assert unsigned.status_code == 200 and unsigned.json()["status"] == "ignored"
    assert zalo_hook(client, ev, secret="wrong").status_code == 403
    assert zalo_hook(client, ev, app_id="other-app").status_code == 403
    assert zalo_hook(client, fixtures.zalo_event(OA, "u1", "giá bao nhiêu"), tamper=True).status_code == 403


def test_signature_is_computed_over_raw_bytes_including_unicode_escapes(client, make_shop, zl):
    setup(client, make_shop)
    ev = fixtures.zalo_event(OA, "u2", "Tã quần XXL giá bao nhiêu?")
    assert zalo_hook(client, ev, ensure_ascii=True).status_code == 200  # \u escapes: same bytes signed and sent
    assert zalo_hook(client, fixtures.zalo_event(OA, "u3", "Tã quần XXL giá?"), ensure_ascii=False).status_code == 200


def test_webhook_without_server_secret_acks_and_drops(client, make_shop, monkeypatch, db):
    # Zalo only saves the Webhook URL after a 200, which can come before the OA Secret Key is configured.
    shop = setup(client, make_shop)
    monkeypatch.delenv("NANA_ZALO_OA_SECRET_KEY")
    r = client.post(WEBHOOK, content=b"{}", headers={"X-ZEvent-Signature": "mac=00"})
    assert r.status_code == 200 and r.json()["status"] == "ignored"
    ev = fixtures.zalo_event(OA, "u9", "giá bao nhiêu")
    r = client.post(WEBHOOK, content=json.dumps(ev).encode(), headers={"X-ZEvent-Signature": "mac=00"})
    assert r.status_code == 200 and r.json()["status"] == "ignored"
    assert db.query(ShopConversation).filter(ShopConversation.shop_id == shop.id).count() == 0


# ------------------------------------------------------------------ messages
def test_follower_message_gets_reply_and_name_lookup_once(client, make_shop, zl, db):
    shop = setup(client, make_shop)
    r = zalo_hook(client, fixtures.zalo_event(OA, "u100", "Tã quần size XXL giá bao nhiêu shop?"))
    res = r.json()["results"][0]
    assert res["status"] == "replied" and res["channel"] == "zalo"
    sent = zl.of("send_cs_text")[-1]
    assert sent["user_id"] == "u100" and "139.000đ" in sent["text"]
    conv = db.query(ShopConversation).one()
    assert conv.channel == "zalo" and conv.page_pk is None and conv.customer_name.startswith("Khách Zalo")
    zalo_hook(client, fixtures.zalo_event(OA, "u100", "Tã quần size XXL giá bao nhiêu shop?"))
    assert len(zl.of("user_detail")) == 1
    # Usage is Claude-style session/week bars (not a legacy message counter).
    q = shop.get("").json()["quota"]
    assert "session" in q and "week" in q and q["percent"] >= 0


def test_duplicate_follow_unknown_oa_and_other_events(client, make_shop, zl):
    setup(client, make_shop)
    ev = fixtures.zalo_event(OA, "u1", "Tã quần XXL giá?", msg_id="same")
    assert zalo_hook(client, ev).json()["results"][0]["status"] == "replied"
    assert zalo_hook(client, ev).json()["results"][0]["status"] == "duplicate"
    assert zalo_hook(client, fixtures.zalo_follow(OA, "u1")).json()["results"][0]["reason"] == "follow"
    assert zalo_hook(client, fixtures.zalo_event("424242", "u1", "hi")).json()["results"][0]["reason"] == "unknown_account"
    other = fixtures.zalo_event(OA, "u1", "", event_name="user_seen_message")
    assert zalo_hook(client, other).json()["results"][0]["status"] == "ignored"
    assert len(zl.of("send_cs_text")) == 1


def test_image_message_hands_off_to_human(client, make_shop, zl):
    shop = setup(client, make_shop)
    ev = fixtures.zalo_event(OA, "u7", "", event_name="user_send_image")
    assert zalo_hook(client, ev).json()["results"][0]["status"] == "handoff"
    assert shop.get("").json()["needs_human"] == 1


def test_zalo_order_is_extracted_with_channel(client, make_shop, zl, db):
    shop = setup(client, make_shop)
    zalo_hook(client, fixtures.zalo_event(
        OA, "u8", "Lấy 1 gói tã quần size XXL. Tên Lan, sđt 0912345678, địa chỉ 12 Nguyễn Trãi Hà Nội"))
    o = db.query(ShopOrder).one()
    assert o.source == "zalo"
    assert shop.get("/orders", params={"channel": "zalo"}).json()["orders"][0]["channel"] == "zalo"
    inbox = shop.get("/conversations", params={"channel": "zalo"}).json()["conversations"]
    assert inbox and inbox[0]["platform"] == "zalo"
    assert shop.get("/conversations", params={"channel": "instagram"}).json()["conversations"] == []


def test_long_reply_is_chunked_to_2000_chars(make_shop, client, zl, db):
    from app.shop.channels import registry

    shop = setup(client, make_shop)
    adapter = registry.get("zalo")
    ref = adapter.accounts(db, shop.id)[0]
    adapter.send_text(ref, "u1", "\n".join("Dòng quảng cáo rất dài số %d" % i * 3 for i in range(200)))
    calls = zl.of("send_cs_text")
    assert len(calls) >= 2 and all(len(c["text"]) <= 2000 for c in calls)


# ------------------------------------------------------------------ tokens
def _row(db):
    return db.query(ShopChannelAccount).filter(ShopChannelAccount.channel == "zalo").one()


def test_expiring_token_is_rotated_before_sending(client, make_shop, zl, db):
    setup(client, make_shop)
    row = _row(db)
    old_access, old_refresh = security.decrypt(row.token_enc), security.decrypt(row.refresh_token_enc)
    row.token_expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)
    db.commit()
    assert zalo_hook(client, fixtures.zalo_event(OA, "u1", "Tã quần XXL giá?")).json()["results"][0]["status"] == "replied"
    db.refresh(row)
    assert zl.of("refresh")[-1]["refresh_token"] == old_refresh  # the stored refresh token was spent...
    assert security.decrypt(row.refresh_token_enc) != old_refresh  # ...and the new one persisted
    assert zl.of("send_cs_text")[-1]["token"] == security.decrypt(row.token_enc) != old_access


def test_invalid_token_error_triggers_one_refresh_and_retry(client, make_shop, zl, db):
    setup(client, make_shop)
    zl.fail_next, zl.fail_with_code = "send_cs_text", -216
    res = zalo_hook(client, fixtures.zalo_event(OA, "u1", "Tã quần XXL giá?")).json()["results"][0]
    assert res["status"] == "replied" and len(zl.of("refresh")) == 1 and len(zl.of("send_cs_text")) == 1


def test_failed_refresh_marks_account_needs_reauth(client, make_shop, zl, db):
    shop = setup(client, make_shop)
    row = _row(db)
    row.token_expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)
    row.refresh_token_enc = ""  # e.g. refresh token lost / revoked: only a new OAuth can fix it
    db.commit()
    res = zalo_hook(client, fixtures.zalo_event(OA, "u1", "Tã quần XXL giá?")).json()["results"][0]
    assert res["status"] == "send_failed"
    db.refresh(row)
    assert row.status == "needs_reauth" and row.last_error
    z = next(c for c in shop.c.get(f"/v1/shop/shops/{shop.id}/channels", headers=shop.h).json()["channels"] if c["key"] == "zalo")
    assert z["status"] == "needs_reauth"


def test_transient_refresh_failure_recovers_on_retry(client, make_shop, zl, db):
    setup(client, make_shop)
    row = _row(db)
    row.token_expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)
    db.commit()
    zl.fail_next = "refresh"
    res = zalo_hook(client, fixtures.zalo_event(OA, "u1", "Tã quần XXL giá?")).json()["results"][0]
    assert res["status"] == "replied"
    db.refresh(row)
    assert row.status == "connected"


def test_admin_refresh_job_rotates_only_expiring_accounts(client, make_shop, zl, db):
    setup(client, make_shop)
    h = {"X-Admin-Token": "admin-test-token"}
    assert client.post("/v1/shop/admin/channels/refresh-tokens", headers={"X-Admin-Token": "bad"}).status_code == 401
    assert client.post("/v1/shop/admin/channels/refresh-tokens", headers=h).json()["results"] == []
    row = _row(db)
    row.token_expires_at = datetime.now(timezone.utc) + timedelta(hours=2)
    db.commit()
    out = client.post("/v1/shop/admin/channels/refresh-tokens", headers=h).json()["results"]
    assert out == [{"channel": "zalo", "account": OA, "ok": True}]


def test_live_client_oauth_and_send_wire_format():
    forms, calls = [], []

    def form(method, url, fields, headers):
        forms.append((method, url, fields, headers))
        return {"access_token": "AT", "refresh_token": "RT", "expires_in": "90000"}

    def transport(method, url, payload, headers):
        calls.append((method, url, payload, headers))
        return {"error": 0, "message": "Success", "data": {"message_id": "m1"}}

    c = LiveZaloClient(transport, form)
    import os
    os.environ["NANA_ZALO_APP_SECRET"] = "sek"
    c.exchange_code("CODE", "VERIFIER")
    method, url, fields, headers = forms[0]
    assert (method, url) == ("POST", "https://oauth.zaloapp.com/v4/oa/access_token")
    assert fields["grant_type"] == "authorization_code" and fields["code_verifier"] == "VERIFIER" and fields["app_id"] == ZALO_APP_ID
    assert headers == {"secret_key": "sek"}
    c.refresh("RT0")
    assert forms[1][2]["grant_type"] == "refresh_token" and forms[1][2]["refresh_token"] == "RT0"
    c.send_cs_text("TOKEN", "u1", "xin chào")
    assert calls[0][1] == "https://openapi.zalo.me/v3.0/oa/message/cs"
    assert calls[0][2] == {"recipient": {"user_id": "u1"}, "message": {"text": "xin chào"}}
    assert calls[0][3] == {"access_token": "TOKEN"}  # token in a header, never in the URL
    c.user_detail("TOKEN", "u1")
    assert calls[1][1].startswith("https://openapi.zalo.me/v3.0/oa/user/detail?data=")
    assert "TOKEN" not in calls[1][1]


def test_live_client_raises_on_http_200_error_body():
    c = LiveZaloClient(lambda *a: {"error": -230, "message": "User has not interacted with the OA in the past 7 days"}, lambda *a: {})
    with pytest.raises(ZaloApiError) as e:
        c.send_cs_text("T", "u", "hi")
    assert e.value.zalo_code == -230
    c2 = LiveZaloClient(lambda *a: {}, lambda *a: {"error": 1, "error_name": "invalid_grant"})
    with pytest.raises(ChannelError):
        c2.refresh("x")


# ------------------------------------------------------------------ windows
def _conv(db, hours):
    conv = db.query(ShopConversation).one()
    conv.last_customer_at = datetime.now(timezone.utc) - timedelta(hours=hours)
    db.commit()
    return conv


def test_owner_reply_windows_on_zalo(client, make_shop, zl, db, monkeypatch):
    shop = setup(client, make_shop)
    zalo_hook(client, fixtures.zalo_event(OA, "u1", "Tã quần XXL giá?"))
    conv = _conv(db, 10)
    assert shop.post(f"/conversations/{conv.id}/reply", {"text": "Dạ em Hà ạ"}).status_code == 200
    _conv(db, 60)
    r = shop.post(f"/conversations/{conv.id}/reply", {"text": "Dạ em trả lời trễ"})
    assert r.status_code == 409 and "48" in r.json()["detail"]
    monkeypatch.setenv("NANA_ZALO_PAID_CS_ENABLED", "1")
    assert shop.post(f"/conversations/{conv.id}/reply", {"text": "Dạ em trả lời trễ"}).status_code == 200
    meta = [json.loads(m.meta_json) for m in db.query(ShopMessage).filter(ShopMessage.role == "owner")]
    assert meta[-1].get("billable") is True
    _conv(db, 24 * 8)
    assert shop.post(f"/conversations/{conv.id}/reply", {"text": "x"}).status_code == 409


# ------------------------------------------------------------------ ZNS add-on
ORDER_MSG = "Lấy 1 gói tã quần size XXL. Tên Lan, sđt 0912345678, địa chỉ 12 Nguyễn Trãi Hà Nội"


def test_zns_is_off_by_default_and_needs_flag_plan_and_account(client, make_shop, zl, db):
    shop = make_shop("bebe")
    body = {"enabled": True, "template_id": "tpl_1234"}
    r = shop.c.put(f"/v1/shop/shops/{shop.id}/channels/zalo/zns", json=body, headers=shop.h)
    assert r.status_code == 409 and r.json()["code"] == "zns_disabled"
    import os
    os.environ["NANA_ZALO_ZNS_ENABLED"] = "1"
    try:
        r = shop.c.put(f"/v1/shop/shops/{shop.id}/channels/zalo/zns", json=body, headers=shop.h)
        assert r.json()["code"] == "no_account"
        connect_zalo(client, shop, OA)
        shop.set_plan(db, "free")
        assert shop.c.put(f"/v1/shop/shops/{shop.id}/channels/zalo/zns", json=body, headers=shop.h).status_code == 402
        shop.set_plan(db, "pro")
        bad = shop.c.put(f"/v1/shop/shops/{shop.id}/channels/zalo/zns", json={**body, "param_map": {"x": "secret_field"}}, headers=shop.h)
        assert bad.status_code == 422
        ok = shop.c.put(f"/v1/shop/shops/{shop.id}/channels/zalo/zns", json=body, headers=shop.h)
        assert ok.status_code == 200 and ok.json()["zns"]["mode"] == "development"
    finally:
        del os.environ["NANA_ZALO_ZNS_ENABLED"]


def test_new_order_sends_zns_once_in_development_mode(client, make_shop, zl, db, monkeypatch):
    monkeypatch.setenv("NANA_ZALO_ZNS_ENABLED", "1")
    shop = setup(client, make_shop)
    shop.set_plan(db, "pro")
    shop.c.put(f"/v1/shop/shops/{shop.id}/channels/zalo/zns", headers=shop.h, json={
        "enabled": True, "template_id": "tpl_1234", "param_map": {"customer": "customer_name", "code": "order_id", "total": "total_amount"}})
    zalo_hook(client, fixtures.zalo_event(OA, "u9", ORDER_MSG))
    sent = zl.of("send_zns")
    assert len(sent) == 1
    z = sent[0]
    assert z["phone"] == "84912345678" and z["template_id"] == "tpl_1234" and z["mode"] == "development"
    assert z["template_data"]["customer"] == "Lan" and z["template_data"]["total"] == "139000"
    assert z["tracking_id"].startswith("nana") and len(z["tracking_id"]) <= 48 and z["tracking_id"].isalnum()
    zalo_hook(client, fixtures.zalo_event(OA, "u9", "Cho mình đổi địa chỉ: 99 Lê Lợi Hà Nội"))
    assert len(zl.of("send_zns")) == 1  # an order update never re-notifies


def test_zns_production_mode_and_failure_isolation(client, make_shop, zl, db, monkeypatch):
    monkeypatch.setenv("NANA_ZALO_ZNS_ENABLED", "1")
    monkeypatch.setenv("NANA_ZALO_ZNS_MODE", "production")
    shop = setup(client, make_shop)
    shop.set_plan(db, "pro")
    shop.c.put(f"/v1/shop/shops/{shop.id}/channels/zalo/zns", headers=shop.h, json={"enabled": True, "template_id": "tpl_1234"})
    zl.fail_next = "send_zns"
    res = zalo_hook(client, fixtures.zalo_event(OA, "u9", ORDER_MSG)).json()["results"][0]
    assert res["order_id"] and db.query(ShopOrder).count() == 1  # order is safe even if ZNS fails
    zalo_hook(client, fixtures.zalo_event(OA, "u10", ORDER_MSG))
    assert zl.of("send_zns")[-1]["mode"] == "production"


def test_zns_silent_when_flag_off_even_if_configured(client, make_shop, zl, db, monkeypatch):
    monkeypatch.setenv("NANA_ZALO_ZNS_ENABLED", "1")
    shop = setup(client, make_shop)
    shop.set_plan(db, "pro")
    shop.c.put(f"/v1/shop/shops/{shop.id}/channels/zalo/zns", headers=shop.h, json={"enabled": True, "template_id": "tpl_1234"})
    monkeypatch.delenv("NANA_ZALO_ZNS_ENABLED")
    zalo_hook(client, fixtures.zalo_event(OA, "u9", ORDER_MSG))
    assert not zl.of("send_zns")


def test_legacy_zalo_oa_addon_slot_stays_inert(client, make_shop):
    shop = make_shop("bebe")
    r = shop.put("/addons/zalo_oa", {"enabled": True, "config": {"oa_id": "1", "access_token": "t"}})
    assert r.status_code == 409 and "Kênh" in r.json()["detail"]
