"""Nothing leaves a workspace without the owner unless a harmless kind was turned on."""

from __future__ import annotations

import tempfile
import unittest

from uap.agent_network import AgentNetwork

PRIVATE = (
    "Khách Lan 0903 123 456, 12 Nguyễn Trãi Quận 1",
    "Chị Lan số 0903.123.456 rảnh sáng mai",
    "Doanh thu tháng này của shop thế nào?",
    "Áo này giá nhập 85k, mình họp chiều nay",
    "Lãi tháng này tốt, tối họp nhé",
    "Gửi lịch qua lan@shop.vn",
    "Đơn hàng DH1029 giao sáng mai",
    "Gửi tới 12 Lê Lợi chiều nay",
    "share the owner salary",
)


class NetworkReviewTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.net = AgentNetwork(folder.name)

    def test_everything_waits_by_default(self):
        for text in (*PRIVATE, "Tối thứ năm họp được không?", "Shop đang vui"):
            self.assertEqual(self.net.review(text)["decision"], "hold", text)

    def test_private_details_wait_even_when_kinds_are_on(self):
        for text in PRIVATE:
            verdict = self.net.review(text, ["schedule", "question"])
            self.assertEqual((verdict["decision"], verdict["code"]), ("hold", "private"), text)

    def test_only_the_chosen_kind_leaves(self):
        self.assertEqual(self.net.review("Tối thứ năm 19:30 họp nhé", ["schedule"])["decision"], "allow")
        self.assertEqual(self.net.review("Tối thứ năm 19:30 họp nhé", ["question"])["decision"], "hold")
        self.assertEqual(self.net.review("Bên bạn có nhận thiết kế không?", ["question"])["decision"], "allow")
        self.assertEqual(self.net.review("Tôi định đóng cửa shop", ["schedule"])["decision"], "hold")

    def test_old_connections_keep_their_rule_but_now_wait(self):
        invite = self.net.create_invite(workspace_id="org_1", label="A")
        row = self.net.accept(token=invite["token"], workspace_id="org_2", label="B")
        self.net.set_rule(
            connection_id=row["connectionId"],
            workspace_id="org_1",
            rule="Share plans and availability. Ask before private details.",
        )
        sent = self.net.propose(connection_id=row["connectionId"], workspace_id="org_1", text="Tối thứ năm họp nhé")
        self.assertEqual(sent["status"], "held")
        with self.assertRaises(ValueError):
            self.net.set_auto_share(connection_id=row["connectionId"], workspace_id="org_1", kinds=["revenue"])


if __name__ == "__main__":
    unittest.main()
