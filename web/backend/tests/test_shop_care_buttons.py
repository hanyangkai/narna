"""Buttons on keyword replies, Get Started, greeting and the persistent menu of a Page."""

import json

import pytest

from conftest import comment_event, fb_post, msg_event

from app.shop.care.models import MessengerProfile
from app.shop.llm import LLMProvider, ReplyResult, set_provider
from app.shop.models import Shop, ShopConversation, ShopMessage, ShopPage
from app.shop.services.facebook.graph import LiveGraph
from app.shop.usage import quota_status

PAGE, PAGE_2 = "100069381623482", "100069381623483"


class Spy(LLMProvider):
    name = "spy"

    def __init__(self):
        self.asked = []

    def generate_reply(self, req):
        self.asked.append(req.user_text)
        return ReplyResult(reply_text="Dạ bạn cần gì ạ?", intent="other")


@pytest.fixture()
def ai():
    spy = Spy()
    set_provider(spy)
    return spy


@pytest.fixture()
def shop(make_shop):
    s = make_shop("bebe")
    s.page_pk = s.connect_page(PAGE)["id"]
    return s


def rule(shop, words, reply, code=200, **kw):
    r = shop.post("/care/rules", {"scope": "message", "enabled": True, "keywords": words, "dm_text": reply, **kw})
    assert r.status_code == code, r.text
    return r.json().get("rule") or r.json()["detail"]


def say(client, who, said, payload=None, page=PAGE):
    ev = msg_event(page, who, said)
    if payload:
        ev["entry"][0]["messaging"][0]["message"]["quick_reply"] = {"payload": payload}
    return fb_post(client, ev).json()["results"][0]


_taps = iter(range(1, 10**6))


def tap(client, who, title, payload, page=PAGE):
    ev = {"sender": {"id": who}, "recipient": {"id": page}, "timestamp": 1,
          "postback": {"mid": f"pb{next(_taps)}", "title": title, "payload": payload}}
    return fb_post(client, {"object": "page", "entry": [{"id": page, "messaging": [ev]}]}).json()["results"][0]


def last(graph):
    return [c for c in graph.calls if c["op"] in ("send_message", "send_buttons")][-1]


def used(db, shop):
    db.expire_all()
    q = quota_status(db, db.get(Shop, shop.id))
    db.commit()  # quota_status may flush a billing row; release the SQLite write lock
    return q["session"]["percent"]


# ------------------------------------------------------------------------------- keyword rules
def test_rule_matches_with_or_without_accents_without_the_ai_or_quota(client, shop, db, graph, ai):
    rule(shop, ["bảng giá"], "Bảng giá của shop đây ạ")
    for i, said in enumerate(("bang gia", "Bảng Giá", "cho xin BẢNG GIÁ với")):
        assert say(client, f"c{i}", said)["reason"] == "keyword_rule"
        assert last(graph)["text"].endswith("Bảng giá của shop đây ạ")
    assert ai.asked == [] and used(db, shop) == 0
    say(client, "c9", "shop có gì hay không")
    assert len(ai.asked) == 1 and used(db, shop) > 0


def test_comment_rule_uses_no_quota(client, shop, db, graph, ai):
    assert shop.post("/care/rules", {"enabled": True, "keywords": ["giá"], "dm_text": "Giá đây"}).status_code == 200
    out = fb_post(client, comment_event(PAGE, "c1", "lan", "giá sao")).json()["results"][0]
    assert out["status"] == "replied" and graph.of("private_reply") and used(db, shop) == 0


def test_rule_still_answers_when_the_quota_is_used_up(client, shop, db, graph, ai, monkeypatch):
    from app.shop import engine

    rule(shop, ["bảng giá"], "Đây ạ")
    monkeypatch.setattr(engine, "quota_status", lambda *a: {"exhausted": True})
    assert say(client, "a", "bang gia")["status"] == "replied"
    assert say(client, "b", "hàng đẹp không")["status"] == "quota_exhausted"


def test_handoff_rule_wins_over_keyword_rule(client, shop, graph, ai):
    profile = f"/pages/{shop.page_pk}/profile"
    k = shop.get(profile).json()["knowledge"]
    k["handoff_rules"] = [{"name": "sỉ", "keywords": ["giá sỉ"]}]
    assert shop.put(profile, {"knowledge": k}).status_code == 200
    rule(shop, ["giá"], "Bảng giá đây")
    out = say(client, "a", "cho hỏi giá sỉ")
    assert out["status"] == "handoff" and out["reason"] == "rule:sỉ"
    assert "Bảng giá đây" not in last(graph)["text"] and ai.asked == []


