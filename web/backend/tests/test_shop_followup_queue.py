"""Follow-up queue: approving several texts at once, the 24 hour limit, the send log and automatic sending."""

from datetime import datetime, timedelta, timezone

import pytest

from conftest import fb_post, msg_event
from test_shop_crm_api import mk_conv, mk_order
from test_shop_followups import product, rows, talk
from test_shop_security_and_units import BEBE_PAGE

from app.shop.access import allowed
from app.shop.care import jobs
from app.shop.care.models import CareCampaign, CareJob
from app.shop.crm import autofollow, followups
from app.shop.crm import router as crm_router
from app.shop.crm.models import CrmFollowupDone, CrmFollowupSend, CrmFollowupSettings, CrmOrderExt
from app.shop.models import Shop, ShopConversation, ShopMessage
from app.shop.services.facebook.graph import GraphError
from app.shop.usage import get_billing, quota_status

NOON = datetime(2027, 3, 10, 5, 0, tzinfo=timezone.utc)  # 12:00 in Vietnam


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(crm_router, "BATCH_PAUSE_S", 0)


@pytest.fixture()
def shop(make_shop):
    s = make_shop("bebe")
    s.connect_page(BEBE_PAGE)
    return s


def chat_at(client, db, psid, at, text="shop ơi tư vấn em với"):
    fb_post(client, msg_event(BEBE_PAGE, psid, text))
    conv = db.query(ShopConversation).filter_by(psid=psid).one()
    for m in db.query(ShopMessage).filter_by(conversation_id=conv.id):
        m.created_at = at
    conv.last_customer_at = conv.last_message_at = at
    conv.status, conv.bot_paused, conv.paused_until = "open", False, None
    db.commit()
    return conv


def chat(client, db, psid, **ago):
    return chat_at(client, db, psid, datetime.now(timezone.utc) - timedelta(**ago))


def sent(graph, psid):
    return [c["text"] for c in graph.of("send_message") if c["psid"] == psid]


def item(row, text="Mình còn cần không ạ?"):
    return {"customer_id": row["customer_id"], "key": row["key"], "text": text}


def by_psid(db, shop):
    """Queue rows by the customer's Messenger id."""
    names = {c.id: c.psid for c in db.query(ShopConversation).filter_by(shop_id=shop.id)}
    return {names[r["conversation_id"]]: r for r in rows(shop)["followups"]}


def batch(shop, *items):
    r = shop.post("/crm/followups/send-batch", {"items": list(items)})
    assert r.status_code == 200, r.text
    return r.json()


def tag_no_contact(shop, row):
    assert shop.patch(f"/crm/customers/{row['customer_id']}", {"tags": [followups.NO_CONTACT_TAG]}).status_code == 200


# ------------------------------------------------------------------------------- approve and send several
def test_batch_sends_the_open_ones_and_reports_the_rest(client, shop, db, graph):
    for psid, hours in (("a", 5), ("late", 30), ("out", 5), ("b", 6)):
        chat(client, db, psid, hours=hours)
    unconnected = mk_conv(db, shop.id, "zalo-x", channel="zalo", name="Z")
    talk(db, unconnected, "shop ơi", datetime.now(timezone.utc) - timedelta(hours=5))
    q = by_psid(db, shop)
    tag_no_contact(shop, q["out"])  # tagged after the owner loaded the list
    out = batch(shop, *(item(q[p], f"Chào {p}") for p in ("a", "late", "out", "zalo-x", "b")))
    assert [r["status"] for r in out["results"]] == ["sent", "skipped", "skipped", "skipped", "sent"]
    assert (out["sent"], out["skipped"], out["failed"]) == (2, 3, 0)
    details = [r["detail"] for r in out["results"]]
    assert "24 giờ" in details[1] and "không muốn nhận tin" in details[2] and "chưa được kết nối" in details[3]
    assert sent(graph, "a")[-1] == "Chào a" and sent(graph, "b")[-1] == "Chào b"
    assert "Chào late" not in sent(graph, "late") and "Chào out" not in sent(graph, "out")
    log = shop.get("/crm/followups/history").json()["history"]
    assert [(h["status"], h["mode"], h["approved_by"], h["text"]) for h in log] == [
        ("sent", "manual", "Chủ shop", "Chào b"), ("sent", "manual", "Chủ shop", "Chào a")]


