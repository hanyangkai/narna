"""Threads adapter: OAuth, replies (webhook + polling), public answers, publishing, insights. No DMs exist."""

import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from channel_helpers import *  # noqa: F401,F403
from channel_helpers import THREADS_SECRET, connect_threads, post_json
from conftest import sign

from app.shop import security
from app.shop.channels import fixtures
from app.shop.channels.base import ChannelError
from app.shop.channels.threads import LiveThreadsClient, normalize_insights, threads_text_len
from app.shop.models import ShopChannelAccount, ShopComment, ShopConversation

WEBHOOK = "/v1/shop/channels/threads/webhook"
OWNER = "17841400000000001"  # id returned by the mock profile call


def th_hook(client, payload, secret=THREADS_SECRET):
    body = json.dumps(payload).encode()
    headers = {"X-Hub-Signature-256": sign(body, secret)} if secret is not None else {}
    return post_json(client, WEBHOOK, payload, headers, raw=body)


def setup(client, make_shop):
    shop = make_shop("bebe")
    connect_threads(client, shop)
    return shop


# ------------------------------------------------------------------ connect + webhook auth
def test_oauth_flow_exchanges_for_long_lived_token(client, make_shop, th, db):
    shop = make_shop("bebe")
    out = shop.post("/channels/threads/oauth/connect-url").json()
    q = parse_qs(urlparse(out["authorize_url"]).query)
    assert urlparse(out["authorize_url"]).netloc == "threads.com"
    assert q["client_id"] == ["990602627938098"] and q["response_type"] == ["code"] and q["state"] == [out["state"]]
    assert set(q["scope"][0].split(",")) == {"threads_basic", "threads_content_publish", "threads_read_replies",
                                              "threads_manage_replies", "threads_manage_insights"}
    cb = client.get(f"/v1/shop/channels/threads/oauth/callback?code=AQBx123%23_&state={out['state']}", follow_redirects=False)
    assert "oauth=ok" in cb.headers["location"]
    assert [c["op"] for c in th.calls[:3]] == ["exchange_code", "long_lived", "profile"]
    assert th.of("exchange_code")[0]["code"] == "AQBx123"  # '#_' suffix stripped
    row = db.query(ShopChannelAccount).one()
    assert security.decrypt(row.token_enc) == "mock_threads_long_lived" and row.name == "@mock_shop"
    exp = row.token_expires_at if row.token_expires_at.tzinfo else row.token_expires_at.replace(tzinfo=timezone.utc)
    assert exp - datetime.now(timezone.utc) > timedelta(days=59)
    assert shop.post("/channels/threads/oauth/connect-url").status_code == 200  # reconnect flow is allowed


def test_webhook_verify_and_signature(client, make_shop):
    setup(client, make_shop)
    ok = client.get(WEBHOOK, params={"hub.mode": "subscribe", "hub.verify_token": "threads-verify", "hub.challenge": "77"})
    assert ok.text == "77"
    assert client.get(WEBHOOK, params={"hub.mode": "subscribe", "hub.verify_token": "x", "hub.challenge": "1"}).status_code == 403
    ev = fixtures.threads_reply(OWNER, "r0", "khach", "hi")
    assert th_hook(client, ev, secret=None).status_code == 401
    assert th_hook(client, ev, secret="wrong").status_code == 403
    assert th_hook(client, ev).status_code == 200


# ------------------------------------------------------------------ replies
def test_price_question_gets_one_public_reply_and_no_dm(client, make_shop, th, db):
    shop = setup(client, make_shop)
    res = th_hook(client, fixtures.threads_reply(OWNER, "r1", "khach1", "Tã quần XXL giá bao nhiêu shop?")).json()["results"][0]
    assert res["status"] == "replied" and res["channel"] == "threads" and res["dm_sent"] is False
    cont = th.of("create_container")[-1]
    assert cont["user_id"] == OWNER and cont["params"]["media_type"] == "TEXT" and cont["params"]["reply_to_id"] == "r1"
    assert "139.000đ" in cont["params"]["text"] and len(cont["params"]["text"]) <= 500
    assert th.of("publish")
    assert db.query(ShopConversation).count() == 0  # Threads has no inbox: replies live in the comments list
    row = db.query(ShopComment).one()
    assert row.comment_id == "threads:r1" and row.status == "replied" and row.reply_text
    c = shop.get("/comments", params={"channel": "threads"}).json()["comments"]
    assert c[0]["channel"] == "threads" and c[0]["status"] == "replied"
    q = shop.get("").json()["quota"]
    assert "session" in q and "week" in q and q["percent"] >= 0