def test_amounts_outside_the_product_list_are_flagged_but_sent_as_written(client, shop, graph):
    assert rule(shop, ["a"], "Tã 139.000đ, gọi 0912.345.678")["unlisted_amounts"] == []
    bad = rule(shop, ["phí ship"], "Phí ship 31.000đ, tã 139k")
    assert bad["unlisted_amounts"] == [31000]
    assert [r["unlisted_amounts"] for r in shop.get("/care/rules").json()["rules"]] == [[], [31000]]
    say(client, "x", "phi ship")
    assert "31.000đ" in last(graph)["text"]


# ------------------------------------------------------------------------------- buttons
def test_quick_replies_lead_to_another_rule_or_a_person(client, shop, db, graph, ai):
    ship = rule(shop, ["phí ship"], "Ship toàn quốc")
    rule(shop, ["bảng giá"], "Giá đây", buttons=[
        {"title": "Phí ship", "type": "rule", "rule_id": ship["id"]}, {"title": "Gặp shop", "type": "human"}])
    say(client, "a", "bang gia")
    sent = last(graph)
    assert sent["op"] == "send_buttons" and sent["style"] == "quick" and sent["text"].endswith("Giá đây")
    assert sent["buttons"] == [
        {"content_type": "text", "title": "Phí ship", "payload": f"NANA_RULE:{ship['id']}"},
        {"content_type": "text", "title": "Gặp shop", "payload": "NANA_HUMAN"}]
    assert say(client, "a", "Phí ship", sent["buttons"][0]["payload"])["reason"] == "keyword_rule"
    assert last(graph)["text"] == "Ship toàn quốc"
    assert say(client, "a", "Gặp shop", "NANA_HUMAN") ["status"] == "handoff"
    assert db.query(ShopConversation).filter_by(psid="a").one().status == "needs_human"
    assert ai.asked == [] and used(db, shop) == 0


def test_a_tap_follows_its_rule_even_when_the_title_sounds_like_a_complaint(client, shop, graph, ai):
    r = rule(shop, ["đổi trả"], "Đổi trong 7 ngày")
    assert tap(client, "a", "Hoàn tiền", f"NANA_RULE:{r['id']}")["reason"] == "keyword_rule"
    assert last(graph)["text"].endswith("Đổi trong 7 ngày")


def test_unknown_or_foreign_payloads_fall_back_to_the_ai(client, shop, make_shop, other_owner, graph, ai):
    theirs = make_shop("bebe", headers=other_owner["headers"])
    foreign = rule(theirs, ["x"], "Của shop khác")
    off = rule(shop, ["y"], "Đã tắt", enabled=False)
    for i, p in enumerate(("PROMO_2020", "NANA_RULE:abc", "NANA_RULE:99999", "NANA_RULE:²", f"NANA_RULE:{foreign['id']}",
                           f"NANA_RULE:{off['id']}")):
        assert tap(client, f"u{i}", "Tư vấn mẫu", p)["status"] == "replied", p
    assert ai.asked == ["Tư vấn mẫu"] * 6
    assert not any("Của shop khác" in c["text"] for c in graph.of("send_message"))


def test_template_buttons_open_links_and_long_text_goes_first(client, shop, graph, ai):
    link = {"title": "Xem web", "type": "url", "url": "https://bebe.vn/a?b=1"}
    rule(shop, ["web"], "Mời bạn xem", button_style="template", buttons=[link])
    rule(shop, ["dài"], "chữ " * 200, button_style="template", buttons=[link])
    say(client, "a", "web")
    assert last(graph)["buttons"] == [{"type": "web_url", "title": "Xem web", "url": "https://bebe.vn/a?b=1"}]
    before = len(graph.calls)
    say(client, "a", "dài")
    assert [c["op"] for c in graph.calls[before:]] == ["send_message", "send_buttons"]
    assert len(last(graph)["text"]) < 640


def test_refused_buttons_still_leave_the_customer_with_the_text(client, shop, graph, ai):
    rule(shop, ["web"], "Mời bạn xem", button_style="template",
         buttons=[{"title": "Xem", "type": "url", "url": "https://bebe.vn"}])
    graph.fail_next, graph.fail_code = "send_buttons", 100
    assert say(client, "a", "web")["status"] == "replied"
    assert last(graph)["text"].endswith("Mời bạn xem\nXem: https://bebe.vn")
    graph.fail_next, graph.fail_code = "send_buttons", 2
    assert say(client, "b", "web")["status"] == "send_failed"  # may have arrived: never sent twice


