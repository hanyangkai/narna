"""Channel abstraction: registry/capabilities endpoint, adapter contract, unified inbox/orders, shared quota."""

import json
from datetime import datetime, timezone

import pytest
from channel_helpers import *  # noqa: F401,F403
from channel_helpers import PAGE, THREADS_SECRET, ZALO_APP_ID, ZALO_OA_SECRET, connect_instagram, connect_threads, connect_zalo, post_json
from conftest import APP_SECRET, fb_post, msg_event, sign

from app.shop import config
from app.shop.channels import fixtures, registry
from app.shop.channels.base import ChannelAdapter, UnsupportedCapability
from app.shop.channels.instagram import InstagramAdapter, LiveInstagramClient, MockInstagramClient, get_ig_client, set_ig_client
from app.shop.channels.threads import LiveThreadsClient, get_threads_client, set_threads_client
from app.shop.channels.zalo import LiveZaloClient, get_zalo_client, set_zalo_client
from app.shop.models import Shop, ShopConversation, ShopUsageMonthly
from app.shop.usage import period_of

KEYS = ["facebook", "instagram", "zalo", "threads"]
OA = "388613280878808645"


def manifest(shop):
    return {c["key"]: c for c in shop.c.get(f"/v1/shop/shops/{shop.id}/channels", headers=shop.h).json()["channels"]}


def zalo_post(client, payload):
    raw, headers = fixtures.zalo_signed(payload, ZALO_APP_ID, ZALO_OA_SECRET)
    return client.post("/v1/shop/channels/zalo/webhook", content=raw, headers=headers)


def ig_post(client, payload):
    return post_json(client, "/v1/shop/channels/instagram/webhook", payload, {"X-Hub-Signature-256": sign(json.dumps(payload).encode())})


def threads_post(client, payload):
    body = json.dumps(payload).encode()
    return post_json(client, "/v1/shop/channels/threads/webhook", payload,
                     {"X-Hub-Signature-256": sign(body, THREADS_SECRET)}, raw=body)


def all_channels(client, make_shop):
    shop = make_shop("bebe")
    shop.connect_page(PAGE)
    ig_id = shop.post("/channels/instagram/connect", {}).json()["account"]["external_id"]
    connect_zalo(client, shop, OA)
    connect_threads(client, shop)
    return shop, ig_id


# ------------------------------------------------------------------ catalogue / capabilities endpoint
def test_public_catalogue_lists_all_channels_with_capabilities(client):
    r = client.get("/v1/shop/channels")
    assert r.status_code == 200
    chans = r.json()["channels"]
    assert [c["key"] for c in chans] == KEYS
    by = {c["key"]: c for c in chans}
    assert by["facebook"]["capabilities"]["schedule_post"] is True
    assert by["instagram"]["capabilities"]["publish_kinds"] == ["post", "reel"]
    assert by["instagram"]["capabilities"]["human_agent_window_hours"] == 168
    assert by["zalo"]["capabilities"]["inbound_comments"] is False and by["zalo"]["capabilities"]["paid_addons"] == ["zns_order_notification"]
    assert by["threads"]["capabilities"]["inbound_messages"] is False
    for c in chans:
        assert "/v1/shop/" in c["webhook_url"] and c["webhook_url"].startswith("https://")
        assert c["connect_steps"] and c["permissions"] and c["env_vars"] and c["review_requirements"]
    blob = json.dumps(chans)
    assert APP_SECRET not in blob and ZALO_OA_SECRET not in blob and THREADS_SECRET not in blob  # env var names only


