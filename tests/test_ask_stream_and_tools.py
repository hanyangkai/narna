"""The person sees the answer only: no tool JSON, no doubled text, and few tool schemas per chat."""

from __future__ import annotations

import json
import tempfile
import unittest

from uap.model_router import FallbackRouter, ModelRouter, RouterResult, _add_call_part, _finished_calls, split_for_stream
from uap.narna_agent import NarnaAgent
from uap.stream_gate import StreamGate
from uap.tool_select import find_tools, select_tools


class ScriptedRouter:
    """Streams one scripted reply per round and records what it was sent."""

    provider = "gemini"

    def __init__(self, replies: list) -> None:
        self.replies = list(replies)
        self.sent: list[dict] = []

    def capabilities(self, _task: str = "reason") -> dict:
        return {"contextChars": 48000, "tools": True, "thinking": False}

    def pick_model(self, _task: str) -> str:
        return "scripted"

    def stream_complete(self, *, messages, tools=None, sink=None, **_kwargs):
        self.sent.append({"messages": messages, "tools": tools})
        reply = self.replies.pop(0)
        if isinstance(reply, dict):
            sink["toolCalls"] = [reply]
            return
        for piece in reply:
            if isinstance(piece, Exception):
                raise piece
            yield piece

    def complete(self, *, messages, **_kwargs):
        self.sent.append({"messages": messages, "tools": _kwargs.get("tools")})
        return RouterResult(content=str(self.replies.pop(0)), model="scripted", provider="gemini", task="reason", usage={})


class Screen:
    """What the web chat shows while the answer is streamed."""

    def __init__(self) -> None:
        self.text = ""
        self.seen = ""
        self.steps: list[str] = []

    def token(self, text: str) -> None:
        self.text += text
        self.seen += text

    def event(self, kind: str, data: dict) -> None:
        if kind == "reset":
            self.text = ""
        if kind == "step":
            self.steps.append(data["tool"])


