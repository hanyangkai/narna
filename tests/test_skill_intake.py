"""External skill packages become NARNA instructions with honest tool limits."""

from __future__ import annotations

import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from uap.agent_skills import SkillStore, import_skill_markdown, import_skill_zip, skill_catalog
from uap.practice_skills import PRACTICE_SKILLS, ensure_practice_skills
from uap.skill_intake import adapt_skill_markdown
from uap.skill_md import markdown_to_skill


ADOBE = """---
name: adobe-create-social-variations
description: >-
  Resize a photo for social platforms.
  Use when the user asks for Instagram sizes.
allowed-tools: adobe_mandatory_init image_crop_and_resize web_search
---

# Adobe Create Social Variations

Call adobe_mandatory_init, then crop the image.
"""


class SkillIntakeTests(unittest.TestCase):
    def test_folded_description_becomes_when_to_use(self):
        parsed = markdown_to_skill(ADOBE)
        self.assertEqual(parsed["name"], "adobe-create-social-variations")
        self.assertIn("Instagram sizes", str(parsed["description"]))
        self.assertIn("image_crop_and_resize", parsed["allowedTools"])

    def test_missing_adobe_tools_are_named_and_search_is_mapped(self):
        adapted = adapt_skill_markdown(ADOBE, references=[("sizes.md", "Story is 1080 by 1920.")])
        self.assertIn("Not connected in NARNA: Adobe Creative Cloud", adapted["body"])
        self.assertIn("web_search -> web_search", adapted["body"])
        self.assertIn("Story is 1080 by 1920.", adapted["body"])
        self.assertIn("crop the image", adapted["body"])
        self.assertLessEqual(len(adapted["body"]), 20000)

    def test_plugin_zip_imports_skill_and_reference_not_the_reference_as_its_own_skill(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("plugins/adobe/skills/social/SKILL.md", ADOBE)
            archive.writestr("plugins/adobe/skills/social/references/sizes.md", "Story is 1080 by 1920.")
            archive.writestr("plugins/adobe/.codex-plugin/plugin.json", '{"name":"adobe"}')
        with tempfile.TemporaryDirectory() as tmp:
            store = SkillStore(Path(tmp))
            rows = import_skill_zip(store, buf.getvalue())
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["skillId"], "imp-adobe-create-social-variations")
            self.assertIn("Story is 1080 by 1920.", rows[0]["body"])
            again = import_skill_markdown(store, ADOBE)
            self.assertEqual(again["skillId"], rows[0]["skillId"])
            listed = store.list_skills()
            self.assertEqual(len(listed), 1)

    def test_long_imported_skill_tells_chat_to_load_the_rest(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SkillStore(Path(tmp))
            body = "pricing research " + ("detail " * 500)
            store.save(
                skill_id="imp-long-research",
                name="Long research",
                body=body,
                when_to_use="competitor pricing research",
                description="competitor pricing research",
            )
            lines, sources = skill_catalog(store, "Need competitor pricing research")
            loaded = "\n".join(lines)
            self.assertIn("Call skill_get with skillId imp-long-research", loaded)
            self.assertTrue(any(item.get("name") == "Long research" for item in sources))

    def test_practice_pack_installs_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = ensure_practice_skills(tmp)
            second = ensure_practice_skills(tmp)
            self.assertEqual(len(first), len(PRACTICE_SKILLS))
            self.assertEqual([row["skillId"] for row in first], [row["skillId"] for row in second])
            self.assertTrue(all(len(spec["body"]) < 2000 for spec in PRACTICE_SKILLS))


if __name__ == "__main__":
    unittest.main()