def test_shop_manifest_reports_connection_status(client, make_shop, ig, zl, th):
    shop = make_shop("bebe")
    m = manifest(shop)
    assert {k: m[k]["status"] for k in KEYS} == {k: "not_connected" for k in KEYS}
    shop.connect_page(PAGE)
    assert manifest(shop)["facebook"]["status"] == "connected"
    shop.post("/channels/instagram/connect", {})
    connect_zalo(client, shop, OA)
    connect_threads(client, shop)
    m = manifest(shop)
    assert all(m[k]["status"] == "connected" for k in KEYS)
    assert m["instagram"]["accounts"][0]["username"] == f"shop_{PAGE}"
    assert m["zalo"]["accounts"][0]["external_id"] == OA
    assert m["threads"]["accounts"][0]["name"] == "@mock_shop"
    assert m["zalo"]["mode"] == "mock" and m["zalo"]["live_ready"] is True


def test_manifest_flags_missing_env_in_live_mode(client, make_shop, monkeypatch):
    shop = make_shop("bebe")
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.delenv("NANA_ZALO_OA_SECRET_KEY")
    monkeypatch.delenv("NANA_THREADS_VERIFY_TOKEN")
    m = manifest(shop)
    assert m["zalo"]["live_ready"] is False and "NANA_ZALO_OA_SECRET_KEY" in m["zalo"]["missing_env"]
    assert "NANA_THREADS_VERIFY_TOKEN" in m["threads"]["missing_env"]
    assert m["facebook"]["live_ready"] is False and "NANA_FB_APP_ID" in m["facebook"]["missing_env"]
    monkeypatch.setenv("NANA_FB_APP_ID", "1234567890")
    m = manifest(shop)
    assert m["facebook"]["live_ready"] is True and m["instagram"]["live_ready"] is True


def test_manifest_is_scoped_to_the_owner(client, make_shop, other_owner):
    shop = make_shop("bebe")
    r = client.get(f"/v1/shop/shops/{shop.id}/channels", headers=other_owner["headers"])
    assert r.status_code == 404


# ------------------------------------------------------------------ adapter contract
@pytest.mark.parametrize("key", KEYS)
def test_adapter_contract(key):
    a = registry.get(key)
    assert isinstance(a, ChannelAdapter) and a.key == key and a.conversation_channel
    for junk in (None, [], {}, "x", 5, {"object": "unknown"}, {"entry": "nope"}):
        assert isinstance(a.parse_inbound(junk), list)  # never raises on garbage
    caps = a.capabilities
    if not caps.reply_messages:
        with pytest.raises(UnsupportedCapability):
            a.send_text(None, "u", "x")  # type: ignore[arg-type]
    if not caps.private_reply:
        with pytest.raises(UnsupportedCapability):
            a.private_reply(None, "c", "x")  # type: ignore[arg-type]
    if not caps.reply_comments:
        with pytest.raises(UnsupportedCapability):
            a.reply_comment(None, "c", "x")  # type: ignore[arg-type]
    if not caps.publish_post:
        with pytest.raises(UnsupportedCapability):
            a.publish(None, None)  # type: ignore[arg-type]
    assert a.webhook_path.startswith("/v1/shop/")
    d = a.describe()
    assert set(d["capabilities"]) >= {"inbound_messages", "reply_messages", "inbound_comments", "reply_comments",
                                      "private_reply", "publish_post", "schedule_post", "insights"}


def test_facebook_adapter_normalizes_page_events():
    a = registry.get("facebook")
    evs = a.parse_inbound({"object": "page", "entry": [{"id": PAGE, "messaging": [
        {"sender": {"id": "p1"}, "message": {"mid": "m1", "text": "hi"}},
        {"sender": {"id": "p2"}, "message": {"mid": "m2", "is_echo": True, "text": "x"}},
        {"sender": {"id": "p3"}, "postback": {"payload": "GET_STARTED", "mid": "m3"}},
        {"sender": {"id": "p4"}, "message": {"mid": "m4", "attachments": [{"type": "image"}]}}],
        "changes": [{"field": "feed", "value": {"item": "comment", "verb": "add", "comment_id": "c1", "post_id": "po",
                                                "from": {"id": "u", "name": "N"}, "message": "giá?"}}]}]})
    assert [e.kind for e in evs] == ["message", "ignored", "message", "message", "comment"]
    assert evs[2].text == "xin chào" and evs[3].has_attachment and evs[4].comment_id == "c1" and evs[4].account_id == PAGE


