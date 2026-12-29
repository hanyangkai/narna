"""Vouchers, points and bringing old customers back, by plain commands and in customer chat."""

from datetime import datetime, timedelta, timezone

import pytest

from conftest import fb_post, msg_event

from app.shop import deletion
from app.shop.care import jobs
from app.shop.care.models import CareJob
from app.shop.loyalty import commands, points, vouchers
from app.shop.loyalty.models import LoyaltyBatch, LoyaltyPoint, LoyaltyVoucher
from app.shop.models import Shop, ShopConversation, ShopMessage, ShopOrder

PAGE = "100069381623482"
NOW = datetime(2027, 3, 10, 5, 0, tzinfo=timezone.utc)  # 12:00 in Vietnam
ORDER = "lấy 2 tã quần size XXL, tên Lan, sđt 0912345678, địa chỉ 1 Hà Nội xa lắm"  # 2 x 139.000đ


@pytest.fixture()
def shop(make_shop):
    s = make_shop("bebe")
    s.connect_page(PAGE)
    return s


def tell(shop, text):
    r = shop.post("/assistant/chat", {"message": text})
    assert r.status_code == 200, r.text
    return r.json()


def say(client, who, text):
    return fb_post(client, msg_event(PAGE, who, text)).json()["results"][0]


def heard(graph, who):
    return [c["text"] for c in graph.of("send_message") if c["psid"] == who]


def last_order(db):
    db.expire_all()
    return db.query(ShopOrder).order_by(ShopOrder.id.desc()).first()


# ------------------------------------------------------------------------------- commands
@pytest.mark.parametrize("said, want", [
    ("Tạo voucher giảm 10% tối đa 50k cho đơn từ 300k, 100 mã, hết hạn 31/12",
     {"kind": "percent", "value": 10, "max_discount": 50_000, "min_order": 300_000, "max_uses": 100, "ends_at": "2027-12-31"}),
    ("tao ma giam gia TET2028 giam 50.000d don 500k tro len trong 7 ngay",
     {"code": "TET2028", "kind": "amount", "value": 50_000, "min_order": 500_000, "ends_at": "2027-03-17"}),
    ("voucher cho khách mua 500k giảm 50k mỗi khách 2 lần không giới hạn ngày",
     {"kind": "amount", "value": 50_000, "min_order": 500_000, "per_customer": 2, "ends_at": None}),
    ("tạo mã FREE01 freeship đơn từ 1tr đến hết tháng này", {"code": "FREE01", "kind": "freeship", "min_order": 1_000_000, "ends_at": "2027-03-31"}),
    ("làm voucher tặng 1 ly trà đào cho đơn từ 200k", {"kind": "gift", "gift": "1 ly trà đào", "min_order": 200_000}),
    ("tạo mã riêng VIP99 giảm 15%, hạn 5/1", {"code": "VIP99", "kind": "percent", "value": 15, "listed": False, "ends_at": "2028-01-05"}),
    ("tạo voudher 20k", {"kind": "amount", "value": 20_000}),
    ("tạo voucher cho khách", {}),
])
def test_reads_the_numbers_in_a_command(said, want):
    got = commands.read_offer(said, Shop(name="x", timezone="Asia/Ho_Chi_Minh"), NOW)
    if got.get("ends_at"):
        got["ends_at"] = (got["ends_at"] + timedelta(hours=7)).date().isoformat()
    assert got == want


def test_owner_runs_a_voucher_by_chat(shop, db):
    out = tell(shop, "Tạo voucher SALE10 giảm 10% đơn từ 100k")
    assert out["action"] == "voucher_created" and out["data"]["code"] == "SALE10" and "/v/" in out["reply"]
    assert "đã có rồi" in tell(shop, "tạo mã SALE10 giảm 20%")["reply"]
    assert "SALE10" in tell(shop, "xem voucher")["reply"]
    assert tell(shop, "Tắt mã SALE10")["action"] == "voucher_updated"
    assert db.query(LoyaltyVoucher).one().status == "off"
    assert "15/02" in tell(shop, "gia hạn mã SALE10 đến 15/2")["reply"]
    db.expire_all()
    assert db.query(LoyaltyVoucher).one().status == "active"


