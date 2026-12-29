"""Contract between the /v1/shop API and the iOS client (apps/mobile-ios/NARNA/ShopCore).

Every response shape the iPhone app decodes is captured here from the REAL backend and compared with
the committed fixtures that the Swift unit tests decode. If the API changes shape this test fails until
the fixtures (and the Swift models) are updated:

    UPDATE_SHOP_FIXTURES=1 python -m pytest tests/test_shop_mobile_contract.py
"""

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import comment_event, fb_post, msg_event

FIXTURES = Path(__file__).resolve().parents[3] / "apps/mobile-ios/NARNA/ShopCoreTests/Fixtures"
PAGE = "100069381623482"
SEPAY = {"Authorization": "Apikey sepay-test-key"}

_TS = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(\+00:00|Z)?$")
_REF = re.compile(r"(?:NARNA\d{1,12}|NANA[A-Z0-9]{6})")


def normalize(value):
    if isinstance(value, dict):
        return {k: normalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize(v) for v in value]
    if isinstance(value, str):
        if _TS.match(value):
            return "2026-01-01T00:00:00+00:00"
        value = re.sub(r"uap_live_[\w-]+", "uap_live_FIXTURE", value)
        return _REF.sub("NANA234567", value)
    return value


class Recorder:
    def __init__(self):
        self.captured: dict[str, object] = {}

    def __call__(self, name, response, status=200):
        assert response.status_code == status, (name, response.status_code, response.text)
        self.captured[name] = normalize(response.json())
        return response.json()


