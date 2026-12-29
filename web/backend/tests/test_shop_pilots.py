"""Pilot presets end to end: Huyền Cơ (primary, service/content funnel) and BEBE STORE (secondary, retail)."""

import json

from conftest import fb_post, msg_event

from app.shop.addons import telegram
from app.shop.knowledge import load_knowledge
from app.shop.llm import LLMProvider, ReplyResult, set_provider
from app.shop.models import Shop, ShopConversation, ShopKnowledge, ShopOrder, ShopPage
from app.shop.presets import PRESETS, PRIMARY_PRESET
from app.shop.seed import seed_preset
from app.shop.textutil import extract_amounts

HC_PAGE = "1524703890722861"
BEBE_PAGE = "100069381623482"
TG = {"enabled": True, "config": {"bot_token": "1:T", "chat_id": "7"}}


class Rogue(LLMProvider):
    """A model that tries to improvise a chart reading."""

    def __init__(self):
        self.calls = 0

    def generate_reply(self, req):
        self.calls += 1
        return ReplyResult(reply_text="Bạn mệnh Hỏa, năm nay Thái Tuế chiếu, sự nghiệp thăng tiến.", intent="other")


def chat(client, page, text, psid="u1"):
    r = fb_post(client, msg_event(page, psid, text))
    assert r.status_code == 200
    return r.json()["results"][0]


# ------------------------------------------------------------------ seeds / presets
def test_huyenco_is_the_primary_preset(client):
    assert PRIMARY_PRESET == "huyenco" and list(PRESETS)[0] == "huyenco"
    presets = client.get("/v1/shop/presets").json()["presets"]
    assert [p["key"] for p in presets] == ["huyenco", "bebe"]
    assert presets[0]["primary"] is True and presets[1]["primary"] is False
    assert presets[0]["page_id"] == "1524703890722861"
    assert presets[0]["page_url"] == "https://www.facebook.com/profile.php?id=1524703890722861"


def test_huyenco_seed_is_idempotent_and_preserves_owner_edits(client, owner, db):
    h = owner["headers"]
    first = client.post("/v1/shop/shops", json={"preset": "huyenco"}, headers=h).json()
    second = client.post("/v1/shop/shops", json={"preset": "huyenco"}, headers=h).json()
    assert first["created"] is True and second["created"] is False
    assert first["shop"]["id"] == second["shop"]["id"] and db.query(Shop).count() == 1
    assert db.query(ShopPage).count() == 1
    page = db.query(ShopPage).one()
    assert page.page_id == HC_PAGE and page.status == "awaiting_token" and page.token_enc == ""

    sid = first["shop"]["id"]
    k = client.get(f"/v1/shop/shops/{sid}/knowledge", headers=h).json()["knowledge"]
    k["opening_hours"] = "8h-22h"
    client.put(f"/v1/shop/shops/{sid}/knowledge", json={"knowledge": k}, headers=h)
    client.post("/v1/shop/shops", json={"preset": "huyenco"}, headers=h)
    assert load_knowledge(db, sid)["opening_hours"] == "8h-22h", "re-seeding must not clobber edits"
    seed_preset(db, owner["org_id"], "huyenco", reset=True)
    assert load_knowledge(db, sid)["opening_hours"] == "", "explicit reset restores the preset"
    assert db.query(ShopKnowledge).count() == 1


def test_both_presets_can_coexist_for_one_owner(client, owner, db):
    h = owner["headers"]
    a = client.post("/v1/shop/shops", json={"preset": "huyenco"}, headers=h).json()["shop"]["id"]
    b = client.post("/v1/shop/shops", json={"preset": "bebe"}, headers=h).json()["shop"]["id"]
    assert a != b
    assert {s["preset"] for s in client.get("/v1/shop/shops", headers=h).json()["shops"]} == {"huyenco", "bebe"}
    assert client.post("/v1/shop/shops", json={"preset": "nope"}, headers=h).status_code == 404


def test_page_id_claimed_by_first_org_is_not_stolen_by_seeding(client, owner, other_owner, db):
    client.post("/v1/shop/shops", json={"preset": "huyenco"}, headers=owner["headers"])
    client.post("/v1/shop/shops", json={"preset": "huyenco"}, headers=other_owner["headers"])
    assert db.query(ShopPage).count() == 1