def test_asks_for_the_value_then_uses_the_answer(shop, db):
    assert tell(shop, "tạo voucher cho khách mới, đơn từ 200k")["action"] == "voucher_ask"
    assert db.query(LoyaltyVoucher).count() == 0
    assert tell(shop, "15%")["action"] == "voucher_created"
    v = db.query(LoyaltyVoucher).one()
    assert (v.value, v.min_order) == (15, 200_000)


def test_other_commands_still_work(shop):
    assert tell(shop, "Soạn bài đăng về voucher tã quần")["action"] == "draft_post"
    assert tell(shop, "Thêm FAQ: có tích điểm không? Có ạ")["action"] == "faq_added"
    assert tell(shop, "Tóm tắt đơn hôm nay")["action"] == "orders_today"
    assert tell(shop, "địa điểm cho khách ghé ở đâu")["action"] == "help"
    assert tell(shop, "voucher")["action"] == "voucher_help"


def test_model_may_rephrase_but_not_invent_numbers():
    class Says:
        def __init__(self, command):
            self.command = command

        def complete_json(self, *_):
            return {"command": self.command}

    assert commands._rephrase(Says("Tạo voucher giảm 10%"), "phát phiếu bớt 10 phần") == "Tạo voucher giảm 10%"
    assert commands._rephrase(Says("Tạo voucher giảm 90%"), "phát phiếu bớt 10 phần") == ""


# ------------------------------------------------------------------------------- customer chat
def test_code_typed_before_the_order_is_taken_off_the_order(client, shop, db, graph):
    tell(shop, "Tạo voucher SALE10 giảm 10% đơn từ 200k")
    assert say(client, "lan", "mình có mã SALE10 dùng được không")["status"] == "replied"
    assert "dùng được" in heard(graph, "lan")[-1]
    say(client, "lan", ORDER)
    o = last_order(db)
    assert (o.discount_amount, o.total_amount, o.voucher_code) == (27_800, 250_200, "SALE10")
    assert "tổng còn 250.200đ" in heard(graph, "lan")[-1]
    # Used once per customer, also from another chat with the same phone.
    say(client, "lan2", ORDER)
    assert "đã dùng" not in heard(graph, "lan2")[-1]
    say(client, "lan2", "sale10")
    assert "đã dùng mã SALE10 rồi" in heard(graph, "lan2")[-1] and last_order(db).discount_amount == 0
    # A canceled order gives the use back.
    first = db.query(ShopOrder).filter(ShopOrder.discount_amount > 0).one()
    shop.patch(f"/orders/{first.id}", {"status": "canceled"})
    say(client, "lan2", "sale10")
    assert last_order(db).discount_amount == 27_800


def test_code_and_order_in_one_message_and_after_the_order(client, shop, db, graph):
    tell(shop, "Tạo mã GIAM30 giảm 30k")
    say(client, "a", ORDER + ", mã GIAM30")
    assert last_order(db).total_amount == 248_000 and "GIAM30" in heard(graph, "a")[-1]
    say(client, "b", ORDER.replace("0912345678", "0987654321"))
    assert last_order(db).total_amount == 278_000
    say(client, "b", "à mình có mã giam30")
    assert last_order(db).total_amount == 248_000


def test_minimum_order_limit_and_unknown_code(client, shop, db, graph):
    tell(shop, "Tạo mã LON500 giảm 50k cho đơn từ 500k, 1 lượt")
    say(client, "a", ORDER)
    say(client, "a", "mã LON500")
    assert "đơn này mới 278.000đ" in heard(graph, "a")[-1] and last_order(db).discount_amount == 0
    say(client, "a", "mã KHONGCO")
    assert last_order(db).voucher_id is None


