"""Tenancy, secret storage, Meta data-deletion callback, text/knowledge utilities, LLM adapters."""

import base64
import hashlib
import hmac
import json

import pytest
from conftest import APP_SECRET, fb_post, msg_event

from app.shop import security
from app.shop.guardrails import detect_handoff, invalid_amounts, spam_reason
from app.shop.knowledge import match_products, normalize_knowledge
from app.shop.llm.base import ReplyRequest
from app.shop.llm.http_providers import GeminiProvider, OpenAICompatProvider, result_from_json
from app.shop.models import ShopConversation, ShopMessage, ShopOrder
from app.shop.presets import PRESETS
from app.shop.textutil import extract_amounts, normalize, parse_price

BEBE_PAGE = "100069381623482"


# ------------------------------------------------------------------ auth & tenancy
def test_owner_endpoints_require_api_key(client):
    assert client.get("/v1/shop/shops").status_code == 401
    assert client.post("/v1/shop/shops", json={"preset": "huyenco"}).status_code == 401
    assert client.get("/v1/shop/shops/1/orders").status_code == 401


def test_shops_are_isolated_between_owners(client, make_shop, other_owner):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    fb_post(client, msg_event(BEBE_PAGE, "c1", "lấy 1 tã quần size XXL sđt 0912345678"))
    h = other_owner["headers"]
    for path in ("", "/orders", "/conversations", "/knowledge", "/posts", "/addons", "/comments", "/pages",
                 "/facebook/capabilities", "/ads/drafts", "/billing/invoices"):
        assert client.get(f"/v1/shop/shops/{shop.id}{path}", headers=h).status_code == 404, path
    assert client.put(f"/v1/shop/shops/{shop.id}/knowledge", json={"shop_name": "hacked"}, headers=h).status_code == 404
    assert client.patch(f"/v1/shop/shops/{shop.id}/orders/1", json={"status": "canceled"}, headers=h).status_code == 404
    assert client.get("/v1/shop/shops", headers=h).json()["shops"] == []


def test_page_tokens_are_never_returned_or_stored_in_plaintext(client, make_shop, db):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE, token="EAAB-very-secret-token-ABCD")
    overview = json.dumps(shop.get("").json()) + json.dumps(shop.get("/pages").json())
    assert "very-secret" not in overview
    from app.shop.models import ShopPage
    assert "very-secret" not in db.query(ShopPage).one().token_enc


def test_encryption_roundtrip_and_tamper_handling(monkeypatch):
    blob = security.encrypt("hello")
    assert blob.startswith("enc:v1:") and security.decrypt(blob) == "hello"
    assert security.decrypt(blob[:-3] + "xyz") == ""
    assert security.decrypt("plaintext-not-encrypted") == ""
    assert security.encrypt("") == "" and security.mask("abcdefgh") == "****efgh"


def test_live_mode_requires_a_real_secret_key(monkeypatch):
    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.delenv("NANA_SHOP_SECRET_KEY")
    with pytest.raises(RuntimeError):
        security.encrypt("x")


# ------------------------------------------------------------------ Meta data deletion
def _signed_request(payload: dict, secret: str = APP_SECRET) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"algorithm": "HMAC-SHA256", **payload}).encode()).decode().rstrip("=")
    sig = hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(sig).decode().rstrip("=") + "." + body


def test_data_deletion_callback_erases_customer_and_reports_status(client, make_shop, db):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    fb_post(client, msg_event(BEBE_PAGE, "FBUSER1", "lấy 1 tã quần size XXL, tên Lan, sđt 0912345678"))
    assert db.query(ShopOrder).filter(ShopOrder.phone == "0912345678").count() == 1
    r = client.post("/v1/shop/data-deletion", data={"signed_request": _signed_request({"user_id": "FBUSER1"})})
    assert r.status_code == 200
    code = r.json()["confirmation_code"]
    assert r.json()["url"].endswith(f"/data-deletion?code={code}")
    db.expire_all()
    assert db.query(ShopConversation).filter_by(psid="FBUSER1").count() == 0
    assert db.query(ShopMessage).count() == 0
    o = db.query(ShopOrder).one()
    assert o.phone == "" and o.customer_name == "[đã xóa]"
    st = client.get("/v1/shop/data-deletion/status", params={"code": code}).json()
    assert st["status"] == "completed" and st["deleted_conversations"] == 1
    assert client.get("/v1/shop/data-deletion/status", params={"code": "nope"}).status_code == 404


def test_data_deletion_rejects_forged_requests(client):
    bad = client.post("/v1/shop/data-deletion", data={"signed_request": _signed_request({"user_id": "1"}, "other-secret")})
    assert bad.status_code == 403
    assert client.post("/v1/shop/data-deletion", data={"signed_request": "garbage"}).status_code == 403
    assert client.post("/v1/shop/data-deletion", data={}).status_code == 403


def test_owner_can_erase_a_customer(client, make_shop, db):
    shop = make_shop("bebe")
    shop.connect_page(BEBE_PAGE)
    fb_post(client, msg_event(BEBE_PAGE, "cus9", "xin chào"))
    r = client.delete(f"/v1/shop/shops/{shop.id}/customers/cus9", headers=shop.h)
    assert r.json() == {"deleted_conversations": 1}


