"""Posts are read one by one, praise the owner did not give is found, and a calendar only holds written posts."""

from __future__ import annotations

import unittest

from uap.company_drafts import drafts_problem, plain_math, read_drafts, schedule_problem, unsupported_claims
from uap.run_checker import check_run

POSTS = """Dạ em gửi anh/chị các bài.

### Bài 1 | Facebook | Áo thun cotton
> **Tìm áo mặc hằng ngày?**
> Áo thun cotton 2 chiều, size S đến XL, giá 150.000đ.

---

**Bài 2 | Video ngắn | Tai nghe X1**
0-3 giây: cầm hộp lên.

[chủ điền trải nghiệm thật]

*Em xin phép dừng lại để chờ anh/chị duyệt.*
"""


class CompanyDraftsTest(unittest.TestCase):
    def test_posts_are_ready_to_paste(self) -> None:
        first, second = read_drafts(POSTS)
        self.assertEqual((first["number"], first["channel"], first["product"]), (1, "facebook", "Áo thun cotton"))
        self.assertEqual(first["text"], "Tìm áo mặc hằng ngày?\nÁo thun cotton 2 chiều, size S đến XL, giá 150.000đ.")
        self.assertEqual((second["channel"], second["product"]), ("tiktok", "Tai nghe X1"))
        self.assertEqual(second["text"], "0-3 giây: cầm hộp lên.\n\n[chủ điền trải nghiệm thật]")
        self.assertIsNone(drafts_problem(POSTS))
        self.assertIn("could not be read", drafts_problem("Một bài không có tiêu đề."))
        self.assertIn("same number", drafts_problem(POSTS.replace("Bài 2", "Bài 1")))

    def test_praise_the_owner_did_not_give(self) -> None:
        facts = "Áo thun cotton: đặc điểm chủ ghi: Cotton 2 chiều, co giãn. Bình giữ nhiệt 500ml: chủ chưa ghi đặc điểm"
        text = "Áo co giãn, thấm hút mồ hôi tốt, mặc bền. Bên em có bình giữ nhiệt 500ml, giữ nhiệt nhiều giờ. Giảm 20% hôm nay."
        self.assertEqual(unsupported_claims(text, facts), ["thấm hút", "mặc bền", "giữ nhiệt nhiều giờ", "giảm 20%"])
        self.assertEqual(unsupported_claims("Bên em còn đủ size. [chủ điền, ví dụ: chống ồn]", facts), [])
        self.assertEqual(unsupported_claims("Dạ shop chưa có thông tin về chống nước ạ.", facts), [])
        checked = check_run(".", {"goal": "Bán áo", "facts": facts, "answer": text}, criteria=["Có bài"], must_score=True)
        self.assertFalse(checked["passed"])
        self.assertIn("thấm hút; mặc bền", checked["reason"])

    def test_buyers_do_not_see_commission_and_the_opening_is_written(self) -> None:
        head = "### Bài 1 | Facebook | Tai nghe X1\n"
        self.assertIn("in Bài 1", drafts_problem(head + "Tai nghe X1 giá 250.000đ, hoa hồng 10% khoảng 25.000đ một đơn."))
        self.assertIn("opening line", drafts_problem(head + "[chủ điền câu móc]\nTai nghe X1 giá 250.000đ."))
        self.assertIsNone(drafts_problem(head + "Cần tai nghe đi làm?\nMình nhận hoa hồng khi bạn mua qua link."))
        self.assertEqual(
            unsupported_claims("Kết nối bluetooth nhanh chóng. Đeo vào tai rất thoải mái.", "Tai nghe bluetooth X1"),
            ["kết nối bluetooth nhanh", "đeo vào tai rất thoải mái"],
        )

    def test_calendar_only_holds_written_posts(self) -> None:
        drafts = read_drafts(POSTS)
        self.assertIsNone(schedule_problem("Lịch đăng bài 7 ngày\n| Ngày 1 | Bài 1 |\n| Ngày 3 | Bài số 2 |", drafts))
        self.assertIn("(Bài 3)", schedule_problem("Ngày 1: Bài 1. Ngày 2: Bài 3.", drafts))
        self.assertIn("not written", schedule_problem("Ngày 1: đăng bài đánh giá pin.", drafts))

    def test_formulas_become_plain_text(self) -> None:
        self.assertEqual(plain_math("Lãi: $40 \\times 70.000\\text{đ} = 2.800.000\\text{đ}$."), "Lãi: 40 × 70.000đ = 2.800.000đ.")
        self.assertEqual(plain_math("Giá $5 và $6"), "Giá $5 và $6")


if __name__ == "__main__":
    unittest.main()
