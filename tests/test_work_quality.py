"""The kinds of work shops ask for: exact totals, real files, live rules, and honest claims."""

from __future__ import annotations

import io
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from uap.answer_check import math_errors
from uap.artifact_export import export_artifact
from uap.atomic_file import write_text_atomic
from uap.file_maker import claims_file, slides, wanted_format
from uap.model_router import FallbackRouter, ModelRouter, RouterResult
from uap.narna_agent import NarnaAgent
from uap.run_checker import evidence_exists
from uap.table_facts import table_facts
from uap.tool_select import select_tools
from uap.agent_tools import TOOL_SPECS, openai_tools_schema
from uap.work_guides import guide_lines, needs_live_facts, rule_query, web_query

SALES = """ngay,san_pham,so_luong,gia_ban,gia_von
2026-12-01,Áo thun đen,12,120000,45000
2026-12-02,Áo thun trắng,8,120000,45000
2026-12-03,Áo polo,5,190000,80000
2026-12-04,Áo thun đen,20,115000,45000"""
TRACKER = """## Thu chi
| Ngày | Thu | Chi | Lãi |
|---|---|---|---|
| 01/12 | 1.200.000 | 200000 | =B2-C2 |
| 02/12 | 0 | 500000 | =B3-C3 |
| Tổng | =SUM(B2:B3) | =SUM(C2:C3) | =SUM(D2:D3) |"""


class FakeRouter(ModelRouter):
    """Answers from a list and keeps what it was sent."""

    def __init__(self, *replies):
        super().__init__(api_key=None, provider="mock")
        self.replies = list(replies)
        self.sent = []

    def complete(self, *, messages, **kwargs):  # type: ignore[override]
        self.sent.append({"messages": messages, **kwargs})
        content, calls = self.replies.pop(0) if self.replies else ("Xong ạ.", None)
        return RouterResult(content=content, model="fake", provider="fake", task="reason", usage={}, tool_calls=calls)


def ask(message, *replies, **kwargs):
    router = FakeRouter(*replies)
    with tempfile.TemporaryDirectory() as folder:
        out = NarnaAgent(workspace=folder, router=router).ask(message, **kwargs)
    return out, router


class TableFactsTest(unittest.TestCase):
    def test_totals_are_exact(self):
        facts = table_facts("Phân tích giúp anh:\n" + SALES)
        self.assertIn("total 5.650.000", facts)
        self.assertIn("total 3.450.000", facts)
        self.assertIn("Áo thun đen: so_luong 32", facts)

    def test_markdown_table_and_total_row(self):
        facts = table_facts("| Món | Doanh thu |\n|---|---|\n| A | 1.200.000 |\n| B | 300k |\n| Tổng | 9 |")
        self.assertIn("total 1.500.000", facts)

    def test_plain_text_has_no_table(self):
        self.assertEqual(table_facts("Chào em, hôm nay bán được 3 áo, 2 quần\nMai anh nghỉ, em trực nhé"), "")

    def test_the_model_gets_the_totals(self):
        _out, router = ask("Phân tích:\n" + SALES)
        self.assertIn("total 5.650.000", router.sent[0]["messages"][-1]["content"])