def test_nana_lists_open_vouchers_and_keeps_private_ones_quiet(client, shop, graph):
    tell(shop, "Tạo voucher SALE10 giảm 10%")
    tell(shop, "tạo mã riêng BIMAT1 giảm 40%")
    say(client, "a", "shop có voucher không")
    assert "SALE10" in heard(graph, "a")[-1] and "BIMAT1" not in heard(graph, "a")[-1]


def test_last_use_goes_to_one_order(shop, db):
    s = db.get(Shop, shop.id)
    v = vouchers.create(db, s, kind="amount", value=10_000, max_uses=1)
    a, b = (ShopOrder(shop_id=s.id, phone=p, total_amount=100_000) for p in ("0911111111", "0922222222"))
    db.add_all([a, b])
    db.commit()
    assert shop.post("/loyalty/apply", {"order_id": a.id, "code": v.code}).json()["data"]["total"] == 90_000
    assert shop.post("/loyalty/apply", {"order_id": a.id, "code": v.code}).json()["data"]["total"] == 90_000  # not twice
    r = shop.post("/loyalty/apply", {"order_id": b.id, "code": v.code})
    assert r.status_code == 422 and "hết lượt" in r.json()["detail"]


# ------------------------------------------------------------------------------- points
def test_points_are_earned_spent_and_taken_back(client, shop, db, graph):
    assert "1 điểm đổi được 500đ" in tell(shop, "Bật tích điểm, mua 10k được 1 điểm, 1 điểm = 500đ, đổi từ 20 điểm")["reply"]
    say(client, "lan", ORDER)
    o = last_order(db)
    shop.patch(f"/orders/{o.id}", {"status": "completed"})
    say(client, "lan", "mình có bao nhiêu điểm rồi")
    assert "27 điểm" in heard(graph, "lan")[-1]
    say(client, "lan", "đổi 100 điểm")
    assert "chưa đủ 100 điểm" in heard(graph, "lan")[-1]
    say(client, "lan", "đổi 20 điểm")
    v = db.query(LoyaltyVoucher).one()
    assert v.code in heard(graph, "lan")[-1] and v.value == 10_000 and v.max_uses == 1 and "còn 7 điểm" in heard(graph, "lan")[-1]
    assert "7 điểm" in tell(shop, "xem điểm khách 0912345678")["reply"]
    assert "57 điểm" in tell(shop, "cộng 50 điểm cho 0912345678")["reply"]
    assert "không trừ quá" in tell(shop, "trừ 500 điểm của 0912345678")["reply"]
    shop.patch(f"/orders/{o.id}", {"status": "canceled"})
    points.sync(db, shop.id)
    assert shop.get("/loyalty/points").json()["members"][0]["points"] == 30


def test_someone_typing_another_phone_cannot_spend_their_points(client, shop, db, graph):
    tell(shop, "Bật tích điểm")
    say(client, "lan", ORDER)
    shop.patch(f"/orders/{last_order(db).id}", {"status": "completed"})
    points.sync(db, shop.id)
    say(client, "thief", ORDER)  # same phone: the two chats are now one customer profile
    say(client, "thief", "đổi hết điểm")
    assert db.query(LoyaltyVoucher).count() == 0
    say(client, "thief", "xem điểm")
    assert "đang có 0 điểm" in heard(graph, "thief")[-1]


def test_points_program_rejects_a_giveaway(shop):
    assert "chưa hợp lý" in tell(shop, "Bật tích điểm, mua 1k được 1 điểm, 1 điểm = 5k")["reply"]
    assert shop.get("/loyalty/points").json()["program"]["enabled"] is False


