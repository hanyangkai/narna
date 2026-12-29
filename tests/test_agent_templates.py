"""Agent role templates install as real skills."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from uap.agent_skills import SkillStore
from uap.agent_templates import ensure_all_templates, install_template, list_templates


class AgentTemplateTests(unittest.TestCase):
    def test_catalog_and_idempotent_install(self):
        templates = list_templates()
        self.assertGreaterEqual(len(templates), 8)
        ids = {row["templateId"] for row in templates}
        self.assertIn("research-analyst", ids)
        self.assertIn("financial-analyst", ids)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            first = install_template(td, "research-analyst")
            second = install_template(td, "research-analyst")
            self.assertTrue(first["created"])
            self.assertFalse(second["created"])
            self.assertEqual(first["skill"]["skillId"], second["skill"]["skillId"])
            skills = SkillStore(td).list_skills()
            self.assertEqual(len(skills), 1)
            self.assertIn("agent-template", skills[0]["tags"])
            body = SkillStore(td).get(first["skill"]["skillId"])
            self.assertIn("Do not invent facts", body["body"])

    def test_ensure_all_templates_installs_catalog(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            first = ensure_all_templates(td)
            second = ensure_all_templates(td)
            catalog = list_templates()
            self.assertEqual(len(first), len(catalog))
            self.assertTrue(all(row["created"] for row in first))
            self.assertTrue(all(not row["created"] for row in second))
            tags = {
                tag
                for skill in SkillStore(td).list_skills()
                for tag in (skill.get("tags") or [])
            }
            for template in catalog:
                self.assertIn(f"template:{template['templateId']}", tags)

    def test_unknown_template(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            with self.assertRaises(KeyError):
                install_template(Path(td), "not-a-template")


if __name__ == "__main__":
    unittest.main()
