"""Application workspace APIs: tasks, members, automations, activity, health."""


def test_members_tasks_and_owner_rename(make_shop):
    shop = make_shop("huyenco")

    renamed = shop.patch("", {"name": "Shop Kiểm Thử"})
    # Shopper.patch prefixes /shops/{id}; empty path is the shop itself.
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["shop"]["name"] == "Shop Kiểm Thử"

    members = shop.get("/members")
    assert members.status_code == 200, members.text
    body = members.json()
    assert body["members"][0]["role"] == "owner"
    assert "staff" in body["permissions"]

    created = shop.post("/members", {"name": "Lan", "email": "lan@example.com", "role": "staff"})
    assert created.status_code == 200, created.text
    member_id = created.json()["member"]["id"]

    task = shop.post("/tasks", {"title": "Gọi khách", "assignee_id": member_id})
    assert task.status_code == 200, task.text
    task_id = task.json()["task"]["id"]
    assert task.json()["task"]["assignee_name"] == "Lan"

    done = shop.patch(f"/tasks/{task_id}", {"status": "done"})
    assert done.status_code == 200, done.text
    assert done.json()["task"]["status"] == "done"

    blocked = shop.c.delete(shop.url(f"/members/{body['members'][0]['id']}"), headers=shop.h)
    assert blocked.status_code == 422


def test_automation_creates_task_once_for_due_reminder(make_shop, db):
    from datetime import datetime, timedelta, timezone

    from app.shop.crm.models import CrmCustomer, CrmReminder

    shop = make_shop("huyenco")
    customer = CrmCustomer(shop_id=shop.id, display_name="Khách A")
    db.add(customer)
    db.flush()
    db.add(CrmReminder(
        shop_id=shop.id,
        customer_id=customer.id,
        text="Gọi lại",
        due_at=datetime.now(timezone.utc) - timedelta(hours=1),
    ))
    db.commit()

    rule = shop.post("/automations", {"name": "Nhắc đến hạn", "trigger": "reminder_due", "action": "create_task"})
    assert rule.status_code == 200, rule.text

    first = shop.get("/activity")
    assert first.status_code == 200, first.text
    tasks = shop.get("/tasks", params={"status": "open"}).json()["tasks"]
    assert any(t["title"] == "Nhắc đến hạn" for t in tasks)

    shop.get("/activity")
    again = shop.get("/tasks", params={"status": "open"}).json()["tasks"]
    assert sum(1 for t in again if t["title"] == "Nhắc đến hạn") == 1


def test_workspace_reads_are_shop_scoped(make_shop, client, other_owner):
    shop = make_shop("huyenco")
    foreign = client.get(f"/v1/shop/shops/{shop.id}/tasks", headers=other_owner["headers"])
    assert foreign.status_code == 404

    health = shop.get("/integrations/health")
    assert health.status_code == 200, health.text
    assert "channels" in health.json()

    social = shop.get("/analytics/social")
    assert social.status_code == 200, social.text
    assert "posts" in social.json()

    workforce = shop.get("/workforce")
    assert workforce.status_code == 200, workforce.text
    assert workforce.json()["agents"]


def test_skill_run_is_recorded(make_shop):
    shop = make_shop("huyenco")
    ran = shop.post("/skills/run", {"text": "giá bao nhiêu", "agent": "sales"})
    assert ran.status_code == 200, ran.text
    runs = shop.get("/workforce").json()["runs"]
    assert runs
    assert runs[0]["input_text"] == "giá bao nhiêu"


def test_product_sku_stays_off_knowledge_contract(make_shop):
    shop = make_shop("huyenco")
    knowledge = shop.get("/knowledge").json()["knowledge"]
    knowledge["products"] = [{
        "name": "Áo thử",
        "price": 100000,
        "stock": 2,
        "aliases": [],
        "combos": [],
    }]
    saved = shop.put("/knowledge", {"knowledge": knowledge})
    assert saved.status_code == 200, saved.text
    product = saved.json()["knowledge"]["products"][0]
    assert "sku" not in product
    assert product["stock"] == 2

    stored = shop.put("/product-skus", {"skus": {"Áo thử": "AO-01"}})
    assert stored.status_code == 200, stored.text
    assert stored.json()["skus"]["Áo thử"] == "AO-01"
    assert shop.get("/product-skus").json()["skus"]["Áo thử"] == "AO-01"
