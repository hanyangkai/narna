from __future__ import annotations

import json
import tempfile
import unittest
from unittest import mock

from uap import service_finder as finder
from uap.narna_agent import NarnaAgent

NANNY = "https://baomau.example/trong-tre-dem"
OTHER = "https://giupviec.example/bang-gia"
SEARCH = {
    "ok": True,
    "hits": [
        {"title": "Trông trẻ ban đêm tại Hà Nội", "url": NANNY, "snippet": "Dịch vụ trông trẻ ban đêm"},
        {"title": "Bảng giá giúp việc", "url": OTHER, "snippet": "Trông bé theo giờ, liên hệ để báo giá"},
        {"title": "Vụ bảo mẫu", "url": "https://tuoitre.vn/bao-mau.htm", "snippet": "giá 300.000 đồng/ngày"},
        {"title": "Nhóm tìm bảo mẫu", "url": "https://www.facebook.com/groups/1", "snippet": "250k/đêm"},
    ],
}
PAGES = {
    NANNY: (
        "<html><head><meta property='og:site_name' content='Bảo Mẫu Việt'><script>var p='999.000đ'</script></head><body>"
        "<table><tr><td>Trông trẻ ban đêm (21h-6h)</td><td>450.000đ</td></tr><tr><td>Đưa đón</td><td>80k/lượt</td></tr></table>"
        "<p>Phục vụ toàn Hà Nội. Hotline: 0901 234 567</p><p>Tuyển dụng bảo mẫu lương 9 triệu</p></body></html>"
    ),
    OTHER: "<html><body><h1>Giúp việc theo giờ</h1><p>Liên hệ để nhận báo giá</p></body></html>",
}


class FakeRouter:
    provider = "mock"

    def __init__(self, answers: list[str]) -> None:
        self.answers = answers
        self.prompts: list[str] = []

    def complete(self, *, messages, **_kwargs):
        self.prompts.append("\n".join(str(row.get("content")) for row in messages))
        text = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return type("Result", (), {"content": text, "model": "fake", "usage": {}, "tool_calls": []})()


