"""Remaining application-spec modules: projects, inventory, agents, automations, finance, members."""


def test_projects_documents_and_memory(make_shop):
    shop = make_shop("huyenco")
    project = shop.post("/projects", {"name": "Ra mắt", "detail": "Chuẩn bị hàng"})
    assert project.status_code == 200, project.text
    project_id = project.json()["project"]["id"]

    task = shop.post("/tasks", {"title": "Chụp ảnh", "project_id": project_id})
    assert task.status_code == 200, task.text
    assert task.json()["task"]["project_id"] == project_id

    doc = shop.post("/documents", {"title": "Quy trình giao", "body": "Gọi khách trước khi giao", "kind": "sop", "project_id": project_id})
    assert doc.status_code == 200, doc.text
    memory = shop.get("/memory")
    assert memory.status_code == 200, memory.text
    assert any(row["title"] == "Quy trình giao" for row in memory.json()["documents"])


def test_inventory_ledger_updates_knowledge_stock(make_shop):
    shop = make_shop("huyenco")
    knowledge = shop.get("/knowledge").json()["knowledge"]
    knowledge["products"] = [{"name": "Áo kho", "price": 100000, "stock": 4, "aliases": [], "combos": []}]
    saved = shop.put("/knowledge", {"knowledge": knowledge})
    assert saved.status_code == 200, saved.text
    assert "sku" not in saved.json()["knowledge"]["products"][0]

    adjusted = shop.post("/inventory/adjust", {"name": "Áo kho", "delta": -1, "reason": "Bán tại quầy"})
    assert adjusted.status_code == 200, adjusted.text
    product = next(row for row in adjusted.json()["products"] if row["name"] == "Áo kho")
    assert product["stock"] == 3
    assert any(move["product_name"] == "Áo kho" and move["delta"] == -1 for move in adjusted.json()["moves"])
    again = shop.get("/knowledge").json()["knowledge"]["products"][0]
    assert again["stock"] == 3
    assert "sku" not in again


def test_task_keeps_due_date(make_shop):
    shop = make_shop("huyenco")
    created = shop.post("/tasks", {"title": "Gọi khách", "detail": "Hỏi size", "due_at": "2030-01-02T09:00:00"})
    assert created.status_code == 200, created.text
    assert created.json()["task"]["due_at"].startswith("2030-01-02")
    listed = shop.get("/tasks").json()["tasks"]
    assert any(task["title"] == "Gọi khách" and task["due_at"] for task in listed)


def test_custom_agent_runs_existing_skill(make_shop):
    shop = make_shop("huyenco")
    created = shop.post("/agents", {"name": "Tư vấn ca tối", "skill_key": "consult_close", "instructions": "Trả lời giá"})
    assert created.status_code == 200, created.text
    agent_id = created.json()["agent"]["id"]
    task = shop.post("/tasks", {"title": "Hỏi giá", "detail": "giá bao nhiêu", "assignee_agent_id": agent_id})
    assert task.status_code == 200, task.text
    ran = shop.post(f"/tasks/{task.json()['task']['id']}/run-agent", {})
    assert ran.status_code == 200, ran.text
    assert ran.json()["result"]["skill"] == "consult_close"
    runs = shop.get("/workforce").json()["runs"]
    assert runs and runs[0]["skill_key"] == "consult_close"


def test_automation_condition_schedule_and_notification(make_shop):
    shop = make_shop("huyenco")
    blocked = shop.post("/automations", {
        "name": "Đơn lớn",
        "trigger": "new_order",
        "action": "create_notification",
        "config": {"condition": "min_total", "condition_value": 500000},
    })
    assert blocked.status_code == 200, blocked.text
    scheduled = shop.post("/automations", {
        "name": "Việc sáng",
        "trigger": "schedule",
        "action": "create_task",
        "config": {"every": "hour"},
    })
    assert scheduled.status_code == 200, scheduled.text
    shop.get("/activity")
    tasks = shop.get("/tasks").json()["tasks"]
    assert any(task["title"] == "Việc sáng" for task in tasks)
    shop.get("/activity")
    again = shop.get("/tasks").json()["tasks"]
    assert sum(1 for task in again if task["title"] == "Việc sáng") == 1


def test_finance_fulfillment_and_session(make_shop):
    shop = make_shop("huyenco")
    finance = shop.get("/analytics/finance")
    assert finance.status_code == 200, finance.text
    assert "receivables" in finance.json()
    assert "payments" in finance.json()
    fulfillment = shop.get("/fulfillment")
    assert fulfillment.status_code == 200, fulfillment.text
    assert "items" in fulfillment.json()
    session = shop.get("/session")
    assert session.status_code == 200, session.text
    assert session.json()["role"] == "owner"


def test_member_login_enforces_staff_limits(make_shop, client):
    shop = make_shop("huyenco")
    created = shop.post("/members", {"name": "Lan", "email": "lan-staff@example.com", "role": "staff"})
    assert created.status_code == 200, created.text
    member_id = created.json()["member"]["id"]
    password = shop.post(f"/members/{member_id}/password", {"password": "member-pass"})
    assert password.status_code == 200, password.text

    login = client.post("/v1/shop/member-login", json={"email": "lan-staff@example.com", "password": "member-pass"})
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['apiKey']}"}
    assert login.json()["shopId"] == shop.id

    listed = client.get("/v1/shop/shops", headers=headers)
    assert listed.status_code == 200, listed.text
    assert [row["id"] for row in listed.json()["shops"]] == [shop.id]

    orders = client.get(shop.url("/orders"), headers=headers)
    assert orders.status_code == 200, orders.text
    session = client.get(shop.url("/session"), headers=headers)
    assert session.status_code == 200, session.text
    assert session.json()["role"] == "staff"
    caps = client.get(shop.url("/facebook/capabilities"), headers=headers)
    assert caps.status_code == 200, caps.text
    billing = client.get(shop.url("/billing/invoices"), headers=headers)
    assert billing.status_code == 403
    customers = client.get(shop.url("/crm/customers"), headers=headers)
    assert customers.status_code == 200, customers.text
    skills = client.get(shop.url("/skills"), headers=headers)
    assert skills.status_code == 403
    note = client.post(shop.url("/crm/customers/1/notes"), json={"text": "không được"}, headers=headers)
    assert note.status_code == 403
    denied = client.post("/v1/shop/shops", json={"name": "Shop khác"}, headers=headers)
    assert denied.status_code == 403


def test_post_approval_blocks_publish_until_approved(make_shop):
    shop = make_shop("huyenco")
    shop.put("/session/settings", {"require_post_approval": True})
    draft = shop.post("/posts", {"message": "Bài cần duyệt"})
    assert draft.status_code == 200, draft.text
    post_id = draft.json()["post"]["id"]
    blocked = shop.post(f"/posts/{post_id}/publish", {})
    assert blocked.status_code == 409

    submitted = shop.post("/approvals", {"post_id": post_id})
    assert submitted.status_code == 200, submitted.text
    approval_id = submitted.json()["approval"]["id"]
    decided = shop.post(f"/approvals/{approval_id}/decide", {"status": "approved"})
    assert decided.status_code == 200, decided.text
    notes = shop.get("/notifications")
    assert notes.status_code == 200, notes.text
    assert notes.json()["unread"] >= 1
