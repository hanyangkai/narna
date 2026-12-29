"""Keyword replies, saved replies, appointments, order updates, follow-up steps and bulk messages."""

from datetime import datetime, timedelta, timezone

import pytest

from conftest import comment_event, fb_post, msg_event

from app.shop import deletion
from app.shop.care import jobs, plan, text
from app.shop.care.models import CareAppointment, CareJob, CareRule
from app.shop.care.settings import DEFAULTS
from app.shop.models import ShopComment, ShopConversation, ShopMessage, ShopOrder
from app.shop.workspace.models import ShopNotification

PAGE = "100069381623482"
NOON = datetime(2027, 3, 10, 5, 0, tzinfo=timezone.utc)  # 12:00 in Vietnam


@pytest.fixture()
def shop(make_shop):
    s = make_shop("bebe")
    s.connect_page(PAGE)
    return s


def rule(shop, **kw):
    r = shop.post("/care/rules", {"enabled": True, "keywords": ["giá"], "dm_text": "Bảng giá đây {ten}", **kw})
    assert r.status_code == 200, r.text
    return r.json()["rule"]


def comment(client, cid, who, said, post="post1"):
    return fb_post(client, comment_event(PAGE, cid, who, said, post_id=f"{PAGE}_{post}")).json()["results"][0]


def say(client, who, said):
    return fb_post(client, msg_event(PAGE, who, said)).json()["results"][0]


def conv_at(client, db, who, said, at):
    """A real Messenger chat whose messages all happened at `at`."""
    say(client, who, said)
    c = db.query(ShopConversation).filter_by(psid=who).one()
    for m in db.query(ShopMessage).filter_by(conversation_id=c.id):
        m.created_at = at
    c.last_customer_at = c.last_message_at = at
    c.status, c.bot_paused, c.paused_until, c.customer_name = "open", False, None, who.title()
    db.commit()
    return c


def sent(graph, psid):
    return [c["text"] for c in graph.of("send_message") if c["psid"] == psid]


# ------------------------------------------------------------------------------- text
def test_template_variables_and_wordings():
    assert text.render("[Chào|Hi] {ten}", {"ten": "[a|b]"}) in ("Chào [a|b]", "Hi [a|b]")
    assert "{gia}" in text.problem("Giá {gia}") and text.problem("{ten} {shop}") is None
    for group, kind in (("orders", "order"), ("appointments", "appointment")):
        assert all(text.problem(x["text"], kind) is None for x in DEFAULTS[group].values())


# ------------------------------------------------------------------------------- comments
def test_comment_rule_answers_hides_and_tags_once_per_post(client, shop, db, graph):
    graph.commenters = {"c1": "lan-dm"}
    r = rule(shop, public_text="Shop nhắn {ten} rồi ạ", hide=True, tag="Hỏi giá")
    out = comment(client, "c1", "lan", "GIA sao shop")
    assert out["status"] == "replied" and graph.of("hide_comment")[0]["comment_id"] == "c1"
    assert graph.of("reply_comment")[0]["text"] == "Shop nhắn Khách A rồi ạ"
    assert graph.of("private_reply")[0]["text"].endswith("Bảng giá đây Khách A")
    assert comment(client, "c2", "lan", "giá nhiêu")["status"] == "ignored"  # same person, same post
    assert comment(client, "c3", "lan", "giá nhiêu", post="post2")["status"] == "replied"
    assert db.get(CareRule, r["id"]).hits == 2
    people = shop.get("/crm/customers").json()["customers"]
    assert any("Hỏi giá" in p["tags"] for p in people)


def test_phone_and_any_comment_rules_only_fire_when_switched_on(client, shop, graph):
    off = rule(shop, match="any", keywords=[], enabled=False)
    assert comment(client, "c1", "a", "đẹp quá")["status"] == "ignored"
    rule(shop, match="phone", keywords=[], hide=True, dm_text="Shop gọi mình ngay nhé")
    assert comment(client, "c2", "b", "0912 345 678 nha")["status"] == "replied"
    assert [c["comment_id"] for c in graph.of("hide_comment")] == ["c2"]
    shop.put(f"/care/rules/{off['id']}", {"match": "any", "dm_text": "Chào {ten}", "enabled": True})
    assert comment(client, "c3", "c", "đẹp quá")["status"] == "replied"
    assert comment(client, "c4", "d", "xem http://spam.xyz")["status"] == "skipped_spam"
    assert comment(client, "c5", "e", "shop lừa đảo, hàng giả")["status"] == "needs_human"