def test_window_is_checked_again_when_each_message_goes(client, shop, db, graph, monkeypatch):
    a, b = chat(client, db, "a", hours=5), chat(client, db, "b", hours=5)
    q = by_psid(db, shop)
    assert q["a"]["send"]["allowed"] and q["b"]["send"]["allowed"]
    real, b_id = graph.send_message, b.id

    def slow(token, psid, text, *args, **kw):
        # While the first message goes out, the second customer's window closes. The key must stay the same,
        # so only the stored messages age.
        for m in db.query(ShopMessage).filter_by(conversation_id=b_id):
            m.created_at = datetime.now(timezone.utc) - timedelta(hours=25)
        db.commit()
        return real(token, psid, text, *args, **kw)

    monkeypatch.setattr(graph, "send_message", slow)
    out = batch(shop, item(q["a"]), item(q["b"], "Trễ"))
    assert [r["status"] for r in out["results"]] == ["sent", "skipped"] and "24 giờ" in out["results"][1]["detail"]
    assert "Trễ" not in sent(graph, "b")


def test_platform_error_is_logged_and_the_others_still_go(client, shop, db, graph, monkeypatch):
    chat(client, db, "a", hours=5)
    chat(client, db, "b", hours=5)
    q, real = by_psid(db, shop), graph.send_message

    def flaky(token, psid, *args, **kw):
        if psid == "a":
            raise GraphError("(#10) outside allowed window")
        return real(token, psid, *args, **kw)

    monkeypatch.setattr(graph, "send_message", flaky)
    out = batch(shop, item(q["a"]), item(q["b"]))
    assert [r["status"] for r in out["results"]] == ["failed", "sent"]
    log = {h["status"]: h for h in shop.get("/crm/followups/history").json()["history"]}
    assert "(#10)" in log["failed"]["detail"]
    left = by_psid(db, shop)
    assert set(left) == {"a"} and left["a"]["send"]["allowed"]  # a failed message does not use up the 24 hours


def test_batch_size_and_empty_text(client, shop, db):
    chat(client, db, "a", hours=5)
    row = by_psid(db, shop)["a"]
    assert batch(shop, item(row, "   "))["results"][0]["status"] == "skipped"
    assert shop.post("/crm/followups/send-batch", {"items": []}).status_code == 422
    assert shop.post("/crm/followups/send-batch", {"items": [item(row)] * (crm_router.MAX_BATCH + 1)}).status_code == 422


def test_a_comment_alone_does_not_open_the_window(client, shop, db):
    conv = chat(client, db, "a", hours=5)
    for m in db.query(ShopMessage).filter_by(conversation_id=conv.id, role="customer"):
        m.meta_json = '{"source": "comment"}'
    db.commit()
    assert "bình luận" in by_psid(db, shop)["a"]["send"]["why"]


# ------------------------------------------------------------------------------- one per 24 hours
def test_one_followup_per_customer_per_day(client, shop, db, graph):
    conv = chat(client, db, "a", hours=5)
    assert batch(shop, item(by_psid(db, shop)["a"], "Một"))["sent"] == 1
    # The customer writes again and goes quiet: a new suggestion, still inside 24 hours of the first message.
    talk(db, conv, "để mình xem", datetime.now(timezone.utc) - timedelta(hours=3))
    conv.last_message_at = conv.last_customer_at
    db.commit()
    row = by_psid(db, shop)["a"]
    assert row["send"]["capped"] and not row["send"]["allowed"]
    assert shop.post("/crm/followups/send", item(row, "Hai")).status_code == 409
    assert batch(shop, item(row, "Hai"))["results"][0]["detail"] == followups.CAPPED
    assert "Hai" not in sent(graph, "a")

    # An answer to a customer who is waiting for the shop is not a follow-up.
    talk(db, conv, "cho mình gặp nhân viên", datetime.now(timezone.utc))
    conv.status = "needs_human"
    db.commit()
    waiting = by_psid(db, shop)["a"]
    assert waiting["reason"] == "waiting" and shop.post("/crm/followups/send", item(waiting, "Dạ có ạ")).status_code == 200

    conv.status = "open"
    conv.last_customer_at = conv.last_message_at = datetime.now(timezone.utc) - timedelta(hours=3)
    for r in db.query(CrmFollowupSend):
        r.created_at = datetime.now(timezone.utc) - timedelta(hours=25)
    db.query(CrmFollowupDone).delete()
    db.commit()
    assert not followups.list_followups(db, conv_shop(db, conv))["followups"][0]["send"]["capped"]


def conv_shop(db, conv):
    return db.get(Shop, conv.shop_id)


