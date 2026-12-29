"""Instagram adapter (professional account linked to a Page): webhook, DM, comments, windows, publishing."""

import json
from datetime import datetime, timedelta, timezone

from channel_helpers import *  # noqa: F401,F403  (autouse fixtures + helpers)
from channel_helpers import PAGE, connect_instagram, post_json
from conftest import APP_SECRET, sign

from app.shop.channels import fixtures
from app.shop.channels.base import split_utf8
from app.shop.models import ShopComment, ShopConversation, ShopMessage, ShopOrder, ShopUsageMonthly
from app.shop.usage import period_of

WEBHOOK = "/v1/shop/channels/instagram/webhook"


def ig_hook(client, payload, secret=APP_SECRET):
    body = json.dumps(payload).encode()
    headers = {"X-Hub-Signature-256": sign(body, secret)} if secret is not None else {}
    return post_json(client, WEBHOOK, payload, headers, raw=body)


def setup(make_shop):
    shop = make_shop("bebe")
    acct = connect_instagram(shop)
    return shop, acct["account"]["external_id"]


# ------------------------------------------------------------------ connect + webhook auth
def test_connect_discovers_account_and_merges_webhook_fields(client, make_shop, ig, db):
    shop = make_shop("bebe")
    shop.connect_page(PAGE)
    acct = shop.post("/channels/instagram/connect", {}).json()["account"]
    assert acct["external_id"] == f"ig_{PAGE}" and acct["channel"] == "instagram" and acct["status"] == "connected"
    sub = ig.of("subscribe_page")[-1]
    # Facebook's own fields must survive: subscribing REPLACES the Page's field list on Meta's side
    assert {"messages", "messaging_postbacks", "feed", "comments"} <= set(sub["fields"])
    listing = {c["key"]: c for c in shop.c.get(f"/v1/shop/shops/{shop.id}/channels", headers=shop.h).json()["channels"]}
    assert listing["instagram"]["status"] == "connected"


def test_connect_requires_page_and_supports_manual_id(client, make_shop, ig):
    shop = make_shop("bebe")
    r = shop.post("/channels/instagram/connect", {})
    assert r.status_code == 409 and r.json()["code"] == "no_page"
    shop.connect_page(PAGE)
    ig.fail_next = "discover_account"
    r = shop.post("/channels/instagram/connect", {})
    assert r.status_code == 409 and r.json()["code"] == "no_instagram"
    ig.fail_next = "discover_account"
    r = shop.post("/channels/instagram/connect", {"ig_user_id": "17841400111122223"})
    assert r.status_code == 200 and r.json()["account"]["external_id"] == "17841400111122223"


def test_instagram_account_cannot_be_hijacked_by_another_shop(client, make_shop, owner, other_owner, ig):
    a = make_shop("bebe")
    connect_instagram(a)
    b = make_shop("huyenco", headers=other_owner["headers"])
    b.connect_page("1524703890722861")
    ig.account = {"id": f"ig_{PAGE}", "username": "dup"}
    r = b.post("/channels/instagram/connect", {})
    assert r.status_code == 409 and r.json()["code"] == "account_taken"


def test_webhook_verification_and_signature(client, make_shop):
    setup(make_shop)
    ok = client.get(WEBHOOK, params={"hub.mode": "subscribe", "hub.verify_token": "test-verify-token", "hub.challenge": "42"})
    assert ok.status_code == 200 and ok.text == "42"
    assert client.get(WEBHOOK, params={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "1"}).status_code == 403
    payload = fixtures.instagram_message("x", "y", "hi")
    assert ig_hook(client, payload, secret=None).status_code == 401
    assert ig_hook(client, payload, secret="wrong").status_code == 403
    assert ig_hook(client, payload).status_code == 200


def test_ig_specific_secret_overrides_facebook_secret(client, make_shop, monkeypatch):
    setup(make_shop)
    monkeypatch.setenv("NANA_IG_APP_SECRET", "ig-only-secret")
    payload = fixtures.instagram_message("x", "y", "hi")
    assert ig_hook(client, payload, secret=APP_SECRET).status_code == 403
    assert ig_hook(client, payload, secret="ig-only-secret").status_code == 200