# ------------------------------------------------------------------------------- old customers
def old_customer(db, shop, who, days=90, wrote=None, phone="", channel="messenger"):
    page = db.query(ShopConversation.page_pk).first()
    from app.shop.models import ShopPage

    at = datetime.now(timezone.utc) - timedelta(days=days)
    c = ShopConversation(shop_id=shop.id, page_pk=db.query(ShopPage).filter_by(shop_id=shop.id).first().id, psid=who, channel=channel,
                         customer_name=who.title(), last_customer_at=wrote or at, last_message_at=wrote or at, created_at=at)
    db.add(c)
    db.flush()
    db.add(ShopMessage(conversation_id=c.id, role="customer", text="chào shop", created_at=wrote or at))
    db.add(ShopOrder(shop_id=shop.id, conversation_id=c.id, customer_name=who.title(), phone=phone, total_amount=200_000,
                     status="completed", created_at=at, updated_at=at))
    db.commit()
    assert page is None or page
    return c


def test_old_customers_get_one_voucher_each_after_the_owner_says_send(client, shop, db, graph):
    recent = datetime.now(timezone.utc) - timedelta(hours=2)
    old_customer(db, shop, "gan", wrote=recent, phone="0911111111")
    far = old_customer(db, shop, "xa", phone="0922222222")
    old_customer(db, shop, "moi", days=5)
    stop = old_customer(db, shop, "chan")
    db.add(ShopMessage(conversation_id=stop.id, role="customer", text="đừng nhắn nữa"))
    db.commit()
    out = tell(shop, "Tặng voucher 50k cho khách cũ 60 ngày chưa mua, đơn từ 200k")
    assert out["action"] == "voucher_confirm" and out["data"]["customers"] == 2 and out["data"]["now"] == 1
    assert db.query(LoyaltyVoucher).count() == 0 and db.query(CareJob).count() == 0 and not graph.of("send_message")

    sent = tell(shop, "gửi")
    assert sent["action"] == "voucher_sent" and sent["data"]["queued"] == 1 and sent["data"]["by_hand"] == 1
    noon = datetime.now(timezone.utc).replace(hour=6, minute=0)
    if noon < datetime.now(timezone.utc):
        noon += timedelta(days=1)
    for c in db.query(ShopConversation).filter_by(psid="gan"):
        c.last_customer_at = noon - timedelta(hours=1)
        db.query(ShopMessage).filter_by(conversation_id=c.id).update({"created_at": noon - timedelta(hours=1)})
    db.commit()
    jobs.run_due(db, noon)
    codes = {v.conversation_id: v.code for v in db.query(LoyaltyVoucher)}
    assert len(codes) == 2 and codes[db.query(ShopConversation).filter_by(psid="gan").one().id] in heard(graph, "gan")[0]
    assert heard(graph, "xa") == []

    bid = db.query(LoyaltyBatch).filter_by(status="sent").one().id
    people = {p["name"]: p for p in shop.get(f"/loyalty/winbacks/{bid}").json()["people"]}
    assert people["Gan"]["state"] == "told" and people["Xa"]["state"] == "by_hand"
    assert codes[far.id] in people["Xa"]["text"] and "{" not in people["Xa"]["text"] and people["Xa"]["phone"] == "0922222222"

    # The far customer writes again: Nana mentions the voucher once, and the order uses it.
    say(client, "xa", "tã quần size XXL giá sao shop")
    assert codes[far.id] in heard(graph, "xa")[-1]
    say(client, "xa", "tã quần size XL giá sao shop")
    assert codes[far.id] not in heard(graph, "xa")[-1]
    say(client, "xa", ORDER.replace("0912345678", "0922222222") + f" mã {codes[far.id]}")
    assert last_order(db).discount_amount == 50_000
    row = shop.get("/loyalty/winbacks").json()["winbacks"][0]
    assert (row["customers"], row["came_back"], row["revenue"]) == (2, 1, 228_000)
    # Nobody is invited twice while the first voucher is unused.
    assert tell(shop, "tặng voucher 50k cho khách cũ 60 ngày chưa mua")["action"] == "voucher_none"


def test_cancel_and_stray_send(shop, db, graph):
    old_customer(db, shop, "gan", wrote=datetime.now(timezone.utc) - timedelta(hours=2))
    tell(shop, "gửi voucher 20% cho khách lâu không mua")
    assert tell(shop, "thôi")["action"] == "voucher_canceled"
    assert tell(shop, "gửi")["action"] == "help" and db.query(LoyaltyVoucher).count() == 0
    tell(shop, "gửi voucher 20% cho khách lâu không mua")
    tell(shop, "Tóm tắt đơn hôm nay")
    assert tell(shop, "ok")["action"] == "help"  # the offer is no longer the last thing said