def test_channels_without_buttons_get_the_links_as_text(shop, ai):
    rule(shop, ["web"], "Mời bạn xem", button_style="template",
         buttons=[{"title": "Xem", "type": "url", "url": "https://bebe.vn"}, {"title": "Gặp shop", "type": "human"}])
    out = json.dumps(shop.post("/playground", {"message": "web"}).json(), ensure_ascii=False)
    assert "Xem: https://bebe.vn" in out and ai.asked == []


def test_button_limits(shop, make_shop, other_owner):
    human = lambda n: [{"title": f"Nút {i}", "type": "human"} for i in range(n)]  # noqa: E731
    foreign = rule(make_shop("bebe", headers=other_owner["headers"]), ["x"], "y")
    rule(shop, ["a"], "b", buttons=human(13))
    rule(shop, ["a"], "b", buttons=human(3), button_style="template")
    for kw in ({"buttons": human(14)}, {"buttons": human(4), "button_style": "template"},
               {"buttons": [{"title": "x" * 21, "type": "human"}]}, {"buttons": [{"title": " ", "type": "human"}]},
               {"buttons": [{"title": "A", "type": "human"}, {"title": "a", "type": "human"}]},
               {"buttons": [{"title": "W", "type": "url", "url": "https://a.vn"}]},  # quick replies open nothing
               {"buttons": [{"title": "W", "type": "url", "url": "javascript:alert(1)"}], "button_style": "template"},
               {"buttons": [{"title": "R", "type": "rule", "rule_id": foreign["id"]}]},
               {"buttons": [{"title": "R", "type": "rule"}]}):
        rule(shop, ["a"], "b", code=422, **kw)


def test_two_rules_can_point_at_each_other_and_a_switched_off_one_is_hidden(client, shop, graph, ai):
    a = rule(shop, ["aaa"], "A")
    b = rule(shop, ["bbb"], "B", buttons=[{"title": "Về A", "type": "rule", "rule_id": a["id"]}])
    put = lambda r, **kw: shop.put(f"/care/rules/{r['id']}", {**r, **kw})  # noqa: E731
    a2 = put(a, buttons=[{"title": "Sang B", "type": "rule", "rule_id": b["id"]}]).json()["rule"]
    assert put(a2, enabled=False).status_code == put(b, enabled=False).status_code == 200
    assert put(b, enabled=True).json()["rule"]["buttons"]
    say(client, "x", "bbb")
    assert last(graph)["op"] == "send_message"
    assert put(a2, enabled=True).status_code == 200
    say(client, "x", "bbb")
    assert last(graph)["buttons"][0]["title"] == "Về A"


# ------------------------------------------------------------------------------- greeting, Get Started, menu
def url(shop, tail="", page_pk=None):
    return f"/pages/{page_pk or shop.page_pk}/messenger-profile{tail}"


def profile_calls(graph):
    return [c for c in graph.calls if c["op"].endswith("messenger_profile")]


def test_facebook_is_only_called_when_the_owner_applies(client, shop, db, graph, ai):
    ship = rule(shop, ["phí ship"], "Ship toàn quốc")
    body = {"greeting": "Chào {ten}, {shop} nghe đây", "start_text": "Mình giúp gì cho {ten} ạ?",
            "start_buttons": [{"title": "Phí ship", "type": "rule", "rule_id": ship["id"]}],
            "menu": [{"title": "Phí ship", "type": "rule", "rule_id": ship["id"]},
                     {"title": "Website", "type": "url", "url": "https://bebe.vn"}, {"title": "Gặp nhân viên", "type": "human"}]}
    saved = shop.put(url(shop), body).json()
    shop.get(url(shop))
    assert profile_calls(graph) == [] and saved["pending"] and saved["applied"] is None
    tap(client, "early", "Bắt đầu", "GET_STARTED")
    assert ai.asked == ["xin chào"]  # not applied yet: as before

    done = shop.post(url(shop, "/apply")).json()
    assert not done["pending"] and done["applied_at"] and done["error"] is None
    fields = profile_calls(graph)[0]["fields"]
    assert fields["greeting"][0]["text"].startswith("Chào {{user_first_name}}, ")
    assert fields["get_started"] == {"payload": "GET_STARTED"}
    menu = fields["persistent_menu"][0]
    assert menu["locale"] == "default" and menu["composer_input_disabled"] is False
    assert menu["call_to_actions"] == [
        {"type": "postback", "title": "Phí ship", "payload": f"NANA_RULE:{ship['id']}"},
        {"type": "web_url", "title": "Website", "url": "https://bebe.vn"},
        {"type": "postback", "title": "Gặp nhân viên", "payload": "NANA_HUMAN"}]

    assert tap(client, "a", "Bắt đầu", "GET_STARTED")["reason"] == "get_started"
    assert last(graph)["text"].endswith("Mình giúp gì cho bạn ạ?") and last(graph)["buttons"][0]["title"] == "Phí ship"
    assert tap(client, "a", "Phí ship", menu["call_to_actions"][0]["payload"])["reason"] == "keyword_rule"
    assert tap(client, "a", "Gặp nhân viên", "NANA_HUMAN")["status"] == "handoff"
    assert len(ai.asked) == 1 and len(profile_calls(graph)) == 1