# ------------------------------------------------------------------ DMs
def test_dm_gets_priced_reply_and_counts_toward_shared_quota(client, make_shop, ig, db):
    shop, ig_id = setup(make_shop)
    r = ig_hook(client, fixtures.instagram_message(ig_id, "igsid1", "Tã quần size XXL giá bao nhiêu shop?"))
    res = r.json()["results"][0]
    assert res["status"] == "replied" and res["channel"] == "instagram"
    sent = ig.of("send_message")[-1]
    assert sent["page_id"] == PAGE and sent["recipient_id"] == "igsid1" and sent["tag"] is None
    assert "139.000đ" in sent["text"]
    conv = db.query(ShopConversation).one()
    assert conv.channel == "instagram" and conv.page_pk is not None
    assert db.query(ShopUsageMonthly).filter(ShopUsageMonthly.period == period_of(datetime.now(timezone.utc))).one().ai_replies == 1


def test_quota_is_shared_across_messenger_and_instagram(client, make_shop, ig, graph, db):
    from conftest import fb_post, msg_event

    shop, ig_id = setup(make_shop)
    fb_post(client, msg_event(PAGE, "psid1", "Tã quần size XXL giá bao nhiêu?"))
    ig_hook(client, fixtures.instagram_message(ig_id, "igsid1", "Tã quần size XXL giá bao nhiêu?"))
    q = shop.get("").json()["quota"]
    assert q["session"]["percent"] > 0 and q["week"]["percent"] > 0
    assert q["exhausted"] is False
    assert {c.channel for c in db.query(ShopConversation)} == {"messenger", "instagram"}


def test_instagram_order_is_tagged_with_channel(client, make_shop, ig, db):
    shop, ig_id = setup(make_shop)
    ig_hook(client, fixtures.instagram_message(
        ig_id, "igsid9", "Lấy 1 gói tã quần size XXL. Tên Lan, sđt 0912345678, địa chỉ 12 Nguyễn Trãi Hà Nội"))
    order = db.query(ShopOrder).one()
    assert order.source == "instagram"
    orders = shop.get("/orders").json()["orders"]
    assert orders[0]["channel"] == "instagram"
    assert shop.get("/orders", params={"channel": "instagram"}).json()["orders"]
    assert shop.get("/orders", params={"channel": "facebook"}).json()["orders"] == []


def test_echo_deleted_unknown_account_and_duplicates_are_ignored(client, make_shop, ig, db):
    shop, ig_id = setup(make_shop)
    echo = fixtures.instagram_message(ig_id, ig_id, "tin của shop")
    assert ig_hook(client, echo).json()["results"][0]["reason"] == "echo"
    flagged = fixtures.instagram_message(ig_id, "igsid1", "x", is_echo=True)
    assert ig_hook(client, flagged).json()["results"][0]["reason"] == "echo"
    gone = fixtures.instagram_message(ig_id, "igsid1", "", is_deleted=True)
    assert ig_hook(client, gone).json()["results"][0]["reason"] == "deleted"
    unknown = fixtures.instagram_message("999", "igsid1", "hi")
    assert ig_hook(client, unknown).json()["results"][0]["reason"] == "unknown_account"
    first = fixtures.instagram_message(ig_id, "igsid2", "Tã quần XXL giá?", mid="dup-mid")
    assert ig_hook(client, first).json()["results"][0]["status"] == "replied"
    assert ig_hook(client, first).json()["results"][0]["status"] == "duplicate"
    assert len(ig.of("send_message")) == 1


def test_attachment_hands_off_to_human(client, make_shop, ig, db):
    shop, ig_id = setup(make_shop)
    ev = fixtures.instagram_message(ig_id, "igsid3", "", attachments=[{"type": "image", "payload": {"url": "https://x/y.jpg"}}])
    assert ig_hook(client, ev).json()["results"][0]["status"] == "handoff"
    assert shop.get("").json()["needs_human"] == 1