def test_voucher_for_one_customer(client, shop, db):
    old_customer(db, shop, "xa", phone="0922222222")
    out = tell(shop, "tặng voucher 30k cho khách 0922222222")
    v = db.query(LoyaltyVoucher).one()
    assert out["action"] == "voucher_created" and v.source == "gift" and v.max_uses == 1 and v.customer_id and v.code in out["reply"]
    assert "Chưa có khách" in tell(shop, "tặng voucher 30k cho khách 0999999999")["reply"]


# ------------------------------------------------------------------------------- API
def test_public_page_and_isolation(client, shop, db, other_owner):
    out = shop.post("/loyalty/vouchers", {"kind": "percent", "value": 10, "code": "sale10", "last_day": "2030-01-31"}).json()["voucher"]
    assert out["terms"] == "dùng đến hết 31/01/2030" and out["code"] == "SALE10"
    page = client.get("/v1/shop/public/vouchers/" + out["link"].rsplit("/", 1)[1]).json()
    assert page["offer"] == "giảm 10%" and page["problem"] is None and page["chat"].startswith(f"https://m.me/{PAGE}?text=")
    assert client.get("/v1/shop/public/vouchers/nope").status_code == 404
    for path in ("vouchers", "points", "winbacks"):
        assert client.get(shop.url(f"/loyalty/{path}"), headers=other_owner["headers"]).status_code == 404
        assert client.get(shop.url(f"/loyalty/{path}")).status_code == 401
    assert shop.post("/loyalty/vouchers", {"kind": "percent", "value": 0}).status_code == 422


def test_erasing_a_customer_removes_points_and_unlinks_vouchers(client, shop, db):
    tell(shop, "Bật tích điểm, tính cả đơn cũ")
    old_customer(db, shop, "xa", phone="0922222222")
    points.sync(db, shop.id)
    tell(shop, "tặng voucher 30k cho khách 0922222222")
    assert db.query(LoyaltyPoint).count() == 1
    deletion.erase_customer(db, "xa", shop.id)
    v = db.query(LoyaltyVoucher).one()
    assert db.query(LoyaltyPoint).count() == 0 and v.customer_id is None and v.status == "off"


def test_main_chat_tool_needs_approval_and_never_messages(client, shop, db, owner, graph):
    from uap.approval_store import ApprovalStore
    from uap.social_outbox import write_request

    from app.social_outbox import process_request
    from app.tenants import tenant_workspace

    old_customer(db, shop, "gan", wrote=datetime.now(timezone.utc) - timedelta(hours=2))
    space = tenant_workspace(owner["org_id"])

    def run(command):
        row = write_request(space, "social_voucher", {"shopId": shop.id, "command": command})
        return process_request(space, row["requestId"]) if row.get("requestId") else row

    assert run("Tạo voucher giảm 10%")["error"] == "approval required"
    item = ApprovalStore(space).create(tool="social_voucher", args={}, level=3, reason="t")
    ApprovalStore(space).decide(item["approvalId"], status="approved")
    assert run("Tạo voucher giảm 10%")["ok"] is True
    out = run("Tặng voucher 50k cho khách cũ 60 ngày chưa mua")
    assert out["action"] == "voucher_confirm" and "Chưa gửi gì cả" in out["reply"]
    run("gửi")
    assert db.query(CareJob).count() == 0 and not graph.of("send_message")
    draft = shop.get("/loyalty/winbacks").json()["draft"]
    assert draft["customers"] == 1 and draft["now"] == 1
    assert shop.post(f"/loyalty/winbacks/{draft['id']}/send").json()["data"]["queued"] == 1
    assert shop.post(f"/loyalty/winbacks/{draft['id']}/send").status_code == 422