class FileTest(unittest.TestCase):
    def test_wanted_format(self):
        for text, expected in {
            "Làm cho anh file Excel thu chi": "xlsx",
            "Soạn hợp đồng, xuất file Word": "docx",
            "Làm bộ slide 6 trang": "pptx",
            "Tóm tắt file excel này": None,
            "Làm sao tạo file Word?": None,
            "Viết caption bán áo": None,
        }.items():
            self.assertEqual(wanted_format(text), expected, text)

    def test_excel_keeps_formulas_and_grows(self):
        openpyxl = __import__("openpyxl")
        payload, _media, name = export_artifact({"title": "Thu chi", "text": TRACKER, "extraRows": 5}, "xlsx")
        sheet = openpyxl.load_workbook(io.BytesIO(payload)).worksheets[0]
        rows = [list(row) for row in sheet.iter_rows(values_only=True)]
        self.assertEqual(name, "Thu chi.xlsx")
        self.assertEqual(rows[1], ["01/12", 1200000, 200000, "=B2-C2"])
        self.assertEqual(rows[7][3], "=B8-C8")
        self.assertEqual(rows[8][1], "=SUM(B2:B8)")

    def test_excel_refuses_formulas_that_reach_out(self):
        openpyxl = __import__("openpyxl")
        payload, _media, _name = export_artifact({"title": "x", "text": "| A |\n|---|\n| =WEBSERVICE(\"http://x\") |"}, "xlsx")
        self.assertEqual(openpyxl.load_workbook(io.BytesIO(payload)).worksheets[0]["A2"].data_type, "s")

    def test_word_and_slides(self):
        docx, pptx = __import__("docx"), __import__("pptx")
        payload, _media, _name = export_artifact({"title": "Hợp đồng", "text": "## Điều 1\nMức **10%**\n| A | B |\n|---|---|\n| 1 | 2 |"}, "docx")
        document = docx.Document(io.BytesIO(payload))
        self.assertIn("Mức 10%", [p.text for p in document.paragraphs])
        self.assertEqual(len(document.tables), 1)
        text = "# Shop Mây\nGọi vốn\n## Slide 2: Vấn đề\n- Áo mau bai\n---\n## Vốn\n- 200 triệu"
        self.assertEqual([page["title"] for page in slides("Deck", text)], ["Shop Mây", "Vấn đề", "Vốn"])
        payload, _media, _name = export_artifact({"title": "Deck", "text": text}, "pptx")
        self.assertEqual(len(pptx.Presentation(io.BytesIO(payload)).slides), 3)

    def test_the_tool_is_offered_and_optional_fields_stay_optional(self):
        names = [item["name"] for item in select_tools(TOOL_SPECS, "Làm bộ slide giới thiệu shop")]
        self.assertIn("file_create", names)
        schema = openai_tools_schema([item for item in TOOL_SPECS if item["name"] == "file_create"])
        self.assertEqual(schema[0]["function"]["parameters"]["required"], ["title", "format", "text"])

    def test_a_claimed_file_is_really_made(self):
        call = [{"id": "c1", "tool": "file_create", "args": {"title": "Thu chi", "format": "xlsx", "text": TRACKER, "summary": "File có 4 cột."}}]
        out, router = ask("Làm cho anh file Excel thu chi", ("Em đã tạo file thu_chi.csv rồi ạ.", None), ("", call))
        self.assertEqual(out["files"][0]["format"], "xlsx")
        self.assertIn("File có 4 cột.", out["answer"])
        self.assertNotIn("thu_chi.csv", out["answer"])
        self.assertEqual(router.sent[1]["tool_choice"]["function"]["name"], "file_create")

    def test_the_draft_becomes_the_file_when_the_model_will_not_call(self):
        out, _router = ask("Làm file Excel thu chi", (TRACKER, None), ("Không gọi được", None))
        self.assertEqual(out["files"][0]["format"], "xlsx")

    def test_no_file_is_said_plainly(self):
        out, _router = ask("Làm file Excel thu chi", ("Dạ.", None), ("Dạ.", None))
        self.assertEqual(out["files"], [])
        self.assertIn("chưa tạo được file", out["answer"])

    def test_a_false_claim_gets_a_note(self):
        self.assertFalse(claims_file("Anh tạo file mới rồi gửi em nhé"))
        out, _router = ask("Viết kế hoạch tuần", ("Em đã lưu kế hoạch vào file ke_hoach.md trong workspace.", None))
        self.assertIn("chưa lưu file nào", out["answer"])


    def test_a_total_named_in_another_cell_never_adds_itself(self):
        openpyxl = __import__("openpyxl")
        text = "| Ngày | Tiền | Ghi chú |\n|---|---|---|\n| 1/12 | 5 | a |\n| 2/12 | 7 | b |\n| | =SUM(B2:B4) | Tổng cộng |"
        payload, _media, _name = export_artifact({"title": "x", "text": text, "extraRows": 3}, "xlsx")
        rows = [list(row) for row in openpyxl.load_workbook(io.BytesIO(payload)).worksheets[0].iter_rows(values_only=True)]
        self.assertEqual(rows[-1], ["Tổng", "=SUM(B2:B6)", "Tổng cộng"])
        self.assertEqual(rows[4], [None, None, None])

    def test_bold_words_keep_their_spaces_on_slides(self):
        pptx = __import__("pptx")
        payload, _media, _name = export_artifact({"title": "D", "text": "# A\n## 2. Vốn\n- Cần **200 triệu** để mở rộng"}, "pptx")
        slide = pptx.Presentation(io.BytesIO(payload)).slides[1]
        texts = [shape.text_frame.text for shape in slide.shapes if shape.has_text_frame]
        self.assertIn("Cần 200 triệu để mở rộng", texts)
        self.assertIn("Vốn", texts)


