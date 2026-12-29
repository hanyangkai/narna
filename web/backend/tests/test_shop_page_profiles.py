"""Every connected Page answers from its own business profile, never from a demo or another tenant's."""

from __future__ import annotations

import json

import pytest
from conftest import Shopper, comment_event, fb_post, msg_event

from app.database import _backfill_page_profiles
from app.models import SchemaRevision
from app.shop import page_profiles, setup, wording
from app.shop.engine import handle_customer_message
from app.shop.knowledge import empty_knowledge, load_knowledge, save_knowledge
from app.shop.llm import set_provider
from app.shop.llm.mock import MockProvider
from app.shop.models import Shop, ShopComment, ShopKnowledge, ShopPage, ShopPageProfile
from app.shop.services.facebook.graph import GraphError, LiveGraph

NANA, OTHER = "1425226490677560", "2000000000000001"
RETAIL_WORDS = ("size", "lên đơn", "tồn kho", "ship", "shop")
SPA = {"shop_name": "Spa Hoa", "business_type": "service", "website": "https://spahoa.vn",
       "products": [{"name": "Gội đầu dưỡng sinh", "price": 150000}], "faq": [{"q": "Spa ở đâu", "a": "12 Lê Lợi ạ."}]}
CAFE = {"shop_name": "Cà phê Mộc", "business_type": "retail", "products": [{"name": "Cà phê hạt", "price": 220000}]}


@pytest.fixture(autouse=True)
def no_rate_history():
    setup._recent_drafts.clear()


@pytest.fixture()
def shop(client, owner):
    sid = client.post("/v1/shop/shops", json={"name": "Công ty A"}, headers=owner["headers"]).json()["shop"]["id"]
    return Shopper(client, owner["headers"], sid)


class Model(MockProvider):
    def __init__(self, out):
        self.out, self.prompts = out, []

    def complete_json(self, system, prompt):
        self.prompts.append(system)
        if isinstance(self.out, Exception):
            raise self.out
        return self.out


def confirm(shop, pk, k):
    r = shop.put(f"/pages/{pk}/profile", {"knowledge": k})
    assert r.status_code == 200, r.text
    return r.json()


def sent(graph):
    return graph.of("send_message")[-1]["text"]


def comment(client, page, text, cid="c1", psid="u1"):
    return fb_post(client, comment_event(page, f"{page}_{cid}", psid, text))


def last_comment(db):
    db.expire_all()
    return db.query(ShopComment).order_by(ShopComment.id.desc()).first()


# ------------------------------------------------------------------ which profile answers
def test_page_on_a_demo_shop_never_speaks_as_the_demo(client, make_shop, db, graph):
    demo = make_shop("bebe")
    assert db.get(Shop, demo.id).is_demo
    demo.connect_page(NANA)
    page = db.query(ShopPage).filter(ShopPage.page_id == NANA).one()
    fb_post(client, msg_event(NANA, "u1", "xin chào"))
    fb_post(client, msg_event(NANA, "u1", "giá bao nhiêu"))
    texts = " ".join(c["text"] for c in graph.of("send_message"))
    assert page.name in texts
    assert "BEBE" not in texts and "Tã" not in texts and "đ " not in texts.replace("được", "")
    assert demo.get(f"/pages/{page.id}/profile").json()["profile"]["source"] == "none"


def test_page_without_a_profile_asks_about_the_question_and_calls_a_person(client, shop, db, graph):
    pk = shop.connect_page(OTHER)["id"]
    fb_post(client, msg_event(OTHER, "u1", "bên mình giá bao nhiêu vậy"))
    text = sent(graph)
    name = db.get(ShopPage, pk).name
    assert name in text and "giá" in text and "nhân viên" in text
    assert not any(ch in text for ch in ("000đ", "BEBE"))


def test_page_uses_the_shop_profile_until_it_has_its_own(client, shop, graph):
    shop.put("/knowledge", {"knowledge": CAFE})
    pk = shop.connect_page(OTHER)["id"]
    assert shop.get(f"/pages/{pk}/profile").json()["profile"]["source"] == "shop"
    fb_post(client, msg_event(OTHER, "u1", "cà phê hạt giá bao nhiêu"))
    assert "220.000đ" in sent(graph)
    assert confirm(shop, pk, SPA)["profile"]["source"] == "own"
    fb_post(client, msg_event(OTHER, "u2", "gội đầu dưỡng sinh giá bao nhiêu"))
    assert "150.000đ" in sent(graph) and "Spa Hoa" in sent(graph)
    assert shop.c.delete(shop.url(f"/pages/{pk}/profile"), headers=shop.h).json()["profile"]["source"] == "shop"


