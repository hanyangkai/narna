"""A new shop is told what Nana lacks and gets a draft made only from its own words."""

from __future__ import annotations

import io
from email.message import Message

import pytest
from conftest import fb_post, msg_event

from app.shop import setup
from app.shop.knowledge import empty_knowledge
from app.shop.llm import set_provider
from app.shop.llm.mock import MockProvider

PAGE = "1524703890722861"
SOURCE = "Áo thun cotton 149.000đ, size S-XL. Áo khoác 299k.\nPhí ship 30.000đ, giao 2-4 ngày. Đổi trả trong 7 ngày."


class Extractor(MockProvider):
    """Stands in for a live model: returns what it is told to have found."""

    def __init__(self, out):
        self.out, self.prompts = out, []

    def complete_json(self, system, prompt):
        self.prompts.append(prompt)
        if isinstance(self.out, Exception):
            raise self.out
        return self.out


@pytest.fixture(autouse=True)
def no_rate_history():
    setup._recent_drafts.clear()


@pytest.fixture()
def shop(client, owner):
    from conftest import Shopper

    sid = client.post("/v1/shop/shops", json={"name": "Shop mới"}, headers=owner["headers"]).json()["shop"]["id"]
    return Shopper(client, owner["headers"], sid)


def test_empty_shop_is_told_what_is_missing_until_it_is_filled(shop):
    keys = [m["key"] for m in shop.get("/setup").json()["missing"]]
    assert keys == ["products", "shipping_policy", "payment_policy", "return_policy", "opening_hours", "contact"]
    k = shop.get("/knowledge").json()["knowledge"]
    k.update(products=[{"name": "Áo thun"}], shipping_policy="30.000đ", payment_policy="COD", return_policy="7 ngày",
             opening_hours="8h-21h", hotline="0900000000")
    shop.put("/knowledge", {"knowledge": k})
    assert [m["key"] for m in shop.get("/setup").json()["missing"]] == ["prices"]
    k["products"] = [{"name": "Áo thun", "price": 149000}]
    shop.put("/knowledge", {"knowledge": k})
    assert shop.get("/setup").json()["missing"] == []


def test_unanswered_customer_question_shows_until_the_faq_has_it(client, shop):
    shop.connect_page(PAGE)
    asked = "Chào shop, xem lá số tử vi giá bao nhiêu?"
    for psid in ("u1", "u2"):
        fb_post(client, msg_event(PAGE, psid, asked))
    fb_post(client, msg_event(PAGE, "u3", "Cho mình gặp nhân viên"))  # asks for a person: no answer would help
    fb_post(client, msg_event(PAGE, "u4", "Giá bao nhiêu, gọi mình 0912345678"))  # personal details stay in the inbox
    shop.post("/playground", {"message": "Giá áo len bao nhiêu"})  # the owner's own test
    assert [(q["text"], q["count"]) for q in shop.get("/setup").json()["questions"]] == [(asked, 2)]
    k = shop.get("/knowledge").json()["knowledge"]
    k["faq"] = [{"q": asked, "a": "Dạ miễn phí ạ."}]
    shop.put("/knowledge", {"knowledge": k})
    assert shop.get("/setup").json()["questions"] == []


def test_draft_from_the_page_fills_blanks_only_and_saves_nothing(shop, graph):
    shop.connect_page(PAGE)
    graph.about = {"phone": "0901 234 567", "single_line_address": "12 Lê Lợi, Huế", "about": "Shop áo thun",
                   "hours": {f"{d}_1_{e}": t for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
                             for e, t in (("open", "08:00"), ("close", "21:00"))}}
    graph.posts = [SOURCE]
    set_provider(Extractor({
        "shipping_policy": "Phí ship 30.000đ, giao 2-4 ngày", "return_policy": "Đổi trả trong 7 ngày",
        "products": [{"name": "Áo thun cotton", "price": "149.000đ", "note": "size S-XL"}, {"name": "Áo khoác", "price": "299k"}],
    }))
    form = {**empty_knowledge(), "hotline": "0999", "products": [{"name": "Áo khoác", "price": 250000}]}
    out = shop.post("/setup/draft", {"source": "page", "knowledge": form}).json()
    k = out["knowledge"]
    assert k["hotline"] == "0999" and k["address"] == "12 Lê Lợi, Huế" and k["opening_hours"] == "08:00-21:00 hằng ngày"
    assert [(p["name"], p["price"]) for p in k["products"]] == [("Áo khoác", 250000), ("Áo thun cotton", 149000)]
    assert k["shipping_policy"] == "Phí ship 30.000đ, giao 2-4 ngày" and out["added"]["products"] == 1
    assert [m["key"] for m in out["missing"]] == ["payment_policy"]
    assert shop.get("/knowledge").json()["knowledge"]["products"] == []


def test_draft_drops_everything_the_source_does_not_say():
    found = setup.extract(Extractor({
        "shipping_policy": "Miễn phí ship đơn từ 500.000đ", "payment_policy": "Nhận chuyển khoản, COD, ví điện tử",
        "return_policy": "Đổi trả trong 30 ngày", "hotline": "0909999999",
        "products": [{"name": "Áo thun cotton", "price": "129.000đ", "note": "vải cao cấp nhập khẩu"},
                     {"name": "Quần jean", "price": "299k"}, "rác"],
        "faq": [{"q": "Có bảo hành không?", "a": "Bảo hành trọn đời"}, {"q": "Ship bao lâu?", "a": "giao 2-4 ngày"}],
    }), SOURCE)
    assert found == {"products": [{"name": "Áo thun cotton", "price": None, "unit": "", "note": ""}],
                     "faq": [{"q": "Ship bao lâu?", "a": "giao 2-4 ngày"}]}


def test_draft_errors_are_clear_and_limited(shop, graph, client, other_owner):
    assert shop.post("/setup/draft", {"source": "page"}).status_code == 409  # no Page yet
    assert shop.post("/setup/draft", {"source": "text", "text": "  "}).json()["code"] == "empty_source"
    assert shop.post("/setup/draft", {"source": "website", "url": "http://127.0.0.1:8000/"}).json()["code"] == "source_unreadable"
    set_provider(Extractor(RuntimeError("busy")))
    assert shop.post("/setup/draft", {"source": "text", "text": SOURCE}).status_code == 503
    codes = [shop.post("/setup/draft", {"source": "text", "text": SOURCE}).status_code for _ in range(7)]
    assert codes[-1] == 429
    assert client.get(shop.url("/setup"), headers=other_owner["headers"]).status_code == 404


def test_one_failed_page_read_still_drafts_from_the_other(shop, graph):
    shop.connect_page(PAGE)
    graph.posts, graph.fail_next = [SOURCE], "page_about"
    set_provider(Extractor({"return_policy": "Đổi trả trong 7 ngày"}))
    assert shop.post("/setup/draft", {"source": "page"}).json()["added"]["fields"] == ["return_policy"]


def test_website_reader_skips_scripts_and_refuses_private_redirects(monkeypatch):
    from uap import knowledge_urls as ku

    parser = ku._Text()
    parser.feed("<style>.a{}</style><p>Áo thun 149k</p><script>var price=1</script><p>Ship 30k</p>")
    assert parser.parts == ["Áo thun 149k", "Ship 30k"]
    with pytest.raises(ValueError):
        ku._PublicRedirects().redirect_request(None, io.BytesIO(), 302, "", Message(), "http://127.0.0.1/admin")
