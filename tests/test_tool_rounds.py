"""A tool round stays with the model that asked for the tool, and the answer tells the truth about the cash book."""

from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from tempfile import TemporaryDirectory
from unittest import mock

from uap.model_router import FallbackRouter, ModelRouter, RouterResult, _messages_for, tool_call_message
from uap.narna_agent import NarnaAgent
from uap.reliability import provider_breaker
from uap.agent_tools import TOOL_SPECS
from uap.tool_select import claims_cash_entry, has_money, nearest_year, said_day, select_tools

SIGNED = {"google": {"thought_signature": "sig-1"}}


class _Gemini(BaseHTTPRequestHandler):
    """Asks for one tool, then refuses the next request unless its signature came back."""

    def do_POST(self):  # noqa: N802
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        turns = [m for m in asked["messages"] if m.get("tool_calls")]
        call = {"index": 0, "id": "c1", "type": "function", "extra_content": SIGNED, "function": {"name": "calculator", "arguments": '{"expression": "6*7"}'}}
        status, message = 200, {"content": None, "tool_calls": [call]}
        if turns:
            status = 200 if turns[-1]["tool_calls"][0].get("extra_content") == SIGNED else 400
            message = {"content": "Bằng 42."}
        self.send_response(status)
        self.end_headers()
        body = json.dumps({"model": "gemini-x", "choices": [{"delta" if asked.get("stream") else "message": message}]})
        self.wfile.write((f"data: {body}\n\n" if asked.get("stream") else body).encode())

    def log_message(self, *_args):
        pass


class ToolRoundTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def test_the_answer_after_a_tool_comes_from_the_same_model(self):
        provider_breaker().success("gemini")
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Gemini)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        second = mock.Mock(provider="openrouter", models={})
        second.capabilities.return_value = {"tools": True, "contextChars": 24000}
        first = ModelRouter(provider="gemini", api_key="k", base_url=f"http://127.0.0.1:{server.server_port}")
        for on_token in (None, lambda _t: None):
            with self.subTest(stream=bool(on_token)):
                out = NarnaAgent(workspace=self.folder, router=FallbackRouter([first, second])).ask("tính 6*7 giúp anh", on_token=on_token)
                self.assertIn("42", out["answer"])
                self.assertEqual({"gemini-x"}, set(out["modelsUsed"]))
        second.complete.assert_not_called()
        second.stream_complete.assert_not_called()

    def test_signatures_go_only_to_the_provider_that_made_them(self):
        turn = tool_call_message(None, [{"tool": "a", "args": {}, "id": "1", "extra": SIGNED}, {"tool": "b", "args": {}, "id": "2"}])
        self.assertNotIn("extra_content", json.dumps(_messages_for("openrouter", [turn])))
        self.assertEqual(SIGNED, _messages_for("gemini", [turn])[0]["tool_calls"][0]["extra_content"])
        other = tool_call_message(None, [{"tool": "a", "args": {}, "id": "1"}])
        self.assertIn("skip_thought_signature_validator", json.dumps(_messages_for("gemini", [other])))

    def ask(self, message, *replies):
        router = ModelRouter(api_key=None, provider="mock")
        answers = [RouterResult(content=text, model="m", provider="mock", task="reason", usage={}, tool_calls=calls) for text, calls in replies]
        saved = {"ok": True, "saved": {"kind": "out", "amount": "1.000.000đ", "category": "Chủ rút dùng riêng", "date": "2026-12-29", "note": ""}}
        with mock.patch.object(router, "complete", side_effect=answers), mock.patch("uap.social_outbox.write_request", return_value=saved) as wrote:
            return NarnaAgent(workspace=self.folder, router=router).ask(message)["answer"], wrote

    def test_an_entry_that_was_only_claimed_is_written_or_taken_back(self):
        lie = "Dạ, em đã ghi nhận khoản rút 1 triệu đồng tiêu riêng ngày hôm qua vào sổ của mình rồi ạ."
        call = [{"tool": "cash_entry_add", "args": {"kind": "out", "amount": 1000000, "category": "owner_out"}, "id": "1"}]
        answer, wrote = self.ask("hôm qua anh rút 1 triệu tiêu riêng", (lie, None), ("", call))
        self.assertEqual(1, wrote.call_count)
        self.assertIn("Chi 1.000.000đ, Chủ rút dùng riêng, ngày 29/12/2026", answer)
        answer, wrote = self.ask("hôm qua anh rút 1 triệu tiêu riêng", (lie, None), ("Dạ rồi ạ.", None))
        wrote.assert_not_called()
        self.assertIn("chưa ghi được", answer)
        answer, wrote = self.ask("khoản rút 1 triệu hôm qua ghi chưa em?", (lie, None))
        wrote.assert_not_called()
        self.assertIn("chưa mở sổ", answer)

    def test_noted_without_naming_the_book_is_written_too(self):
        """Seen live on 2026-12-31: this answer came twice and the book stayed empty."""
        said = "Hôm nay thu 4.500.000 tiền bán áo cho lớp 12A, chi 1.200.000 mua vải"
        lie = "Dạ, em đã ghi nhận giao dịch hôm nay của anh/chị:\n\n- **Doanh thu bán áo:** 4.500.000đ\n- **Chi phí mua vải:** 1.200.000đ"
        calls = [{"tool": "cash_entry_add", "args": {"kind": kind, "amount": amount, "category": category}, "id": str(amount)} for kind, amount, category in (("in", 4500000, "sales"), ("out", 1200000, "goods"))]
        answer, wrote = self.ask(said, (lie, None), ("", calls))
        self.assertEqual(2, wrote.call_count)
        self.assertIn("đã ghi vào sổ thu chi", answer)
        answer, wrote = self.ask(said, (lie, None), ("OK", None))
        wrote.assert_not_called()
        self.assertIn("chưa có khoản nào được ghi vào sổ", answer)
        # A price is not money that moved: the answer stays as it is and nothing is asked again.
        answer, wrote = self.ask("nhớ giúp anh giá áo thun là 150k một cái", ("Em đã ghi nhận giá áo thun 150.000đ.", None))
        wrote.assert_not_called()
        self.assertNotIn("Lưu ý", answer)

    def test_an_entry_that_the_tool_refused_is_not_called_saved(self):
        call = [{"tool": "cash_entry_add", "args": {"kind": "out", "amount": 500000, "category": "x"}, "id": "1"}]
        router = ModelRouter(api_key=None, provider="mock")
        replies = [RouterResult(content=text, model="m", provider="mock", task="reason", usage={}, tool_calls=calls) for text, calls in (("", call), ("Đã ghi 500.000đ vào sổ thu chi.", None), ("", call))]
        with mock.patch.object(router, "complete", side_effect=replies), mock.patch("uap.social_outbox.write_request", return_value={"ok": False, "error": "no"}):
            answer = NarnaAgent(workspace=self.folder, router=router).ask("chi 500k tiền điện")["answer"]
        self.assertIn("chưa ghi được", answer)

    def test_asking_what_came_in_offers_the_book(self):
        for asked in ("Tháng này xưởng thu bao nhiêu, chi bao nhiêu, còn lại bao nhiêu?", "tháng này lãi bao nhiêu"):
            self.assertIn("cash_book_read", {row["name"] for row in select_tools(TOOL_SPECS, asked)}, asked)

    def test_a_day_that_the_model_left_out_is_not_today(self):
        call = [{"tool": "cash_entry_add", "args": {"kind": "out", "amount": 1000000, "category": "owner_out"}, "id": "1"}]
        with mock.patch("uap.narna_agent._today", return_value="2026-12-31 (Thursday)"):
            _answer, wrote = self.ask("hôm qua anh rút 1 triệu tiêu riêng", ("", call), ("Đã ghi.", None))
        self.assertEqual("2026-12-30", wrote.call_args.args[2]["date"])
        for asked, day in (("hôm kia thu 900k", "2026-12-30"), ("tối qua đổ xăng 100k", "2026-12-31"), ("chi 500k tiền điện", ""),
                           ("hôm qua chi 300k, hôm nay thu 2 triệu", ""), ("hôm qua 1 triệu, hôm kia 2 triệu", "")):
            self.assertEqual(day, said_day(asked, "2027-01-01"), asked)

    def test_a_day_without_a_year_is_the_nearest_one(self):
        """On 31/12 the model kept "hạn 05/01" as January of the year that was ending."""
        for asked, today, given, kept in (
            ("Thêm việc: anh Tuấn sửa máy số 4, hạn 05/01", "2026-12-31", '{"viec":"sửa máy","han":"2026-01-05"}', '{"viec":"sửa máy","han":"2027-01-05"}'),
            ("chị Ngọc kiểm kho ngày 9 tháng 1", "2026-12-31", "2026-01-09", "2027-01-09"),
            ("hôm 28/12 chi 200k", "2027-01-02", "2027-12-28", "2026-12-28"),
            ("hạn 05/01/2026", "2026-12-31", "2026-01-05", "2026-01-05"),
            ("hạn 05/01", "2026-12-31", "2026-02-07", "2026-02-07"),
            ("hạn 29/02", "2026-12-31", "2028-02-29", "2028-02-29"),
            ("tỉ lệ 1/2", "2026-12-31", "2026-06-06", "2026-06-06"),
        ):
            self.assertEqual(kept, nearest_year(asked, today, given), asked)
        self.assertEqual([{"han": "2027-01-05"}], nearest_year("hạn 5/1", "2026-12-31", [{"han": "2026-01-05"}]))

    def test_which_words_count(self):
        for yes in ("rút 1 triệu", "đổ xăng 100k", "thu 2 triệu 3", "chi 500.000", "mua 1tr2 cà phê", "thu 4.500.000 tiền bán áo", "chi 1.200.000 mua vải", "thu 4500000", "thu 1.234.567"):
            self.assertTrue(has_money(yes), yes)
        for no in ("tháng 12 bán sao", "tuyển 2 bạn", "ngày 30/12/2026", "gọi 0901234567", "gọi 0901234000", "gọi 0901.234.000"):
            self.assertFalse(has_money(no), no)
        for yes in ("Đã ghi 500.000đ vào sổ thu chi.", "Em vừa lưu khoản chi 1 triệu."):
            self.assertTrue(claims_cash_entry(yes), yes)
        for no in ("Em chưa ghi vào sổ.", "Em đã lưu số điện thoại.", "Anh nên ghi vào sổ mỗi ngày."):
            self.assertFalse(claims_cash_entry(no), no)


if __name__ == "__main__":
    unittest.main()