def test_public_answer_is_trimmed_to_500_chars_on_line_boundaries(client, make_shop, th):
    shop = setup(client, make_shop)
    th_hook(client, fixtures.threads_reply(OWNER, "r2", "khach2", "Cho mình xin bảng giá với shop"))
    text = th.of("create_container")[-1]["params"]["text"]
    assert threads_text_len(text) <= 500 and text.startswith("Dạ") and text.endswith("(Trợ lý AI trả lời tự động)")


def test_unknown_question_goes_to_human_not_public_guess(client, make_shop, th):
    shop = setup(client, make_shop)
    res = th_hook(client, fixtures.threads_reply(OWNER, "r3", "khach3", "shop ơi giá bao nhiêu, có khiếu nại gì không")).json()["results"][0]
    assert res["status"] == "needs_human" and not th.of("create_container")


def test_own_nested_duplicate_and_unknown_owner(client, make_shop, th):
    setup(client, make_shop)
    own = th_hook(client, fixtures.threads_reply(OWNER, "r4", "mock_shop", "Tã quần XXL giá 139k")).json()["results"][0]
    assert own["reason"] == "own_comment"
    nested = th_hook(client, fixtures.threads_reply(OWNER, "r5", "khach5", "giá bao nhiêu", parent_id="r1")).json()["results"][0]
    assert nested["reason"] == "nested_reply"
    first = fixtures.threads_reply(OWNER, "r6", "khach6", "Tã quần XXL giá?")
    assert th_hook(client, first).json()["results"][0]["status"] == "replied"
    assert th_hook(client, first).json()["results"][0]["status"] == "duplicate"
    stranger = fixtures.threads_reply("424242", "r7", "khach7", "Tã quần XXL giá?")
    assert th_hook(client, stranger).json()["results"][0]["reason"] == "unknown_account"
    assert len(th.of("publish")) == 1


def test_other_webhook_fields_are_ignored(client, make_shop):
    setup(client, make_shop)
    ev = fixtures.threads_reply(OWNER, "r8", "k", "x")
    ev["values"]["field"] = "mentions"
    assert th_hook(client, ev).json()["results"][0]["reason"] == "field:mentions"


def test_reply_still_processing_is_recorded_as_error_not_counted(client, make_shop, th):
    shop = setup(client, make_shop)
    th.statuses = ["IN_PROGRESS"] * 5
    res = th_hook(client, fixtures.threads_reply(OWNER, "r9", "khach9", "Tã quần XXL giá?")).json()["results"][0]
    assert res["status"] == "error" and shop.get("").json()["quota"]["used"] == 0


def test_polling_sync_picks_up_replies_without_webhook(client, make_shop, th, db):
    shop = setup(client, make_shop)
    th.posts = [{"id": "post_a", "has_replies": True}, {"id": "post_b", "has_replies": False}]
    th.replies["post_a"] = [
        {"id": "pr1", "username": "khachA", "text": "Tã quần XXL giá bao nhiêu?", "replied_to": {"id": "post_a"}},
        {"id": "pr2", "username": "mock_shop", "text": "Dạ giá 139.000đ ạ", "replied_to": {"id": "pr1"}},
        {"id": "pr3", "username": "khachB", "text": "cảm ơn shop", "replied_to": {"id": "post_a"}},
    ]
    out = shop.post("/channels/threads/sync").json()["results"]
    statuses = {r["status"] for r in out}
    assert "replied" in statuses and len(th.of("publish")) == 1  # only the question is answered
    assert th.of("list_replies") and not th.of("list_replies")[0].get("post_b")
    again = shop.post("/channels/threads/sync").json()["results"]
    assert {r["status"] for r in again} <= {"duplicate", "ignored"}
    assert len(th.of("publish")) == 1


