"""The jobs of a small business are found from a plain Vietnamese sentence."""

from __future__ import annotations

import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from uap.agent_skills import SkillStore, skill_catalog
from uap.agent_tools import TOOL_SPECS, AgentToolbelt
from uap.business_skills import BUSINESS_SKILLS, _TOOLS, business_tools, ensure_business_skills
from uap.model_router import ModelRouter, RouterResult
from uap.narna_agent import NarnaAgent
from uap.practice_skills import ensure_practice_skills
from uap.tool_select import select_tools
from uap.universal_connect.runtime import TOOL_ACTIONS

ASKS = {
    "biz-ban-tin-sang": ("sáng nay có việc gì gấp cần anh xử lý không em", "hom nay shop minh the nao roi em"),
    "biz-gia-von-lai": ("mặt hàng nào đang bán lỗ vậy em", "ly tra sua ban 35k co loi khong em"),
    "biz-doi-tra": ("chị khách đòi hoàn tiền vì giao sai màu", "khach mac khong vua muon doi size lon hon"),
    "biz-khieu-nai": ("có khách dọa bóc phốt shop trên facebook", "khách ăn bánh xong bị đau bụng, đòi bồi thường"),
    "biz-don-ket": ("đơn GHTK đứng im 3 ngày nay rồi", "bưu cục báo hoàn 6 đơn, xử lý giúp anh"),
    "biz-chuan-bi-gap": ("chiều mai anh đi gặp khách hàng mới, chuẩn bị giúp anh",),
    "biz-xem-hop-dong": ("rà soát giúp chị bản hợp đồng này trước khi ký", "anh sắp ký với đại lý này, em soi điều khoản giúp"),
    "biz-quang-cao-dung-luat": ("bài quảng cáo này có vi phạm gì không em",),
    "biz-nghe-khach": ("khách hay phàn nàn về cái gì nhất", "tổng hợp phản hồi khách hàng quý 4"),
    "biz-tin-tuyen": ("viết giúp anh tin tuyển nhân viên bán hàng", "soạn JD cho vị trí kế toán"),
    "biz-chung-tu-vao": ("nhập mấy hóa đơn đầu vào này thành bảng giúp chị",),
    "biz-doi-chieu-ngan-hang": ("so sao kê Vietcombank với đơn hàng giúp anh",),
    "biz-dong-tien-13": ("ba tháng tới anh có bị thiếu tiền không", "dự báo dòng tiền giúp chị"),
    "biz-bao-cao-lai-lo": ("tháng này công ty lãi hay lỗ", "tính giúp anh lợi nhuận tháng 11"),
    "biz-so-ho-kinh-doanh": ("doanh thu năm nay sắp chạm 1 tỷ thì phải làm gì", "mẫu sổ doanh thu cho hộ cá thể"),
    "biz-bo-ho-so-ke-toan": ("chuẩn bị hồ sơ tháng 12 gửi cho kế toán",),
    "biz-co-hoi": ("mấy khách đang thương lượng dở tới đâu rồi",),
    "biz-kho-hop-dong": ("hợp đồng nào sắp hết hạn",),
    "biz-don-mua": ("lập đơn đặt hàng gửi nhà cung cấp vải",),
    "biz-cham-cong-luong": ("tính lương tháng này cho 5 nhân viên",),
}
OTHER = (
    "chào em", "viết caption bán áo len", "dịch câu này sang tiếng anh", "làm cho anh một app đặt bàn", "soạn hợp đồng thuê nhà",
    "nhắc anh 3 giờ chiều gọi cho mẹ", "tìm thợ sửa máy lạnh", "tạo slide giới thiệu công ty", "giá vàng hôm nay",
    "write a blog post about coffee", "tạo mã giảm giá 10%", "ngân hàng nào lãi suất cao", "gửi email cho anh Nam",
)


class BusinessSkillsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        ensure_practice_skills(self.tmp.name)
        ensure_business_skills(self.tmp.name)
        self.store = SkillStore(self.tmp.name)
        self.names = {row["skillId"]: row["name"] for row in BUSINESS_SKILLS}

    def loaded(self, message: str) -> list[str]:
        return [row["name"] for row in skill_catalog(self.store, message)[1]]

    def test_plain_sentences_load_their_skill(self):
        self.assertEqual(set(ASKS), set(self.names))
        for skill_id, messages in ASKS.items():
            for message in messages:
                with self.subTest(message):
                    self.assertIn(self.names[skill_id], self.loaded(message))
                    # Phones and Macs can send the tone marks as separate characters.
                    self.assertIn(self.names[skill_id], self.loaded(unicodedata.normalize("NFD", message)))

    def test_other_requests_load_none(self):
        for message in OTHER:
            with self.subTest(message):
                self.assertFalse(set(self.loaded(message)) & set(self.names.values()))

    def test_reading_one_bill_is_not_sorting_many(self):
        """The method for many bills ends in an Excel file, and a person who only asked what a bill says got one."""
        name = self.names["biz-chung-tu-vao"]
        for message in ("Đọc hóa đơn này, tổng bao nhiêu và gồm những gì?", "đọc giúp chị hóa đơn này", "em đọc cái biên lai này xem ngày nào"):
            self.assertNotIn(name, self.loaded(message), message)
            self.assertNotIn("file_create", business_tools(message), message)
        for message in ("đọc mấy hóa đơn này giúp chị", "đọc 12 hóa đơn trong tệp", "đọc hết các biên lai này", "nhập hóa đơn này ra excel"):
            self.assertIn(name, self.loaded(message), message)

    def test_own_vietnamese_skill_is_found_without_its_name(self):
        self.store.save(name="Bảo hành máy", body="Xin số máy.", when_to_use="Khi khách hỏi bảo hành điện thoại")
        self.assertIn("Bảo hành máy", self.loaded("khách hỏi bảo hành thì trả lời sao"))
        self.assertNotIn("Bảo hành máy", self.loaded("viết bài bán điện thoại"))

    def test_pack_installs_once_and_fits_the_prompt(self):
        before = {row["skillId"]: row["updatedAt"] for row in self.store.list_skills()}
        ensure_business_skills(self.tmp.name)
        self.assertEqual(before, {row["skillId"]: row["updatedAt"] for row in self.store.list_skills()})
        for row in BUSINESS_SKILLS:
            self.assertLess(len(row["body"]), 2000, row["skillId"])
            self.assertLessEqual(len(row["whenToUse"]), 240)

    def test_tools_of_the_job_are_offered(self):
        known = {spec["name"] for spec in TOOL_SPECS} | set(TOOL_ACTIONS)
        for skill_id, tools in _TOOLS.items():
            self.assertLessEqual(set(tools), known, skill_id)
        message = "ba tháng tới anh có bị thiếu tiền không"
        offered = {spec["name"] for spec in select_tools(TOOL_SPECS, message, wanted=business_tools(message), connected=set())}
        self.assertLessEqual({"file_create", "calculator", "skill_get"}, offered)
        self.assertNotIn("sheets_read", offered)
        self.assertEqual([], business_tools("chào em"))

    def test_a_chat_turn_carries_the_method_and_its_tools(self):
        router = FakeRouter()
        NarnaAgent(workspace=self.tmp.name, router=router).ask("dự báo dòng tiền giúp chị")
        prompt = router.sent[0]["messages"][-1]["content"]
        self.assertIn("Loaded skill Dự báo dòng tiền 13 tuần (follow this method", prompt)
        self.assertIn("file_create", str(router.sent[0].get("tools")))

    def test_money_that_moved_reaches_the_cash_book(self):
        for asked in ("hôm nay chi 500k tiền điện", "vừa trả tiền mặt bằng 12 triệu", "tháng này thu chi thế nào", "I paid 2 million for rent"):
            with self.subTest(asked):
                names = {row["name"] for row in select_tools(TOOL_SPECS, asked)}
                self.assertTrue({"cash_entry_add", "cash_book_read"} <= names)

    def test_the_model_cannot_say_who_is_asking_for_the_totals(self):
        with mock.patch("uap.social_outbox.write_request", return_value={"ok": True}) as wrote:
            tools = AgentToolbelt(workspace=self.tmp.name)
            tools.chat_owner = "member:7"
            tools.call("cash_book_read", {"principal": "owner:1"})
        self.assertEqual(wrote.call_args.args[2]["principal"], "member:7")


class FakeRouter(ModelRouter):
    """Keeps what it was sent."""

    def __init__(self):
        super().__init__(api_key=None, provider="mock")
        self.sent = []

    def complete(self, *, messages, **kwargs):  # type: ignore[override]
        self.sent.append({"messages": messages, **kwargs})
        return RouterResult(content="Xong ạ.", model="fake", provider="fake", task="reason", usage={}, tool_calls=None)


if __name__ == "__main__":
    unittest.main()
