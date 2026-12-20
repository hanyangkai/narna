"""Desktop next-gen workspace routes."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from uap.desktop_server import create_app


class DesktopOsTests(unittest.TestCase):
    def test_desktop_tasks_approvals_and_marketplace(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            client = TestClient(create_app(workspace=Path(td)))
            created = client.post("/v1/agent/tasks", json={"title": "Việc desktop"})
            self.assertEqual(created.status_code, 200, created.text)
            listed = client.get("/v1/agent/tasks")
            self.assertEqual(listed.json()["count"], 1)
            market = client.get("/v1/agent/marketplace")
            self.assertEqual(market.status_code, 200)
            self.assertTrue(any(row["id"] == "mcp" and row["ready"] for row in market.json()["ready"]))
            ask = client.post("/v1/agent/ask", json={"message": "tạo việc Từ Ask"})
            self.assertEqual(ask.status_code, 200, ask.text)
            self.assertIn("Từ Ask", ask.json()["answer"])
            page = client.get("/")
            self.assertIn("Hộp duyệt", page.text)
            self.assertIn("Tạo việc", page.text)
            self.assertIn("Giao cho đội ngũ", page.text)
            members = client.get("/v1/agent/members")
            self.assertEqual(members.status_code, 200, members.text)
            self.assertEqual(members.json()["actor"]["role"], "owner")
            costs = client.get("/v1/agent/costs")
            self.assertEqual(costs.status_code, 200, costs.text)
            self.assertGreaterEqual(costs.json()["count"], 1)


if __name__ == "__main__":
    unittest.main()
