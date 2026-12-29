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


def make(shop, text):
    """Order a voucher and confirm it by name."""
    out = tell(shop, text)
    assert out["action"] == "voucher_confirm", out
    done = tell(shop, f"xác nhận {out['data']['code']}")
    assert done["action"] == "voucher_created", done
    return done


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
    out = make(shop, "Tạo voucher SALE10 giảm 10% đơn từ 100k")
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
    assert tell(shop, "15%")["action"] == "voucher_confirm"
    assert tell(shop, "xác nhận")["action"] == "voucher_created"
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
    make(shop, "Tạo voucher SALE10 giảm 10% đơn từ 200k")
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
    make(shop, "Tạo mã GIAM30 giảm 30k")
    say(client, "a", ORDER + ", mã GIAM30")
    assert last_order(db).total_amount == 248_000 and "GIAM30" in heard(graph, "a")[-1]
    say(client, "b", ORDER.replace("0912345678", "0987654321"))
    assert last_order(db).total_amount == 278_000
    say(client, "b", "à mình có mã giam30")
    assert last_order(db).total_amount == 248_000


def test_minimum_order_limit_and_unknown_code(client, shop, db, graph):
    make(shop, "Tạo mã LON500 giảm 50k cho đơn từ 500k, 1 lượt")
    say(client, "a", ORDER)
    say(client, "a", "mã LON500")
    assert "đơn này mới 278.000đ" in heard(graph, "a")[-1] and last_order(db).discount_amount == 0
    say(client, "a", "mã KHONGCO")
    assert last_order(db).voucher_id is None


def test_nana_lists_open_vouchers_and_keeps_private_ones_quiet(client, shop, graph):
    make(shop, "Tạo voucher SALE10 giảm 10%")
    make(shop, "tạo mã riêng BIMAT1 giảm 40%")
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
    assert "đừng nhắn" in people["Xa"]["text"] and not any("đừng nhắn" in t for t in heard(graph, "gan"))
    assert codes[far.id] in people["Xa"]["text"] and "{" not in people["Xa"]["text"] and people["Xa"]["phone"] == "0922222222"

    # The far customer writes again: Nana mentions the voucher once, and the order uses it.
    say(client, "xa", "tã quần size XXL giá sao shop")
    assert codes[far.id] in heard(graph, "xa")[-1]
    say(client, "xa", "tã quần size XL giá sao shop")
    assert codes[far.id] not in heard(graph, "xa")[-1]
    say(client, "xa", ORDER.replace("0912345678", "0922222222") + f" mã {codes[far.id]}")
    assert last_order(db).discount_amount == 50_000
    row = shop.get("/loyalty/winbacks").json()["winbacks"][0]
    assert (row["customers"], row["came_back"], row["revenue"], row["pending"]) == (2, 1, 0, 228_000)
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
    out = make(shop, "tặng voucher 30k cho khách 0922222222")
    assert "đừng nhắn" in out["reply"]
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
    make(shop, "tặng voucher 30k cho khách 0922222222")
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

    store = ApprovalStore(space)

    def run(command, approval=""):
        return write_and_process(space, {"shopId": shop.id, "command": command, "approvalId": approval})

    def write_and_process(space, args):
        row = write_request(space, "social_voucher", args)
        return process_request(space, row["requestId"]) if row.get("requestId") else row

    def approve(command):
        item = store.create(tool="social_voucher", args={"shopId": shop.id, "command": command}, level=3, reason="t")
        store.decide(item["approvalId"], status="approved")
        return item["approvalId"]

    def approved(command):
        return run(command, approve(command))

    make_it = "Tạo voucher giảm 10%"
    assert run(make_it)["error"] == "approval required"
    yes = approve(make_it)
    assert run(make_it)["error"] == "approval required"  # an approval lying around is not enough
    assert run("Tạo voucher giảm 40%", yes)["error"] == "approval required"  # nor one for other numbers
    out = run(make_it, yes)
    assert out["ok"] is True and out["action"] == "voucher_confirm"
    assert run(make_it, yes)["error"] == "approval required"  # and it is spent once
    # The draft needs its own yes, by name and with its own approval.
    v = db.query(LoyaltyVoucher).one()
    assert v.status == "pending" and f"«xác nhận {v.code}»" in out["reply"]
    assert approved("xác nhận")["ok"] is False
    assert run(f"xác nhận {v.code}")["error"] == "approval required"
    assert approved(f"xác nhận {v.code}")["action"] == "voucher_created"
    out = approved("Tặng voucher 50k cho khách cũ 60 ngày chưa mua")
    assert out["action"] == "voucher_confirm" and "Chưa gửi gì cả" in out["reply"]
    approved("gửi")
    assert db.query(CareJob).count() == 0 and not graph.of("send_message")
    draft = shop.get("/loyalty/winbacks").json()["draft"]
    assert draft["customers"] == 1 and draft["now"] == 1
    assert shop.post(f"/loyalty/winbacks/{draft['id']}/send").json()["data"]["queued"] == 1
    assert shop.post(f"/loyalty/winbacks/{draft['id']}/send").status_code == 422