def test_two_pages_of_one_shop_answer_as_two_businesses(client, shop, graph, db):
    shop.set_plan(db, "business")
    a, b = shop.connect_page(NANA)["id"], shop.connect_page(OTHER)["id"]
    confirm(shop, a, SPA)
    confirm(shop, b, CAFE)
    for page, mine, price, theirs in ((NANA, "Spa Hoa", "150.000đ", "Cà phê"), (OTHER, "Cà phê Mộc", "220.000đ", "Spa")):
        fb_post(client, msg_event(page, "u1", "gội đầu dưỡng sinh giá bao nhiêu" if page == NANA else "cà phê hạt giá bao nhiêu"))
        assert mine in sent(graph) and price in sent(graph) and theirs not in sent(graph)
    assert load_knowledge_name(shop) == ""


def load_knowledge_name(shop):
    return shop.get("/knowledge").json()["knowledge"]["shop_name"]


def test_disclosure_names_the_page_profile(client, shop, graph):
    pk = shop.connect_page(NANA)["id"]
    confirm(shop, pk, {**SPA, "shop_name": "Nana AI"})
    fb_post(client, msg_event(NANA, "u1", "xin chào"))
    assert sent(graph).startswith("[Mình là trợ lý AI của Nana AI.")


def test_a_tenant_cannot_read_or_write_another_tenants_page(client, shop, other_owner, db):
    pk = shop.connect_page(NANA)["id"]
    confirm(shop, pk, SPA)
    sid = client.post("/v1/shop/shops", json={"name": "B"}, headers=other_owner["headers"]).json()["shop"]["id"]
    for shop_id in (sid, shop.id):
        url = f"/v1/shop/shops/{shop_id}/pages/{pk}/profile"
        h = other_owner["headers"]
        assert client.get(url, headers=h).status_code == 404
        assert client.put(url, json={"knowledge": CAFE}, headers=h).status_code == 404
        assert client.delete(url, headers=h).status_code == 404
        assert client.post(url + "/draft", headers=h).status_code == 404
        assert client.get(f"/v1/shop/shops/{shop_id}/setup?page_pk={pk}", headers=h).status_code == 404
        body = {"message": "hi", "page_pk": pk}
        assert client.post(f"/v1/shop/shops/{shop_id}/playground", json=body, headers=h).status_code == 404
    page, stranger = db.get(ShopPage, pk), db.get(Shop, sid)
    with pytest.raises(ValueError):
        page_profiles.load_for_page(db, stranger, page)
    db.query(ShopPageProfile).filter_by(page_pk=pk).update({"shop_id": sid})  # a row left behind by another tenant
    db.commit()
    assert page_profiles.resolve(db, page)[1] == page_profiles.NONE


# ------------------------------------------------------------------ drafts
def test_connecting_a_page_writes_a_draft_that_is_not_used_until_confirmed(client, shop, db, graph):
    graph.about = {"about": "Spa dưỡng sinh. Gội đầu dưỡng sinh 150.000đ", "phone": "0900000000"}
    set_provider(Model({"products": [{"name": "Gội đầu dưỡng sinh", "price": 150000}, {"name": "Massage đá nóng", "price": 990000}]}))
    pk = shop.connect_page(NANA)["id"]
    out = shop.get(f"/pages/{pk}/profile").json()
    assert out["profile"]["draft_status"] == "ready" and out["profile"]["source"] == "none"
    draft = out["draft"]
    assert [p["price"] for p in draft["products"] if p["price"]] == [150000], "a price the source never states is dropped"
    assert draft["hotline"] == "0900000000"
    set_provider(None)
    fb_post(client, msg_event(NANA, "u1", "gội đầu dưỡng sinh giá bao nhiêu"))
    assert "150.000đ" not in sent(graph)
    played = shop.post("/playground", {"message": "gội đầu dưỡng sinh giá bao nhiêu", "page_pk": pk, "draft": True}).json()
    assert "150.000đ" in " ".join(played["replies"])

    out = confirm(shop, pk, draft)
    assert out["profile"]["source"] == "own" and out["draft"] is None and not out["profile"]["has_draft"]
    fb_post(client, msg_event(NANA, "u2", "gội đầu dưỡng sinh giá bao nhiêu"))
    assert "150.000đ" in sent(graph)