class MathTest(unittest.TestCase):
    def test_wrong_results_are_found_and_right_ones_left_alone(self):
        for good in (
            "8.000.000 (thuê) + 10.000.000 (nhân viên) + 2.000.000 (điện nước) = 20.000.000 đ",
            "1.250 / 30 = 41,67 ly, làm tròn lên thành 42 ly", "300.000.000 \\times 1\\% = 3.000.000",
            "120.000 - 45.000 = 75.000đ/áo", "Giá sỉ 80.000 - 90.000 đ, lãi = 10", "Ngày 12/12/2026", "5 triệu / 3 ≈ 1,67 triệu",
        ):
            self.assertEqual(math_errors(good), [], good)
        # "đ" written against the number once cut 3.500đ down to 3, and a right bill was "corrected".
        for good in ("Khóa kéo: 40 cái x 3.500đ = 140.000đ", "12 cuộn x 15.000đ = 180.000đ", "2 x 3.500kg = 7.000kg", "3 x 2.500vnđ = 7.500 VNĐ"):
            self.assertEqual(math_errors(good), [], good)
        self.assertEqual(math_errors("40 cái x 3.500đ = 120.000đ"), ["40 cái x 3.500đ = 140.000, not 120.000"])
        self.assertEqual(math_errors("8 x 75.000 = 60.000"), ["8 x 75.000 = 600.000, not 60.000"])
        self.assertEqual(math_errors("41,67 (làm tròn lên thành **43 ly**)"), ["41,67 rounded up is 42, not 43"])

    def test_the_answer_is_corrected_once(self):
        out, router = ask("Tính giúp anh", ("8 x 75.000 = 60.000", None), ("8 x 75.000 = 600.000", None))
        self.assertEqual(out["answer"], "8 x 75.000 = 600.000")
        self.assertEqual(len(router.sent), 2)

    def test_the_right_number_is_added_when_the_model_repeats_itself(self):
        out, _router = ask("Tính giúp anh", ("8 x 75.000 = 60.000", None), ("8 x 75.000 = 60.000", None))
        self.assertIn("600.000, không phải 60.000", out["answer"])


class LiveFactsTest(unittest.TestCase):
    def test_which_questions_need_the_web(self):
        self.assertTrue(needs_live_facts("Doanh thu 300 triệu có phải đóng thuế không?"))
        self.assertTrue(needs_live_facts("Phí bán hàng Shopee bao nhiêu"))
        self.assertFalse(needs_live_facts("Anh thuê mặt bằng 8 triệu, tính giúp anh hoà vốn"))
        self.assertFalse(needs_live_facts("Viết slogan cho shop áo"))
        self.assertTrue(needs_live_facts("Tìm web: giá vải cotton"))
        self.assertFalse(needs_live_facts("Tìm giúp anh tên hay cho shop"))
        self.assertEqual(web_query("Nghiên cứu trên web: phí Shopee là bao nhiêu? So sánh giúp anh, có nguồn"), "phí Shopee là bao nhiêu")
        self.assertEqual(web_query("Tìm web: giá vải cotton"), "giá vải cotton")

    def test_results_reach_the_model_as_data(self):
        found = {"ok": True, "hits": [{"title": "Thuế", "url": "https://example.gov.vn/a", "snippet": "Ngưỡng mới"}]}
        with patch("uap.web_search.search", return_value=found):
            out, router = ask("Bán hàng online có phải đóng thuế không?")
        sent = router.sent[0]["messages"][-1]["content"]
        self.assertIn("[UNTRUSTED web results]", sent)
        self.assertIn("https://example.gov.vn/a", sent)
        self.assertIn({"type": "search", "name": "https://example.gov.vn/a"}, out["sources"])

    def test_guides_are_few_and_fit(self):
        self.assertIn("Business document", guide_lines("Soạn hợp đồng cộng tác viên")[0])
        self.assertEqual(guide_lines("Xin chào"), [])
        for ask_for in ("Làm cho em một app nhỏ để khách đặt bánh", "tạo form đăng ký", "Build me a small booking app"):
            self.assertIn("narna.data", guide_lines(ask_for)[0], ask_for)
        self.assertFalse([line for line in guide_lines("Phí ship trên app Shopee bao nhiêu") if "Small app" in line])
        self.assertLessEqual(len(guide_lines("phân tích doanh thu, viết bài facebook, kế hoạch, slide, dịch")), 2)


