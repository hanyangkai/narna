"""Pages & posts, comment-to-DM automation, and the Facebook Services Registry."""

from datetime import datetime, timedelta, timezone

import pytest
from conftest import comment_event, fb_post

from app.shop.models import ShopComment, ShopConversation, ShopPage, ShopPost, Shop
from app.shop.services.facebook import WebhookContext, registry
from app.shop.services.facebook.registry import AVAILABLE, FacebookService, ServiceSpec

BEBE_PAGE = "100069381623482"
HC_PAGE = "1524703890722861"


# ------------------------------------------------------------------ pages
def test_connect_page_stores_token_encrypted_and_subscribes_webhooks(client, make_shop, graph, db):
    shop = make_shop("bebe")
    page = shop.connect_page(BEBE_PAGE, token="EAAB-secret-token-WXYZ")
    assert page["status"] == "connected" and page["token_last4"] == "WXYZ"
    assert "EAAB-secret" not in str(page)
    row = db.query(ShopPage).filter_by(page_id=BEBE_PAGE).one()
    assert row.token_enc.startswith("enc:v1:") and "EAAB-secret" not in row.token_enc
    sub = graph.of("subscribe_page")[0]
    assert sub["fields"] == ["messages", "messaging_postbacks", "feed"]


def test_page_cannot_be_claimed_by_another_shop_and_plan_limits_apply(client, make_shop, owner, other_owner, db, monkeypatch):
    from app.shop.plans import PLANS

    monkeypatch.setitem(PLANS["free"], "max_pages", 1)
    a = make_shop("bebe")
    a.connect_page(BEBE_PAGE)
    other = client.post("/v1/shop/shops", json={"name": "Shop B"}, headers=other_owner["headers"]).json()["shop"]
    r = client.post(f"/v1/shop/shops/{other['id']}/pages", json={"page_id": BEBE_PAGE, "access_token": "t"},
                    headers=other_owner["headers"])
    assert r.status_code == 409 and r.json()["code"] == "page_taken"
    # the cap applies
    r1 = client.post(f"/v1/shop/shops/{other['id']}/pages", json={"page_id": "111", "access_token": "t"},
                     headers=other_owner["headers"])
    assert r1.status_code == 200
    r2 = client.post(f"/v1/shop/shops/{other['id']}/pages", json={"page_id": "222", "access_token": "t"},
                     headers=other_owner["headers"])
    assert r2.status_code == 402 and r2.json()["code"] == "plan_limit"


def test_connect_page_rejects_bad_input_and_graph_failure(client, make_shop, graph):
    shop = make_shop("bebe")
    assert shop.post("/pages", {"page_id": "abc", "access_token": "t"}).status_code == 400
    graph.fail_next = "get_page"
    r = shop.post("/pages", {"page_id": BEBE_PAGE, "access_token": "t"})
    assert r.status_code == 502 and r.json()["code"] == "graph_error"


# ------------------------------------------------------------------ posts
def test_draft_publish_flow(client, make_shop, graph, db):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    post = shop.post("/posts", {"message": "Thanh lý tã quần 139k"}).json()["post"]
    assert post["status"] == "draft" and graph.of("publish_post") == []
    pub = shop.post(f"/posts/{post['id']}/publish").json()["post"]
    assert pub["status"] == "published" and pub["fb_post_id"]
    call = graph.of("publish_post")[0]
    assert call["page_id"] == BEBE_PAGE and call["scheduled_unix"] is None
    assert shop.post(f"/posts/{post['id']}/publish").status_code == 409  # already published


def test_schedule_validates_window_and_uses_native_facebook_scheduling(client, make_shop, graph, db):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    pid = shop.post("/posts", {"message": "Sale cuối tuần"}).json()["post"]["id"]
    now = datetime.now(timezone.utc)
    too_soon = shop.post(f"/posts/{pid}/schedule", {"scheduled_at": (now + timedelta(minutes=2)).isoformat()})
    assert too_soon.status_code == 422 and too_soon.json()["code"] == "bad_schedule_time"
    too_far = shop.post(f"/posts/{pid}/schedule", {"scheduled_at": (now + timedelta(days=45)).isoformat()})
    assert too_far.status_code == 422
    when = now + timedelta(hours=3)
    ok = shop.post(f"/posts/{pid}/schedule", {"scheduled_at": when.isoformat()})
    assert ok.status_code == 200 and ok.json()["post"]["status"] == "scheduled"
    assert graph.of("publish_post")[-1]["scheduled_unix"] == int(when.timestamp())


def test_scheduled_post_becomes_published_once_facebook_confirms(client, make_shop, graph, db):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    pid = shop.post("/posts", {"message": "Hello"}).json()["post"]["id"]
    when = datetime.now(timezone.utc) + timedelta(hours=1)
    shop.post(f"/posts/{pid}/schedule", {"scheduled_at": when.isoformat()})
    assert shop.get("/posts").json()["posts"][0]["status"] == "scheduled"
    row = db.get(ShopPost, pid)
    row.scheduled_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db.commit()
    assert shop.get("/posts").json()["posts"][0]["status"] == "published"