def test_facebook_still_works_through_the_generic_channel_route(client, make_shop, graph):
    shop = make_shop("bebe")
    shop.connect_page(PAGE)
    payload = msg_event(PAGE, "psid1", "Tã quần size XXL giá bao nhiêu?")
    body = json.dumps(payload).encode()
    r = client.post("/v1/shop/channels/facebook/webhook", content=body,
                    headers={"Content-Type": "application/json", "X-Hub-Signature-256": sign(body)})
    assert r.status_code == 200 and r.json()["results"][0]["status"] == "replied"
    assert "139.000đ" in graph.of("send_message")[-1]["text"]
    assert client.post("/v1/shop/channels/facebook/webhook", content=body).status_code == 401


def test_unknown_channel_is_404(client, make_shop):
    assert client.get("/v1/shop/channels/myspace/webhook").status_code == 404
    shop = make_shop("bebe")
    assert shop.post("/channels/myspace/simulate", {"text": "x"}).status_code == 404


# ------------------------------------------------------------------ unified inbox / orders / quota
def test_unified_inbox_orders_and_comments_across_channels(client, make_shop, graph, ig, zl, th, db):
    shop, ig_id = all_channels(client, make_shop)
    fb_post(client, msg_event(PAGE, "fbuser", "Tã quần size XXL giá bao nhiêu?"))
    ig_post(client, fixtures.instagram_message(ig_id, "iguser", "Tã quần size XXL giá bao nhiêu?"))
    zalo_post(client, fixtures.zalo_event(OA, "zuser", "Tã quần size XXL giá bao nhiêu?"))
    ig_post(client, fixtures.instagram_comment(ig_id, "ic1", "igc", "Tã quần XXL giá?"))
    threads_post(client, fixtures.threads_reply("17841400000000001", "tr1", "thu", "Tã quần XXL giá?"))

    convs = shop.get("/conversations").json()["conversations"]
    assert {c["platform"] for c in convs} == {"facebook", "instagram", "zalo"}
    assert {c["channel"] for c in convs} == {"messenger", "instagram", "zalo"}  # raw value stays backwards compatible
    for p in ("facebook", "instagram", "zalo"):
        only = shop.get("/conversations", params={"channel": p}).json()["conversations"]
        assert only and {c["platform"] for c in only} == {p}
    assert shop.get("/conversations", params={"channel": "threads"}).json()["conversations"] == []
    q = shop.get("").json()["quota"]
    assert q["used"] == 5  # 3 DMs + Instagram comment + Threads reply: ONE shared counter

    comments = shop.get("/comments").json()["comments"]
    assert {c["channel"] for c in comments} == {"instagram", "threads"}
    assert [c["channel"] for c in shop.get("/comments", params={"channel": "threads"}).json()["comments"]] == ["threads"]


def test_orders_from_every_channel_share_one_list(client, make_shop, graph, ig, zl, db):
    shop, ig_id = all_channels(client, make_shop)
    msg = "Lấy 1 gói tã quần size XXL. Tên Lan, sđt 0912345678, địa chỉ 12 Nguyễn Trãi Hà Nội"
    fb_post(client, msg_event(PAGE, "fbuser", msg))
    ig_post(client, fixtures.instagram_message(ig_id, "iguser", msg))
    zalo_post(client, fixtures.zalo_event(OA, "zuser", msg))
    orders = shop.get("/orders").json()["orders"]
    assert sorted(o["channel"] for o in orders) == ["facebook", "instagram", "zalo"]
    assert sorted(o["source"] for o in orders) == ["instagram", "messenger", "zalo"]
    assert [o["channel"] for o in shop.get("/orders", params={"channel": "facebook"}).json()["orders"]] == ["facebook"]
    csv = shop.get("/orders.csv").text
    assert csv.splitlines()[0].endswith(",channel") and "instagram" in csv and "facebook" in csv
    assert shop.get("").json()["new_orders"] == 3