def test_apply_takes_off_only_what_narna_set(shop, graph):
    shop.put(url(shop), {"greeting": "Chào", "menu": [{"title": "Gặp shop", "type": "human"}]})
    shop.post(url(shop, "/apply"))
    shop.put(url(shop), {"greeting": "Chào bạn"})
    shop.post(url(shop, "/apply"))
    assert [c["op"] for c in profile_calls(graph)] == ["set_messenger_profile", "set_messenger_profile", "delete_messenger_profile"]
    assert profile_calls(graph)[-1]["fields"] == ["persistent_menu", "get_started"]
    out = shop.post(url(shop, "/remove")).json()
    assert profile_calls(graph)[-1]["fields"] == ["greeting"]
    assert out["applied"] is None and out["draft"]["greeting"] == "Chào bạn"
    assert shop.post(url(shop, "/remove")).status_code == 409


def test_graph_error_is_shown_and_a_half_done_apply_is_finished_later(shop, db, graph):
    assert shop.post(url(shop, "/apply")).status_code == 422  # nothing saved
    shop.put(url(shop), {"start_text": "Chào", "menu": [{"title": "Gặp shop", "type": "human"}]})
    graph.fail_next, graph.fail_code = "set_messenger_profile", 100
    r = shop.post(url(shop, "/apply"))
    assert r.status_code == 502 and "mã 100" in r.json()["detail"] and "mock failure" in r.json()["detail"]
    seen = shop.get(url(shop)).json()
    assert seen["error"]["code"] == 100 and seen["error"]["message"] and seen["applied"] is None and seen["pending"]
    assert shop.post(url(shop, "/apply")).json()["error"] is None

    shop.put(url(shop), {"greeting": "Chào"})
    graph.fail_next = "delete_messenger_profile"
    assert shop.post(url(shop, "/apply")).status_code == 502
    assert shop.post(url(shop, "/apply")).status_code == 200
    assert profile_calls(graph)[-1]["fields"] == ["persistent_menu", "get_started"]


def test_expired_token_asks_to_reconnect(shop, db, graph):
    shop.put(url(shop), {"greeting": "Chào"})
    graph.fail_next, graph.fail_code = "set_messenger_profile", 190
    assert shop.post(url(shop, "/apply")).status_code == 502
    assert db.get(ShopPage, shop.page_pk).status == "needs_reauth"
    calls = len(graph.calls)
    assert shop.post(url(shop, "/apply")).status_code == 409 and len(graph.calls) == calls


def test_menu_limits_and_a_rule_switched_off_before_applying(shop, graph):
    human = lambda n, title="Mục": [{"title": f"{title} {i}", "type": "human"} for i in range(n)]  # noqa: E731
    r = rule(shop, ["a"], "b")
    for body in ({"menu": human(4)}, {"menu": human(1, "x" * 30)}, {"greeting": "x" * 161}, {"greeting": "{sdt}"},
                 {"menu": [{"title": "W", "type": "url", "url": "bebe"}]}, {"menu": [{"title": "R", "type": "rule", "rule_id": 999}]},
                 {"start_buttons": human(1)}, {"start_text": "a", "start_buttons": human(14)}):
        assert shop.put(url(shop), body).status_code == 422, body
    assert shop.put(url(shop), {"menu": [*human(2), {"title": "x" * 30, "type": "rule", "rule_id": r["id"]}]}).status_code == 200
    shop.put(f"/care/rules/{r['id']}", {**r, "enabled": False})
    assert shop.post(url(shop, "/apply")).status_code == 422 and profile_calls(graph) == []