def test_reconnecting_keeps_the_confirmed_profile(shop, db):
    pk = shop.connect_page(NANA)["id"]
    confirm(shop, pk, SPA)
    shop.connect_page(NANA)
    out = shop.get(f"/pages/{pk}/profile").json()
    assert out["knowledge"]["shop_name"] == "Spa Hoa" and out["draft"] is None


def test_a_new_draft_does_not_touch_the_profile_in_use(shop, graph):
    pk = shop.connect_page(NANA)["id"]
    confirm(shop, pk, SPA)
    graph.about = {"about": "Nội dung mới"}
    set_provider(Model({"description": "Nội dung mới"}))
    out = shop.post(f"/pages/{pk}/profile/draft").json()
    assert out["draft"]["description"] == "Nội dung mới" and out["knowledge"]["description"] == ""
    assert out["profile"]["source"] == "own"


def test_draft_failure_is_shown_and_never_breaks_the_connection(shop, monkeypatch):
    def boom(*a):
        raise RuntimeError("x")

    monkeypatch.setattr(page_profiles, "build_draft", boom)
    pk = shop.connect_page(NANA)["id"]
    p = shop.get(f"/pages/{pk}/profile").json()["profile"]
    assert p["status"] == "connected" and p["draft_status"] == "failed" and p["draft_note"]


# ------------------------------------------------------------------ comments
def test_comment_reply_says_inbox_only_after_the_private_reply_arrived(client, shop, db, graph):
    confirm(shop, shop.connect_page(NANA)["id"], SPA)
    comment(client, NANA, "gội đầu dưỡng sinh giá bao nhiêu ạ")
    call, public = graph.of("private_reply")[0], graph.of("reply_comment")[0]["text"]
    assert (call["page_id"], call["comment_id"]) == (NANA, f"{NANA}_c1") and "150.000đ" in call["text"]
    assert "Gội đầu dưỡng sinh" in public and "đã inbox" in public and "Spa Hoa" in public
    assert not any(w in public.lower() for w in RETAIL_WORDS)
    row = last_comment(db)
    assert row.dm_sent and row.status == "replied" and row.reply_text == public


@pytest.mark.parametrize("template", ["", "Dạ đã gửi thông tin qua tin nhắn cho bạn rồi ạ, bạn kiểm tra inbox nhé"])
def test_failed_private_reply_is_never_called_an_inbox(client, shop, db, graph, template):
    confirm(shop, shop.connect_page(NANA)["id"], {**SPA, "comment_reply_template": template})
    graph.fail_next = "private_reply"
    graph.fail_with = GraphError("Unsupported post request", code=100, subcode=33)
    comment(client, NANA, "gội đầu dưỡng sinh giá bao nhiêu ạ")
    public = graph.of("reply_comment")[0]["text"]
    assert not wording.claims_dm(public)
    assert "150.000đ" in public and "nhắn tin cho Spa Hoa" in public
    row = last_comment(db)
    assert row.dm_sent is False and row.status == "error"
    assert "100" in row.note and "33" in row.note


def test_comment_on_a_page_with_no_profile_asks_and_calls_a_person(client, shop, db, graph):
    pk = shop.connect_page(NANA)["id"]
    comment(client, NANA, "giá bao nhiêu vậy ad")
    name = db.get(ShopPage, pk).name
    assert name in graph.of("private_reply")[0]["text"] and "giá" in graph.of("private_reply")[0]["text"]
    assert name in graph.of("reply_comment")[0]["text"]
    row = last_comment(db)
    assert row.status == "needs_human" and row.dm_sent


def test_model_written_comment_reply_is_checked(client, shop, graph):
    confirm(shop, shop.connect_page(NANA)["id"], SPA)
    set_provider(Model({"public_reply": "Dạ gội đầu dưỡng sinh giá 150.000đ ạ.", "private_reply": "Dạ giá 150.000đ, mời bạn ghé 12 Lê Lợi ạ."}))
    comment(client, NANA, "gội đầu giá bao nhiêu ạ")
    assert graph.of("reply_comment")[0]["text"].startswith("Dạ gội đầu dưỡng sinh giá 150.000đ ạ.")
    set_provider(Model({"public_reply": "Dạ giá 99.000đ, mình đã inbox bạn ạ.", "private_reply": "Dạ giá 99.000đ ạ."}))
    graph.fail_next = "private_reply"
    comment(client, NANA, "gội đầu giá bao nhiêu ạ", cid="c2", psid="u2")
    public = graph.of("reply_comment")[1]["text"]
    assert "99.000" not in public and not wording.claims_dm(public)


