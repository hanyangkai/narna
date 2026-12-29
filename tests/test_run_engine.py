"""Runs keep tools available, continue after approval, and survive restart."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from uap.action_policy import ActionPolicy
from uap.model_router import ModelRouter
from uap.narna_agent import NarnaAgent
from uap.run_engine import resume_approval, resume_open_runs
from uap.run_store import RunStore


class _ScriptRouter(ModelRouter):
    def __init__(self, steps: list[dict], *, style: str) -> None:
        super().__init__(provider="mock")
        self.steps = list(steps)
        self.style = style
        self.tools_seen: list[bool] = []

    def complete(self, **kwargs):  # type: ignore[no-untyped-def]
        self.tools_seen.append(kwargs.get("tools") is not None)
        result = super().complete(**kwargs)
        if not self.steps:
            result.tool_calls = None
            result.content = "final result"
            return result
        step = self.steps.pop(0)
        if step.get("final"):
            result.tool_calls = None
            result.content = str(step["final"])
            return result
        call = {"tool": step["tool"], "args": step.get("args") or {}, "id": step.get("id") or step["tool"]}
        if self.style == "native":
            result.tool_calls = [call]
            result.content = ""
        else:
            result.tool_calls = None
            result.content = f"NARNA_TOOL: {call['tool']} {json.dumps(call['args'])}"
        return result


THREE = [
    {"tool": "calculator", "args": {"expression": "1+1"}, "id": "c1"},
    {"tool": "datetime_now", "args": {}, "id": "c2"},
    {"tool": "uuid", "args": {}, "id": "c3"},
    {"final": "finished three tools"},
]


class RunEngineTests(unittest.TestCase):
    def test_three_tools_complete_for_native_and_json_calls(self):
        for style in ("native", "json"):
            with self.subTest(style=style), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
                router = _ScriptRouter(THREE, style=style)
                out = NarnaAgent(workspace=Path(td), router=router).ask(
                    "Use three tools and finish.",
                    capture_skill=False,
                )
                used = [row["tool"] for row in out["toolsUsed"]]
                self.assertEqual(used, ["calculator", "datetime_now", "uuid"])
                self.assertIn("finished three tools", out["answer"])
                self.assertTrue(all(router.tools_seen[:3]))
                run = RunStore(Path(td)).get(out["runId"])
                self.assertEqual(run["status"], "done")

    def test_approval_continues_and_second_approve_runs_once(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            ActionPolicy(root).save({"requireApprovalFrom": 0, "preActionAdqaFrom": 4})
            router = _ScriptRouter(
                [
                    {"tool": "calculator", "args": {"expression": "2+2"}, "id": "need-ok"},
                    {"final": "approved work is finished"},
                ],
                style="native",
            )
            agent = NarnaAgent(workspace=root, router=router)
            held = agent.ask("Calculate after approval.", capture_skill=False)
            approval_id = held["pendingApprovals"][0]["approvalId"]
            self.assertEqual(held["toolsUsed"][0]["result"].get("needsApproval"), True)
            calls = {"n": 0}
            original = agent.tools.call

            def counted(name, args=None):
                calls["n"] += 1
                return original(name, args)

            agent.tools.call = counted  # type: ignore[method-assign]
            first = resume_approval(root, approval_id, agent=agent)
            second = resume_approval(root, approval_id, agent=agent)
            self.assertEqual(calls["n"], 1)
            self.assertIn("approved work is finished", (first.get("ask") or {}).get("answer") or "")
            self.assertFalse(second.get("continued"))
            self.assertEqual((first.get("run") or {}).get("status"), "done")

    def test_restart_continues_without_repeating_a_finished_write(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            runs = RunStore(root)
            run = runs.create(sessionId="sess_restart", goal="write once")
            self.assertTrue(runs.claim_call(run["runId"], "write-1"))
            run["status"] = "running"
            run["messages"] = [
                {"role": "system", "content": "system"},
                {"role": "user", "content": "write once"},
            ]
            run["toolTrace"] = [
                {"tool": "workspace_write", "args": {"path": "note.txt", "content": "once"}, "result": {"ok": True}}
            ]
            runs.save(run)
            router = _ScriptRouter([{"final": "continued after restart"}], style="native")
            agent = NarnaAgent(workspace=root, router=router)
            writes = {"n": 0}
            original = agent.tools.call

            def counted(name, args=None):
                if name == "workspace_write":
                    writes["n"] += 1
                return original(name, args)

            agent.tools.call = counted  # type: ignore[method-assign]
            resume_open_runs(root, agent=agent)
            self.assertEqual(writes["n"], 0)
            saved = runs.get(run["runId"])
            self.assertEqual(saved["status"], "done")
            self.assertIn("continued after restart", saved.get("answer") or "")

    def test_unknown_external_call_needs_a_person(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            root = Path(td)
            runs = RunStore(root)
            run = runs.create(goal="send")
            run["status"] = "running"
            run["inFlight"] = {"tool": "workspace_write", "callId": "send-1"}
            runs.save(run)
            resume_open_runs(root, agent=NarnaAgent(workspace=root, router=ModelRouter(provider="mock")))
            self.assertEqual(runs.get(run["runId"])["status"], "needs_human")


if __name__ == "__main__":
    unittest.main()