def test_long_replies_are_split_under_the_1000_byte_limit(make_shop, ig, db):
    from app.shop.channels import registry
    from app.shop.channels.base import ChannelAccountRef

    shop, ig_id = setup(make_shop)
    adapter = registry.get("instagram")
    ref = adapter.accounts(db, shop.id)[0]
    text = "\n".join(f"• Dòng {i}: tã quần size XXL giá 139.000đ rất tiết kiệm cho bé" for i in range(40))
    adapter.send_text(ref, "igsid1", text)
    calls = ig.of("send_message")
    assert len(calls) >= 2 and all(len(c["text"].encode()) <= 1000 for c in calls)
    assert "".join(c["text"] for c in calls).replace("\n", "").replace(" ", "") == text.replace("\n", "").replace(" ", "")


def test_split_utf8_never_breaks_a_character():
    word = "ệ" * 700  # 3 bytes each, no spaces
    chunks = split_utf8(word, 1000)
    assert all(len(c.encode()) <= 1000 for c in chunks) and "".join(chunks) == word


# ------------------------------------------------------------------ comments
def test_comment_gets_private_reply_and_public_reply(client, make_shop, ig, db):
    shop, ig_id = setup(make_shop)
    r = ig_hook(client, fixtures.instagram_comment(ig_id, "c1", "igsid5", "Tã quần XXL giá bao nhiêu shop?"))
    assert r.json()["results"][0]["status"] == "replied"
    pr = ig.of("private_reply")[-1]
    assert pr["ig_user_id"] == ig_id and pr["comment_id"] == "c1" and "139.000đ" in pr["text"]
    assert ig.of("reply_comment")[-1]["comment_id"] == "c1"
    row = db.query(ShopComment).one()
    assert row.comment_id == "ig:c1" and row.dm_sent
    comments = shop.get("/comments").json()["comments"]
    assert comments[0]["channel"] == "instagram"
    assert shop.get("/comments", params={"channel": "facebook"}).json()["comments"] == []
    conv = db.query(ShopConversation).one()
    assert conv.channel == "instagram"


def test_comment_edge_cases(client, make_shop, ig, db):
    shop, ig_id = setup(make_shop)
    own = ig_hook(client, fixtures.instagram_comment(ig_id, "c2", ig_id, "Tã quần XXL giá 139k")).json()["results"][0]
    assert own["reason"] == "own_comment"
    nested = ig_hook(client, fixtures.instagram_comment(ig_id, "c3", "igsid6", "giá bao nhiêu", parent_id="c1")).json()["results"][0]
    assert nested["reason"] == "nested_reply"
    spam = ig_hook(client, fixtures.instagram_comment(ig_id, "c4", "igsid7", "ib mình nhận kèo http://spam.example")).json()["results"][0]
    assert spam["status"] in ("skipped_spam", "ignored")
    live = fixtures.instagram_comment(ig_id, "c5", "igsid8", "giá bao nhiêu")
    live["entry"][0]["changes"][0]["field"] = "live_comments"
    assert ig_hook(client, live).json()["results"][0]["reason"] == "live_comment_not_automated"
    assert not ig.of("private_reply")


def test_private_reply_failure_is_recorded_and_not_counted(client, make_shop, ig, db):
    shop, ig_id = setup(make_shop)
    ig.fail_next = "private_reply"
    res = ig_hook(client, fixtures.instagram_comment(ig_id, "c6", "igsid9", "Tã quần XXL giá?")).json()["results"][0]
    q = shop.get("").json()["quota"]
    assert res["status"] == "error" and q["session"]["percent"] == 0 and q["week"]["percent"] == 0


def test_instagram_login_style_comment_payload_is_understood(client, make_shop, ig):
    shop, ig_id = setup(make_shop)
    payload = {"object": "instagram", "entry": [{"id": ig_id, "time": 1, "changes": [{"field": "comments", "value": {
        "id": "c7", "from": {"id": "igsid10", "username": "u"}, "text": "Tã quần XXL giá?", "media": {"id": "m1"}}}]}]}
    assert ig_hook(client, payload).json()["results"][0]["status"] == "replied"


