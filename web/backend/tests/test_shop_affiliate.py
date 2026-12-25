"""Affiliate section: links per post, approval, posting and commission. No network."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

import pytest
from app.models import ApiKey
from app.shop.affiliate import accesstrade, drafting, links, report
from app.shop.affiliate.models import AffiliateAccount, AffiliateConversion
from app.shop.http import HttpError

A = "/affiliate"
KEY = "at-test-key-0123456789abcd"
URL = "https://shopee.vn/Tai-nghe-Bluetooth-X1-i.123.456"
PRODUCT = {"url": URL, "price": 200_000, "commission_rate": 10, "notes": "Pin 6 giờ"}
UTC = timezone.utc


@pytest.fixture(autouse=True)
def at():
    client = accesstrade.MockAccesstrade()
    accesstrade.set_client(client)
    yield client
    accesstrade.set_client(None)


@pytest.fixture()
def shop(make_shop):
    s = make_shop()
    assert s.put(f"{A}/connections/accesstrade", {"api_key": KEY}).status_code == 200
    return s


def new_item(shop, **extra):
    r = shop.post(f"{A}/items", {**PRODUCT, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def by_channel(item):
    return {p["channel"]: p for p in item["posts"]}


def sale(code, commission=20_000, status=0, order="o1", when=None, **extra):
    return {"transaction_id": order, "product_id": "p1", "transaction_time": (when or datetime.now(UTC)).isoformat(),
            "commission": commission, "status": status, "utm_content": code, "merchant": "shopee", **extra}


# --- account
def test_key_is_checked_encrypted_and_never_returned(make_shop, at, db):
    s = make_shop()
    at.fail = accesstrade.AccesstradeError("bad_key", "sai khóa")
    assert s.put(f"{A}/connections/accesstrade", {"api_key": KEY}).status_code == 400
    assert db.query(AffiliateAccount).count() == 0
    at.fail = None
    r = s.put(f"{A}/connections/accesstrade", {"api_key": KEY})
    assert r.json()["accesstrade"]["key_last4"] == KEY[-4:]
    assert KEY not in r.text and KEY not in s.get(f"{A}/connections").text
    row = db.query(AffiliateAccount).one()
    assert KEY not in row.token_enc
    s.c.delete(s.url(f"{A}/connections/accesstrade"), headers=s.h)
    db.refresh(row)
    assert row.token_enc == "" and s.get(f"{A}/connections").json()["accesstrade"]["connected"] is False


# --- links and drafts
def test_each_post_gets_its_own_link_and_discloses(shop, at):
    item = new_item(shop)
    assert item["name"] == "Tai nghe Bluetooth X1" and item["commission_per_order"] == 20_000
    posts = by_channel(item)
    assert set(posts) == {"facebook", "threads", "tiktok"}
    assert len({p["tracking_url"] for p in posts.values()}) == 3
    assert all(p["code"] in p["tracking_url"] and "link tiếp thị" in p["body"] for p in posts.values())
    assert {x["campaign_id"] for x in at.links} == {"c-shopee"}


def test_missing_campaign_keeps_the_drafts_and_can_be_retried(shop, at):
    item = new_item(shop, url="https://www.lazada.vn/products/noi-chien-i55-s66.html", name="Nồi chiên")
    assert all(p["tracking_url"] == "" and p["link_error"] for p in item["posts"])
    ids = [p["id"] for p in item["posts"]]
    assert shop.post(f"{A}/items/{item['id']}/approve", {"post_ids": ids}).json()["code"] == "no_link"
    own = shop.patch(f"{A}/posts/{ids[0]}", {"tracking_url": "https://go.example.com/mine"}).json()
    assert own["tracking_url"] == "https://go.example.com/mine" and own["link_error"] == ""
    assert shop.patch(f"{A}/posts/{ids[0]}", {"tracking_url": "javascript:alert(1)"}).status_code == 400


def test_tiktok_shop_link_needs_no_campaign(shop, at):
    new_item(shop, url="https://www.tiktok.com/view/product/99", name="Áo")
    assert {x["campaign_id"] for x in at.links} == {None}


def test_name_is_required_when_the_link_has_none(shop):
    for url in ("https://shope.ee/abc", "https://www.lazada.vn/products/noi-chien-i55-s66.html"):
        r = shop.post(f"{A}/items", {"url": url})
        assert r.status_code == 400 and r.json()["code"] == "need_name"


@pytest.mark.parametrize("body", ["Bài này không có link tiếp thị đâu", "Mua đi"])
def test_disclosure_cannot_be_denied(body):
    assert drafting.DISCLOSURE["vi"] in drafting.final_text(body, "https://x.vn/a", "vi")


# --- approval and posting
def test_approve_publishes_facebook_once_and_waits_for_the_rest(shop, graph):
    shop.connect_page("111")
    item = new_item(shop)
    fb = by_channel(item)["facebook"]
    shop.patch(f"{A}/posts/{fb['id']}", {"body": "Tai nghe mình đang dùng"})
    ids = [p["id"] for p in item["posts"]]
    r = shop.post(f"{A}/items/{item['id']}/approve", {"post_ids": ids})
    assert r.status_code == 200, r.text
    posts = by_channel(r.json())
    assert [posts[c]["status"] for c in ("facebook", "threads", "tiktok")] == ["published", "waiting", "waiting"]
    sent = str(graph.calls)
    assert fb["tracking_url"] in sent and drafting.DISCLOSURE["vi"].split(":")[0] in sent
    n = len(graph.calls)
    assert shop.post(f"{A}/items/{item['id']}/approve", {"post_ids": ids}).status_code == 409
    assert len(graph.calls) == n
    tk = posts["tiktok"]["id"]
    assert drafting.DISCLOSURE["vi"] in shop.patch(f"{A}/posts/{tk}", {"body": "Kịch bản mới"}).json()["body"]
    assert shop.post(f"{A}/posts/{tk}/posted").json()["status"] == "published"
    assert shop.post(f"{A}/posts/{tk}/posted").status_code == 409


def test_schedule_and_bad_times(shop):
    shop.connect_page("111")
    item = new_item(shop)
    fb = by_channel(item)["facebook"]["id"]
    path = f"{A}/items/{item['id']}/approve"
    soon = (datetime.now(UTC) + timedelta(minutes=3)).isoformat()
    assert shop.post(path, {"post_ids": [fb], "scheduled_at": soon}).json()["code"] == "bad_time"
    later = (datetime.now(UTC) + timedelta(hours=3)).isoformat()
    r = shop.post(path, {"post_ids": [fb], "scheduled_at": later})
    assert by_channel(r.json())["facebook"]["status"] == "scheduled", r.text
    today = shop.get(f"{A}/today").json()
    assert [p["id"] for p in today["upcoming"]] == [fb]
    assert today["review"][0]["channels"] == ["threads", "tiktok"]
    assert shop.c.delete(shop.url(f"{A}/items/{item['id']}"), headers=shop.h).status_code == 409


def test_failed_facebook_post_can_be_retried(shop, graph):
    shop.connect_page("111")
    item = new_item(shop)
    fb = by_channel(item)["facebook"]["id"]
    graph.fail_next = "publish_post"
    path = f"{A}/items/{item['id']}/approve"
    first = by_channel(shop.post(path, {"post_ids": [fb]}).json())["facebook"]
    assert first["status"] == "failed" and first["error"]
    assert [p["id"] for p in shop.get(f"{A}/today").json()["failed"]] == [fb]
    assert by_channel(shop.post(path, {"post_ids": [fb]}).json())["facebook"]["status"] == "published"


def test_operator_drafts_but_cannot_approve(shop, db, owner):
    key = "uap_live_operator_key_00000000000003"
    db.add(ApiKey(org_id=owner["org_id"], key_prefix=key[:16], role="operator",
                  key_hash=hashlib.sha256(key.encode()).hexdigest()))
    db.commit()
    shop.h = {"Authorization": f"Bearer {key}"}
    item = new_item(shop)
    r = shop.post(f"{A}/items/{item['id']}/approve", {"post_ids": [item["posts"][0]["id"]]})
    assert r.status_code == 403
    assert shop.put(f"{A}/connections/accesstrade", {"api_key": KEY}).status_code == 403


def test_another_account_sees_nothing(shop, make_shop, other_owner):
    item = new_item(shop)
    post = item["posts"][0]["id"]
    other = make_shop(headers=other_owner["headers"])
    assert shop.c.get(shop.url(f"{A}/items"), headers=other.h).status_code == 404
    assert other.get(f"{A}/items/{item['id']}").status_code == 404
    assert other.patch(f"{A}/posts/{post}", {"body": "x"}).status_code == 404
    assert other.post(f"{A}/items/{item['id']}/approve", {"post_ids": [post]}).status_code == 404


# --- commission
def test_commission_is_credited_to_the_post_and_adds_up(shop, at, db):
    code = by_channel(new_item(shop))["facebook"]["code"]
    at.rows = [sale(code), sale(code, 30_000, 1, "o2"), sale("", 5_000, 1, "o3"), sale(code, 9_000, 2, "o4"),
               {"transaction_id": "o5", "transaction_time": "2026-12-01"}]
    out = shop.post(f"{A}/commission/sync").json()
    assert (out["new"], out["matched"], out["skipped"]) == (4, 3, 1) and out["warning"]
    got = shop.get(f"{A}/commission").json()
    assert got["total"] == {"orders": 3, "waiting": 20_000, "approved": 35_000, "rejected": 9_000, "commission": 55_000}
    assert [(r["channel"], r["orders"], r["waiting"] + r["approved"]) for r in got["rows"]] == [
        ("facebook", 2, 50_000), (None, 1, 5_000)]
    assert shop.post(f"{A}/commission/sync").status_code == 429
    db.query(AffiliateAccount).update({"last_sync_at": None})
    db.commit()
    at.rows = [sale(code, 20_000, 1)]
    assert shop.post(f"{A}/commission/sync").json()["updated"] == 1
    assert shop.get(f"{A}/commission").json()["total"]["waiting"] == 0
    assert shop.get(f"{A}/commission?marketplace=lazada").json()["rows"] == []
    assert shop.get(f"{A}/commission?month=hello").status_code == 400


def test_months_follow_the_shop_time_zone(shop, at):
    at.rows = [sale("", 1_000, when=datetime(2026, 11, 30, 18, 0, tzinfo=UTC))]  # 01:00 on 1 December in Vietnam
    shop.post(f"{A}/commission/sync")
    assert shop.get(f"{A}/commission?month=2026-12").json()["total"]["commission"] == 1_000
    assert shop.get(f"{A}/commission?month=2026-11").json()["total"]["commission"] == 0


HEAD = "ID đơn hàng,Trạng thái đặt hàng,Thời Gian Đặt Hàng,Item id,Tổng hoa hồng sản phẩm(₫),Sub_id1\n"


def test_shopee_report_import_is_repeatable(shop, db):
    code = by_channel(new_item(shop))["threads"]["code"]
    text = "\ufeff" + HEAD + f"A1,Hoàn thành,2026-12-02 10:00:00,1,\"15,120\",{code}\nA1,Hoàn thành,2026-12-02 10:00:00,2,880.5,{code}\nA2,Đã hủy,2026-12-03 10:00:00,1,500,\n"
    path = f"{A}/commission/shopee-report"
    assert shop.post(path, {"csv": text}).json() == {"new": 3, "updated": 0, "matched": 2}
    assert shop.post(path, {"csv": text}).json()["new"] == 0
    assert db.query(AffiliateConversion).count() == 3
    got = shop.get(f"{A}/commission?month=2026-12").json()
    assert got["total"]["approved"] == 16_000 and got["rows"][0]["orders"] == 1 and got["total"]["rejected"] == 500
    bad = shop.post(path, {"csv": "a,b\n1,2\n"})
    assert bad.status_code == 400 and "ID đơn hàng" in bad.json()["detail"]


@pytest.mark.parametrize("raw,value", [("15.120", 15120), ("15,120", 15120), ("15120.50", 15120), ("15.120,5", 15120),
                                       ("₫1.234.567", 1234567), ("", 0), ("-300", -300)])
def test_money(raw, value):
    assert report.money(raw) == value


# --- the live client, over a fake transport
def test_live_client_requests():
    seen = []

    def transport(method, url, payload=None, headers=None):
        seen.append((method, url, payload, headers))
        if "/campaigns" in url:
            if "page=1" in url:
                return {"total": 3, "data": [{"id": 8, "name": "Khác", "approval": "pending"},
                                             {"id": 9, "name": "Đã dừng", "approval": "successful", "status": 0}]}
            return {"total": 3, "data": [{"id": 7, "merchant": "shopee", "approval": "successful", "status": 1}]}
        if "tiktokshop" in url:
            return {"data": {"aff_short_url": "https://s.vn/tt"}}
        if "create" in url:
            return {"data": {"success_link": [{"short_link": "https://s.vn/a"}]}}
        return {"data": []}

    c = accesstrade.LiveAccesstrade(transport)
    assert [x["id"] for x in c.campaigns("k")] == ["7"]
    assert c.create_link("k", URL, "nr1", "facebook", "7") == "https://s.vn/a"
    assert seen[-1][2]["utm_content"] == seen[-1][2]["sub1"] == "nr1"
    assert c.create_link("k", URL, "nr2", "tiktok", None) == "https://s.vn/tt"
    now = datetime(2026, 12, 25, tzinfo=UTC)
    assert c.transactions("k", now - timedelta(days=90), now) == ([], True)
    assert len(seen) == 7
    assert all(h == {"Authorization": "Token k"} and u.startswith("https://api.accesstrade.vn/") for _, u, _, h in seen)


def test_documented_transaction_is_read():
    """Shape from https://developers.accesstrade.vn (list of transactions)."""
    row = {"merchant": "shopee", "status": 1, "transaction_time": "2023-01-04T09:02:45", "utm_content": "nr1",
           "product_id": "brand_bonus_1@shopee@bonus", "is_confirmed": 1, "commission": 225.0,
           "conversion_id": 148916905, "transaction_id": "230104EETP0VN8"}
    out = accesstrade.parse_row(row)
    assert out["external_id"] == "230104EETP0VN8:148916905" and out["commission"] == 225
    assert out["status"] == "approved" and out["codes"][0] == "nr1"
    assert out["ordered_at"] == datetime(2023, 1, 4, 9, 2, 45, tzinfo=UTC)