@pytest.fixture()
def scenario(client, make_shop, db, graph):
    """Drive one realistic session through every endpoint the iPhone app calls."""
    rec = Recorder()
    shop = make_shop("bebe")
    h = shop.h
    rec("shops_list", client.get("/v1/shop/shops", headers=h))
    rec("presets", client.get("/v1/shop/presets"))
    rec("create_shop_preset", client.post("/v1/shop/shops", json={"preset": "huyenco"}, headers=h))
    rec("plans", client.get("/v1/shop/plans"))
    rec("signup", client.post("/v1/auth/signup", json={"email": "mobile@example.com", "name": "Chủ shop"}))

    # Agent workspace shapes decoded by the iPhone home, before inbox traffic fills activity.
    rec("workspace_session", shop.get("/session"))
    created_agent = rec("workspace_agent_created", shop.post("/agents", {
        "name": "Kịch bản sáng", "purpose": "Trả lời giá", "skill_key": "consult_close",
    }))
    created_task = rec("workspace_task_created", shop.post("/tasks", {
        "title": "Soạn câu trả lời giá",
        "detail": "Khách hỏi giá áo",
        "due_at": "2020-01-01T08:00:00+00:00",
        "assignee_agent_id": created_agent["agent"]["id"],
    }))
    rec("workspace_run_agent", shop.post(f"/tasks/{created_task['task']['id']}/run-agent"))
    rec("workspace_agents", shop.get("/agents"))
    rec("workspace_tasks", shop.get("/tasks"))
    rec("workspace_activity", shop.get("/activity"))
    rec("workspace_skills", shop.get("/skills"))
    rec("workspace_approvals", shop.get("/approvals"))
    rec("workspace_workforce", shop.get("/workforce"))

    rec("page_connect", shop.post("/pages", {"page_id": PAGE, "access_token": "EAAB-secret-token-1234"}))
    rec("pages", shop.get("/pages"))
    graph.commenters["c1"] = "psid-comment"
    fb_post(client, msg_event(PAGE, "cus-human", "cho mình gặp nhân viên"))
    fb_post(client, msg_event(PAGE, "cus-order", "lấy 2 tã quần size XXL, tên Lan, sđt 0912345678, địa chỉ 12 Ruby City 3 Long Biên"))
    fb_post(client, comment_event(PAGE, "c1", "u1", "giá sao shop", from_name="Mẹ Bắp"))
    fb_post(client, comment_event(PAGE, "c2", "u2", "xem tại http://spam.xyz giá", from_name="Spam"))

    rec("overview", shop.get(""))
    rec("capabilities", shop.get("/facebook/capabilities"))

    rec("chat_reply", shop.post("/assistant/chat", {"message": "Tóm tắt đơn hôm nay"}))
    rec("chat_history", shop.get("/assistant/history"))

    convs = rec("conversations", shop.get("/conversations"))
    rec("conversations_needs_human", shop.get("/conversations", params={"status": "needs_human"}))
    cid = next(c["id"] for c in convs["conversations"] if c["status"] == "needs_human")
    rec("thread", shop.get(f"/conversations/{cid}"))
    rec("takeover_on", shop.patch(f"/conversations/{cid}", {"human_takeover": True}))
    order_conv = next(c["id"] for c in convs["conversations"] if c["psid"] == "cus-order")
    rec("reply", shop.post(f"/conversations/{order_conv}/reply", {"text": "Dạ shop xác nhận đơn ạ"}))
    rec("comments", shop.get("/comments"))

    orders = rec("orders", shop.get("/orders"))
    oid = orders["orders"][0]["id"]
    rec("order_patch", shop.patch(f"/orders/{oid}", {"status": "confirmed"}))

    draft = rec("post_draft", shop.post("/posts", {"message": "Thanh lý tã quần 139k"}))
    rec("post_publish", shop.post(f"/posts/{draft['post']['id']}/publish"))
    d2 = rec("post_draft2", shop.post("/posts", {"message": "Sale cuối tuần"}))
    when = (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rec("post_schedule", shop.post(f"/posts/{d2['post']['id']}/schedule", {"scheduled_at": when}))
    rec("posts", shop.get("/posts"))

    graph.insights["campaign"] = [{
        "campaign_name": "Thanh lý tã", "spend": "300000", "impressions": "12000", "clicks": "340",
        "actions": [{"action_type": "onsite_conversion.messaging_conversation_started_7d", "value": "30"}]}]
    rec("ads_connect", shop.post("/ads/account", {"ad_account_id": "123456789", "access_token": "EAAB-ads-token"}))
    rec("ads_summary", shop.get("/ads/summary", params={"date_preset": "last_7d"}))
    props = rec("ads_proposals", shop.post("/ads/proposals", {"goal": ""}))
    rec("ads_draft_create", shop.post("/ads/drafts", props["proposals"][0]))
    rec("ads_drafts", shop.get("/ads/drafts"))

    rec("knowledge", shop.get("/knowledge"))
    k = shop.get("/knowledge").json()["knowledge"]
    k["opening_hours"] = "8h-21h"
    rec("knowledge_saved", shop.put("/knowledge", {"knowledge": k}))

    rec("addons", shop.get("/addons"))
    rec("addon_set", shop.put("/addons/telegram", {"enabled": True, "config": {"bot_token": "123:ABC-secret", "chat_id": "-100"}}))
    rec("addon_test", shop.post("/addons/telegram/test"))

    shop.set_plan(db, "free")
    inv = rec("invoice_created", shop.post("/billing/invoices", {"plan": "pro", "period": "month"}))["invoice"]
    rec("invoice_pending", shop.get(f"/billing/invoices/{inv['ref_code']}"))
    # Casso is the production webhook; SePay remains optional in tests when configured.
    client.post("/v1/shop/billing/webhooks/casso", headers={"secure-token": "casso-test-token"}, json={
        "error": 0,
        "data": {"id": "t1", "description": inv["ref_code"], "amount": inv["amount"]},
    })
    rec("invoice_paid", shop.get(f"/billing/invoices/{inv['ref_code']}"))
    return rec.captured


def test_ios_fixtures_match_the_live_api(scenario):
    update = os.environ.get("UPDATE_SHOP_FIXTURES") == "1"
    FIXTURES.mkdir(parents=True, exist_ok=True)
    stale = []
    for name, payload in scenario.items():
        path = FIXTURES / f"{name}.json"
        text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if update:
            path.write_text(text, encoding="utf-8")
        elif not path.exists() or path.read_text(encoding="utf-8") != text:
            stale.append(name)
    assert not stale, f"iOS fixtures out of date for {stale}; run with UPDATE_SHOP_FIXTURES=1 and update the Swift models"
    if not update:
        extra = {p.stem for p in FIXTURES.glob("*.json")} - set(scenario)
        assert not extra, f"orphan fixtures: {sorted(extra)}"


def test_ios_never_depends_on_an_activate_endpoint(scenario):
    """The iPhone ads screen is read-only + PAUSED drafts; the API it talks to has nothing that activates."""
    assert scenario["ads_draft_create"]["draft"]["status"] == "PAUSED"
    assert all(d["status"] == "PAUSED" for d in scenario["ads_drafts"]["drafts"])