def test_bebe_seed_has_exact_clearance_prices_and_leaves_unknowns_empty(client, make_shop, db):
    shop = make_shop("bebe")
    k = load_knowledge(db, shop.id)
    prices = {p["name"]: p["price"] for p in k["products"]}
    assert prices == {
        "Tã quần 3 size M, L, XL": 149000, "Tã quần 3 size L, XL, XXL": 139000,
        "Băng vệ sinh gói nhỏ": 28000, "Băng vệ sinh Beauty Hip": 80000, "Băng vệ sinh Comfy Night": 65000}
    combos = {p["name"]: [c["price"] for c in p["combos"]] for p in k["products"] if p["combos"]}
    assert combos == {"Băng vệ sinh Beauty Hip": [145000], "Băng vệ sinh Comfy Night": [110000]}
    for field in ("opening_hours", "shipping_policy", "payment_policy", "return_policy", "buyback_policy", "consignment_policy"):
        assert k[field] == "", field
    assert k["hotline"] == "0906112891" and "Ruby City 3" in k["address"]
    assert db.query(ShopPage).filter_by(page_id=BEBE_PAGE).count() == 1


# ------------------------------------------------------------------ Huyền Cơ behaviour
def hc(client, make_shop, with_tg=True):
    shop = make_shop("huyenco")
    shop.connect_page(HC_PAGE)
    if with_tg:
        shop.put("/addons/telegram", TG)
    return shop


def test_huyenco_onboarding_questions_are_answered_from_knowledge(client, make_shop, graph):
    hc(client, make_shop)
    r = chat(client, HC_PAGE, "huyenco.net là gì vậy shop")
    assert r["status"] == "replied"
    assert "nền tảng Tử Vi, Bát Tự" in graph.of("send_message")[-1]["text"]
    chat(client, HC_PAGE, "làm sao để lập lá số", psid="u2")
    assert "https://huyenco.net" in graph.of("send_message")[-1]["text"]
    chat(client, HC_PAGE, "chào shop", psid="u3")
    assert "huyenco.net" in graph.of("send_message")[-1]["text"]


def test_huyenco_never_interprets_charts_it_redirects_to_the_site(client, make_shop, graph):
    hc(client, make_shop)
    rogue = Rogue()
    set_provider(rogue)
    for i, text in enumerate([
        "xem lá số giúp mình với, sinh ngày 12/03/1990",
        "tử vi năm nay của tôi thế nào",
        "mình sinh 05-11-1985 lúc 3h chiều, vận hạn ra sao",
        "luận giải bát tự của mình đi",
    ]):
        r = chat(client, HC_PAGE, text, psid=f"u{i}")
        assert r["status"] == "replied" and r["reason"] == "redirect", text
        reply = graph.of("send_message")[-1]["text"]
        assert "https://huyenco.net" in reply and "Mình không tự luận giải" in reply
        assert "Hỏa" not in reply
    assert rogue.calls == 0, "chart questions never reach the model"


def test_service_page_guard_replaces_any_improvised_model_answer(client, make_shop, graph):
    hc(client, make_shop)
    rogue = Rogue()
    set_provider(rogue)
    r = chat(client, HC_PAGE, "mình tuổi Thìn có hợp làm ăn không nhỉ")
    assert rogue.calls == 1 and r["status"] == "replied"
    reply = graph.of("send_message")[-1]["text"]
    assert "Hỏa" not in reply and "Thái Tuế" not in reply and "https://huyenco.net" in reply


def test_huyenco_pricing_refund_consult_and_account_issues_trigger_handoff_and_alert(client, make_shop, db, graph):
    hc(client, make_shop)
    cases = [
        ("Xem lá số ở đây giá bao nhiêu vậy?", "rule:pricing"),
        ("mình bị trừ tiền nhưng chưa xem được kết quả", "rule:account_payment"),
        ("mình muốn được tư vấn riêng 1-1", "rule:custom_consultation"),
        ("shop hoàn tiền giúp mình với", "complaint"),
        ("mình quên mật khẩu rồi", "rule:account_payment"),
        ("bên mình muốn hợp tác quảng cáo", "rule:partnership"),
    ]
    for i, (text, reason) in enumerate(cases):
        r = chat(client, HC_PAGE, text, psid=f"h{i}")
        assert r["status"] == "handoff" and r["reason"] == reason, (text, r)
        conv = db.query(ShopConversation).filter_by(psid=f"h{i}").one()
        assert conv.status == "needs_human" and conv.bot_paused
    alerts = [m for m in telegram.OUTBOX if m["event"] == "handoff"]
    assert len(alerts) == len(cases)
    sent = " ".join(c["text"] for c in graph.of("send_message"))
    assert "chuyển nhân viên" in sent and extract_amounts(sent) == set(), "no price was invented"


