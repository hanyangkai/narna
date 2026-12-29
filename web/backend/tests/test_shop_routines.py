"""The four shop routines report stored records only, and scheduled work can read the shop."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from uap.agent_workflows import WorkflowStore
from uap.shop_work import read_shop_work, save_shop_work

from app.business_context import ask_files_for_org
from app.shop.knowledge import save_knowledge
from app.shop.models import Shop, ShopConversation, ShopOrder
from app.shop_routines import shop_texts
from app.tenants import tenant_workspace

NOW = datetime(2026, 12, 25, 1, 0, tzinfo=timezone.utc)  # 08:00 in Vietnam


def _account(client, label: str) -> tuple[dict[str, str], int]:
    body = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"}).json()
    return {"Authorization": f"Bearer {body['apiKey']}"}, int(body["orgId"])


def _shop(db, org_id: int) -> Shop:
    shop = Shop(org_id=org_id, name="Tiệm Na")
    db.add(shop)
    db.commit()
    return shop


def _order(db, shop, hours_ago: float, total: int, **extra) -> None:
    stamp = NOW - timedelta(hours=hours_ago)
    items = json.dumps([{"name": "Áo thun", "qty": 2, "unit_price": total // 2}])
    db.add(ShopOrder(**{"shop_id": shop.id, "items_json": items, "total_amount": total, "status": "completed", "created_at": stamp, **extra}))
    db.commit()


def _talk(db, shop, psid: str, hours_ago: float, **extra) -> ShopConversation:
    stamp = NOW - timedelta(hours=hours_ago)
    row = ShopConversation(**{"shop_id": shop.id, "psid": psid, "last_customer_at": stamp, "last_message_at": stamp, **extra})
    db.add(row)
    db.commit()
    return row


def test_no_shop_or_no_record_is_said_plainly(client, db):
    _headers, org_id = _account(client, "routine-empty")
    assert "Chưa có shop" in shop_texts(db, org_id, now=NOW)["orders_day"]
    _shop(db, org_id)
    texts = shop_texts(db, org_id, now=NOW)
    assert "Chưa có đơn nào được lưu" in texts["orders_day"] and " 0 đơn" not in texts["orders_day"]
    assert "chưa có ai để nhắc" in texts["follow_up"]
    assert "chưa có sản phẩm" in texts["low_stock"]
    assert texts["week_posts"] == ""


def test_order_report_covers_yesterday_in_vietnam_time(client, db):
    _headers, org_id = _account(client, "routine-orders")
    shop = _shop(db, org_id)
    _order(db, shop, 2, 900_000)  # 06:00 today
    _order(db, shop, 9, 300_000)  # 23:00 yesterday
    _order(db, shop, 20, 200_000, source="zalo", status="new")
    _order(db, shop, 21, 700_000, status="canceled")
    text = shop_texts(db, org_id, now=NOW)["orders_day"]
    assert "(24/12/2026) có **2 đơn**, doanh thu **500.000đ**" in text
    assert "Zalo: 1 đơn, 200.000đ" in text and "Áo thun (4)" in text
    assert "Đơn hủy: 1" in text and "chờ xác nhận: 1 đơn" in text


def test_quiet_customers_follow_each_reply_window(client, db):
    _headers, org_id = _account(client, "routine-quiet")
    shop = _shop(db, org_id)
    draft = json.dumps({"items": [{"name": "Áo polo", "qty": 1}]})
    _talk(db, shop, "a", 5, customer_name="Lan", order_draft_json=draft)
    _talk(db, shop, "b", 30, customer_name="Minh")
    _talk(db, shop, "c", 30, customer_name="Hoa", channel="zalo")
    _talk(db, shop, "d", 1, customer_name="Đang nói")
    _talk(db, shop, "e", 24 * 9, customer_name="Lâu rồi")
    _talk(db, shop, "f", 5, customer_name="Thử", channel="playground")
    buyer = _talk(db, shop, "g", 5, customer_name="Đã mua")
    _order(db, shop, 5, 100_000, conversation_id=buyer.id)
    can, late = shop_texts(db, org_id, now=NOW)["follow_up"].split("Đã quá hạn")
    assert "Có 3 khách" in can and "chưa gửi tin nào" in can
    assert "Dạ Lan ơi, mình còn quan tâm Áo polo" in can and "Hoa" in can
    assert "Minh" in late and "Tin gợi ý" not in late
    for name in ("Đang nói", "Lâu rồi", "Thử", "Đã mua"):
        assert name not in can + late


def test_low_stock_names_what_is_not_recorded(client, db):
    _headers, org_id = _account(client, "routine-stock")
    shop = _shop(db, org_id)
    save_knowledge(db, shop.id, {"products": [
        {"name": "Áo thun", "price": 120000, "stock": 3}, {"name": "Mũ", "price": 50000, "stock": 0},
        {"name": "Quần", "price": 200000, "stock": 40}, {"name": "Tất", "price": 20000},
    ]})
    db.commit()
    texts = shop_texts(db, org_id, now=NOW)
    assert "Có 2 món" in texts["low_stock"] and "Áo thun: còn 3" in texts["low_stock"] and "Mũ: hết hàng" in texts["low_stock"]
    assert "Quần" not in texts["low_stock"] and "Chưa ghi tồn kho: Tất" in texts["low_stock"]
    assert "Áo thun, giá 120.000đ" in texts["week_posts"] and "Mũ" not in texts["week_posts"]


def test_a_saved_routine_runs_on_fresh_figures_without_a_model(client, db):
    headers, org_id = _account(client, "routine-run")
    shop = _shop(db, org_id)
    _talk(db, shop, "a", (NOW - datetime.now(timezone.utc)).total_seconds() / 3600 + 5, customer_name="Lan")
    listed = client.get("/v1/shop-routines", headers=headers).json()["routines"]
    assert [row["id"] for row in listed] == ["orders_day", "follow_up", "week_posts", "low_stock"]
    assert not any(row["workflowId"] for row in listed)
    tried = client.post("/v1/shop-routines/follow_up/try", headers=headers)
    assert tried.status_code == 200 and "Lan" in tried.json()["text"]
    pick = listed[1]
    saved = client.post("/v1/agent/workflows", json={"name": pick["name"], "nodes": pick["nodes"]}, headers=headers)
    assert saved.status_code == 200, saved.text
    workflow = saved.json()["workflow"]
    assert workflow["nextRunAt"] and workflow["nodes"][1]["shopData"] == "follow_up"
    assert client.get("/v1/shop-routines", headers=headers).json()["routines"][1]["workflowId"] == workflow["workflowId"]
    ran = client.post(f"/v1/agent/workflows/{workflow['workflowId']}/run", headers=headers)
    assert ran.status_code == 200, ran.text
    assert ran.json()["workflow"]["status"] == "done"
    assert "Lan" in ran.json()["workflow"]["runs"][-1]["outputs"][-1]["answer"]


def test_another_account_never_sees_the_customers(client, db):
    _headers, org_id = _account(client, "routine-owner")
    _talk(db, _shop(db, org_id), "a", 5, customer_name="Khách riêng")
    other, _other_org = _account(client, "routine-stranger")
    seen = client.post("/v1/shop-routines/follow_up/try", headers=other)
    assert "Khách riêng" not in seen.text
    assert client.post("/v1/shop-routines/follow_up/try").status_code in {401, 403}


def test_old_or_missing_figures_stop_the_routine(client):
    _headers, org_id = _account(client, "routine-stale")
    ws = tenant_workspace(org_id)
    nodes = [{"type": "trigger", "title": "x", "prompt": "manual"}, {"type": "action", "title": "Đơn", "prompt": "x", "shopData": "orders_day"}]
    store = WorkflowStore(ws)
    row = store.create(name="Đơn", nodes=nodes)
    save_shop_work(ws, {"orders_day": "cũ"}, now=datetime.now(timezone.utc) - timedelta(hours=3))
    assert read_shop_work(ws, "orders_day") is None
    ran = store.run(row["workflowId"], ask_fn=lambda _prompt: 1 / 0)
    assert ran["status"] == "failed" and "không viết con số nào" in ran["blockedReason"]


def test_scheduled_jobs_get_the_shop_files(client, db, monkeypatch):
    from uap.narna_agent import NarnaAgent
    from uap.sandbox_worker import run_job

    _headers, org_id = _account(client, "routine-files")
    _shop(db, org_id)
    ws = tenant_workspace(org_id)
    files = ask_files_for_org(db, org_id)
    NarnaAgent(workspace=ws).jobs.create(prompt="Báo cáo đơn", schedule="every minute")
    seen = []
    monkeypatch.setattr(NarnaAgent, "ask", lambda self, prompt, **kw: seen.append(kw.get("files")) or {"answer": "ok"})
    monkeypatch.setattr("uap.agent_jobs.AgentJobStore.due_jobs", lambda self: self.list_jobs())
    run_job(ws, {"kind": "ask-jobs", "files": files})
    assert seen and any(item["name"] == "shop-30-day.json" for item in seen[0])