def test_quota_exhaustion_is_enforced_across_channels(client, make_shop, graph, ig, zl, th, db):
    shop, ig_id = all_channels(client, make_shop)
    shop.set_plan(db, "free")  # 300 / month
    db.add(ShopUsageMonthly(shop_id=shop.id, period=period_of(datetime.now(timezone.utc)), ai_replies=299))
    db.commit()
    ok = ig_post(client, fixtures.instagram_message(ig_id, "iguser", "Tã quần size XXL giá bao nhiêu?")).json()["results"][0]
    assert ok["status"] == "replied"
    over = zalo_post(client, fixtures.zalo_event(OA, "zuser", "Tã quần size XXL giá bao nhiêu?")).json()["results"][0]
    assert over["status"] == "quota_exhausted"
    assert "nhân viên" in zl.of("send_cs_text")[-1]["text"]
    skipped = ig_post(client, fixtures.instagram_comment(ig_id, "qc", "igc", "Tã quần XXL giá?")).json()["results"][0]
    assert skipped["status"] == "skipped_quota"
    fb = fb_post(client, msg_event(PAGE, "fbuser", "Tã quần size XXL giá bao nhiêu?")).json()["results"][0]
    assert fb["status"] == "quota_exhausted"
    assert shop.get("").json()["quota"]["exhausted"]


def test_handoffs_from_any_channel_show_in_needs_human(client, make_shop, ig, zl, th, db):
    shop, ig_id = all_channels(client, make_shop)
    ig_post(client, fixtures.instagram_message(ig_id, "iguser", "cho mình gặp nhân viên"))
    zalo_post(client, fixtures.zalo_event(OA, "zuser", "mình muốn khiếu nại đơn hàng"))
    assert shop.get("").json()["needs_human"] == 2
    needs = shop.get("/conversations", params={"status": "needs_human"}).json()["conversations"]
    assert {c["platform"] for c in needs} == {"instagram", "zalo"}


def test_playground_stays_out_of_the_unified_inbox(client, make_shop):
    shop = make_shop("bebe")
    shop.post("/playground", {"message": "Tã quần XXL giá?"})
    assert shop.get("/conversations").json()["conversations"] == []


def test_reply_to_conversation_of_disconnected_channel_is_409(client, make_shop, zl, db):
    shop = make_shop("bebe")
    connect_zalo(client, shop, OA)
    zalo_post(client, fixtures.zalo_event(OA, "zuser", "Tã quần XXL giá?"))
    conv = db.query(ShopConversation).one()
    shop.c.delete(f"/v1/shop/shops/{shop.id}/channels/zalo", headers=shop.h)
    assert shop.post(f"/conversations/{conv.id}/reply", {"text": "hi"}).status_code == 409


def test_customer_erasure_covers_every_channel(client, make_shop, zl, db):
    shop = make_shop("bebe")
    connect_zalo(client, shop, OA)
    zalo_post(client, fixtures.zalo_event(OA, "zuser", "Tã quần XXL giá?"))
    r = shop.c.delete(f"/v1/shop/shops/{shop.id}/customers/zuser", headers=shop.h)
    assert r.json()["deleted_conversations"] == 1 and db.query(ShopConversation).count() == 0


