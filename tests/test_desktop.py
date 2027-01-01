"""NARNA Desktop local server tests."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from uap.desktop_server import create_app, load_config, save_config


class DesktopServerTests(unittest.TestCase):
    def test_health_and_ask_mock(self):
        try:
            from fastapi.testclient import TestClient  # noqa: F401
        except ImportError:
            self.skipTest("fastapi not installed")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            app = create_app(workspace=Path(td))
            client = TestClient(app)
            h = client.get("/v1/health")
            self.assertEqual(h.status_code, 200)
            self.assertTrue(h.json()["ok"])
            self.assertEqual(h.json()["mode"], "desktop")
            self.assertIn("version", h.json())
            page = client.get("/")
            self.assertEqual(page.status_code, 200)
            self.assertIn("NARNA Desktop", page.text)
            self.assertIn("Update", page.text)
            self.assertIn("/v1/desktop/update/apply", page.text)
            ask = client.post("/v1/agent/ask", json={"message": "Should I proceed?"})
            self.assertEqual(ask.status_code, 200)
            body = ask.json()
            self.assertTrue(body.get("answer"))
            self.assertIn("dqs", body)

    def test_agent_status_tools(self):
        try:
            from fastapi.testclient import TestClient  # noqa: F401
        except ImportError:
            self.skipTest("fastapi not installed")
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            app = create_app(workspace=Path(td))
            client = TestClient(app)
            st = client.get("/v1/agent/status")
            self.assertEqual(st.status_code, 200)
            body = st.json()
            self.assertTrue(body["ok"])
            self.assertIn("toolCount", body)
            self.assertGreater(body["toolCount"], 0)
            tools = client.get("/v1/agent/tools")
            self.assertEqual(tools.status_code, 200)
            self.assertGreater(len(tools.json()["tools"]), 0)
            skills = client.get("/v1/agent/skills")
            self.assertEqual(skills.status_code, 200)
            self.assertIn("skills", skills.json())

    def test_config_roundtrip(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            ws = Path(td)
            save_config(ws, {"provider": "openai", "apiKey": "sk-test-12345678"})
            cfg = load_config(ws)
            self.assertEqual(cfg["provider"], "openai")
            app = create_app(workspace=ws)
            client = TestClient(app)
            got = client.get("/v1/desktop/config").json()
            self.assertTrue(got["hasKey"])
            self.assertEqual(got["provider"], "openai")

    def test_jobs_and_gateway_endpoints(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            app = create_app(workspace=Path(td))
            client = TestClient(app)
            jobs = client.get("/v1/agent/jobs")
            self.assertEqual(jobs.status_code, 200)
            self.assertIn("jobs", jobs.json())
            gw = client.get("/v1/gateway/status")
            self.assertEqual(gw.status_code, 200)
            br = client.get("/v1/browser/status")
            self.assertEqual(br.status_code, 200)

    def test_sessions_and_templates(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            app = create_app(workspace=Path(td))
            client = TestClient(app)
            ask = client.post("/v1/agent/ask", json={"message": "Draft a weekly report"})
            self.assertEqual(ask.status_code, 200)
            session_id = ask.json()["sessionId"]
            listed = client.get("/v1/agent/sessions")
            self.assertEqual(listed.status_code, 200)
            self.assertTrue(any(row["sessionId"] == session_id for row in listed.json()["sessions"]))
            renamed = client.patch(f"/v1/agent/sessions/{session_id}", json={"title": "Weekly report"})
            self.assertEqual(renamed.status_code, 200)
            self.assertEqual(renamed.json()["session"]["title"], "Weekly report")
            templates = client.get("/v1/agent/templates")
            self.assertEqual(templates.status_code, 200)
            self.assertGreaterEqual(templates.json()["count"], 8)
            installed = client.post("/v1/agent/templates/operations-manager/install")
            self.assertEqual(installed.status_code, 200)
            self.assertEqual(installed.json()["skill"]["name"], "Operations Manager")
            deleted = client.delete(f"/v1/agent/sessions/{session_id}")
            self.assertEqual(deleted.status_code, 200)
            page = client.get("/")
            self.assertIn("Conversations", page.text)
            # The bar goes inside the page: above the doctype it pushed the chat buttons out of the window.
            self.assertTrue(page.text.lstrip().lower().startswith("<!doctype html>"))
            self.assertLess(page.text.index("<body>"), page.text.index("Open business workspace"))
            project = client.post("/v1/agent/projects", json={"name": "Báo cáo tuần", "goal": "Tóm tắt"})
            self.assertEqual(project.status_code, 200)
            skill = client.post(
                "/v1/agent/skills",
                json={"name": "Trợ lý báo cáo", "body": "Viết báo cáo ngắn."},
            )
            self.assertEqual(skill.status_code, 200)
            deleted = client.delete(f"/v1/agent/skills/{skill.json()['skill']['skillId']}")
            self.assertEqual(deleted.status_code, 200)
            policy = client.post("/v1/policy/evaluate", json={"permission": "memory.read"})
            self.assertEqual(policy.status_code, 200)
            self.assertIn("decision", policy.json()["decision"])
            self.assertIn("Giao việc", page.text)


class DesktopBridgeTests(unittest.TestCase):
    def test_window_handle_is_not_a_public_js_api_attribute(self):
        from uap.desktop_bridge import DesktopBridge

        with tempfile.TemporaryDirectory() as td:
            bridge = DesktopBridge(Path(td))
            self.assertFalse(hasattr(bridge, "window"))
            self.assertIsNone(bridge._window)
            self.assertEqual(bridge.pick_file(), "")


if __name__ == "__main__":
    unittest.main()