# ------------------------------------------------------------------ windows
def _conv(db, **kw):
    conv = db.query(ShopConversation).filter(ShopConversation.channel == "instagram").one()
    for k, v in kw.items():
        setattr(conv, k, v)
    db.commit()
    return conv


def _open_conv(client, ig_id):
    ig_hook(client, fixtures.instagram_message(ig_id, "igsidW", "Tã quần XXL giá?"))


def test_owner_reply_inside_24h_is_plain_and_pauses_bot(client, make_shop, ig, db):
    shop, ig_id = setup(make_shop)
    _open_conv(client, ig_id)
    conv = _conv(db)
    r = shop.post(f"/conversations/{conv.id}/reply", {"text": "Dạ em Hà đây ạ"})
    assert r.status_code == 200
    last = ig.of("send_message")[-1]
    assert last["tag"] is None and last["recipient_id"] == "igsidW"
    assert shop.get(f"/conversations/{conv.id}").json()["conversation"]["bot_paused"]


def test_owner_reply_after_24h_uses_human_agent_only_when_enabled(client, make_shop, ig, db, monkeypatch):
    shop, ig_id = setup(make_shop)
    _open_conv(client, ig_id)
    conv = _conv(db, last_customer_at=datetime.now(timezone.utc) - timedelta(hours=30))
    r = shop.post(f"/conversations/{conv.id}/reply", {"text": "Dạ xin lỗi em trả lời trễ ạ"})
    assert r.status_code == 409 and "24 giờ" in r.json()["detail"]
    monkeypatch.setenv("NANA_HUMAN_AGENT_ENABLED", "1")
    r = shop.post(f"/conversations/{conv.id}/reply", {"text": "Dạ xin lỗi em trả lời trễ ạ"})
    assert r.status_code == 200
    assert ig.of("send_message")[-1]["tag"] == "HUMAN_AGENT"
    meta = json.loads(db.query(ShopMessage).filter(ShopMessage.role == "owner").one().meta_json)
    assert meta["human_agent"] is True


def test_owner_reply_after_7_days_is_never_allowed(client, make_shop, ig, db, monkeypatch):
    monkeypatch.setenv("NANA_HUMAN_AGENT_ENABLED", "1")
    shop, ig_id = setup(make_shop)
    _open_conv(client, ig_id)
    conv = _conv(db, last_customer_at=datetime.now(timezone.utc) - timedelta(days=8))
    assert shop.post(f"/conversations/{conv.id}/reply", {"text": "hi"}).status_code == 409


def test_bot_never_uses_the_human_agent_tag(client, make_shop, ig, db, monkeypatch):
    monkeypatch.setenv("NANA_HUMAN_AGENT_ENABLED", "1")
    shop, ig_id = setup(make_shop)
    for i in range(3):
        ig_hook(client, fixtures.instagram_message(ig_id, f"igsid{i}", "Tã quần XXL giá?"))
    assert all(c["tag"] is None for c in ig.of("send_message"))


def test_comment_only_conversation_allows_just_the_private_reply(client, make_shop, ig, db):
    shop, ig_id = setup(make_shop)
    ig_hook(client, fixtures.instagram_comment(ig_id, "c8", "igsidC", "Tã quần XXL giá?"))
    conv = _conv(db)
    r = shop.post(f"/conversations/{conv.id}/reply", {"text": "thêm một tin nữa"})
    assert r.status_code == 409 and "1 tin nhắn" in r.json()["detail"]
    ig_hook(client, fixtures.instagram_message(ig_id, "igsid_of_c8", "Cho mình đặt nhé"))
    r = shop.post(f"/conversations/{conv.id}/reply", {"text": "Dạ shop lên đơn ngay ạ"})
    assert r.status_code == 200