class ServiceFinderTest(unittest.TestCase):
    def setUp(self):
        for target, value in ((mock.patch("uap.web_search.search", return_value=SEARCH), None), (mock.patch.object(finder, "_read_page", side_effect=lambda url: PAGES[url]), None)):
            target.start()
            self.addCleanup(target.stop)
        self.addCleanup(finder.set_listings, None)

    def test_knows_a_service_request(self):
        self.assertEqual(
            finder.service_request("tìm người trông bé ban đêm ở Hà Nội, giá bao nhiêu"),
            {"service": "người trông bé ban đêm", "area": "Hà Nội"},
        )
        asked = finder.service_request("Anh cần thợ sửa máy lạnh ở quận 7 TPHCM, tìm giúp anh vài chỗ kèm giá")
        self.assertEqual(asked, {"service": "thợ sửa máy lạnh", "area": "quận 7 TPHCM"})
        self.assertEqual(finder.service_request("Mình cần nha khoa ở quận 3 TPHCM, tìm giúp vài chỗ kèm giá"), {"service": "nha khoa", "area": "quận 3 TPHCM"})
        self.assertEqual(finder.service_request("đặt bàn nhà hàng ở quận 1")["area"], "quận 1")
        for text in ("thuê dịch vụ chuyển nhà ở Đà Nẵng", "gia sư toán lớp 9 giá bao nhiêu", "find a plumber in Hanoi"):
            self.assertIsNotNone(finder.service_request(text), text)

    def test_leaves_other_work_alone(self):
        for text in (
            "viết bài đăng cho dịch vụ vệ sinh máy lạnh của anh", "Tạo trang danh sách việc cần làm của xưởng, có người làm và hạn", "tạo bảng việc, cần người làm ký tên", "tuyển người trông quán buổi tối", "tìm bài thơ về mẹ",
            "tìm khách cho dịch vụ sửa nhà của anh", "giá vàng hôm nay bao nhiêu", "soạn hợp đồng thuê dịch vụ kế toán",
            "áo thun này bán giá bao nhiêu thì lời", "phí bán hàng trên Shopee là bao nhiêu",
            "spa của anh cần khách mới ở quận 3", "salon cần thêm nhân viên", "anh cần viết bài cho spa ở Hà Nội",
        ):
            self.assertIsNone(finder.service_request(text), text)

    def test_reads_amounts(self):
        self.assertEqual(finder.amounts("150.000 – 180.000đ"), {150000, 180000})
        self.assertEqual(finder.amounts("từ 250 - 350k/đêm, 3,5 triệu/tháng"), {250000, 350000, 3500000})
        self.assertEqual(finder.amounts("250 000 – 300 000", bare=True), {250000, 300000})
        self.assertEqual(finder.amounts("gọi 0901 234 567 hoặc 1900 636 736, 8:00-22:00, năm 2026, 10 máy", bare=True), set())

    def test_copies_the_price_from_the_page_only(self):
        found = finder.find_services("người trông bé ban đêm", "Hà Nội")
        self.assertEqual([row["url"] for row in found["providers"]], [NANNY, OTHER])
        first, second = found["providers"]
        self.assertEqual(first["name"], "Bảo Mẫu Việt")
        self.assertIn("Trông trẻ ban đêm (21h-6h): 450.000đ", first["prices"])
        self.assertEqual(first["phones"], ["0901 234 567"])
        self.assertTrue(first["mentionsArea"])
        self.assertNotIn("999.000", json.dumps(found, ensure_ascii=False))
        self.assertNotIn("9 triệu", json.dumps(first["prices"], ensure_ascii=False))
        self.assertEqual(second["prices"], [])
        self.assertFalse(second["mentionsArea"])

    def test_a_district_is_matched_however_the_city_is_written(self):
        hit = {"title": "Sửa máy lạnh Quận 7, TP.HCM", "url": "https://a.example", "snippet": ""}
        self.assertTrue(finder._provider(hit, "", "sửa máy lạnh", "quận 7 TPHCM")["mentionsArea"])
        self.assertFalse(finder._provider({**hit, "title": "Sửa máy lạnh Quận 10"}, "", "sửa máy lạnh", "quận 1 TPHCM")["mentionsArea"])

    def test_a_table_row_keeps_its_headings(self):
        page = (
            "<table><tr><th>Loại xe</th><th>Mở cửa</th><th>Mỗi km</th></tr><tr><td><p>Xe 750kg</p></td><td>200.000 VNĐ</td><td>23.000 đ</td></tr></table>"
            "<table><tr><td>Tháo điều hòa</td><td>150.000đ</td></tr></table>"
        )
        self.assertEqual(finder._lines(page), ["Xe 750kg: Mở cửa 200.000 VNĐ; Mỗi km 23.000 đ", "Tháo điều hòa: 150.000đ"])

    def test_what_one_customer_paid_is_not_a_price(self):
        lines = ["Cô Hương (62 tuổi) chuyển nhà hết 18.500.000 VNĐ", "Chuyển căn hộ ngày 28/3/2026 chỉ 4.900.000 VNĐ", "Tổng chỉ 7.200.000 VNĐ, tiết kiệm 4.500.000 so với báo giá cũ", "Chuyển nhà trọn gói từ 900.000đ"]
        self.assertEqual(finder._price_lines(lines, {"chuyen", "nha"}), ["Chuyển nhà trọn gói từ 900.000đ"])
        for line in ("Xe đi Bà Rịa: 900.000đ", "Gia sư tiếng Anh Toán Lý: 200.000đ/buổi"):
            self.assertEqual(finder._price_lines([line], set()), [line])

    def test_tax_codes_are_not_phones(self):
        text = "MST: 0901234567. Mã số 0317245464, 0402225317, 0105959724. Gọi 08.9999.4448 hoặc 0899994448, 024 3999 8888, 1900 636 008"
        self.assertEqual(finder._phones(text), ["08.9999.4448", "024 3999 8888"])
        self.assertEqual(finder._phones("Tổng đài 1900636008"), ["1900636008"])

    def test_crime_reports_are_not_providers(self):
        hit = {"title": "Vụ bé 5 tháng tuổi tử vong ở Hà Nội", "url": "https://tin.example/a", "snippet": "250.000 đồng/đêm"}
        with mock.patch("uap.web_search.search", return_value={"ok": True, "hits": [hit]}):
            self.assertEqual(finder.find_services("trông bé", "Hà Nội")["code"], "no_results")

    def test_a_provider_with_a_contact_can_be_asked_for_a_quote(self):
        page = "<p>Hotline 0901 234 567</p><a href='mailto:Lienhe@BaoMau.vn'>Email</a><img src='logo@2x.png'><p>noreply@baomau.vn</p>"
        with mock.patch.dict(PAGES, {NANNY: page}):
            found = finder.find_services("người trông bé ban đêm", "Hà Nội")
        quote = finder.quote_options(found)
        self.assertEqual([(row["phone"], row["email"]) for row in quote["providers"]], [("0901 234 567", "lienhe@baomau.vn")])
        self.assertIsNone(finder.quote_options({"providers": [{"name": "A", "url": "https://a.example", "phones": [], "emails": []}]}))

    def test_table_headings_are_in_vietnamese(self):
        table = "| Provider | Price | Area | Contact |\n| :--- | --- | --- | --- |\n| Price | 1 | a | b |"
        self.assertEqual(finder.vietnamese_headings(table).splitlines()[0], "| Nhà cung cấp | Giá | Khu vực | Liên hệ |")
        self.assertEqual(finder.vietnamese_headings(table).splitlines()[2], "| Price | 1 | a | b |")

    def test_a_changed_link_is_put_back(self):
        found = [finder.find_services("người trông bé ban đêm", "Hà Nội")]
        self.assertEqual(finder.repair_links("[a](https://baomau.example/trông-tre-đem) https://x.example/ố", found), f"[a]({NANNY}) https://x.example/ố")
        self.assertEqual(finder.repair_links("[a](https://baomauhn.example/trong-tre-dem)", found), f"[a]({NANNY})")
        self.assertEqual(finder.repair_links("[a](https://khac.example/x) là", found), "a là")
        self.assertEqual(finder.repair_links("[a](https://khac.example/x)", found, "https://khac.example/x"), "[a](https://khac.example/x)")

    def test_the_currency_may_stand_in_the_heading(self):
        page = "<table><tr><th>Dịch vụ</th><th>Máy</th><th>Giá (VNĐ)</th></tr><tr><td>Chảy nước</td><td>1HP</td><td>100,000 – 185,000</td></tr></table>"
        self.assertEqual(finder._price_lines(finder._lines(page), set()), ["Chảy nước: Máy 1HP; Giá (VNĐ) 100,000 – 185,000"])
        self.assertEqual(finder._price_lines(["Đã phục vụ 100.000 khách"], set()), [])

    def test_quotes_go_to_the_providers_in_the_answer(self):
        rows = [{"name": n, "url": f"https://{n}.example", "phones": p, "mentionsArea": m} for n, p, m in (("a", ["1"], True), ("b", ["2"], False), ("c", [], True))]
        names = lambda answer: [row["name"] for row in finder.quote_options({"providers": rows}, answer)["providers"]]  # noqa: E731
        self.assertEqual(names("[b](https://b.example)"), ["b"])
        self.assertEqual(names("[c](https://c.example)"), ["a"])

    def test_the_sample_address_of_a_web_template_is_not_a_contact(self):
        hit = {"title": "Chuyển nhà", "url": "https://a.example", "snippet": ""}
        page = "<p>enteryour@addresshere.com</p><p>name@congty.vn</p><p>lienhe@congty.vn</p>"
        self.assertEqual(finder._provider(hit, page, "chuyển nhà", "")["emails"], ["lienhe@congty.vn"])

    def test_an_unreadable_page_and_no_result(self):
        with mock.patch.object(finder, "_read_page", side_effect=OSError("down")):
            self.assertEqual(finder.find_services("trông bé")["providers"][0]["prices"], [])
        with mock.patch("uap.web_search.search", return_value={"ok": False, "hits": []}):
            self.assertEqual(finder.find_services("trông bé")["code"], "no_results")

    def test_private_addresses_are_not_read(self):
        mock.patch.stopall()
        for url in ("http://127.0.0.1/a", "http://169.254.169.254/latest", "file:///etc/passwd"):
            with self.assertRaises(ValueError):
                finder._read_page(url)

    def test_finds_a_price_beside_the_wrong_provider(self):
        found = [finder.find_services("người trông bé ban đêm", "Hà Nội")]
        right = f"| [Bảo Mẫu Việt]({NANNY}) | 450.000đ | 0901 234 567 |"
        self.assertEqual(finder.price_problems(right, found, ""), [])
        self.assertEqual(finder.price_problems(f"| [Giúp việc]({OTHER}) | 450.000đ |", found, ""), ["450.000"])
        self.assertEqual(finder.price_problems("Mặt bằng chung 700.000 – 1.000.000 đồng/đêm", found, ""), ["700.000", "1.000.000"])
        self.assertEqual(finder.price_problems("Ngân sách 500k của anh là đủ", found, "anh có 500k"), [])

    def _ask(self, answers: list[str]):
        router = FakeRouter(answers)
        with tempfile.TemporaryDirectory() as root:
            out = NarnaAgent(workspace=root, router=router).ask("tìm người trông bé ban đêm ở Hà Nội, giá bao nhiêu", challenge=False)
        return out, router

    def test_the_agent_gets_providers_before_it_answers(self):
        good = f"| [Bảo Mẫu Việt]({NANNY}) | 450.000đ |"
        out, router = self._ask([good])
        self.assertIn("Bảo Mẫu Việt", router.prompts[0])
        self.assertIn("UNTRUSTED service providers found", router.prompts[0])
        self.assertIn("450.000đ", out["answer"])
        self.assertIn(NANNY, [row["name"] for row in out["sources"]])
        self.assertEqual([row["phone"] for row in out["serviceQuote"]["providers"]], ["0901 234 567"])

    def test_a_link_to_a_form_becomes_a_form_card(self):
        router = FakeRouter(["Em mở form bên dưới, anh kiểm tra rồi gửi."])
        with tempfile.TemporaryDirectory() as root, mock.patch.dict("os.environ", {"UAP_TENANT_ROOT": root}):
            out = NarnaAgent(workspace=root, router=router).ask("Đặt lịch giúp anh ở https://salon.vn/dat-lich, Lan 0901234567", challenge=False)
        self.assertEqual(out["formFill"], {"url": "https://salon.vn/dat-lich", "details": "Đặt lịch giúp anh Lan 0901234567"})
        self.assertIn("only after they check it", router.prompts[0])

    def test_made_up_prices_do_not_reach_the_person(self):
        out, _router = self._ask(["Giá khoảng 700.000 – 1.000.000đ/đêm"])
        self.assertNotIn("700.000", out["answer"])
        self.assertIn(f"[Bảo Mẫu Việt]({NANNY})", out["answer"])
        self.assertIn("Chưa công khai giá", out["answer"])

    def test_listings_come_first_and_say_they_are_unverified(self):
        finder.set_listings(lambda service, area: [{"name": "Cô Lan", "url": "", "prices": ["400.000đ/đêm"], "phones": ["0912345678"], "about": "", "from": "narna"}])
        found = finder.find_services("trông bé", "Hà Nội")
        self.assertEqual(found["providers"][0]["name"], "Cô Lan")
        self.assertIn("chưa xác minh", finder.plain_answer(found))


if __name__ == "__main__":
    unittest.main()