# ------------------------------------------------------------------ publish / insights
def test_publish_text_post_and_limits(client, make_shop, th):
    shop = setup(client, make_shop)
    r = shop.post("/channels/threads/publish", {"text": "Hàng mới về shop ơi 🎉"})
    assert r.status_code == 200, r.text
    post = r.json()["post"]
    assert post["status"] == "published" and post["permalink"].startswith("https://www.threads.com/")
    assert th.of("create_container")[-1]["params"] == {"media_type": "TEXT", "text": "Hàng mới về shop ơi 🎉"}
    assert shop.post("/channels/threads/publish", {"text": "a" * 501}).status_code == 422
    emoji = "😀" * 126  # 126 * 4 UTF-8 bytes = 504 > 500
    assert shop.post("/channels/threads/publish", {"text": emoji}).status_code == 422
    assert shop.post("/channels/threads/publish", {"text": ""}).status_code == 422
    assert shop.post("/channels/threads/publish", {"text": "x", "image_url": "http://insecure/a.jpg"}).status_code == 422
    assert shop.post("/channels/threads/publish", {"text": "x", "kind": "reel", "video_url": "https://v/x.mp4"}).status_code == 422


def test_publish_image_and_video_types(client, make_shop, th):
    shop = setup(client, make_shop)
    shop.post("/channels/threads/publish", {"text": "ảnh", "image_url": "https://cdn.example/a.jpg"})
    assert th.of("create_container")[-1]["params"]["media_type"] == "IMAGE"
    shop.post("/channels/threads/publish", {"text": "video", "video_url": "https://cdn.example/a.mp4"})
    assert th.of("create_container")[-1]["params"]["media_type"] == "VIDEO"


def test_publish_processing_then_refresh(client, make_shop, th):
    shop = setup(client, make_shop)
    th.statuses = ["IN_PROGRESS"] * 3
    post = shop.post("/channels/threads/publish", {"text": "đang xử lý"}).json()["post"]
    assert post["status"] == "processing"
    th.statuses = ["FINISHED"]
    assert shop.post(f"/channels/posts/{post['id']}/refresh").json()["post"]["status"] == "published"
    th.statuses = ["ERROR"]
    p2 = shop.post("/channels/threads/publish", {"text": "lỗi"})
    assert p2.status_code == 502


def test_insights_endpoint_normalizes_metrics(client, make_shop, th):
    shop = setup(client, make_shop)
    out = shop.get("/channels/threads/insights").json()["insights"]
    assert out == {"views": 1200, "likes": 85, "replies": 12, "reposts": 4, "quotes": 1, "followers_count": 340}
    assert normalize_insights([{"name": "views", "values": [{"value": 5}, {"value": 7}]}]) == {"views": 12}


def test_two_threads_accounts_have_their_own_insights(client, make_shop, th):
    shop = make_shop("bebe")
    connect_threads(client, shop)
    connect_threads(client, shop, code="mock-2")
    listing = {c["key"]: c for c in shop.c.get(f"/v1/shop/shops/{shop.id}/channels", headers=shop.h).json()["channels"]}
    assert len(listing["threads"]["accounts"]) == 2
    url = f"/v1/shop/shops/{shop.id}/channels/threads/insights?account_id="
    assert shop.c.get(url + "17841400000000002", headers=shop.h).status_code == 200
    assert shop.c.get(url + "nope", headers=shop.h).status_code == 409


def test_insights_require_a_connected_account(client, make_shop):
    shop = make_shop("bebe")
    assert shop.get("/channels/threads/insights").status_code == 409