def test_rule_for_one_post_wins_and_other_pages_are_left_alone(client, shop, graph):
    rule(shop, dm_text="Chung")
    rule(shop, dm_text="Riêng bài 9", post_id="post9")
    comment(client, "c1", "a", "giá", post="post9")
    comment(client, "c2", "b", "giá", post="post1")
    assert [c["text"].split("\n")[-1] for c in graph.of("private_reply")] == ["Riêng bài 9", "Chung"]
    assert shop.post("/care/rules", {"keywords": ["x"], "dm_text": "y", "page_pk": 999}).status_code == 422


def test_matching_modes(shop):
    def hit(mode, words, said):
        body = {"rule": {"mode": mode, "keywords": words, "dm_text": "ok"}, "message": said}
        return shop.post("/care/rules/try", body).json()["matched"]

    assert hit("exact", ["giá"], "Gia?") and not hit("exact", ["giá"], "giá sao")
    assert hit("phrase", ["bảng giá"], "cho xin bang gia nha") and not hit("phrase", ["gia"], "giao hàng")
    assert hit("words", ["size bé"], "bé 5kg mặc size nào") and not hit("words", ["size bé"], "size nào")
    assert shop.get("/care/rules").json()["rules"] == []


def test_bad_rules_are_refused(shop):
    for body in ({"dm_text": "a"}, {"keywords": ["a"]}, {"keywords": ["a"], "dm_text": "{sdt}"},
                 {"scope": "message", "match": "any", "dm_text": "a"}, {"scope": "message", "keywords": ["a"]}):
        assert shop.post("/care/rules", body).status_code == 422, body


# ------------------------------------------------------------------------------- messages
def test_message_rule_answers_before_the_ai_and_can_call_a_person(client, shop, db, graph):
    rule(shop, scope="message", keywords=["bảo hành"], dm_text="Bảo hành 12 tháng {ten} nhé")
    rule(shop, scope="message", keywords=["đặt lịch"], dm_text="Mình cho shop xin giờ và SĐT nhé", handoff=True)
    assert say(client, "a", "bảo hành sao shop")["reason"] == "keyword_rule"
    assert sent(graph, "a")[-1].endswith("Bảo hành 12 tháng bạn nhé")
    assert say(client, "b", "cho mình đặt lịch")["status"] == "handoff"
    assert db.query(ShopConversation).filter_by(psid="b").one().status == "needs_human"
    assert say(client, "c", "lừa đảo, trả tiền lại, bảo hành gì")["reason"] != "keyword_rule"


# ------------------------------------------------------------------------------- saved replies and inbox
def test_saved_replies(shop, other_owner, client):
    q = shop.post("/care/quick-replies", {"shortcut": "/gia", "text": "Giá đây {ten}"}).json()["quick_reply"]
    assert q["shortcut"] == "gia"
    assert shop.post("/care/quick-replies", {"shortcut": "gia", "text": "x"}).status_code == 422
    assert client.get(shop.url("/care/quick-replies"), headers=other_owner["headers"]).status_code == 404
    assert shop.put(f"/care/quick-replies/{q['id']}", {"shortcut": "gia", "text": "Mới"}).json()["quick_reply"]["text"] == "Mới"
    shop.c.delete(shop.url(f"/care/quick-replies/{q['id']}"), headers=shop.h)
    assert shop.get("/care/quick-replies").json()["quick_replies"] == []


def test_inbox_views(client, shop, db):
    say(client, "phone", "sđt mình 0912345678")
    say(client, "plain", "shop ơi")
    c = db.query(ShopConversation).filter_by(psid="plain").one()
    db.add(ShopMessage(conversation_id=c.id, role="customer", text="alo"))
    db.commit()
    seen = lambda v: [x["psid"] for x in shop.get(f"/conversations?view={v}").json()["conversations"]]  # noqa: E731
    assert seen("has_phone") == ["phone"] and seen("unanswered") == ["plain"]


# ------------------------------------------------------------------------------- order updates
def order_on(shop, *names):
    conf = shop.get("/care/settings").json()["settings"]
    for n in names:
        conf["orders"][n]["on"] = True
    assert shop.put("/care/settings", {"orders": conf["orders"]}).status_code == 200


def make_order(db, shop, conv, **kw):
    o = ShopOrder(shop_id=shop.id, conversation_id=conv.id if conv else None, customer_name="Lan", total_amount=250000,
                  items_json='[{"name": "Tã", "qty": 2}]', **kw)
    db.add(o)
    db.commit()
    return o


