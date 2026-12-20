"""Customer Support inbox: curated demo threads + owner reply/draft without live CS scopes."""

from __future__ import annotations


def test_support_inbox_seed_is_idempotent_and_replyable(client, make_shop, db):
    shop = make_shop("bebe")
    r1 = shop.post("/crm/support-inbox-demo")
    assert r1.status_code == 200, r1.text
    body = r1.json()
    assert body["seeded"] is True and body["conversations"] >= 4 and body["messages"] >= 8

    r2 = shop.post("/crm/support-inbox-demo")
    assert r2.status_code == 200 and r2.json() == {"seeded": False, "conversations": 0, "messages": 0}

    convs = shop.get("/conversations").json()["conversations"]
    support = [c for c in convs if c["psid"].startswith("demo-support-")]
    assert len(support) >= 4
    assert any(c["platform"] == "tiktok_shop" for c in support)
    assert any(c["status"] == "needs_human" for c in support)

    target = next(c for c in support if c["status"] == "needs_human")
    thread = shop.get(f"/conversations/{target['id']}").json()
    assert len(thread["messages"]) >= 2
    assert thread["messages"][0]["role"] == "customer"

    draft = shop.post(f"/conversations/{target['id']}/draft")
    assert draft.status_code == 200, draft.text
    assert "draft" in draft.json()

    reply = shop.post(f"/conversations/{target['id']}/reply", {"text": "Dạ shop kiểm tra tồn kho và phí ship giúp bạn ngay ạ."})
    assert reply.status_code == 200, reply.text
    msgs = shop.get(f"/conversations/{target['id']}").json()["messages"]
    assert msgs[-1]["role"] == "owner"
    assert "tồn kho" in msgs[-1]["text"]


def test_tiktok_env_aliases_and_configured(monkeypatch):
    from app.shop.channels.tiktok_shop import config

    monkeypatch.delenv("NANA_TIKTOK_APP_KEY", raising=False)
    monkeypatch.delenv("NANA_TIKTOK_APP_SECRET", raising=False)
    monkeypatch.delenv("NANA_TIKTOK_SERVICE_ID", raising=False)
    monkeypatch.setenv("TIKTOK_SHOP_APP_KEY", "alias-key")
    monkeypatch.setenv("TIKTOK_SHOP_APP_SECRET", "alias-secret")
    monkeypatch.setenv("TIKTOK_SHOP_SERVICE_ID", "alias-service")
    monkeypatch.setenv("NANA_SHOP_MODE", "live")

    assert config.app_key() == "alias-key"
    assert config.app_secret() == "alias-secret"
    assert config.service_id() == "alias-service"
    assert config.is_configured() is True
    assert config.missing_config() == []