# ------------------------------------------------------------------------------- review fixes
def test_a_voucher_is_a_draft_until_the_owner_confirms(client, shop, db, graph):
    out = tell(shop, "Tạo voucher SALE10 giảm 10% tối đa 50k cho đơn từ 200k, 100 mã, hết hạn 31/12/2030")
    for part in ("SALE10", "giảm 10% (tối đa 50.000đ)", "200.000đ", "100 lượt", "31/12/2030", "«xác nhận»"):
        assert part in out["reply"]
    v = db.query(LoyaltyVoucher).one()
    assert v.status == "pending"
    # Nobody can see or use it, and it cannot be switched on around the question.
    assert shop.get("/loyalty/vouchers").json()["vouchers"] == []
    assert client.get(f"/v1/shop/public/vouchers/{v.token}").status_code == 404
    assert shop.patch(f"/loyalty/vouchers/{v.id}", {"status": "active"}).status_code == 422
    say(client, "lan", ORDER + ", mã SALE10")
    o = last_order(db)
    assert o.discount_amount == 0 and shop.post("/loyalty/apply", {"order_id": o.id, "code": "SALE10"}).status_code == 422
    # A yes that does not follow the question does nothing; naming the code does.
    tell(shop, "Tóm tắt đơn hôm nay")
    assert tell(shop, "xác nhận")["action"] == "help"
    tell(shop, "bật mã SALE10")
    db.expire_all()
    assert db.query(LoyaltyVoucher).one().status == "pending"
    assert tell(shop, "Xác nhận SALE10")["action"] == "voucher_created"
    assert shop.post("/loyalty/apply", {"order_id": o.id, "code": "SALE10"}).status_code == 200


def test_draft_can_be_dropped_replaced_and_gets_old(shop, db):
    tell(shop, "Tạo voucher giảm 10%")
    assert tell(shop, "thôi")["action"] == "voucher_canceled" and db.query(LoyaltyVoucher).count() == 0
    first = tell(shop, "Tạo voucher SALE10 giảm 10%")["data"]["code"]
    tell(shop, "Tạo voucher SALE10 giảm 20%")
    v = db.query(LoyaltyVoucher).one()
    assert (first, v.code, v.value) == ("SALE10", "SALE10", 20)
    v.created_at = datetime.now(timezone.utc) - timedelta(hours=25)
    db.commit()
    assert "quá 24 giờ" in tell(shop, "xác nhận SALE10")["reply"]
    db.expire_all()
    assert db.query(LoyaltyVoucher).one().status == "pending"
    tell(shop, "Tạo voucher giảm 15%")
    assert tell(shop, "xác nhận luôn nhé")["action"] == "voucher_created"


@pytest.mark.parametrize("said, risky", [
    ("Tạo voucher giảm 60%", True), ("Tạo voucher giảm 50%", False),
    ("Tạo voucher giảm 50k", True), ("Tạo voucher giảm 50k cho đơn từ 200k", False)])
