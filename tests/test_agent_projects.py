"""Business projects persist a name, goal, and status."""

from __future__ import annotations

import tempfile
import unittest

from uap.agent_projects import ProjectStore
from uap.agent_skills import SkillStore


class ProjectStoreTests(unittest.TestCase):
    def test_create_list_and_update(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            store = ProjectStore(td)
            project = store.create(name="Chiến dịch tháng 1", goal="Ra mắt ưu đãi")
            self.assertEqual(project["status"], "open")
            updated = store.update(project["projectId"], status="active", session_id="sess_abc")
            self.assertEqual(updated["status"], "active")
            self.assertEqual(store.list_projects()[0]["sessionId"], "sess_abc")
            with self.assertRaises(ValueError):
                store.create(name="  ")
            with self.assertRaises(ValueError):
                store.update(project["projectId"], status="archived")

    def test_builder_skill_save(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            skill = SkillStore(td).save(
                name="Trợ lý báo cáo",
                body="Viết báo cáo tuần từ số liệu được cung cấp.",
                tags=["agent-builder"],
            )
            self.assertEqual(SkillStore(td).get(skill["skillId"])["name"], "Trợ lý báo cáo")
            self.assertTrue(SkillStore(td).delete(skill["skillId"]))
            self.assertIsNone(SkillStore(td).get(skill["skillId"]))


if __name__ == "__main__":
    unittest.main()
