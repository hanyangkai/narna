"""Add-on architecture: core works standalone; Telegram is optional, isolated and secret-safe."""

import json

from conftest import fb_post, msg_event

from app.shop import security
from app.shop.addons import ADDONS, telegram
from app.shop.models import ShopAddon, ShopOrder

PAGE = "100069381623482"
TG = {"enabled": True, "config": {"bot_token": "123456:ABC-secret", "chat_id": "-1001"}}
ORDER_MSG = "mình lấy 1 bịch băng vệ sinh Comfy Night, tên Hoa, sđt 0911222333, địa chỉ 1 Trần Hưng Đạo Hà Nội"


def bebe(make_shop):
    s = make_shop("bebe")
    s.connect_page(PAGE)
    return s


def test_core_flow_works_with_no_addons_configured(client, make_shop, db, graph):
    bebe(make_shop)
    r = fb_post(client, msg_event(PAGE, "c1", ORDER_MSG)).json()["results"][0]
    assert r["status"] == "replied" and db.query(ShopOrder).count() == 1
    assert telegram.OUTBOX == []


def test_telegram_disabled_does_not_dispatch_but_enabled_does(client, make_shop, db):
    shop = bebe(make_shop)
    shop.put("/addons/telegram", {**TG, "enabled": False})
    fb_post(client, msg_event(PAGE, "c1", ORDER_MSG))
    assert telegram.OUTBOX == []

    shop.put("/addons/telegram", TG)
    fb_post(client, msg_event(PAGE, "c2", ORDER_MSG.replace("0911222333", "0911222444")))
    assert [m["event"] for m in telegram.OUTBOX] == ["new_order"]
    m = telegram.OUTBOX[0]
    assert m["chat_id"] == "-1001" and "0911222444" in m["text"] and "Comfy Night" in m["text"]
    assert "65.000đ" in m["text"]


def test_telegram_receives_human_handoff_alerts(client, make_shop):
    shop = bebe(make_shop)
    shop.put("/addons/telegram", TG)
    fb_post(client, msg_event(PAGE, "angry", "cho mình gặp nhân viên ngay"))
    alert = telegram.OUTBOX[0]
    assert alert["event"] == "handoff" and "gặp nhân viên" in alert["text"]


def test_secrets_are_encrypted_at_rest_and_masked_in_api(client, make_shop, db):
    shop = bebe(make_shop)
    out = shop.put("/addons/telegram", TG).json()["addon"]
    assert out["enabled"] and out["config"]["bot_token"].endswith("cret") and "123456" not in out["config"]["bot_token"]
    assert out["config"]["chat_id"] == "-1001"
    row = db.query(ShopAddon).one()
    assert "ABC-secret" not in row.config_enc and row.config_enc.startswith("enc:v1:")
    # UI echoing the masked value must not overwrite the stored secret
    shop.put("/addons/telegram", {"enabled": True, "config": {"bot_token": out["config"]["bot_token"], "chat_id": "-1002"}})
    fb_post(client, msg_event(PAGE, "c9", "gặp nhân viên"))
    assert telegram.OUTBOX[-1]["chat_id"] == "-1002"
    live_cfg = json.loads(security.decrypt(db.query(ShopAddon).one().config_enc))
    assert live_cfg["bot_token"] == "123456:ABC-secret"


def test_enabling_requires_config(client, make_shop):
    shop = bebe(make_shop)
    r = shop.put("/addons/telegram", {"enabled": True})
    assert r.status_code == 422
    r = shop.put("/addons/telegram", {"enabled": True, "config": {"bot_token": "x", "chat_id": ""}})
    assert r.status_code == 422


def test_stub_addons_expose_config_slots_but_cannot_be_enabled(client, make_shop):
    shop = bebe(make_shop)
    listing = {a["key"]: a for a in shop.get("/addons").json()["addons"]}
    assert set(listing) == {"telegram", "zalo_oa", "webhook_export"}
    assert listing["telegram"]["implemented"] and not listing["zalo_oa"]["implemented"]
    assert [f["name"] for f in listing["zalo_oa"]["config_fields"]] == ["oa_id", "access_token"]
    r = shop.put("/addons/zalo_oa", {"enabled": True, "config": {"oa_id": "1", "access_token": "t"}})
    assert r.status_code == 409
    assert shop.put("/addons/nope", {"enabled": True}).status_code == 404


def test_premium_addon_slots_are_plan_gated_but_telegram_is_free(client, make_shop, db):
    shop = bebe(make_shop)
    shop.set_plan(db, "free")
    assert shop.put("/addons/telegram", TG).status_code == 200
    listing = {a["key"]: a for a in shop.get("/addons").json()["addons"]}
    assert listing["telegram"]["plan_allowed"] and not listing["webhook_export"]["plan_allowed"]


def test_failing_addon_never_breaks_the_core_reply_or_order(client, make_shop, db, graph, monkeypatch):
    shop = bebe(make_shop)
    shop.put("/addons/telegram", TG)

    def boom(self, cfg, event, payload):
        raise RuntimeError("telegram is down")

    monkeypatch.setattr(telegram.TelegramAddon, "dispatch", boom)
    r = fb_post(client, msg_event(PAGE, "c1", ORDER_MSG)).json()["results"][0]
    assert r["status"] == "replied" and r["order_id"]
    assert graph.of("send_message"), "customer still got the reply"


def test_live_telegram_uses_bot_api_via_transport(monkeypatch):
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.setenv("NANA_SHOP_SECRET_KEY", "k")
    calls = []
    telegram.set_transport(lambda m, url, payload, headers: calls.append((m, url, payload)) or {"ok": True})
    try:
        res = ADDONS["telegram"].dispatch({"bot_token": "1:T", "chat_id": "5"}, "quota_warning",
                                          {"shop_name": "S", "used": 700, "remaining": 100})
    finally:
        telegram.set_transport(None)
    assert res["mode"] == "live"
    assert calls[0][1] == "https://api.telegram.org/bot1:T/sendMessage"
    assert calls[0][2]["chat_id"] == "5" and "hạn mức" in calls[0][2]["text"].lower()


def test_telegram_test_endpoint(client, make_shop):
    shop = bebe(make_shop)
    assert shop.post("/addons/telegram/test").status_code == 409  # not enabled yet
    shop.put("/addons/telegram", TG)
    assert shop.post("/addons/telegram/test").status_code == 200
    assert telegram.OUTBOX[-1]["event"] == "handoff"