def test_order_status_messages_the_customer_once(client, shop, db, graph):
    now = datetime.now(timezone.utc)
    conv = conv_at(client, db, "lan", "chào shop", now)
    o = make_order(db, shop, conv)
    shop.patch(f"/orders/{o.id}", {"status": "confirmed"})
    assert db.query(CareJob).count() == 0  # off by default
    order_on(shop, "shipping", "completed")
    shop.patch(f"/orders/{o.id}", {"status": "shipping"})
    assert jobs.run_due(db) == 0  # one minute to undo a wrong tap
    before = len(sent(graph, "lan"))
    assert jobs.run_due(db, now + timedelta(minutes=2)) == 1
    shop.patch(f"/orders/{o.id}", {"status": "confirmed"})
    shop.patch(f"/orders/{o.id}", {"status": "shipping"})
    assert jobs.run_due(db, now + timedelta(minutes=5)) == 0
    new = sent(graph, "lan")[before:]
    assert len(new) == 1 and f"#{o.id}" in new[0] and "Lan" in new[0] and "{" not in new[0]
    assert shop.get("/care/history").json()["history"][0]["status"] == "sent"


def test_order_message_is_dropped_when_undone_and_owner_is_told_when_window_closed(client, shop, db, graph):
    now = datetime.now(timezone.utc)
    order_on(shop, "shipping", "canceled")
    a = make_order(db, shop, conv_at(client, db, "a", "chào", now))
    b = make_order(db, shop, conv_at(client, db, "b", "chào", now - timedelta(hours=30)))
    count = len(graph.of("send_message"))
    shop.patch(f"/orders/{a.id}", {"status": "canceled"})
    shop.patch(f"/orders/{a.id}", {"status": "new"})
    shop.patch(f"/orders/{b.id}", {"status": "shipping"})
    jobs.run_due(db, now + timedelta(minutes=2))
    assert len(graph.of("send_message")) == count
    assert {j.detail for j in db.query(CareJob)} == {"Đơn đã đổi trạng thái", "Đã quá 24 giờ kể từ tin nhắn cuối của khách"}
    assert "Lan" in db.query(ShopNotification).filter_by(kind="care").one().title


def test_a_failed_send_is_kept_and_never_repeated(client, shop, db, graph):
    now = datetime.now(timezone.utc)
    order_on(shop, "shipping")
    o = make_order(db, shop, conv_at(client, db, "a", "chào", now))
    shop.patch(f"/orders/{o.id}", {"status": "shipping"})
    graph.fail_next = "send_message"
    jobs.run_due(db, now + timedelta(minutes=2))
    assert jobs.run_due(db, now + timedelta(minutes=9)) == 0
    assert db.query(CareJob).one().status == "failed"


# ------------------------------------------------------------------------------- appointments
def remind_on(shop, minutes, confirm=False):
    conf = shop.get("/care/settings").json()["settings"]["appointments"]
    conf["remind"].update(on=True, before_minutes=minutes)
    conf["confirm"]["on"] = confirm
    r = shop.put("/care/settings", {"appointments": conf})
    assert r.status_code == 200, r.text


def test_appointment_confirms_and_reminds_and_follows_a_new_time(client, shop, db, graph):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    conv = conv_at(client, db, "lan", "chào", now)
    remind_on(shop, [60], confirm=True)
    start = now + timedelta(hours=5)
    base = len(sent(graph, "lan"))
    r = shop.post("/care/appointments", {"conversation_id": conv.id, "service": "gội đầu", "start_at": start.isoformat()}).json()
    aid = r["appointment"]["id"]
    assert r["appointment"]["customer_name"] == "Lan" and r["overlaps"] == []
    jobs.run_due(db, now + timedelta(seconds=5))
    moved = start + timedelta(hours=2)
    shop.patch(f"/care/appointments/{aid}", {"start_at": moved.isoformat()})
    jobs.run_due(db, now + timedelta(seconds=10))  # confirms the new time
    jobs.run_due(db, start - timedelta(minutes=30))  # the old reminder must not go
    jobs.run_due(db, moved - timedelta(minutes=59))
    msgs = sent(graph, "lan")[base:]
    assert len(msgs) == 3 and all("gội đầu" in m for m in msgs)
    hour = moved.astimezone(timezone(timedelta(hours=7))).strftime("%H:%M")
    assert hour in msgs[2] and "nhắc" in msgs[2]