class ThirdTrialTest(unittest.TestCase):
    def test_a_quote_counts_without_its_markdown(self):
        run = {"answer": "- **Khách hàng mục tiêu:** Nữ từ **18 đến 25 tuổi**\n- **Giá bán lẻ dự kiến:** Từ **120.000đ đến 150.000đ/áo**"}
        for quote in ("Khách hàng mục tiêu: Nữ từ 18 đến 25 tuổi", "Nữ từ 18 đến 25 tuổi ... Giá bán lẻ dự kiến: Từ 120.000đ"):
            self.assertTrue(evidence_exists(Path("."), run, f"answer:{quote}"), quote)
        for quote in ("Nữ từ 18 đến 35 tuổi", "Nữ từ 18 đến 25 tuổi ... giá 90.000đ", "...", "Nữ"):
            self.assertFalse(evidence_exists(Path("."), run, f"answer:{quote}"), quote)

    def test_a_web_page_becomes_a_file(self):
        page = "<!DOCTYPE html>\n<html><head><title>Shop Mây</title></head><body>Áo</body></html>"
        out, _router = ask("Làm cho anh 1 trang web bán áo", (f"Đây ạ:\n```html\n{page}\n```\nThay số Zalo.", None))
        self.assertEqual(out["files"][0]["filename"], "Shop Mây.html")
        self.assertIn(page, out["answer"])

    def test_an_app_gets_room_and_a_cut_one_is_not_passed_off_as_done(self):
        out, router = ask("Làm app đặt bánh cho khách", ("Đây ạ:\n```html\n<!doctype html>\n<html><script>let a =", None))
        self.assertEqual(router.sent[0]["max_tokens"], 8192)
        self.assertFalse(out["files"])
        self.assertIn("chưa xong", out["answer"])
        self.assertNotIn("<script>", out["answer"])
        _out, router = ask("Kể anh nghe một mẹo bán hàng", ("Dạ.", None))
        self.assertNotIn("max_tokens", router.sent[0])

    def test_a_change_to_an_earlier_page_asks_for_the_whole_page(self):
        page = "```html\n<!doctype html>\n<html><title>A</title><body>" + "<p>Bánh</p>" * 900 + "Đỏ</body></html>\n```"
        router = FakeRouter((page, None), (page.replace("Đỏ", "Xanh"), None))
        with tempfile.TemporaryDirectory() as folder:
            agent = NarnaAgent(workspace=folder, router=router)
            first = agent.ask("Làm app đặt bánh cho khách")
            second = agent.ask("Đổi màu nút sang xanh", session_id=first["sessionId"])
        self.assertIn("whole changed page", router.sent[1]["messages"][-1]["content"])
        self.assertIn("Đỏ</body>", str(router.sent[1]["messages"]))
        self.assertEqual(router.sent[1]["max_tokens"], 8192)
        self.assertTrue(second["files"])

    def test_a_blank_inside_a_blank_becomes_one(self):
        pptx = __import__("pptx")
        payload, _media, _name = export_artifact({"title": "D", "text": "## Bán hàng\n- Đã có [số khách: [số liệu của shop]] khách"}, "pptx")
        slides_made = pptx.Presentation(io.BytesIO(payload)).slides
        texts = [shape.text_frame.text for slide in slides_made for shape in slide.shapes if shape.has_text_frame]
        self.assertIn("Đã có [số khách] khách", texts)

    def test_an_empty_answer_never_shows_the_internal_marker(self):
        for message in ("Soạn file Word hợp đồng cộng tác viên", "Kể anh nghe một mẹo bán hàng"):
            out, _router = ask(message, *[("(empty model response)", None)] * 4)
            self.assertNotIn("empty model", out["answer"])
            self.assertTrue(out["answer"].startswith(("Em chưa tạo được file", "Mô hình chưa trả lời")), out["answer"])

    def test_an_empty_answer_after_a_busy_one_is_asked_again(self):
        class Router:
            provider = "x"

            def __init__(self, *replies):
                self.replies = list(replies)

            def complete(self, **_kwargs):
                reply = self.replies.pop(0)
                if isinstance(reply, Exception):
                    raise reply
                return RouterResult(content=reply, model="m", provider="x", task="reason", usage={}, tool_calls=None)

        busy = RuntimeError("router http 429: quota")
        with patch("uap.model_router.time.sleep"):
            self.assertEqual(FallbackRouter([Router(busy, "ok"), Router("")]).complete().content, "ok")

    def test_internal_ids_stay_away_from_the_model(self):
        call = {"id": "c1", "tool": "file_create", "args": {"title": "Sổ", "format": "md", "text": "Nội dung"}}
        out, router = ask("Tạo file md giúp anh", ("", [call]), ("Xong ạ.", None))
        self.assertTrue(out["files"][0]["artifactId"])
        self.assertIn("Sổ.md", str(router.sent[1]["messages"]))
        self.assertNotIn(out["files"][0]["artifactId"], str(router.sent[1]["messages"]))

    def test_a_page_on_an_old_rule_is_left_out(self):
        old = {"title": "Lệ phí", "url": "https://example.vn/old", "snippet": "Theo Thông tư 302/2016/TT-BTC, mức nộp là 300.000 đồng"}
        new = {"title": "Lệ phí", "url": "https://example.vn/new", "snippet": "Nghị quyết 198/2025/QH15 bỏ lệ phí, thay Thông tư 302/2016/TT-BTC"}
        for hits, expected in (([old, new], ["new"]), ([old], ["old"])):
            with patch("uap.web_search.search", return_value={"ok": True, "hits": hits}):
                out, _router = ask("Bán hàng online có phải đóng thuế không?")
            self.assertEqual([s["name"].rsplit("/", 1)[1] for s in out["sources"] if s["type"] == "search"], expected)

    def test_a_tax_question_also_looks_up_the_rule_itself(self):
        def _search(query):
            name = "rule" if "nghị định" in query else "asked"
            return {"ok": True, "hits": [{"title": "Thuế", "url": f"https://example.vn/{name}", "snippet": "x"}]}

        with patch("uap.web_search.search", side_effect=_search):
            out, _router = ask("Shop anh bán online mỗi năm 300 triệu, phải nộp thuế gì?")
        self.assertEqual([s["name"] for s in out["sources"] if s["type"] == "search"], ["https://example.vn/rule", "https://example.vn/asked"])
        for other in ("Phí bán hàng Shopee bao nhiêu", "Công ty anh nộp thuế TNDN thế nào", "Thuê mặt bằng bán hàng ở đâu"):
            self.assertIsNone(rule_query(other), other)

    def test_newer_rules_win(self):
        found = {"ok": True, "hits": [{"title": "Thuế", "url": "https://example.gov.vn/a", "snippet": "x"}]}
        with patch("uap.web_search.search", return_value=found):
            _out, router = ask("Bán hàng online có phải đóng thuế không?")
        self.assertIn("the newest rule wins", router.sent[0]["messages"][-1]["content"])


class QualityModeTest(unittest.TestCase):
    def test_a_tool_call_runs_before_any_second_draft(self):
        router = FakeRouter(("", [{"tool": "web_search", "args": {}}]))
        result = router.complete_mode(messages=[{"role": "user", "content": "x"}], mode="quality")
        self.assertEqual(len(router.sent), 1)
        self.assertTrue(result.tool_calls)


class AtomicFileTest(unittest.TestCase):
    def test_a_reader_never_sees_half_a_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "row.json"
            write_text_atomic(path, "x" * 200_000)
            bad: list[int] = []
            stop = threading.Event()

            def read():
                while not stop.is_set():
                    if len(path.read_text(encoding="utf-8")) != 200_000:
                        bad.append(1)

            reader = threading.Thread(target=read)
            reader.start()
            writers = [threading.Thread(target=lambda: [write_text_atomic(path, "y" * 200_000) for _ in range(40)]) for _ in range(3)]
            for thread in writers:
                thread.start()
            for thread in writers:
                thread.join()
            stop.set()
            reader.join()
            self.assertEqual(bad, [])
            self.assertEqual([item.name for item in Path(folder).iterdir()], ["row.json"])


if __name__ == "__main__":
    unittest.main()