def test_error_inside_a_200_answer_is_not_zero_commission():
    c = accesstrade.LiveAccesstrade(lambda *a, **k: {"success": False, "message": "Rate limit exceeded"})
    with pytest.raises(accesstrade.AccesstradeError):
        c.transactions("k", datetime.now(UTC) - timedelta(days=1), datetime.now(UTC))


def test_live_client_errors_and_call_limit():
    def refuse(*a, **k):
        raise HttpError(401, "secret body")

    with pytest.raises(accesstrade.AccesstradeError) as e:
        accesstrade.LiveAccesstrade(refuse).campaigns("k")
    assert e.value.code == "bad_key" and "secret" not in str(e.value)
    full = accesstrade.LiveAccesstrade(lambda *a, **k: {"data": [{"x": 1}] * accesstrade.PAGE_SIZE})
    now = datetime.now(UTC)
    rows, complete = full.transactions("k", now - timedelta(days=60), now)
    assert len(rows) == accesstrade.MAX_CALLS * accesstrade.PAGE_SIZE and complete is False


def test_marketplace_is_not_fooled_by_lookalikes():
    assert links.marketplace_of("https://shopee.vn.evil.com/x") == "other"
    assert links.marketplace_of("https://vt.tiktok.com/x") == "tiktok_shop"


def test_made_up_praise_is_rewritten_or_replaced_by_the_template(monkeypatch):
    class Writer:
        def __init__(self, *bodies):
            self.bodies, self.prompts = list(bodies), []

        def complete_json(self, _system, prompt):
            self.prompts.append(prompt)
            return {"body": self.bodies.pop(0)}

    praise = "Tai nghe X1 kết nối nhanh, đáng mua."
    writer = Writer(praise, "Tai nghe X1 giá 250.000đ.")
    monkeypatch.setattr(drafting, "writing_provider", lambda: writer)
    body, source = drafting.write("facebook", "Tai nghe X1", 250_000, "", "vi")
    assert source == "model" and body.startswith("Tai nghe X1 giá 250.000đ.")
    assert "kết nối nhanh; đáng mua" in writer.prompts[1]
    monkeypatch.setattr(drafting, "writing_provider", lambda: Writer(praise, praise))
    body, source = drafting.write("facebook", "Tai nghe X1", 250_000, "", "vi")
    assert source == "template" and "đáng mua" not in body
    monkeypatch.setattr(drafting, "writing_provider", lambda: Writer(praise))
    assert drafting.write("facebook", "Tai nghe X1", None, "Kết nối nhanh, đáng mua", "vi")[1] == "model"