def test_canceled_appointment_is_silent_and_overlap_is_reported(client, shop, db, graph):
    now = datetime.now(timezone.utc)
    remind_on(shop, [60])
    start = now + timedelta(hours=5)
    a = shop.post("/care/appointments", {"customer_name": "A", "phone": "0912 345 678", "start_at": start.isoformat()}).json()
    b = shop.post("/care/appointments", {"customer_name": "B", "start_at": (start + timedelta(minutes=30)).isoformat()}).json()
    assert [x["customer_name"] for x in b["overlaps"]] == ["A"] and a["appointment"]["phone"] == "0912345678"
    shop.patch(f"/care/appointments/{a['appointment']['id']}", {"status": "canceled"})
    jobs.run_due(db, start - timedelta(minutes=20))
    assert [n.title for n in db.query(ShopNotification).filter_by(kind="care")][0].startswith("Chưa nhắn được B")
    assert db.query(ShopNotification).filter_by(kind="care").count() == 1
    assert shop.post("/care/appointments", {"customer_name": "C", "start_at": "2020-01-01T10:00:00"}).status_code == 422


def test_reminders_turned_on_later_cover_existing_appointments(shop, db):
    start = datetime.now(timezone.utc) + timedelta(hours=5)
    shop.post("/care/appointments", {"customer_name": "A", "start_at": start.isoformat()})
    assert db.query(CareJob).count() == 0
    remind_on(shop, [60, 120])
    assert db.query(CareJob).filter_by(status="scheduled").count() == 2


# ------------------------------------------------------------------------------- follow-up steps
def sequence(shop, db, at, **kw):
    r = shop.post("/care/sequences", {"name": "Hỏi thăm", "enabled": True,
                                      "steps": [{"after_minutes": 60, "text": "{ten} còn cần không ạ?"},
                                                {"after_minutes": 300, "text": "Shop vẫn giữ hàng nhé"}], **kw})
    assert r.status_code == 200, r.text
    from app.shop.care.models import CareSequence

    s = db.get(CareSequence, r.json()["sequence"]["id"])
    s.enabled_at = at
    db.commit()
    return s


def test_quiet_customer_gets_steps_until_they_write_back(client, shop, db, graph):
    sequence(shop, db, NOON - timedelta(hours=1))
    conv = conv_at(client, db, "lan", "chào shop", NOON)
    base = len(sent(graph, "lan"))
    plan.enroll_due(db, NOON + timedelta(minutes=30))
    assert db.query(CareJob).count() == 0
    plan.enroll_due(db, NOON + timedelta(minutes=61))
    plan.enroll_due(db, NOON + timedelta(minutes=62))
    assert db.query(CareJob).count() == 2
    jobs.run_due(db, NOON + timedelta(minutes=62))
    assert sent(graph, "lan")[base:] == ["Lan còn cần không ạ?"]
    db.add(ShopMessage(conversation_id=conv.id, role="customer", text="để mình xem", created_at=NOON + timedelta(hours=2)))
    db.commit()
    jobs.run_due(db, NOON + timedelta(minutes=301))
    assert len(sent(graph, "lan")) == base + 1
    assert db.query(CareJob).order_by(CareJob.id.desc()).first().detail == "Hai bên đã nhắn tiếp"


@pytest.mark.parametrize("said", ["đừng nhắn nữa", "thôi không mua nữa"])
def test_customers_who_refuse_are_left_alone(client, shop, db, graph, said):
    sequence(shop, db, NOON - timedelta(hours=1))
    conv_at(client, db, "lan", said, NOON)
    base = len(sent(graph, "lan"))
    plan.enroll_due(db, NOON + timedelta(minutes=61))
    jobs.run_due(db, NOON + timedelta(minutes=61))
    assert len(sent(graph, "lan")) == base


def test_offers_wait_for_the_morning(client, shop, db, graph):
    night = NOON + timedelta(hours=9, minutes=30)  # 21:30 in Vietnam
    sequence(shop, db, NOON)
    conv_at(client, db, "lan", "chào shop", night)
    base = len(sent(graph, "lan"))
    plan.enroll_due(db, night + timedelta(minutes=61))
    jobs.run_due(db, night + timedelta(minutes=61))
    assert len(sent(graph, "lan")) == base
    job = db.query(CareJob).order_by(CareJob.id).first()
    assert job.status == "scheduled" and job.run_at.replace(tzinfo=timezone.utc) == datetime(2027, 3, 11, 1, tzinfo=timezone.utc)