def test_private_reply_request_shape():
    calls = []

    def transport(method, url, payload, headers):
        calls.append((method, url, payload))
        return {"recipient_id": "9", "message_id": "m"}

    LiveGraph(transport).private_reply("tok", "PAGE", "PAGE_1_2", "chào")
    method, url, payload = calls[0]
    assert method == "POST" and url.split("?")[0].endswith("/PAGE/messages") and "tok" not in url
    assert payload == {"recipient": {"comment_id": "PAGE_1_2"}, "message": {"text": "chào"}}


# ------------------------------------------------------------------ fortune telling
def test_huyen_co_sends_chart_questions_to_its_website(client, make_shop, graph):
    shop = make_shop("huyenco")
    shop.connect_page("1524703890722861")
    set_provider(Model({"public_reply": "Bạn mệnh Kim, năm nay phát tài.", "private_reply": "Bạn mệnh Kim, năm nay phát tài."}))
    fb_post(client, msg_event("1524703890722861", "u1", "xem tử vi giúp mình, sinh 1990"))
    comment(client, "1524703890722861", "xem lá số tử vi cho mình với")
    everything = " ".join(c["text"] for c in graph.calls if "text" in c)
    assert "huyenco.net" in graph.of("reply_comment")[0]["text"] and "huyenco.net" in graph.of("private_reply")[0]["text"]
    assert "phát tài" not in everything


# ------------------------------------------------------------------ price changes made on the shop
def test_shop_price_change_reaches_pages_but_keeps_their_own_price(shop, db):
    shop.set_plan(db, "business")
    shop.put("/knowledge", {"knowledge": CAFE})
    a, b = shop.connect_page(NANA)["id"], shop.connect_page(OTHER)["id"]
    confirm(shop, a, CAFE)
    confirm(shop, b, {**CAFE, "products": [{"name": "Cà phê hạt", "price": 199000}]})
    shop.put("/knowledge", {"knowledge": {**CAFE, "products": [{"name": "Cà phê hạt", "price": 230000}]}})
    prices = [shop.get(f"/pages/{pk}/profile").json()["knowledge"]["products"][0]["price"] for pk in (a, b)]
    assert prices == [230000, 199000]


# ------------------------------------------------------------------ migration
def _old_database(db, owner, name, knowledge, pages):
    """A shop as it was before this change."""
    shop = Shop(org_id=owner["org_id"], name=name, preset="")
    db.add(shop)
    db.flush()
    for page_id, title in pages:
        db.add(ShopPage(shop_id=shop.id, page_id=page_id, name=title, status="connected"))
    db.commit()
    save_knowledge(db, shop.id, {**empty_knowledge(), **knowledge})
    return shop


def _migrate(db):
    db.query(SchemaRevision).filter_by(revision=page_profiles.MIGRATION).delete()
    db.commit()
    _backfill_page_profiles()
    db.expire_all()


def test_migration_keeps_the_profiles_entered_by_hand(db, owner):
    nana = _old_database(db, owner, "Nana Demo Store", {"shop_name": "Nana AI", "description": "Trợ lý AI"}, [(NANA, "Nana AI")])
    huyen = _old_database(db, owner, "Huyền Cơ", {"shop_name": "Huyền Cơ", "website": "https://huyenco.net"},
                          [("1524703890722861", "Huyền Cơ")])
    before = {r.shop_id: r.data_json for r in db.query(ShopKnowledge)}
    _migrate(db)
    assert {r.shop_id: r.data_json for r in db.query(ShopKnowledge)} == before
    assert db.get(Shop, nana.id).is_demo and not db.get(Shop, huyen.id).is_demo
    pages = {p.page_id: p for p in db.query(ShopPage)}
    k, source = page_profiles.resolve(db, pages[NANA])
    assert (k["shop_name"], k["description"], source) == ("Nana AI", "Trợ lý AI", "own")
    k, source = page_profiles.resolve(db, pages["1524703890722861"])
    assert (k["shop_name"], source) == ("Huyền Cơ", "shop")

    # The reviewers get their sample back, and the Page keeps speaking as itself.
    page_profiles.restore_demo(db, db.get(Shop, nana.id), {"shop_name": "Nana Demo Store", "products": [{"name": "Áo mẫu", "price": 1000}]})
    assert load_knowledge(db, nana.id)["shop_name"] == "Nana Demo Store"
    assert page_profiles.resolve(db, pages[NANA])[0]["shop_name"] == "Nana AI"

    # A second start changes nothing the owner did since.
    page_profiles.save(db, pages[NANA], {"shop_name": "Nana mới", "description": "x"})
    _backfill_page_profiles()
    db.expire_all()
    assert page_profiles.own(db, pages[NANA])["shop_name"] == "Nana mới"