def test_playground_runs_bot_without_touching_facebook(client, make_shop, graph):
    shop = make_shop("bebe")
    r = shop.post("/playground", {"message": "tã quần size XXL giá sao"}).json()
    assert r["status"] == "replied" and "139.000đ" in r["replies"][0]
    assert graph.calls == []
    assert client.get(f"/v1/shop/shops/{shop.id}/conversations", headers=shop.h).json()["conversations"] == []
    assert client.delete(f"/v1/shop/shops/{shop.id}/playground", headers=shop.h).json()["deleted"] == 1


def test_overview_exposes_dashboard_numbers(client, make_shop):
    shop = make_shop("huyenco")
    shop.connect_page("1524703890722861")
    fb_post(client, msg_event("1524703890722861", "a", "gặp nhân viên"))
    o = shop.get("").json()
    assert o["needs_human"] == 1
    assert "session" in o["quota"] and "week" in o["quota"]
    assert o["quota"]["exhausted"] is False and o["quota"]["session"]["percent"] == 0
    assert o["pages"][0]["status"] == "connected" and o["ad_account"] is None and o["mode"] == "mock"


# ------------------------------------------------------------------ utilities
def test_amount_parsing():
    assert extract_amounts("149.000đ, 28k và 1,5tr; 5+1; 0906112891") == {149000, 28000, 1_500_000}
    assert extract_amounts("giá 45000 đ") == {45000}
    assert extract_amounts("Ruby City 3, size 2") == set()
    assert parse_price("149k") == 149000 and parse_price("1.250.000") == 1250000 and parse_price(None) is None
    assert parse_price("abc") is None and parse_price(135000) == 135000


def test_vietnamese_normalisation():
    assert normalize("Tã Quần, size-XXL!") == "ta quan size xxl"
    assert normalize("Đặt hàng") == "dat hang"


def test_guardrail_units():
    k = normalize_knowledge(PRESETS["bebe"]["knowledge"])
    assert invalid_amounts(k, "tã quần 139.000đ nhé") == []
    assert invalid_amounts(k, "tã quần 120k nhé") == [120000]
    assert invalid_amounts(k, "tổng 278.000đ", {278000}) == []
    located = dict(k)
    located["faq"] = [{"q": "Shop ở đâu", "a": "Shop ở 25 Nguyễn Văn Linh. Hotline 0906.112.891."}]
    assert invalid_amounts(
        located,
        "Shop ở 25 Nguyễn Văn Linh. Hotline 0906.112.891.",
        customer_text="Shop ở đâu vậy",
    ) == []
    assert invalid_amounts(located, "Dạ giá 25.000đ ạ") == [25000]
    assert detect_handoff(k, "ship bao lâu nhận được") == "unknown_shipping"
    assert detect_handoff(k, "tã quần giá bao nhiêu") is None
    k["shipping_policy"] = "Freeship nội thành Hà Nội"
    assert detect_handoff(k, "ship bao lâu nhận được") is None, "once the owner fills it in, the bot may answer"
    assert spam_reason("xem tại bit.ly") is None and spam_reason("vào www.abc.com") == "link"


def test_product_matching_and_normalisation_defaults():
    k = normalize_knowledge(PRESETS["bebe"]["knowledge"])
    m, amb = match_products(k, "tã quần size M")
    assert [p["price"] for p in m] == [149000] and not amb
    m, amb = match_products(k, "tã quần")
    assert len(m) == 2 and amb
    assert match_products(k, "xe máy honda") == ([], False)
    n = normalize_knowledge({"products": [{"name": "A", "price": "10k"}, {"name": ""}], "business_type": "weird"})
    assert n["products"][0]["price"] == 10000 and len(n["products"]) == 1 and n["business_type"] == "retail"


# ------------------------------------------------------------------ LLM adapters (no network)
def _req():
    return ReplyRequest(system_prompt="SYS", history=[{"role": "customer", "text": "hi"}, {"role": "bot", "text": "hello"}],
                        user_text="giá?", knowledge={})


def test_gemini_adapter_request_and_response_shape():
    seen = {}

    def transport(method, url, payload, headers):
        seen.update(url=url, payload=payload, headers=headers)
        return {"candidates": [{"content": {"parts": [{"text": json.dumps({
            "reply_text": "Dạ 139.000đ ạ", "intent": "price", "handoff": False,
            "order": {"customer_name": "Lan", "phone": "0912", "address": "HN", "notes": "", "items": [{"name": "x", "qty": "2"}]}})}]}}]}

    out = GeminiProvider("KEY", transport=transport).generate_reply(_req())
    assert "gemini-3.5-flash-lite:generateContent" in seen["url"] and "KEY" not in seen["url"]
    assert seen["headers"]["x-goog-api-key"] == "KEY"
    roles = [c["role"] for c in seen["payload"]["contents"]]
    assert roles == ["user", "model", "user"] and seen["payload"]["systemInstruction"]["parts"][0]["text"] == "SYS"
    assert out.reply_text == "Dạ 139.000đ ạ" and out.order["items"] == [{"name": "x", "qty": 2}] and not out.handoff