def test_limit_is_shared_with_bulk_messages(client, shop, db, graph):
    a = chat_at(client, db, "a", NOON - timedelta(hours=5))
    b = chat_at(client, db, "b", NOON - timedelta(hours=5))
    camp = CareCampaign(shop_id=shop.id, name="x", text="Khuyến mãi", run_at=NOON, status="sending")
    db.add(camp)
    db.flush()
    s = conv_shop(db, a)
    followups.list_followups(db, s, now=NOON)  # creates the customer profiles
    jobs.add_job(db, shop.id, "c:a", "campaign", camp.id, a.id, "Khuyến mãi", NOON)
    db.commit()
    jobs.run_due(db, NOON)
    assert sent(graph, "a")[-1] == "Khuyến mãi"
    data = {r["conversation_id"]: r for r in followups.list_followups(db, s, now=NOON + timedelta(hours=3))["followups"]}
    assert data[a.id]["send"]["capped"] and not data[b.id]["send"]["capped"]

    # and the other way round
    db.add(CrmFollowupSend(shop_id=shop.id, customer_id=data[b.id]["customer_id"], conversation_id=b.id, key="k", reason="asked",
                           mode="manual", status="sent", created_at=NOON))
    jobs.add_job(db, shop.id, "c:b", "campaign", camp.id, b.id, "Khuyến mãi", NOON)
    db.commit()
    jobs.run_due(db, NOON + timedelta(minutes=5))
    assert "Khuyến mãi" not in sent(graph, "b")
    assert db.query(CareJob).filter_by(key="c:b").one().detail == followups.CAPPED


# ------------------------------------------------------------------------------- automatic sending
def switch(shop, db, on=True, at=NOON - timedelta(days=5)):
    assert shop.put("/crm/followup-settings", {"auto_on": on}).json()["auto_on"] is on
    db.expire_all()
    db.get(CrmFollowupSettings, shop.id).changed_at = at
    db.commit()
    return db.get(Shop, shop.id)


def tick(db, now):
    """What the background worker does, at `now`."""
    db.expire_all()
    autofollow.plan_due(db, now)
    jobs.run_due(db, now)
    db.expire_all()


def auto_sends(db, status="sent"):
    return db.query(CrmFollowupSend).filter_by(mode="auto", status=status).all()


def test_auto_is_off_until_the_owner_turns_it_on(client, shop, db, graph):
    chat_at(client, db, "a", NOON - timedelta(hours=5))
    before = len(sent(graph, "a"))
    assert shop.get("/crm/followup-settings").json()["auto_on"] is False
    tick(db, NOON)
    assert len(sent(graph, "a")) == before and db.query(CareJob).count() == 0
    url = f"/v1/shop/shops/{shop.id}/crm/followup-settings"
    assert not allowed("staff", "PUT", url) and allowed("manager", "PUT", url)


def test_auto_sends_once_per_conversation_and_counts_a_reply(client, shop, db, graph):
    name = product(shop)
    conv = chat_at(client, db, "a", NOON - timedelta(hours=5), f"{name} còn hàng không shop")
    s = switch(shop, db)
    before_used = get_billing(db, s, NOON).session_used_micros
    before = len(sent(graph, "a"))
    tick(db, NOON)
    tick(db, NOON + timedelta(minutes=5))
    out = sent(graph, "a")[before:]
    assert len(out) == 1 and name in out[0] and "giảm" not in out[0]
    db.expire_all()
    q = quota_status(db, s, NOON)
    assert get_billing(db, s, NOON).session_used_micros > before_used
    assert q["session"]["percent"] > 0 and q["exhausted"] is False
    log = auto_sends(db)
    assert [(r.reason, r.approved_by) for r in log] == [("asked", "Chủ shop")]
    assert db.query(ShopMessage).filter_by(conversation_id=conv.id).order_by(ShopMessage.id.desc()).first().role == "bot"

    # The customer answers and goes quiet again, two days later: never a second automatic message in this chat.
    later = NOON + timedelta(days=2)
    talk(db, conv, "để mình xem", later - timedelta(hours=5))
    tick(db, later)
    assert len(sent(graph, "a")) == before + 1


def test_auto_only_for_unfinished_orders_and_questions(client, shop, db, graph):
    waiting = chat_at(client, db, "w", NOON - timedelta(hours=5))
    waiting.status = "needs_human"
    taken = chat_at(client, db, "t", NOON - timedelta(hours=5))
    taken.bot_paused = True  # a person is handling this chat
    buyer = chat_at(client, db, "p", NOON - timedelta(hours=5))
    order = mk_order(db, shop.id, "0900000901", 400_000, conv=buyer, days_ago=1, status="confirmed")
    order.created_at = NOON - timedelta(days=5)
    db.add(CrmOrderExt(shop_id=shop.id, order_id=order.id, payment_status="unpaid"))
    draft = chat_at(client, db, "d", NOON - timedelta(hours=5))
    draft.order_draft_json = '{"items": [{"name": "Tã quần", "qty": 1}]}'
    db.commit()
    s = switch(shop, db)
    reasons = {r["reason"] for r in followups.list_followups(db, s, now=NOON)["followups"]}
    assert "waiting" in reasons and "unpaid" in reasons
    for i in range(4):
        tick(db, NOON + timedelta(minutes=i))
    assert [(r.reason, r.conversation_id) for r in auto_sends(db)] == [("draft", draft.id)]
    assert "Tã quần" in sent(graph, "d")[-1]