# ------------------------------------------------------------------ mock mode end-to-end + live guards
@pytest.mark.parametrize("key", KEYS)
def test_simulate_runs_each_channel_end_to_end_in_mock_mode(client, make_shop, graph, ig, zl, th, key):
    shop = make_shop("bebe")
    assert shop.post(f"/channels/{key}/simulate", {"text": "Tã quần XXL giá?"}).status_code == 409  # not connected
    shop.connect_page(PAGE)
    shop.post("/channels/instagram/connect", {})
    connect_zalo(client, shop, OA)
    connect_threads(client, shop)
    kind = "comment" if key == "threads" else "message"
    r = shop.post(f"/channels/{key}/simulate", {"kind": kind, "text": "Tã quần size XXL giá bao nhiêu?"})
    assert r.status_code == 200, r.text
    assert r.json()["results"][0]["status"] == "replied"
    sent = {"facebook": graph.of("send_message"), "instagram": ig.of("send_message"), "zalo": zl.of("send_cs_text"),
            "threads": th.of("publish")}[key]
    assert sent


def test_simulate_is_refused_in_live_mode(client, make_shop, monkeypatch):
    shop = make_shop("bebe")
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    r = shop.post("/channels/zalo/simulate", {"text": "x"})
    assert r.status_code == 409 and r.json()["code"] == "unsupported"


def test_live_clients_are_only_selected_in_live_mode(monkeypatch):
    for setter in (set_ig_client, set_zalo_client, set_threads_client):
        setter(None)
    assert isinstance(get_ig_client(), MockInstagramClient)
    from app.shop.channels.threads import MockThreadsClient
    from app.shop.channels.zalo import MockZaloClient

    assert isinstance(get_zalo_client(), MockZaloClient) and isinstance(get_threads_client(), MockThreadsClient)
    for setter in (set_ig_client, set_zalo_client, set_threads_client):
        setter(None)
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    assert isinstance(get_ig_client(), LiveInstagramClient)
    assert isinstance(get_zalo_client(), LiveZaloClient) and isinstance(get_threads_client(), LiveThreadsClient)
    for setter in (set_ig_client, set_zalo_client, set_threads_client):
        setter(None)


def test_instagram_live_client_wire_format():
    calls = []

    def transport(method, url, payload, headers):
        calls.append((method, url, payload, headers))
        return {"instagram_business_account": {"id": "1784", "username": "u"}, "id": "X", "status_code": "FINISHED", "permalink": "https://p"}

    c = LiveInstagramClient(transport)
    c.send_message("PAGETOK", "PAGE1", "IGSID1", "xin chào", None)
    m, url, body, headers = calls[0]
    assert url == "https://graph.facebook.com/v27.0/PAGE1/messages" and headers == {"Authorization": "Bearer PAGETOK"}
    assert body == {"recipient": {"id": "IGSID1"}, "message": {"text": "xin chào"}, "messaging_type": "RESPONSE"}
    c.send_message("PAGETOK", "PAGE1", "IGSID1", "trễ", "HUMAN_AGENT")
    assert calls[1][2]["messaging_type"] == "MESSAGE_TAG" and calls[1][2]["tag"] == "HUMAN_AGENT"
    c.private_reply("T", "IG1", "CMT1", "hello")
    assert calls[2][1].endswith("/v27.0/IG1/messages") and calls[2][2]["recipient"] == {"comment_id": "CMT1"}
    c.reply_comment("T", "CMT1", "cảm ơn")
    assert calls[3][1].endswith("/v27.0/CMT1/replies") and calls[3][2] == {"message": "cảm ơn"}
    assert c.discover_account("T", "PAGE1")["id"] == "1784"
    assert "instagram_business_account" in calls[4][1] and "access_token" not in calls[4][1]
    c.create_container("T", "IG1", {"image_url": "https://x/a.jpg", "caption": "c"})
    assert calls[5][1].endswith("/v27.0/IG1/media")
    c.media_publish("T", "IG1", "CONT1")
    assert calls[6][1].endswith("/v27.0/IG1/media_publish") and calls[6][2] == {"creation_id": "CONT1"}
    assert c.container_status("T", "CONT1")["status_code"] == "FINISHED"
    assert all(h == {"Authorization": "Bearer T"} or h == {"Authorization": "Bearer PAGETOK"} for _, _, _, h in calls)