def test_openai_compatible_adapter():
    seen = {}

    def transport(method, url, payload, headers):
        seen.update(url=url, payload=payload, headers=headers)
        return {"choices": [{"message": {"content": "```json\n{\"reply_text\": \"ok\", \"intent\": \"faq\"}\n```"}}]}

    out = OpenAICompatProvider("K", "m", "https://api.deepseek.com/v1/", transport).generate_reply(_req())
    assert seen["url"] == "https://api.deepseek.com/v1/chat/completions"
    assert seen["headers"]["Authorization"] == "Bearer K"
    assert [m["role"] for m in seen["payload"]["messages"]] == ["system", "user", "assistant", "user"]
    assert out.reply_text == "ok"


@pytest.mark.parametrize("raw", [None, {}, {"reply_text": ""}, {"reply_text": "x", "handoff": True, "handoff_reason": "r"}])
def test_malformed_or_handoff_model_output_becomes_handoff(raw):
    assert result_from_json(raw).handoff is True


def test_live_mode_without_keys_falls_back_to_mock_provider(monkeypatch):
    from app.shop.llm.http_providers import build_provider
    from app.shop.llm.mock import MockProvider

    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    for name in ("NANA_GEMINI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "UAP_GEMINI_API_KEY", "NANA_OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    assert isinstance(build_provider(), MockProvider)
    monkeypatch.setenv("NANA_GEMINI_API_KEY", "k")
    assert isinstance(build_provider(), GeminiProvider)


def test_shop_accepts_google_api_key_alias(monkeypatch):
    from app.shop.llm.http_providers import build_provider

    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    for name in ("NANA_GEMINI_API_KEY", "GEMINI_API_KEY", "UAP_GEMINI_API_KEY", "NANA_OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "google-k")
    assert isinstance(build_provider(), GeminiProvider)
    assert build_provider().api_key == "google-k"


def test_playground_traffic_is_never_sticky_alerting_or_counted(client, make_shop, db):
    from app.shop.addons import telegram

    shop = make_shop("bebe")
    shop.put("/addons/telegram", {"enabled": True, "config": {"bot_token": "1:T", "chat_id": "7"}})
    r = shop.post("/playground", {"message": "phí ship về Hải Phòng bao nhiêu"}).json()
    assert r["status"] == "handoff"
    r = shop.post("/playground", {"message": "tã quần size XXL giá sao"}).json()
    assert r["status"] == "replied", "a test handoff must not pause the playground conversation"
    r = shop.post("/playground", {"message": "lấy 1 tã quần size XXL, sđt 0912345678"}).json()
    assert r["order_id"]
    assert telegram.OUTBOX == [], "test traffic never pages the owner"
    o = shop.get("").json()
    assert o["needs_human"] == 0 and o["today_orders"] == 0 and o["new_orders"] == 0
    listed = shop.get("/orders").json()["orders"]
    assert listed[0]["source"] == "playground"


def test_fallback_provider_moves_on_after_error_or_unusable_output():
    from app.shop.llm.http_providers import FallbackProvider, OpenAICompatProvider
    from app.shop.http import HttpError

    def quota(method, url, payload, headers):
        raise HttpError(429, "RESOURCE_EXHAUSTED")

    def garbage(method, url, payload, headers):
        return {"candidates": [{"content": {"parts": [{"text": "not json"}]}}]}

    def good(method, url, payload, headers):
        return {"choices": [{"message": {"content": json.dumps({"reply_text": "Dạ còn ạ", "intent": "stock"})}}]}

    backup = OpenAICompatProvider("K2", "openrouter/free", "https://openrouter.ai/api/v1", transport=good)
    assert FallbackProvider([GeminiProvider("K", transport=quota), backup]).generate_reply(_req()).reply_text == "Dạ còn ạ"
    assert FallbackProvider([GeminiProvider("K", transport=garbage), backup]).generate_reply(_req()).reply_text == "Dạ còn ạ"
    try:
        FallbackProvider([GeminiProvider("K", transport=quota)]).generate_reply(_req())
        raise AssertionError("expected error")
    except HttpError:
        pass


def test_build_provider_chains_openrouter_fallback(monkeypatch):
    from app.shop.llm import http_providers as hp

    monkeypatch.setenv("NANA_SHOP_MODE", "live")
    monkeypatch.setenv("NANA_GEMINI_API_KEY", "g")
    monkeypatch.setenv("NANA_OPENROUTER_API_KEY", "o")
    monkeypatch.delenv("NANA_SHOP_LLM_MODEL", raising=False)
    p = hp.build_provider()
    assert isinstance(p, hp.FallbackProvider) and p.name == "gemini+openrouter"
    assert p.providers[0].model == "gemini-3.5-flash-lite" and p.providers[1].base_url == "https://openrouter.ai/api/v1"
    monkeypatch.delenv("NANA_OPENROUTER_API_KEY")
    assert isinstance(hp.build_provider(), hp.GeminiProvider)