# ------------------------------------------------------------------ publishing
def test_publish_image_post(client, make_shop, ig, db):
    shop, ig_id = setup(make_shop)
    r = shop.post("/channels/instagram/publish", {"kind": "post", "text": "Tã mới về #ta", "image_url": "https://cdn.example/a.jpg"})
    assert r.status_code == 200, r.text
    post = r.json()["post"]
    assert post["status"] == "published" and post["permalink"].startswith("https://www.instagram.com/")
    cont = ig.of("create_container")[-1]
    assert cont["ig_user_id"] == ig_id and cont["params"]["image_url"].endswith("a.jpg") and cont["params"]["caption"]
    assert ig.of("media_publish")[-1]["creation_id"] == "igcont_1"
    assert shop.get("/channels/posts", params={"channel": "instagram"}).json()["posts"][0]["id"] == post["id"]


def test_publish_validation(client, make_shop, ig):
    shop, _ = setup(make_shop)
    cases = [
        {"kind": "post", "text": "x", "image_url": "https://cdn.example/a.png"},   # JPEG only
        {"kind": "post", "text": "x", "image_url": "http://cdn.example/a.jpg"},    # https only
        {"kind": "post", "text": "x"},                                              # image required
        {"kind": "reel", "text": "x"},                                              # video required
        {"kind": "post", "text": "x" * 2201, "image_url": "https://cdn.example/a.jpg"},
        {"kind": "post", "text": " ".join(f"#t{i}" for i in range(31)), "image_url": "https://cdn.example/a.jpg"},
        {"kind": "story", "text": "x", "image_url": "https://cdn.example/a.jpg"},
    ]
    for body in cases:
        r = shop.post("/channels/instagram/publish", body)
        assert r.status_code == 422, (body, r.text)
    assert not ig.of("create_container")


def test_reel_processing_then_refresh_publishes(client, make_shop, ig):
    shop, _ = setup(make_shop)
    ig.statuses = ["IN_PROGRESS", "IN_PROGRESS", "IN_PROGRESS"]
    r = shop.post("/channels/instagram/publish", {"kind": "reel", "text": "Reel mới", "video_url": "https://cdn.example/v.mp4"})
    post = r.json()["post"]
    assert post["status"] == "processing" and not ig.of("media_publish")
    assert ig.of("create_container")[-1]["params"]["media_type"] == "REELS"
    ig.statuses = ["FINISHED"]
    done = shop.post(f"/channels/posts/{post['id']}/refresh").json()["post"]
    assert done["status"] == "published" and ig.of("media_publish")


def test_reel_processing_error_marks_post_failed(client, make_shop, ig):
    shop, _ = setup(make_shop)
    ig.statuses = ["ERROR"]
    r = shop.post("/channels/instagram/publish", {"kind": "reel", "text": "r", "video_url": "https://cdn.example/v.mp4"})
    assert r.status_code == 502
    assert shop.get("/channels/posts").json()["posts"][0]["status"] == "failed"


def test_daily_publish_cap(client, make_shop, ig, monkeypatch):
    monkeypatch.setenv("NANA_CHANNEL_POSTS_PER_DAY_CAP", "2")
    shop, _ = setup(make_shop)
    body = {"kind": "post", "text": "x", "image_url": "https://cdn.example/a.jpg"}
    assert shop.post("/channels/instagram/publish", body).status_code == 200
    assert shop.post("/channels/instagram/publish", body).status_code == 200
    r = shop.post("/channels/instagram/publish", body)
    assert r.status_code == 429 and r.json()["code"] == "rate_limited"


def test_disconnect_stops_processing(client, make_shop, ig):
    shop, ig_id = setup(make_shop)
    assert shop.c.delete(f"/v1/shop/shops/{shop.id}/channels/instagram", headers=shop.h).json()["disconnected"] == 1
    res = ig_hook(client, fixtures.instagram_message(ig_id, "igsid1", "hi")).json()["results"][0]
    assert res["reason"] == "unknown_account" and not ig.of("send_message")