def test_huyenco_system_prompt_carries_the_safety_rules(client, make_shop):
    from app.shop.knowledge import build_system_prompt
    from app.database import SessionLocal

    shop = make_shop("huyenco")
    with SessionLocal() as s:
        prompt = build_system_prompt(load_knowledge(s, shop.id))
    assert "KHÔNG tự suy luận" in prompt and "https://huyenco.net" in prompt
    assert "rule-based" in prompt and "chuyển nhân viên" in prompt


# ------------------------------------------------------------------ BEBE STORE end-to-end simulation
def test_bebe_pilot_full_journey(client, make_shop, db, graph):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    shop.put("/addons/telegram", TG)

    # 1. known price inquiry -> accurate reply
    assert chat(client, BEBE_PAGE, "Băng vệ sinh Comfy Night giá sao shop?", "mom1")["status"] == "replied"
    reply = graph.of("send_message")[-1]["text"]
    assert "65.000đ" in reply and "110.000đ" in reply

    # 2. unknown info -> human handoff, no invented answers
    for i, (q, reason) in enumerate([
        ("Shop mấy giờ mở cửa vậy?", "unknown_opening_hours"),
        ("Phí ship về Hải Phòng bao nhiêu?", "unknown_shipping"),
        ("bên mình có COD không", "unknown_shipping"),
        ("sản phẩm lỗi thì đổi trả thế nào", "unknown_returns"),
        ("shop thu mua lại giá bao nhiêu", "unknown_buyback"),
        ("mình muốn ký gửi hàng thì sao", "unknown_consignment"),
    ]):
        r = chat(client, BEBE_PAGE, q, f"mom_h{i}")
        assert r["status"] == "handoff" and r["reason"] == reason, (q, r)
    hand_msg = graph.of("send_message")[-1]["text"]
    assert "nhân viên" in hand_msg and not any(ch.isdigit() for ch in hand_msg)
    assert len([m for m in telegram.OUTBOX if m["event"] == "handoff"]) == 6
    stock = chat(client, BEBE_PAGE, "tã quần XXL còn hàng không", "mom_stock")
    assert stock["status"] == "replied", stock
    stock_reply = graph.of("send_message")[-1]["text"]
    assert "139.000đ" in stock_reply and "shop xác nhận lại tồn kho" in stock_reply

    # 3. order details -> structured order
    r = chat(client, BEBE_PAGE,
             "Mình lấy 3 gói băng vệ sinh Beauty Hip và 1 bịch tã quần size M. Tên Phạm Thu Hà, "
             "sdt 0933 444 555, địa chỉ 25 Ruby City 3 Phúc Lợi Long Biên Hà Nội", "mom2")
    assert r["status"] == "replied" and r["order_id"]
    o = db.get(ShopOrder, r["order_id"])
    assert (o.customer_name, o.phone, o.status) == ("Phạm Thu Hà", "0933444555", "new")
    items = json.loads(o.items_json)
    assert [(i["name"], i["qty"], i["unit_price"]) for i in items] == [
        ("Băng vệ sinh Beauty Hip", 3, 80000), ("Tã quần 3 size M, L, XL", 1, 149000)]
    assert o.total_amount == 3 * 80000 + 149000
    assert "Ruby City 3" in o.address
    new_order_alerts = [m for m in telegram.OUTBOX if m["event"] == "new_order"]
    assert len(new_order_alerts) == 1 and "389.000đ" in new_order_alerts[0]["text"]
    # order shows up in the owner API and can move through statuses
    listed = shop.get("/orders").json()["orders"]
    assert len(listed) == 1 and listed[0]["total_amount"] == 389000
    for status in ("confirmed", "shipping", "completed"):
        assert shop.patch(f"/orders/{o.id}", {"status": status}).json()["order"]["status"] == status
    assert shop.patch(f"/orders/{o.id}", {"status": "teleported"}).status_code == 422
    assert "Phạm Thu Hà" in shop.get("/orders.csv").text
