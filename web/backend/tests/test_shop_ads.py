"""Facebook Ads assistant: metrics summary, AI proposals, and the PAUSED-only spend guardrail."""

import pytest

from app.main import app
from app.shop.models import ShopAdDraft, ShopOrder
from app.shop.services.facebook.graph import (
    GraphError, GuardrailViolation, LiveGraph, MockGraph, assert_paused,
)

PAGE = "100069381623482"
INSIGHTS = [
    {"campaign_name": "Thanh lý tã", "spend": "300000", "impressions": "12000", "clicks": "340",
     "actions": [{"action_type": "onsite_conversion.messaging_conversation_started_7d", "value": "30"}]},
    {"campaign_name": "BVS Beauty Hip", "spend": "200000", "impressions": "8000", "clicks": "100",
     "actions": [{"action_type": "onsite_conversion.messaging_conversation_started_7d", "value": "10"},
                 {"action_type": "link_click", "value": "100"}]},
]


@pytest.fixture()
def ads_shop(client, make_shop, graph):
    shop = make_shop("bebe")  # pilot shops are Pro
    shop.connect_page(PAGE)
    graph.insights["campaign"] = INSIGHTS
    r = shop.post("/ads/account", {"ad_account_id": "act_123456789", "access_token": "EAAB-ads-token-9999"})
    assert r.status_code == 200, r.text
    return shop


def test_connect_ad_account_normalises_id_and_hides_token(ads_shop, db):
    acct = ads_shop.get("").json()["ad_account"]
    assert acct == {"ad_account_id": "123456789", "name": "Mock Ad Account", "currency": "VND",
                    "status": "connected", "token_set": True}
    from app.shop.models import ShopAdAccount
    assert db.query(ShopAdAccount).one().token_enc.startswith("enc:v1:")


def test_ads_summary_aggregates_metrics_in_vietnamese(ads_shop, db):
    db.add(ShopOrder(shop_id=ads_shop.id, customer_name="A", phone="0900000001", total_amount=100000))
    db.add(ShopOrder(shop_id=ads_shop.id, customer_name="B", phone="0900000002", total_amount=100000))
    db.add(ShopOrder(shop_id=ads_shop.id, customer_name="C", phone="0900000003", total_amount=1, status="canceled"))
    db.commit()
    data = ads_shop.get("/ads/summary", params={"date_preset": "last_7d"}).json()
    t = data["totals"]
    assert t["spend"] == 500000 and t["impressions"] == 20000 and t["clicks"] == 440
    assert t["messages"] == 40 and t["cost_per_message"] == 12500
    assert t["orders"] == 2 and t["cost_per_order"] == 250000
    assert data["rows"][0]["cost_per_message"] == 10000
    s = data["summary_vi"]
    assert "7 ngày qua" in s and "500.000đ" in s and "12.500đ/tin nhắn" in s and "250.000đ/đơn" in s
    assert "Thanh lý tã" in s  # best campaign by cost per message


def test_ads_summary_validates_inputs_and_requires_account(client, make_shop, ads_shop):
    assert ads_shop.get("/ads/summary", params={"level": "galaxy"}).status_code == 400
    assert ads_shop.get("/ads/summary", params={"date_preset": "forever"}).status_code == 400
    other = make_shop("huyenco", headers=ads_shop.h)
    r = other.get("/ads/summary")
    assert r.status_code == 409 and r.json()["code"] == "no_ad_account"


def test_ads_locked_on_free_plan(client, ads_shop, db):
    ads_shop.set_plan(db, "free")
    r = ads_shop.get("/ads/summary")
    assert r.status_code == 402 and r.json()["code"] == "plan_required"
    assert ads_shop.post("/ads/proposals").status_code == 402


def test_proposals_use_catalog_prices_and_are_paused(ads_shop):
    props = ads_shop.post("/ads/proposals", {"goal": "tăng đơn"}).json()["proposals"]
    assert 1 <= len(props) <= 3
    assert all(p["status"] == "PAUSED" and p["daily_budget"] <= 1_000_000 for p in props)
    assert any("149.000đ" in p["copy"]["headline"] for p in props)


def test_huyenco_proposal_drives_traffic_to_website(client, make_shop, graph):
    shop = make_shop("huyenco")
    p = shop.post("/ads/proposals").json()["proposals"][0]
    assert p["objective"] == "OUTCOME_TRAFFIC" and p["copy"]["link"] == "https://huyenco.net"


def test_create_draft_creates_campaign_adset_ad_all_paused(ads_shop, graph, db):
    proposal = ads_shop.post("/ads/proposals").json()["proposals"][0]
    r = ads_shop.post("/ads/drafts", proposal)
    assert r.status_code == 200, r.text
    d = r.json()["draft"]
    assert d["status"] == "PAUSED" and d["fb_campaign_id"] and d["fb_adset_id"] and d["fb_ad_id"]
    for op in ("create_campaign", "create_adset", "create_ad"):
        calls = graph.of(op)
        assert len(calls) == 1 and calls[0]["params"]["status"] == "PAUSED", op
    assert graph.of("create_adset")[0]["params"]["campaign_id"] == d["fb_campaign_id"]
    assert ads_shop.get("/ads/drafts").json()["drafts"][0]["id"] == d["id"]
    assert db.query(ShopAdDraft).one().status == "PAUSED"


