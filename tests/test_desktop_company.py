"""Desktop AI Company APIs reuse the local workspace stores."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from uap.desktop_server import create_app


class DesktopCompanyTests(unittest.TestCase):
    def test_desktop_lists_and_deploys_growth_company(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            client = TestClient(create_app(workspace=Path(td)))
            listed = client.get("/v1/company-templates")
            self.assertEqual(listed.status_code, 200, listed.text)
            growth = next(row for row in listed.json()["templates"] if row["templateId"] == "ai-growth-company")
            self.assertTrue(growth["deployable"])

            deployed = client.post("/v1/companies", json={"templateId": "ai-growth-company", "name": "Desktop Growth"})
            self.assertEqual(deployed.status_code, 200, deployed.text)
            company = deployed.json()["company"]
            self.assertEqual(company["name"], "Desktop Growth")
            self.assertEqual(len(company["departments"]), 5)

            objective = client.post(
                f"/v1/companies/{company['companyId']}/objectives",
                json={"title": "Weekly growth report"},
            )
            self.assertEqual(objective.status_code, 200, objective.text)
            delegated = client.post(
                f"/v1/companies/{company['companyId']}/delegate",
                json={"objectiveId": objective.json()["objective"]["objectiveId"], "runWorkforce": False},
            )
            self.assertEqual(delegated.status_code, 200, delegated.text)
            self.assertEqual(len(delegated.json()["company"]["tasks"]), 5)

            page = client.get("/")
            self.assertIn("AI Companies", page.text)
            self.assertIn("Thuê Growth Company", page.text)
            self.assertIn("My Agents", page.text)
            self.assertIn("Mạng xã hội", page.text)
            self.assertIn("Ask NARNA anything...", page.text)


class DesktopUnifiedAppTests(unittest.TestCase):
    def test_desktop_helpers_and_social_use_local_apis(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            client = TestClient(create_app(workspace=Path(td)))
            templates = client.get("/v1/agent/templates")
            self.assertEqual(templates.status_code, 200, templates.text)
            self.assertGreater(templates.json()["count"], 0)

            hired = client.post("/v1/agent/templates/executive-assistant/install")
            self.assertEqual(hired.status_code, 200, hired.text)
            skill_id = hired.json()["skill"]["skillId"]
            asked = client.post("/v1/agent/ask", json={"message": "Soạn lịch họp ngắn", "skillId": skill_id})
            self.assertEqual(asked.status_code, 200, asked.text)
            self.assertTrue(asked.json().get("answer"))

            social = client.get("/v1/desktop/social")
            self.assertEqual(social.status_code, 200, social.text)
            body = social.json()
            self.assertFalse(body["linked"])
            self.assertIn("channels", body)
            self.assertEqual(body["posts"], [])

            from unittest.mock import patch

            with patch("uap.cloud_client.cloud_billing_status", return_value={"ok": True, "plan": "free"}), patch(
                "uap.cloud_client.cloud_sync_status", return_value={"ok": True}
            ):
                linked = client.put(
                    "/v1/desktop/cloud",
                    json={"cloudApiKey": "uap_live_desktop_test", "cloudApiUrl": "http://127.0.0.1:8000"},
                )
            self.assertEqual(linked.status_code, 200, linked.text)
            self.assertTrue(linked.json()["linked"])
            self.assertEqual(linked.json()["cloudApiUrl"], "http://127.0.0.1:8000")