def test_auto_respects_window_opt_out_and_new_messages(client, shop, db, graph):
    chat_at(client, db, "late", NOON - timedelta(hours=25))
    chat_at(client, db, "stop", NOON - timedelta(hours=5), "đừng nhắn cho mình nữa")
    wrote, tagged = (chat_at(client, db, p, NOON - timedelta(hours=5)) for p in ("wrote", "tagged"))
    s = switch(shop, db)
    counts = {p: len(sent(graph, p)) for p in ("late", "stop", "wrote", "tagged")}
    assert autofollow.plan_due(db, NOON) == 2
    # Between planning and sending, one customer writes and the other is tagged.
    talk(db, wrote, "mình hỏi thêm", NOON + timedelta(seconds=1))
    row = next(r for r in followups.list_followups(db, s, now=NOON)["followups"] if r["conversation_id"] == tagged.id)
    tag_no_contact(shop, row)
    db.expire_all()
    jobs.run_due(db, NOON + timedelta(minutes=1))
    assert {p: len(sent(graph, p)) for p in counts} == counts and not auto_sends(db)
    assert sorted(r.detail for r in auto_sends(db, "skipped")) == [
        "Khách không muốn nhận tin", "Khách đã nhắn lại, đã mua hoặc shop đã xử lý"]


def test_quiet_hours_wait_for_the_morning_or_drop(client, shop, db, graph):
    night = datetime(2027, 3, 10, 14, 30, tzinfo=timezone.utc)  # 21:30 in Vietnam
    morning = datetime(2027, 3, 11, 1, 0, tzinfo=timezone.utc)  # 08:00
    chat_at(client, db, "ok", night - timedelta(hours=5))
    chat_at(client, db, "gone", night - timedelta(hours=20))  # window closes before 08:00
    before = {p: len(sent(graph, p)) for p in ("ok", "gone")}
    switch(shop, db)
    tick(db, night)
    tick(db, morning - timedelta(minutes=1))
    assert {p: len(sent(graph, p)) for p in before} == before
    assert db.query(CareJob).filter_by(status="scheduled").one().run_at.replace(tzinfo=timezone.utc) == morning
    assert len(auto_sends(db, "skipped")) == 1
    tick(db, morning)
    tick(db, morning + timedelta(minutes=1))
    assert len(sent(graph, "ok")) == before["ok"] + 1 and len(sent(graph, "gone")) == before["gone"]


@pytest.mark.parametrize("hour,minute,quiet", [(20, 59, False), (21, 0, True), (7, 59, True), (8, 0, False)])
def test_quiet_hours_are_vietnam_time(hour, minute, quiet):
    at = datetime(2027, 3, 10, hour, minute, tzinfo=autofollow.QUIET_TZ)
    assert (autofollow._morning(at) is not None) is quiet


def test_job_planned_by_day_still_waits_when_it_runs_at_night(client, shop, db, graph):
    evening = datetime(2027, 3, 10, 13, 59, tzinfo=timezone.utc)  # 20:59
    chat_at(client, db, "a", evening - timedelta(hours=5))
    before = len(sent(graph, "a"))
    switch(shop, db)
    autofollow.plan_due(db, evening)
    jobs.run_due(db, evening + timedelta(minutes=2))
    assert len(sent(graph, "a")) == before and db.query(CareJob).one().status == "scheduled"


def test_auto_messages_are_spaced_out(client, shop, db, graph):
    for i in range(3):
        chat_at(client, db, f"s{i}", NOON - timedelta(hours=5))
    switch(shop, db)
    autofollow.plan_due(db, NOON)
    at = sorted(j.run_at for j in db.query(CareJob))
    assert at[1] - at[0] == at[2] - at[1] == autofollow.GAP
    jobs.run_due(db, NOON + timedelta(minutes=5))  # the worker was down: still not all at once
    assert len(auto_sends(db)) == 1