def test_publish_without_connected_page_or_on_graph_error(client, make_shop, graph):
    shop = make_shop("bebe")
    pid = shop.post("/posts", {"message": "x"}).json()["post"]["id"]
    r = shop.post(f"/posts/{pid}/publish")
    assert r.status_code == 409 and r.json()["code"] == "no_page"
    shop.connect_page(BEBE_PAGE)
    graph.fail_next = "publish_post"
    r = shop.post(f"/posts/{pid}/publish")
    assert r.status_code == 502
    assert [p["status"] for p in shop.get("/posts").json()["posts"]] == ["failed"]


def test_empty_post_rejected(client, make_shop):
    shop = make_shop("bebe")
    assert shop.post("/posts", {"message": "   "}).status_code == 400


# ------------------------------------------------------------------ comment -> DM
def comment(client, text, cid="c1", uid="u1", page=BEBE_PAGE, **kw):
    r = fb_post(client, comment_event(page, cid, uid, text, **kw))
    assert r.status_code == 200, r.text
    return r.json()["results"][0]


def test_price_comment_gets_public_reply_and_private_dm_with_product_details(client, make_shop, graph, db):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    graph.commenters["c1"] = "psid-77"
    res = comment(client, "giá sao shop ơi, tã quần size XXL")
    assert res["status"] == "replied" and res["dm_sent"] is True
    pr = graph.of("private_reply")[0]
    assert pr["comment_id"] == "c1" and "139.000đ" in pr["text"]
    pub = graph.of("reply_comment")[0]
    assert pub["comment_id"] == "c1" and "inbox" in pub["text"].lower()
    conv = db.query(ShopConversation).filter_by(psid="psid-77").one()
    assert conv.last_customer_at is not None
    row = db.query(ShopComment).filter_by(comment_id="c1").one()
    assert row.status == "replied" and row.dm_sent
    # follow-up Messenger message from the same person continues the same conversation
    from conftest import msg_event
    fb_post(client, msg_event(BEBE_PAGE, "psid-77", "mình lấy 1 bịch nhé"))
    assert db.query(ShopConversation).filter_by(psid="psid-77").count() == 1


def test_generic_price_comment_sends_catalog(client, make_shop, graph):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    comment(client, "ib giá")
    text = graph.of("private_reply")[0]["text"]
    assert "149.000đ" in text and "28.000đ" in text


def test_huyenco_comment_gets_site_link_not_a_reading(client, make_shop, graph):
    shop = make_shop("huyenco")
    shop.connect_page(HC_PAGE)
    comment(client, "xem lá số cho mình với", page=HC_PAGE)
    text = graph.of("private_reply")[0]["text"]
    assert "https://huyenco.net" in text and "Mình không tự luận giải" in text


def test_comment_without_buying_intent_is_ignored(client, make_shop, graph):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    assert comment(client, "đẹp quá 😍")["status"] == "ignored"
    assert graph.of("private_reply") == [] and graph.of("reply_comment") == []


@pytest.mark.parametrize("text,reason", [
    ("giá bao nhiêu http://spam.xyz/win", "link"),
    ("giá giá giá aaaaaaaaaaaa", "repeated_chars"),
    ("ib giá casino nhà cái uy tín", "spam_words"),
])
def test_spam_comments_are_filtered(client, make_shop, graph, text, reason):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    res = comment(client, text)
    assert res["status"] == "skipped_spam" and res["reason"] == reason
    assert graph.of("private_reply") == []


def test_per_user_hourly_rate_limit(client, make_shop, graph):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    statuses = [comment(client, "giá sao", cid=f"c{i}", uid="same-user")["status"] for i in range(5)]
    assert statuses == ["replied"] * 3 + ["skipped_spam"] * 2


def test_comment_dedupe_own_page_and_nested_replies(client, make_shop, graph):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    assert comment(client, "giá sao", cid="dup")["status"] == "replied"
    assert comment(client, "giá sao", cid="dup")["status"] == "duplicate"
    assert comment(client, "giá sao", cid="own", uid=BEBE_PAGE)["reason"] == "own_comment"
    assert comment(client, "giá sao", cid="nested", parent_id="other_comment")["reason"] == "nested_reply"
    assert len(graph.of("private_reply")) == 1


def test_comment_with_unknown_topic_is_flagged_not_answered(client, make_shop, graph, db):
    from app.shop.addons import telegram

    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    shop.put("/addons/telegram", {"enabled": True, "config": {"bot_token": "1:A", "chat_id": "9"}})
    res = comment(client, "ship về Hải Phòng bao nhiêu shop?")
    assert res["status"] == "needs_human" and res["reason"] == "unknown_shipping"
    assert graph.of("private_reply") == [] and graph.of("reply_comment") == []
    assert any(m["event"] == "handoff" for m in telegram.OUTBOX)
    assert shop.get("/comments").json()["comments"][0]["status"] == "needs_human"


