from conftest import fb_post, msg_event

HC_PAGE = "1524703890722861"


def _setup(make_shop):
    shop = make_shop("huyenco")
    shop.connect_page(HC_PAGE)
    return shop


def test_verify_handshake_ok_and_rejects_bad_token(client):
    ok = client.get("/v1/shop/facebook/webhook", params={
        "hub.mode": "subscribe", "hub.verify_token": "test-verify-token", "hub.challenge": "12345"})
    assert ok.status_code == 200 and ok.text == "12345"
    bad = client.get("/v1/shop/facebook/webhook", params={
        "hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "12345"})
    assert bad.status_code == 403


def test_post_without_signature_is_401(client, make_shop):
    _setup(make_shop)
    r = fb_post(client, msg_event(HC_PAGE, "u1", "xin chào"), secret=None)
    assert r.status_code == 401


def test_post_with_invalid_signature_is_403_and_nothing_processed(client, make_shop, graph):
    _setup(make_shop)
    r = fb_post(client, msg_event(HC_PAGE, "u1", "xin chào"), secret="wrong-secret")
    assert r.status_code == 403
    assert graph.of("send_message") == []


def test_post_fails_closed_when_app_secret_unset(client, monkeypatch):
    monkeypatch.delenv("NANA_FB_APP_SECRET")
    r = fb_post(client, msg_event(HC_PAGE, "u1", "hi"), secret="anything")
    assert r.status_code == 503


def test_valid_signature_enqueues_and_replies_in_background(client, make_shop, graph, db):
    from app.shop.models import ShopFacebookWebhookEvent

    _setup(make_shop)
    r = fb_post(client, msg_event(HC_PAGE, "u1", "xin chào"))
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["accepted"] is True
    assert body.get("duplicate") is False
    # TestClient runs BackgroundTasks before returning, so the reply is already sent.
    sent = graph.of("send_message")
    assert len(sent) == 1 and sent[0]["psid"] == "u1" and "huyenco.net" in sent[0]["text"]
    row = db.query(ShopFacebookWebhookEvent).one()
    assert row.status == "processed"
    assert row.page_id == HC_PAGE


def test_unknown_page_and_non_page_objects_are_ignored(client, make_shop, graph, db):
    from app.shop.models import ShopFacebookWebhookEvent

    _setup(make_shop)
    r = fb_post(client, msg_event("999", "u1", "hi"))
    assert r.status_code == 200 and r.json()["accepted"] is True
    assert db.query(ShopFacebookWebhookEvent).count() == 1
    assert db.query(ShopFacebookWebhookEvent).one().status == "ignored"
    r2 = fb_post(client, {"object": "instagram", "entry": []})
    assert r2.json()["status"] == "ignored"
    assert graph.of("send_message") == []


def test_duplicate_delivery_is_acked_without_second_reply(client, make_shop, graph, db):
    from app.shop.models import ShopFacebookWebhookEvent

    _setup(make_shop)
    ev = msg_event(HC_PAGE, "u1", "xin chào", mid="m_same")
    first = fb_post(client, ev)
    second = fb_post(client, ev)
    assert first.json()["accepted"] is True and first.json()["duplicate"] is False
    assert second.json()["accepted"] is True and second.json()["duplicate"] is True
    assert len(graph.of("send_message")) == 1
    assert db.query(ShopFacebookWebhookEvent).count() == 1


def test_duplicate_mid_across_different_payloads_is_processed_once(client, make_shop, graph):
    _setup(make_shop)
    ev = msg_event(HC_PAGE, "u1", "xin chào", mid="m_same")
    # Slightly different envelope (timestamp) but same mid → engine dedupe.
    ev2 = msg_event(HC_PAGE, "u1", "xin chào", mid="m_same")
    ev2["entry"][0]["time"] = 2
    assert fb_post(client, ev).json()["accepted"] is True
    assert fb_post(client, ev2).json()["accepted"] is True
    assert len(graph.of("send_message")) == 1


def test_echo_and_empty_events_are_ignored(client, make_shop, graph):
    _setup(make_shop)
    ev = msg_event(HC_PAGE, "u1", "xin chào")
    ev["entry"][0]["messaging"][0]["message"]["is_echo"] = True
    assert fb_post(client, ev).status_code == 200
    assert graph.of("send_message") == []
    ev2 = msg_event(HC_PAGE, "u1", "")
    assert fb_post(client, ev2).status_code == 200
    assert graph.of("send_message") == []


def test_invalid_json_with_valid_signature_is_400(client):
    import json as _j
    from conftest import sign

    body = b"{not json"
    r = client.post("/v1/shop/facebook/webhook", content=body, headers={"X-Hub-Signature-256": sign(body)})
    assert r.status_code == 400
    assert _j  # keep linters quiet


def test_webhook_worker_retries_queued_rows(client, make_shop, graph, db):
    from app.shop.models import ShopFacebookWebhookEvent
    from app.shop.services.facebook import webhook_jobs

    _setup(make_shop)
    payload = msg_event(HC_PAGE, "u9", "xin chào", mid="m_retry")
    import json
    body = json.dumps(payload).encode()
    row = webhook_jobs.enqueue(db, body, payload)
    assert row is not None and row.status == "queued"
    assert webhook_jobs.run_once() is True
    db.expire_all()
    assert db.get(ShopFacebookWebhookEvent, row.id).status == "processed"
    assert any(c["psid"] == "u9" for c in graph.of("send_message"))


def test_async_ack_path_without_inline(client, make_shop, graph, db, monkeypatch):
    """Production path: enqueue + BackgroundTasks (TestClient still drains the task)."""
    from app.shop.models import ShopFacebookWebhookEvent

    monkeypatch.delenv("NANA_FB_WEBHOOK_INLINE", raising=False)
    _setup(make_shop)
    r = fb_post(client, msg_event(HC_PAGE, "u-async", "xin chào", mid="m_async"))
    assert r.status_code == 200
    body = r.json()
    assert body["accepted"] is True
    assert "results" not in body
    assert len(graph.of("send_message")) == 1
    assert db.query(ShopFacebookWebhookEvent).one().status == "processed"