def test_auto_after_a_manual_send_and_after_switching_off(client, shop, db, graph):
    a = chat_at(client, db, "a", NOON - timedelta(hours=5))
    chat_at(client, db, "b", NOON - timedelta(hours=5))
    s = switch(shop, db)
    assert autofollow.plan_due(db, NOON) == 2
    row = next(r for r in followups.list_followups(db, s, now=NOON)["followups"] if r["conversation_id"] == a.id)
    db.add(CrmFollowupSend(shop_id=shop.id, customer_id=row["customer_id"], conversation_id=a.id, key="other", reason="unpaid",
                           mode="manual", status="sent", created_at=NOON - timedelta(hours=1)))
    db.commit()
    jobs.run_due(db, NOON)
    assert not auto_sends(db) and auto_sends(db, "skipped")[0].detail == followups.CAPPED
    switch(shop, db, on=False)
    jobs.run_due(db, NOON + timedelta(minutes=5))
    assert not auto_sends(db) and db.query(CareJob).filter_by(status="scheduled").count() == 0


def test_auto_failure_is_logged_and_left_for_the_owner(client, shop, db, graph, monkeypatch):
    chat_at(client, db, "a", NOON - timedelta(hours=5))
    s = switch(shop, db)
    used = get_billing(db, s, NOON).session_used_micros

    def boom(*a, **kw):
        raise GraphError("(#551) not available")

    monkeypatch.setattr(graph, "send_message", boom)
    tick(db, NOON)
    tick(db, NOON + timedelta(minutes=5))
    assert ["(#551)" in r.detail for r in auto_sends(db, "failed")] == [True]  # tried once, not again and again
    db.expire_all()
    assert get_billing(db, s, NOON).session_used_micros == used
    assert followups.list_followups(db, s, now=NOON)["followups"][0]["send"]["allowed"]


def test_auto_stops_when_the_quota_is_used_up(client, shop, db, graph, monkeypatch):
    chat_at(client, db, "a", NOON - timedelta(hours=5))
    switch(shop, db)
    monkeypatch.setattr(autofollow, "quota_status", lambda *a: {"exhausted": True})
    tick(db, NOON)
    assert not auto_sends(db) and "hết lượt" in auto_sends(db, "skipped")[0].detail


def test_turning_on_leaves_older_chats_alone(client, shop, db):
    chat_at(client, db, "a", NOON - timedelta(hours=5))
    switch(shop, db, at=NOON - timedelta(hours=1))
    assert autofollow.plan_due(db, NOON) == 0


def test_zalo_uses_its_free_48_hours(client, shop, db, monkeypatch):
    conv = mk_conv(db, shop.id, "demo-z", channel="zalo", name="Z")
    talk(db, conv, "shop ơi", NOON - timedelta(hours=40))
    switch(shop, db)
    tick(db, NOON)
    assert len(auto_sends(db)) == 1
    other = mk_conv(db, shop.id, "demo-z2", channel="zalo", name="Z2")
    talk(db, other, "shop ơi", NOON - timedelta(hours=49))
    monkeypatch.setenv("NANA_ZALO_PAID_CS_ENABLED", "1")
    tick(db, NOON + timedelta(minutes=5))
    assert len(auto_sends(db)) == 1


# ------------------------------------------------------------------------------- other shops, erasure
def test_tenant_isolation(client, shop, db, graph, other_owner):
    chat(client, db, "a", hours=5)
    row = by_psid(db, shop)["a"]
    base, h = f"/v1/shop/shops/{shop.id}/crm", other_owner["headers"]
    assert client.post(f"{base}/followups/send-batch", json={"items": [item(row)]}, headers=h).status_code == 404
    assert client.get(f"{base}/followups/history", headers=h).status_code == 404
    assert client.get(f"{base}/followup-settings", headers=h).status_code == 404
    assert client.put(f"{base}/followup-settings", json={"auto_on": True}, headers=h).status_code == 404

    theirs = client.post("/v1/shop/shops", json={"name": "Shop khác"}, headers=h)
    assert theirs.status_code == 200, theirs.text
    sid = theirs.json()["shop"]["id"]
    out = client.post(f"/v1/shop/shops/{sid}/crm/followups/send-batch", json={"items": [item(row, "Lạ")]}, headers=h).json()
    assert out["results"][0]["status"] == "skipped" and "Lạ" not in sent(graph, "a")
    assert db.query(CrmFollowupSend).count() == 0


def test_erasing_a_customer_removes_the_log(client, shop, db):
    chat(client, db, "a", hours=5)
    row = by_psid(db, shop)["a"]
    batch(shop, item(row))
    assert db.query(CrmFollowupSend).count() == 1
    assert shop.c.delete(shop.url(f"/crm/customers/{row['customer_id']}"), headers=shop.h).status_code == 200
    assert db.query(CrmFollowupSend).count() == 0