def test_comment_automation_respects_quota(client, make_shop, graph, db):
    from app.shop.plans import FREE_SESSION_MICROS
    from app.shop.usage import get_billing

    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    s = db.get(Shop, shop.id)
    s.plan = "free"
    s.plan_expires_at = None
    s.is_trial = False
    row = get_billing(db, s)
    row.session_started_at = datetime.now(timezone.utc)
    row.session_used_micros = FREE_SESSION_MICROS
    db.commit()
    assert comment(client, "giá sao shop")["status"] == "skipped_quota"
    assert graph.of("private_reply") == []


def test_private_reply_failure_is_recorded_and_not_counted(client, make_shop, graph, db):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    graph.fail_next = "private_reply"
    res = comment(client, "giá sao shop")
    assert res["status"] == "error" and res["dm_sent"] is False
    from app.shop.usage import quota_status
    assert quota_status(db, db.get(Shop, shop.id))["used"] == 0


# ------------------------------------------------------------------ registry / capability manifest
def test_capability_manifest_lists_live_and_planned_services(client, make_shop):
    shop = make_shop("huyenco")
    shop.connect_page(HC_PAGE)
    data = shop.get("/facebook/capabilities").json()
    by_key = {s["key"]: s for s in data["services"]}
    assert list(by_key) == ["messenger", "feed", "pages", "ads", "insights", "lead_ads", "capi", "catalog", "reels", "reviews"]
    for key in ("messenger", "feed", "pages"):
        assert by_key[key]["status"] == "available" and by_key[key]["enabled"] is True and by_key[key]["mode"] == "mock"
    assert by_key["ads"]["status"] == "available" and by_key["ads"]["connected"] is False and by_key["ads"]["enabled"] is False
    for key in ("insights", "lead_ads", "capi", "catalog", "reels", "reviews"):
        assert by_key[key]["status"] == "planned" and by_key[key]["enabled"] is False and by_key[key]["mode"] is None
    assert data["subscribed_fields"] == ["messages", "messaging_postbacks", "feed"]
    assert "leads_retrieval" in by_key["lead_ads"]["permissions"]


def test_manifest_reflects_plan_and_connection_state(client, make_shop, db):
    shop = make_shop("huyenco")
    shop.set_plan(db, "free")
    ads = next(s for s in shop.get("/facebook/capabilities").json()["services"] if s["key"] == "ads")
    assert ads["plan_allowed"] is False
    shop.set_plan(db, "pro")
    ads = next(s for s in shop.get("/facebook/capabilities").json()["services"] if s["key"] == "ads")
    assert ads["plan_allowed"] is True


def test_planned_webhook_fields_are_acknowledged_but_inert(client, make_shop, graph):
    shop = make_shop("huyenco")
    shop.connect_page(HC_PAGE)
    ev = {"object": "page", "entry": [{"id": HC_PAGE, "changes": [
        {"field": "leadgen", "value": {"leadgen_id": "1"}}, {"field": "ratings", "value": {}},
        {"field": "mention", "value": {}}]}]}
    res = fb_post(client, ev).json()["results"]
    assert [r["status"] for r in res] == ["planned_not_implemented", "planned_not_implemented", "ignored_field"]
    assert graph.calls and all(c["op"] != "send_message" for c in graph.calls)


def test_new_service_plugs_in_without_touching_core(client, make_shop, db):
    """The extension contract: register a service -> manifest, webhook routing and field subscription follow."""
    seen = []

    class InsightsLike(FacebookService):
        spec = ServiceSpec("zz_test_service", "Test", "t", AVAILABLE, ("p",), ("zz_field",), None, "page")

        def handle_webhook(self, ctx: WebhookContext, field, event):
            seen.append((ctx.shop.id, field, event))
            return {"status": "handled"}

    svc = InsightsLike()
    registry.register(svc)
    try:
        shop = make_shop("huyenco")
        shop.connect_page(HC_PAGE)
        assert "zz_field" in registry.subscribed_fields()
        assert any(s["key"] == "zz_test_service" and s["enabled"] for s in shop.get("/facebook/capabilities").json()["services"])
        res = fb_post(client, {"object": "page", "entry": [{"id": HC_PAGE, "changes": [{"field": "zz_field", "value": {"a": 1}}]}]})
        assert res.json()["results"] == [{"status": "handled"}] and seen[0][1] == "zz_field"
    finally:
        registry._services.pop("zz_test_service")
    assert "zz_field" not in registry.subscribed_fields()


def test_one_failing_handler_does_not_drop_other_events(client, make_shop, graph, monkeypatch):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    from app.shop.services.facebook.messenger import MessengerService

    def boom(self, ctx, field, ev):
        if ev["message"]["text"] == "boom":
            raise RuntimeError("kaboom")
        return orig(self, ctx, field, ev)

    orig = MessengerService.handle_webhook
    monkeypatch.setattr(MessengerService, "handle_webhook", boom)
    from conftest import msg_event
    ev = msg_event(BEBE_PAGE, "a", "boom")
    ev["entry"][0]["messaging"].append(msg_event(BEBE_PAGE, "b", "alo")["entry"][0]["messaging"][0])
    res = fb_post(client, ev).json()["results"]
    assert res[0]["status"] == "error" and res[1]["status"] == "replied"
