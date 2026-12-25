"""Finished tool evidence becomes a lesson the next similar task can read."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from uap.harness_lessons import lesson_lines, record_lesson


class HarnessLessonTests(unittest.TestCase):
    def test_failed_tool_is_stored_and_read_back_for_the_same_domain(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            recorded = record_lesson(
                workspace,
                "Check the customer inbox reply",
                {
                    "toolsUsed": [
                        {"tool": "gmail_search", "result": {"ok": False, "error": "Gmail is disconnected"}},
                    ]
                },
            )
            self.assertIsNotNone(recorded)
            self.assertEqual(recorded["domain"], "sales")
            lines = lesson_lines(workspace, "Draft a customer reply")
            self.assertTrue(any("Gmail is disconnected" in line for line in lines))
            self.assertEqual(lesson_lines(workspace, "Resize a product photo"), [])

    def test_answer_without_tool_evidence_is_not_stored(self):
        with tempfile.TemporaryDirectory() as tmp:
            recorded = record_lesson(Path(tmp), "Write a plan", {"answer": "A plan", "toolsUsed": []})
            self.assertIsNone(recorded)
            self.assertEqual(lesson_lines(Path(tmp), "Write a plan"), [])

    def test_pending_approval_lesson_keeps_the_draft_unpublished(self):
        with tempfile.TemporaryDirectory() as tmp:
            recorded = record_lesson(
                Path(tmp),
                "Post the caption",
                {"pendingApprovals": [{"approvalId": "appr_1"}], "toolsUsed": []},
            )
            self.assertIsNotNone(recorded)
            self.assertIn("unpublished", recorded["lesson"])


if __name__ == "__main__":
    unittest.main()