def test_tag_starts_a_sequence_and_switching_off_stops_it(client, shop, db, graph):
    s = sequence(shop, db, datetime.now(timezone.utc) - timedelta(hours=1), trigger="tag", tag="Quan tâm")
    conv_at(client, db, "lan", "chào", datetime.now(timezone.utc))
    cid = shop.get("/crm/customers").json()["customers"][0]["id"]
    shop.patch(f"/crm/customers/{cid}", {"tags": ["quan tam"]})
    plan.enroll_due(db, datetime.now(timezone.utc))
    assert db.query(CareJob).filter_by(status="scheduled").count() == 2
    shop.put(f"/care/sequences/{s.id}", {"name": "x", "trigger": "tag", "tag": "Quan tâm", "steps": plan.steps_of(s), "enabled": False})
    assert db.query(CareJob).filter_by(status="scheduled").count() == 0
    assert shop.post("/care/sequences", {"name": "x", "steps": [{"after_minutes": 2000, "text": "a"}]}).status_code == 422


# ------------------------------------------------------------------------------- bulk messages
def test_campaign_reaches_only_customers_facebook_allows(client, shop, db, graph):
    now = datetime.now(timezone.utc)
    conv_at(client, db, "moi", "chào", now)
    conv_at(client, db, "cu", "chào", now - timedelta(days=3))
    conv_at(client, db, "tuchoi", "đừng nhắn nữa", now)
    graph.commenters = {"c1": "binhluan"}
    comment(client, "c1", "x", "giá")  # got one private reply, never wrote back
    p = shop.post("/care/campaigns/preview", {}).json()
    assert p["reach"] == 1 and p["names"] == ["Moi"]
    assert {x["why"] for x in p["left_out"]} == {"Đã quá 24 giờ kể từ tin nhắn cuối của khách", "Khách đã nói không muốn nhận tin",
                                                 "Khách mới bình luận, chưa nhắn tin lại cho shop"}
    r = shop.post("/care/campaigns", {"name": "Tết", "text": "Chào {ten}, hàng mới về"})
    assert r.status_code == 200, r.text
    noon = NOON
    for c in db.query(ShopConversation).filter_by(psid="moi"):
        c.last_customer_at = noon
        for m in db.query(ShopMessage).filter_by(conversation_id=c.id):
            m.created_at = noon
    db.commit()
    base = len(graph.of("send_message"))
    plan.start_due_campaigns(db, noon)
    jobs.run_due(db, noon + timedelta(seconds=5))
    jobs.run_due(db, noon + timedelta(seconds=9))
    assert [c["text"] for c in graph.of("send_message")[base:]] == ["Chào Moi, hàng mới về"]
    plan.start_due_campaigns(db, noon + timedelta(minutes=1))
    c = shop.get("/care/campaigns").json()["campaigns"][0]
    assert c["status"] == "done" and c["counts"] == {"sent": 1}
    assert shop.post(f"/care/campaigns/{c['id']}/cancel").status_code == 409


def test_canceled_campaign_sends_nothing(client, shop, db, graph):
    conv_at(client, db, "a", "chào", NOON)
    c = shop.post("/care/campaigns", {"name": "x", "text": "y"}).json()["campaign"]
    plan.start_due_campaigns(db, NOON)
    assert db.query(CareJob).filter_by(status="scheduled").count() == 1
    shop.post(f"/care/campaigns/{c['id']}/cancel")
    base = len(graph.of("send_message"))
    assert jobs.run_due(db, NOON + timedelta(minutes=1)) == 0 and len(graph.of("send_message")) == base


# ------------------------------------------------------------------------------- access and privacy
def test_staff_can_book_but_not_send_in_bulk(client, shop):
    from app.shop.access import allowed

    base = f"/v1/shop/shops/{shop.id}/care"
    assert allowed("staff", "GET", f"{base}/quick-replies") and allowed("staff", "POST", f"{base}/appointments")
    for path in ("campaigns", "rules", "sequences", "settings"):
        assert not allowed("staff", "POST", f"{base}/{path}")


def test_erasing_a_customer_removes_their_care_data(client, shop, db):
    now = datetime.now(timezone.utc)
    conv = conv_at(client, db, "lan", "chào", now)
    remind_on(shop, [60])
    shop.post("/care/appointments", {"conversation_id": conv.id, "start_at": (now + timedelta(hours=5)).isoformat()})
    deletion.erase_customer(db, "lan", shop.id)
    assert db.query(CareJob).count() == 0 and db.query(CareAppointment).count() == 0
    assert db.query(ShopComment).count() == 0
