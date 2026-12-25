"""Project chat uses only the selected project's goal."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from uap.agent_projects import ProjectStore
from uap.model_router import ModelRouter
from uap.narna_agent import NarnaAgent


class _CaptureRouter(ModelRouter):
    def __init__(self) -> None:
        super().__init__(provider="mock")
        self.prompts: list[str] = []

    def complete(self, **kwargs):  # type: ignore[no-untyped-def]
        messages = kwargs.get("messages") or []
        self.prompts.append("\n".join(str(item.get("content") or "") for item in messages))
        return super().complete(**kwargs)


class ProjectChatTests(unittest.TestCase):
    def test_project_prompt_has_only_that_project_goal(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            store = ProjectStore(root)
            first = store.create(name="Alpha", goal="Ship the alpha brief", instructions="Use the alpha notes")
            store.create(name="Beta", goal="Ignore the beta launch")
            store.update(first["projectId"], memory=[{"text": "Alpha owner is Mai", "source": "user"}])
            router = _CaptureRouter()
            NarnaAgent(workspace=root, router=router).ask(
                "What is the goal?",
                project_id=first["projectId"],
                capture_skill=False,
                use_tools=False,
            )
            joined = "\n".join(router.prompts)
            self.assertIn("Ship the alpha brief", joined)
            self.assertIn("Use the alpha notes", joined)
            self.assertIn("Alpha owner is Mai", joined)
            self.assertNotIn("Ignore the beta launch", joined)


if __name__ == "__main__":
    unittest.main()