class AskStreamTests(unittest.TestCase):
    def _ask(self, message: str, replies: list) -> tuple[dict, Screen, ScriptedRouter]:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            router, screen = ScriptedRouter(replies), Screen()
            out = NarnaAgent(workspace=td, router=router).ask(
                message, capture_skill=False, on_token=screen.token, on_event=screen.event
            )
            return out, screen, router

    def test_json_tool_call_runs_and_is_never_shown(self):
        call = ['Để em tính.\n``', '`json\n{"tool":"calcu', 'lator","args":{"expression":"2+3"}}\n```']
        out, screen, _router = self._ask("Tính giúp anh 2+3", [call, ["Kết quả ", "là **5**."]])
        self.assertEqual(out["answer"], "Kết quả là **5**.")
        self.assertEqual(screen.text, out["answer"])
        self.assertNotIn("tool", screen.seen)
        self.assertEqual(screen.steps, ["calculator"])
        self.assertEqual(out["toolsUsed"][0]["tool"], "calculator")

    def test_native_tool_call_streams_the_final_answer(self):
        call = {"tool": "calculator", "args": {"expression": "2+3"}, "id": "c1"}
        out, screen, router = self._ask("Tính giúp anh 2+3", [call, ["Bằng ", "5."]])
        self.assertEqual(out["answer"], "Bằng 5.")
        self.assertEqual(screen.text, "Bằng 5.")
        self.assertEqual(router.sent[1]["messages"][-1]["role"], "tool")

    def test_broken_stream_does_not_pile_text(self):
        out, screen, _router = self._ask("Chào em", [["Dạ em ", RuntimeError("cut")], "Dạ em chào anh."])
        self.assertEqual(out["answer"], "Dạ em chào anh.")
        self.assertEqual(screen.text, "Dạ em chào anh.")

    def test_line_breaks_and_code_survive(self):
        text = "Danh sách:\n\n1. Áo\n2. Quần\n\n```json\n{\"a\": 1}\n```\n"
        out, screen, _router = self._ask("Cho anh danh sách", [[text[:15], text[15:40], text[40:]]])
        self.assertEqual(screen.text, text)
        self.assertEqual("".join(split_for_stream(text)), text)
        self.assertEqual(out["answer"], text)

    def test_leftover_tool_json_is_removed_from_the_final_answer(self):
        call = {"tool": "uuid", "args": {}, "id": "c1"}
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            router = ScriptedRouter([call, 'Xong rồi.\n```json\n{"tool":"uuid","args":{}}\n```'])
            router.stream_complete = lambda **_kwargs: iter(())
            router.replies = ['```json\n{"tool":"uuid","args":{}}\n```', 'Xong rồi.\n```json\n{"tool":"uuid","args":{}}\n```']
            out = NarnaAgent(workspace=td, router=router, max_tool_rounds=0).ask("Tạo mã", capture_skill=False)
        self.assertNotIn('"tool"', out["answer"])

    def test_short_chat_is_small(self):
        _out, _screen, router = self._ask("Chào em, hôm nay làm gì được?", [["Chào anh."]])
        size = len(json.dumps(router.sent[0]["messages"], ensure_ascii=False)) + len(json.dumps(router.sent[0]["tools"]))
        self.assertLess(size, 15_000)
        self.assertLessEqual(len(router.sent[0]["tools"]), 15)

    def test_find_tools_adds_schemas_for_the_next_round(self):
        call = {"tool": "find_tools", "args": {"query": "slack"}, "id": "c1"}
        out, _screen, router = self._ask("Chào em", [call, ["Xong."]])
        first = {row["function"]["name"] for row in router.sent[0]["tools"]}
        second = {row["function"]["name"] for row in router.sent[1]["tools"]}
        self.assertNotIn("slack_send", first)
        self.assertIn("slack_send", second)
        self.assertEqual(out["answer"], "Xong.")

    def test_selection_respects_limits_and_blocks(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            specs = NarnaAgent(workspace=td, router=ModelRouter(provider="mock")).tools.specs()
        names = {row["name"] for row in select_tools(specs, "Trả lời khách trên Facebook giúp anh")}
        self.assertIn("social_reply", names)
        self.assertNotIn("social_reply", {row["name"] for row in select_tools(specs, "Trả lời khách", blocked={"social_reply"})})
        self.assertEqual([row["name"] for row in select_tools(specs, "x", allowed={"calculator"})], ["calculator"])
        self.assertEqual(find_tools(specs, "slack", allowed={"calculator"}), [])
        self.assertIn("slack_send", {row["name"] for row in select_tools(specs, "nhắn lên Slack", connected=set())})
        self.assertNotIn("gmail_send", {row["name"] for row in select_tools(specs, "gửi email", connected=set())})

    def test_gate_holds_a_split_marker(self):
        shown: list[str] = []
        gate = StreamGate(shown.append)
        for piece in ("Xin chào `", "``js", "on\n{}"):
            gate.feed(piece)
        self.assertEqual("".join(shown), "Xin chào ")
        gate.flush()
        self.assertEqual("".join(shown), "Xin chào ```json\n{}")

    def test_streamed_tool_call_fragments_are_joined(self):
        partial: dict = {}
        _add_call_part(partial, 0, {"index": 0, "id": "a", "function": {"name": "calculator", "arguments": '{"expr'}})
        _add_call_part(partial, 0, {"index": 0, "function": {"arguments": 'ession":"1+1"}'}})
        _add_call_part(partial, 0, {"id": "b", "function": {"name": "uuid", "arguments": "{}"}})
        self.assertEqual(
            _finished_calls(partial),
            [{"tool": "calculator", "args": {"expression": "1+1"}, "id": "a"}, {"tool": "uuid", "args": {}, "id": "b"}],
        )

    def test_fallback_does_not_restart_after_text_was_sent(self):
        router = FallbackRouter([ScriptedRouter([["Một ", RuntimeError("cut")]]), ScriptedRouter([["Hai"]])])
        seen: list[str] = []
        with self.assertRaises(RuntimeError):
            for piece in router.stream_complete(messages=[]):
                seen.append(piece)
        self.assertEqual(seen, ["Một "])


if __name__ == "__main__":
    unittest.main()