def test_page_can_take_its_own_copy_of_the_shop_profile(db, owner):
    shop = _old_database(db, owner, "Nana AI", {"shop_name": "Nana AI", "description": "Trợ lý AI"}, [(NANA, "Nana AI")])
    _migrate(db)
    page = db.query(ShopPage).one()
    assert not db.get(Shop, shop.id).is_demo and page_profiles.resolve(db, page)[1] == "shop"
    page_profiles.copy_from_shop(db, page)
    save_knowledge(db, shop.id, {"shop_name": "Mẫu"})
    assert page_profiles.resolve(db, page)[0]["shop_name"] == "Nana AI"
    with pytest.raises(ValueError):
        page_profiles.copy_from_shop(db, page)


def test_migration_does_not_confirm_sample_text(db, owner):
    _old_database(db, owner, "Nana Demo Store", {"shop_name": "Nana Demo Store", "products": [{"name": "Áo mẫu", "price": 1000}]},
                  [(NANA, "Nana AI")])
    _migrate(db)
    page = db.query(ShopPage).one()
    assert page_profiles.resolve(db, page)[1] == "none" and page_profiles.draft(db, page)["products"]
    with pytest.raises(ValueError):
        page_profiles.restore_demo(db, db.query(Shop).one(), {})


def test_engine_reads_the_page_not_the_shop(db, owner):
    shop = _old_database(db, owner, "X", {"shop_name": "Shop chung", "products": [{"name": "Áo", "price": 1000}]}, [(NANA, "P")])
    page = db.query(ShopPage).one()
    page_profiles.save(db, page, SPA)
    out = []
    handle_customer_message(db, shop, page=page, psid="u", text="spa ở đâu", mid=None, send=out.append)
    assert "12 Lê Lợi" in out[-1] and "Shop chung" not in json.dumps(out, ensure_ascii=False)


# ------------------------------------------------------------------ the owner's keyword rules
def _rule(db, shop_id, **kw):
    from app.shop.care.models import CareRule

    db.add(CareRule(shop_id=shop_id, enabled=True, keywords_json='["menu"]', **kw))
    db.commit()


def test_keyword_rule_names_the_page_and_never_claims_a_failed_inbox(client, shop, db, graph):
    confirm(shop, shop.connect_page(NANA)["id"], SPA)
    _rule(db, shop.id, scope="message", dm_text="Dạ {shop} gửi menu ạ")
    _rule(db, shop.id, scope="comment", public_text="Dạ {shop} đã inbox bạn ạ", dm_text="Menu {shop}")
    fb_post(client, msg_event(NANA, "u1", "menu"))
    assert "Spa Hoa gửi menu" in sent(graph) and "Công ty A" not in sent(graph)
    comment(client, NANA, "menu")
    assert graph.of("reply_comment")[0]["text"] == "Dạ Spa Hoa đã inbox bạn ạ"
    graph.fail_next = "private_reply"
    comment(client, NANA, "menu", cid="c2", psid="u2")
    assert not wording.claims_dm(graph.of("reply_comment")[1]["text"])
    assert last_comment(db).dm_sent is False


def test_sample_rules_of_a_demo_shop_do_not_speak_for_a_real_page(client, make_shop, db, graph):
    demo = make_shop("bebe")
    demo.connect_page(NANA)
    _rule(db, demo.id, scope="message", dm_text="Menu mẫu")
    fb_post(client, msg_event(NANA, "u1", "menu"))
    assert "Menu mẫu" not in sent(graph)


def test_vouchers_name_the_page_and_a_demo_shop_offers_none_on_a_real_page(client, shop, make_shop, db, graph):
    from app.shop.loyalty import vouchers

    # Same account shares Page seats; both shops need Business so the demo can add a Page.
    shop.set_plan(db, "business")
    pk = shop.connect_page(OTHER)["id"]
    confirm(shop, pk, SPA)
    v = vouchers.create(db, db.get(Shop, shop.id), kind="amount", value=10000, code="HOA10")
    db.commit()
    assert client.get(f"/v1/shop/public/vouchers/{v.token}").json()["shop"] == "Spa Hoa"
    demo = make_shop("bebe")
    demo.set_plan(db, "business")
    demo.connect_page(NANA)
    vouchers.create(db, db.get(Shop, demo.id), kind="amount", value=10000, code="MAU10")
    db.commit()
    fb_post(client, msg_event(NANA, "u1", "shop có voucher không"))
    assert "MAU10" not in sent(graph)
