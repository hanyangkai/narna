"""When the assistant makes a page inside NARNA, an app for visitors, or neither."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from uap.narna_agent import NarnaAgent, without_inner_names
from uap.work_guides import CHANGE_PAGE, guide_lines, open_page_lines


def kinds(message: str) -> list[str]:
    return [line[2:].split(":")[0] for line in guide_lines(message)]


class SpaceGuideTests(unittest.TestCase):
    def test_a_place_for_the_person_is_a_page_inside_narna(self):
        for message in ("Tạo cho anh một văn phòng riêng", "Làm app quản lý kho hàng", "Dựng trang theo dõi công việc cho team", "tạo sổ thu chi", "Tạo trang danh sách việc cần làm của xưởng, có người làm và hạn", "tạo trang chấm công cho thợ", "Create a workspace for my agency",
                        "làm công cụ theo dõi công nợ", "Build me an app to manage customers"):
            found = kinds(message)
            self.assertIn("Page inside NARNA", found, message)
            self.assertNotIn("Small app for other people to open by a link", found, message)

    def test_an_app_for_visitors_is_still_an_app(self):
        self.assertEqual(kinds("Làm app đặt bánh cho khách")[0], "Small app for other people to open by a link")

    def test_other_office_words_are_not_a_page(self):
        for message in ("Viết hợp đồng thuê văn phòng", "Viết bài bán văn phòng phẩm", "Theo dõi đối thủ giúp anh", "Công việc hôm nay có gì?", "Viết hợp đồng 2 trang", "Làm trang bán hàng cho khách"):
            self.assertNotIn("Page inside NARNA", kinds(message), message)

    def test_an_answer_does_not_show_tool_names_or_ids(self):
        said = "Tháng này (theo dữ liệu từ cash_book_read):\nĐã tạo việc: cắt vải (task_b4b9d9241cd64e35b29a6c08bbbbb6d7).\n```\nf(cash_book_read)\n```\n(thợ may)"
        self.assertEqual(without_inner_names(said), "Tháng này:\nĐã tạo việc: cắt vải.\n```\nf(cash_book_read)\n```\n(thợ may)")

    def test_the_open_page_always_brings_its_guide_once(self):
        lines = open_page_lines(guide_lines("Làm app quản lý kho"))
        self.assertEqual(sum("Page inside NARNA" in line for line in lines), 1)
        self.assertEqual(lines[-1], CHANGE_PAGE)

    def test_a_question_that_is_too_long_is_cut_and_still_answered(self):
        """The cut used the same name as the answer length, and the call to the model then failed."""
        seen = []

        class Router:
            provider = model = "fake"

            def capabilities(self, _task):
                return {"contextChars": 9000, "tools": True}

            def complete(self, **kwargs):
                seen.append(kwargs)
                return SimpleNamespace(content="Dạ xong.", model="fake", provider="fake", tool_calls=None, usage={}, latency_ms=1, raw={})

        with TemporaryDirectory() as folder:
            out = NarnaAgent(workspace=Path(folder), router=Router()).ask("Tóm tắt giúp anh", files=[{"name": "a.txt", "text": "chữ " * 4000}])
        self.assertIn("Dạ xong.", out["answer"])
        self.assertTrue(seen[0]["messages"][-1]["content"].endswith("Tóm tắt giúp anh"))


if __name__ == "__main__":
    unittest.main()