def test_other_tenants_and_other_pages_stay_apart(client, shop, db, graph, ai, make_shop, other_owner):
    # Free/Pro max_pages=1 blocks *new* Pages only. Grandfather a second connected Page
    # (pre-limit multi-Page shop) so replies keep working without upgrading the plan.
    from app.shop import security

    shop.set_plan(db, "free")
    assert shop.post("/pages", {"page_id": PAGE_2, "access_token": "t"}).status_code == 402
    token = "EAAB-grandfathered-page-2"
    second_row = ShopPage(
        shop_id=shop.id, page_id=PAGE_2, name="Page 2", status="connected",
        token_enc=security.encrypt(token), token_last4=token[-4:],
    )
    db.add(second_row)
    db.commit()
    second = second_row.id
    everywhere = rule(shop, ["chung"], "Mọi Page")
    # A Page with no confirmed profile on a sample shop does not get the shop-wide rule, typed or tapped.
    out = tap(client, "b", "Chung", f"NANA_RULE:{everywhere['id']}", page=PAGE_2)
    assert (out["status"], out["reason"]) == ("handoff", "no_profile")
    k = shop.get(f"/pages/{shop.page_pk}/profile").json()["knowledge"]
    assert shop.put(f"/pages/{second}/profile", {"knowledge": k}).status_code == 200
    assert tap(client, "c", "Chung", f"NANA_RULE:{everywhere['id']}", page=PAGE_2)["reason"] == "keyword_rule"
    # Separate customer + their own Page: tenant isolation must stay absolute.
    theirs = make_shop("bebe", headers=other_owner["headers"])
    theirs.set_plan(db, "free")
    theirs.connect_page("100069381623499")
    for tail, call in (("", theirs.get), ("", theirs.put), ("/apply", theirs.post), ("/remove", theirs.post)):
        assert call(url(shop, tail)).status_code == 404
        assert call.__self__.c.request("GET", shop.url(url(shop)), headers=theirs.h).status_code == 404
    only_first = rule(shop, ["riêng"], "Chỉ Page 1", page_pk=shop.page_pk)
    menu = {"menu": [{"title": "Riêng", "type": "rule", "rule_id": only_first["id"]}]}
    assert shop.put(url(shop), menu).status_code == 200
    assert shop.put(url(shop, page_pk=second), menu).status_code == 422
    assert tap(client, "a", "Riêng", f"NANA_RULE:{only_first['id']}", page=PAGE_2)["status"] == "replied"
    assert ai.asked == ["Riêng"]
    assert db.query(MessengerProfile).count() == 1


def test_live_graph_requests():
    calls = []
    g = LiveGraph(lambda *a: calls.append(a) or {})
    g.set_messenger_profile("T", {"get_started": {"payload": "GET_STARTED"}})
    g.delete_messenger_profile("T", ["persistent_menu"])
    g.send_buttons("T", "p", "Chọn", "template", [{"type": "postback"}])
    g.send_buttons("T", "p", "Chọn", "quick", [{"content_type": "text"}])
    assert [(m, u.rsplit("/", 1)[-1]) for m, u, *_ in calls] == [
        ("POST", "messenger_profile"), ("DELETE", "messenger_profile"), ("POST", "messages"), ("POST", "messages")]
    assert calls[1][2] == {"fields": ["persistent_menu"]}
    assert calls[2][2]["message"]["attachment"]["payload"]["template_type"] == "button"
    assert calls[3][2]["message"]["quick_replies"] and all(c[2]["messaging_type"] == "RESPONSE" for c in calls[2:])
    assert not any("T" in c[1].split("?")[-1] for c in calls if "?" in c[1])


def test_buttons_shown_are_kept_with_the_message(client, shop, db, graph, ai):
    rule(shop, ["aaa"], "A", buttons=[{"title": "Gặp shop", "type": "human"}])
    say(client, "x", "aaa")
    m = db.query(ShopMessage).filter_by(role="bot").one()
    assert json.loads(m.meta_json)["buttons"] == ["Gặp shop"]


def test_old_database_gets_the_new_columns():
    from sqlalchemy import inspect, text

    from app.database import _migrate_schema, engine

    with engine.begin() as conn:
        conn.execute(text("DROP TABLE shop_care_rules"))
        conn.execute(text("CREATE TABLE shop_care_rules (id INTEGER PRIMARY KEY, shop_id INTEGER)"))
        conn.execute(text("INSERT INTO shop_care_rules (id, shop_id) VALUES (1, 1)"))
    _migrate_schema()
    _migrate_schema()
    assert {"button_style", "buttons_json"} <= {c["name"] for c in inspect(engine).get_columns("shop_care_rules")}
    with engine.begin() as conn:
        assert conn.execute(text("SELECT button_style, buttons_json FROM shop_care_rules")).one() == ("quick", "[]")