def test_costly_vouchers_must_be_confirmed_by_name(shop, db, said, risky):
    code = tell(shop, said)["data"]["code"]
    out = tell(shop, "xác nhận")
    assert out["action"] == ("voucher_confirm" if risky else "voucher_created")
    if risky:
        assert db.query(LoyaltyVoucher).one().status == "pending"
        assert tell(shop, f"xác nhận {code}")["action"] == "voucher_created"
    db.expire_all()
    assert db.query(LoyaltyVoucher).one().status == "active"


def test_costly_voucher_typed_into_the_form_needs_a_tick(shop):
    body = {"kind": "percent", "value": 60}
    assert shop.post("/loyalty/vouchers", body).status_code == 422
    assert shop.post("/loyalty/vouchers", {"kind": "amount", "value": 50_000}).status_code == 422
    assert shop.post("/loyalty/vouchers", {**body, "confirmed": True}).status_code == 200


def test_personal_voucher_is_refused_for_another_customer(client, shop, db, graph):
    old_customer(db, shop, "xa", phone="0922222222")
    code = make(shop, "tặng voucher 30k cho khách 0922222222")["data"]["code"]
    # Another chat with another phone: refused, and the order keeps its price.
    say(client, "la", f"mã {code}")
    assert "tặng riêng cho khách khác" in heard(graph, "la")[-1]
    say(client, "la", ORDER)
    assert last_order(db).discount_amount == 0
    say(client, "la", f"mã {code}")
    assert "tặng riêng cho khách khác" in heard(graph, "la")[-1] and last_order(db).discount_amount == 0
    # Orders typed in by hand are matched by phone.
    other, mine, nobody = (ShopOrder(shop_id=shop.id, phone=p, total_amount=100_000) for p in ("0933333333", "0922222222", ""))
    db.add_all([other, mine, nobody])
    db.commit()
    for o, why in ((other, "khách khác"), (nobody, "số điện thoại")):
        r = shop.post("/loyalty/apply", {"order_id": o.id, "code": code})
        assert r.status_code == 422 and why in r.json()["detail"]
    assert shop.post("/loyalty/apply", {"order_id": mine.id, "code": code}).json()["data"]["total"] == 70_000


def test_personal_voucher_works_from_a_new_account_with_the_known_phone(client, shop, db, graph):
    old_customer(db, shop, "xa", phone="0922222222")
    code = make(shop, "tặng voucher 30k cho khách 0922222222")["data"]["code"]
    say(client, "xa-moi", f"mã {code}")
    say(client, "xa-moi", ORDER.replace("0912345678", "0922222222"))
    assert last_order(db).discount_amount == 30_000


def test_reversal_keeps_history_and_switches_off_points_vouchers(client, shop, db):
    tell(shop, "Bật tích điểm, mua 10k được 1 điểm, 1 điểm = 500đ, đổi từ 20 điểm")
    say(client, "lan", ORDER)
    o = last_order(db)
    shop.patch(f"/orders/{o.id}", {"status": "completed"})
    say(client, "lan", "đổi 20 điểm")
    v = db.query(LoyaltyVoucher).one()

    def ledger():
        points.sync(db, shop.id)
        points.sync(db, shop.id)  # a second pass changes nothing
        db.expire_all()
        return [(p.key, p.points) for p in db.query(LoyaltyPoint).order_by(LoyaltyPoint.id)]

    earned, spent = (f"order:{o.id}", 27), (f"redeem:{v.id}", -20)
    assert ledger() == [earned, spent]
    shop.patch(f"/orders/{o.id}", {"status": "canceled"})
    back = (f"reverse:{o.id}:1", -27)
    refund = (f"refund:{v.id}", 20)  # the voucher is gone, so what it cost comes back
    assert ledger() == [earned, spent, back, refund] and db.query(LoyaltyVoucher).one().status == "off"
    assert points.balance(db, shop.id, v.customer_id) == 0
    assert "đã được hoàn điểm" in tell(shop, f"bật mã {v.code}")["reply"]
    assert shop.patch(f"/loyalty/vouchers/{v.id}", {"status": "active"}).status_code == 422
    shop.patch(f"/orders/{o.id}", {"status": "completed"})
    again = (f"order:{o.id}:2", 27)
    assert ledger() == [earned, spent, back, refund, again]
    shop.patch(f"/orders/{o.id}", {"status": "canceled"})
    assert ledger() == [earned, spent, back, refund, again, (f"reverse:{o.id}:2", -27)]


