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
            self.assertIn("AI Company", page.text)
            self.assertIn("Hire Growth Company", page.text)