def test_client_cannot_smuggle_an_active_status(ads_shop, graph):
    proposal = ads_shop.post("/ads/proposals").json()["proposals"][0]
    proposal["status"] = "ACTIVE"
    r = ads_shop.post("/ads/drafts", proposal)
    assert r.status_code == 422 and r.json()["code"] == "guardrail"
    assert graph.of("create_campaign") == []


def test_daily_budget_cap_enforced(ads_shop, graph):
    proposal = ads_shop.post("/ads/proposals").json()["proposals"][0]
    proposal["daily_budget"] = 5_000_000
    r = ads_shop.post("/ads/drafts", proposal)
    assert r.status_code == 422 and r.json()["code"] == "budget_cap"
    proposal["daily_budget"] = 0
    assert ads_shop.post("/ads/drafts", proposal).status_code == 422
    assert graph.of("create_campaign") == []


def test_partial_failure_keeps_created_objects_paused_and_reports(ads_shop, graph, db):
    proposal = ads_shop.post("/ads/proposals").json()["proposals"][0]
    graph.fail_next = "create_adset"
    r = ads_shop.post("/ads/drafts", proposal)
    assert r.status_code == 502 and "TẠM DỪNG" in r.json()["detail"]
    d = db.query(ShopAdDraft).one()
    assert d.fb_campaign_id and not d.fb_adset_id and d.status == "PAUSED"


def test_there_is_no_route_that_activates_or_resumes_ads():
    shop_paths = [p for p in app.openapi()["paths"] if p.startswith("/v1/shop")]
    assert shop_paths, "shop routes must be mounted"
    for p in shop_paths:
        assert not any(w in p.lower() for w in ("activate", "resume", "enable", "unpause", "launch", "start"))


@pytest.mark.parametrize("status", ["ACTIVE", "active", "ENABLED", ""])
def test_graph_layer_rejects_non_paused_ad_objects(status):
    g = MockGraph()
    with pytest.raises(GuardrailViolation):
        g.create_campaign("t", "1", {"name": "x", "status": status})
    with pytest.raises(GuardrailViolation):
        g.create_adset("t", "1", {"name": "x", "status": status})
    with pytest.raises(GuardrailViolation):
        g.create_ad("t", "1", {"name": "x", "status": status})
    assert g.calls == []


def test_missing_status_defaults_to_paused():
    assert assert_paused({"name": "x"})["status"] == "PAUSED"
    g = MockGraph()
    g.create_campaign("t", "1", {"name": "x"})
    assert g.calls[0]["params"]["status"] == "PAUSED"


def test_live_graph_uses_bearer_header_and_never_sends_active():
    sent = []

    def transport(method, url, payload, headers):
        sent.append((method, url, payload, headers))
        return {"id": "42"}

    g = LiveGraph(transport)
    g.create_campaign("SECRET-TOKEN", "act_9", {"name": "c", "objective": "OUTCOME_TRAFFIC"})
    method, url, payload, headers = sent[0]
    assert method == "POST" and url.endswith("/act_9/campaigns")
    assert payload["status"] == "PAUSED"
    assert headers["Authorization"] == "Bearer SECRET-TOKEN" and "SECRET-TOKEN" not in url
    with pytest.raises(GuardrailViolation):
        g.create_ad("SECRET-TOKEN", "9", {"name": "a", "status": "ACTIVE"})
    assert len(sent) == 1, "the rejected ACTIVE ad must never reach the network"


def test_live_graph_wraps_transport_errors():
    def transport(*a):
        raise RuntimeError("HTTP 400: bad")

    with pytest.raises(GraphError):
        LiveGraph(transport).send_message("t", "1", "hi")


def test_live_graph_endpoints_match_graph_api_contract():
    sent = []

    def transport(method, url, payload, headers):
        sent.append((method, url.split("v21.0/")[1], payload))
        return {"is_published": True, "data": []}

    g = LiveGraph(transport)
    g.send_message("t", "PSID", "hi")
    g.private_reply("t", "123", "123_456", "dm")
    g.reply_comment("t", "123_456", "pub")
    g.publish_post("t", "777", "msg", scheduled_unix=1900000000)
    g.is_post_published("t", "777_1")
    g.subscribe_page("t", "777", ["messages", "feed"])
    g.ads_insights("t", "55", "campaign", "last_7d")
    by_path = {(m, p.split("?")[0]): pl for m, p, pl in sent}
    assert by_path[("POST", "me/messages")]["messaging_type"] == "RESPONSE"
    assert by_path[("POST", "123/messages")] == {"recipient": {"comment_id": "123_456"}, "message": {"text": "dm"}}
    assert by_path[("POST", "123_456/comments")] == {"message": "pub"}
    feed = by_path[("POST", "777/feed")]
    assert feed["published"] is False and feed["scheduled_publish_time"] == 1900000000
    assert by_path[("POST", "777/subscribed_apps")] == {"subscribed_fields": "messages,feed"}
    assert ("GET", "act_55/insights") in by_path