def test_token_is_refreshed_when_close_to_expiry(client, make_shop, th, db):
    shop = setup(client, make_shop)
    row = db.query(ShopChannelAccount).one()
    row.token_expires_at = datetime.now(timezone.utc) + timedelta(days=3)
    db.commit()
    shop.post("/channels/threads/publish", {"text": "x"})
    assert th.of("refresh") and security.decrypt(db.query(ShopChannelAccount).one().token_enc) == "mock_threads_long_lived_refreshed"


# ------------------------------------------------------------------ capabilities honesty
def test_threads_declares_no_dms_and_owner_reply_is_refused(client, make_shop, db):
    from app.shop.channels.windows import WindowError, plan_owner_reply

    shop = make_shop("bebe")
    t = next(c for c in shop.c.get(f"/v1/shop/shops/{shop.id}/channels", headers=shop.h).json()["channels"] if c["key"] == "threads")
    caps = t["capabilities"]
    assert caps["inbound_messages"] is False and caps["reply_messages"] is False and caps["private_reply"] is False
    assert caps["inbound_comments"] and caps["reply_comments"] and caps["publish_post"] and caps["insights"]
    assert any(u["capability"] == "direct_messages" for u in t["unsupported"])

    class C:
        channel, last_customer_at = "threads", None

    with pytest.raises(WindowError) as e:
        plan_owner_reply(C(), datetime.now(timezone.utc))
    assert e.value.code == "no_direct_messages"


# ------------------------------------------------------------------ live wire format
def test_live_client_wire_format():
    gets, forms = [], []

    def transport(method, url, payload, headers):
        gets.append((method, url))
        return {"data": [{"id": "1"}], "id": "9", "permalink": "https://p"}

    def form(method, url, fields, headers):
        forms.append((method, url, fields))
        return {"id": "55", "access_token": "T", "user_id": 1}

    c = LiveThreadsClient(transport, form)
    c.create_container("TOK", "U1", {"media_type": "TEXT", "text": "hi", "reply_to_id": "R"})
    assert forms[0][1] == "https://graph.threads.com/v1.0/U1/threads"
    assert forms[0][2] == {"media_type": "TEXT", "text": "hi", "reply_to_id": "R", "access_token": "TOK"}
    c.publish("TOK", "U1", "C1")
    assert forms[1][1].endswith("/U1/threads_publish") and forms[1][2]["creation_id"] == "C1"
    c.list_replies("TOK", "M1")
    assert gets[0][1].startswith("https://graph.threads.com/v1.0/M1/replies?") and "access_token=TOK" in gets[0][1]
    c.refresh("LONG")
    assert "grant_type=th_refresh_token" in gets[1][1] and gets[1][1].startswith("https://graph.threads.com/refresh_access_token")
    c.long_lived("SHORT")
    assert "grant_type=th_exchange_token" in gets[2][1] and gets[2][1].startswith("https://graph.threads.com/access_token")
    c.exchange_code("CODE")
    assert forms[2][1] == "https://graph.threads.com/oauth/access_token" and forms[2][2]["grant_type"] == "authorization_code"


def test_threads_length_counts_emoji_as_bytes_but_not_vietnamese_letters():
    assert threads_text_len("Tã quần XXL giá rẻ ệ") == len("Tã quần XXL giá rẻ ệ")
    assert threads_text_len("😀") == 4 and threads_text_len("❤️") == 3 + 3  # heart + variation selector
    assert threads_text_len("a" * 500) == 500


def test_mock_mode_gives_each_shop_its_own_threads_user(client, make_shop, other_owner, th):
    a, b = make_shop("bebe"), make_shop("huyenco", headers=other_owner["headers"])
    for shop in (a, b):
        state = shop.post("/channels/threads/oauth/connect-url").json()["state"]
        cb = client.get(f"/v1/shop/channels/threads/oauth/callback?code=mock-{shop.id}&state={state}", follow_redirects=False)
        assert "oauth=ok" in cb.headers["location"], cb.headers["location"]
    ids = {s.get("/channels/threads/insights").json()["account"] for s in (a, b)}
    assert ids == {"@mock_shop"}  # same display name, different accounts: no cross-shop collision
