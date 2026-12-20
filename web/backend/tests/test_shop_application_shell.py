"""Contracts the application shell reads. No new routes — the UI reuses existing shop APIs."""


def test_shell_pages_read_existing_shop_apis(make_shop):
    shop = make_shop("huyenco")

    overview = shop.get("")
    assert overview.status_code == 200, overview.text
    body = overview.json()
    for key in ("shop", "plan", "quota", "today_orders", "new_orders", "needs_human", "pages", "mode"):
        assert key in body

    knowledge = shop.get("/knowledge")
    assert knowledge.status_code == 200, knowledge.text
    products = knowledge.json()["knowledge"]["products"]
    assert isinstance(products, list)
    if products:
        assert "name" in products[0] and "price" in products[0]

    skills = shop.get("/skills")
    assert skills.status_code == 200, skills.text
    payload = skills.json()
    assert payload["agents"] and payload["skills"]
    skill = payload["skills"][0]
    assert {"key", "name", "trigger", "enabled", "steps"} <= set(skill)

    reminders = shop.get("/crm/reminders", params={"status": "open"})
    assert reminders.status_code == 200, reminders.text
    assert "reminders" in reminders.json()

    dashboard = shop.get("/dashboard")
    assert dashboard.status_code == 200, dashboard.text
    assert dashboard.json()["schema_version"] == 1

    history = shop.get("/assistant/history")
    assert history.status_code == 200, history.text
    assert "messages" in history.json()
