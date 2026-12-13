from conftest import fb_post, msg_event

HC_PAGE = "61597278750535"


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


def test_valid_signature_routes_to_shop_and_replies(client, make_shop, graph):
    _setup(make_shop)
    r = fb_post(client, msg_event(HC_PAGE, "u1", "xin chào"))
    assert r.status_code == 200
    assert r.json()["results"][0]["status"] == "replied"
    sent = graph.of("send_message")
    assert len(sent) == 1 and sent[0]["psid"] == "u1" and "huyenco.net" in sent[0]["text"]


def test_unknown_page_and_non_page_objects_are_ignored(client, make_shop, graph):
    _setup(make_shop)
    r = fb_post(client, msg_event("999", "u1", "hi"))
    assert r.status_code == 200 and r.json()["results"][0]["reason"] == "unknown_page"
    r2 = fb_post(client, {"object": "instagram", "entry": []})
    assert r2.json()["status"] == "ignored"
    assert graph.of("send_message") == []


def test_duplicate_mid_is_processed_once(client, make_shop, graph):
    _setup(make_shop)
    ev = msg_event(HC_PAGE, "u1", "xin chào", mid="m_same")
    assert fb_post(client, ev).json()["results"][0]["status"] == "replied"
    assert fb_post(client, ev).json()["results"][0]["status"] == "duplicate"
    assert len(graph.of("send_message")) == 1


def test_echo_and_empty_events_are_ignored(client, make_shop, graph):
    _setup(make_shop)
    ev = msg_event(HC_PAGE, "u1", "xin chào")
    ev["entry"][0]["messaging"][0]["message"]["is_echo"] = True
    assert fb_post(client, ev).json()["results"][0]["reason"] == "echo"
    ev2 = msg_event(HC_PAGE, "u1", "")
    assert fb_post(client, ev2).json()["results"][0]["reason"] == "empty"
    assert graph.of("send_message") == []


def test_invalid_json_with_valid_signature_is_400(client):
    import json as _j
    from conftest import sign

    body = b"{not json"
    r = client.post("/v1/shop/facebook/webhook", content=body, headers={"X-Hub-Signature-256": sign(body)})
    assert r.status_code == 400
    assert _j  # keep linters quiet