def test_reversal_leaves_vouchers_alone_when_points_remain_or_it_is_used(client, shop, db):
    tell(shop, "Bật tích điểm, mua 10k được 1 điểm, 1 điểm = 500đ, đổi từ 20 điểm")
    say(client, "lan", ORDER)
    o = last_order(db)
    shop.patch(f"/orders/{o.id}", {"status": "completed"})
    say(client, "lan", "đổi 20 điểm")
    v = db.query(LoyaltyVoucher).one()
    tell(shop, "cộng 50 điểm cho 0912345678")
    shop.patch(f"/orders/{o.id}", {"status": "canceled"})
    points.sync(db, shop.id)
    db.expire_all()
    assert v.status == "active"
    shop.patch(f"/orders/{o.id}", {"status": "completed"})
    points.sync(db, shop.id)
    tell(shop, "trừ 50 điểm của 0912345678")
    db.add(ShopOrder(shop_id=shop.id, phone="0912345678", total_amount=50_000, voucher_id=v.id, voucher_code=v.code))
    db.commit()
    shop.patch(f"/orders/{o.id}", {"status": "canceled"})
    points.sync(db, shop.id)
    db.expire_all()
    assert points.balance(db, shop.id, v.customer_id) < 0 and v.status == "active"


def test_revenue_counts_completed_orders_only(shop, db):
    v = vouchers.create(db, db.get(Shop, shop.id), kind="amount", value=10_000, min_order=20_000, per_customer=0)
    for status, total in (("completed", 100_000), ("new", 40_000), ("shipping", 5_000), ("canceled", 900_000)):
        db.add(ShopOrder(shop_id=shop.id, total_amount=total, discount_amount=10_000, status=status, voucher_id=v.id))
    db.commit()
    row = shop.get("/loyalty/vouchers").json()["vouchers"][0]
    assert (row["uses"], row["revenue"], row["pending"]) == (3, 100_000, 45_000)
    assert "thu về 100.000đ từ đơn hoàn thành, 45.000đ ở đơn chưa xong" in tell(shop, "xem voucher")["reply"]


def test_wrong_codes_are_limited_per_chat(client, shop, db, graph):
    make(shop, "tạo mã riêng VIP99 giảm 15%")

    def reopen():  # the mock model hands an unknown code to a person, which pauses the bot
        db.query(ShopConversation).update({"status": "open", "bot_paused": False, "paused_until": None})
        db.commit()

    for i in range(5):
        say(client, "do", f"mã SAI{i}X")
        reopen()
    say(client, "do", "mã VIP99")
    assert "nhập sai mã nhiều lần" in heard(graph, "do")[-1]
    said = len(heard(graph, "do"))
    say(client, "do", "VIP99")  # no hint that this one is real
    assert not any("dùng được" in t or "VIP99" in t for t in heard(graph, "do")[said:])
    say(client, "khac", "mã VIP99")
    assert "dùng được" in heard(graph, "khac")[-1]
    # Many guesses in one message count one by one.
    say(client, "loat", "mã AA11 " + " ".join(f"BB{i}C" for i in range(10, 16)) + " VIP99")
    assert "dùng được" not in " ".join(heard(graph, "loat"))
    # An hour later codes work again.
    db.query(ShopMessage).update({"created_at": datetime.now(timezone.utc) - timedelta(hours=2)})
    reopen()
    say(client, "do", "mã VIP99")
    assert "dùng được" in heard(graph, "do")[-1]


def test_ordinary_messages_are_not_counted_as_wrong_codes():
    from app.shop.loyalty import chat

    for text in ("shop có voucher không", "mình lấy iphone15 với áo size38", "0912345678", "SHOP ƠI CHO MÌNH HỎI GIÁ"):
        assert chat._words(text)[0] == []
    assert chat._words("mã giam30")[0] == ["GIAM30"] and chat._words("Em muốn dùng mã NNABCDEF")[0] == ["NNABCDEF"]
