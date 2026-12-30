"""How long a person waits when the free model is out of turns or a provider hangs."""

from __future__ import annotations

import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from tempfile import TemporaryDirectory
from unittest import mock

from uap.model_router import FallbackRouter, ModelRouter, RouterResult
from uap.narna_agent import NarnaAgent
from uap.reliability import provider_breaker

MINUTE = '[{"error":{"code":429,"message":"You exceeded your current quota. ' + "x" * 600 + ' Please retry in 11.76s."}}]'
DAY = '{"error":{"message":"Please retry in 9s.","details":[{"quotaId":"GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}}'
OK = json.dumps({"choices": [{"message": {"content": "xong"}}]})


class _Provider(BaseHTTPRequestHandler):
    """Answers from a list. "drip" sends signs of life and never an answer."""

    def do_POST(self):  # noqa: N802
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        status, body = self.server.replies.pop(0)
        self.send_response(status)
        self.end_headers()
        if body == "drip":
            try:
                for _ in range(100):
                    self.wfile.write(b": working\n" if asked.get("stream") else b" ")
                    self.wfile.flush()
                    time.sleep(0.05)
            except OSError:
                return
        self.wfile.write(f"data: {json.dumps({'choices': [{'delta': {'content': 'xong'}}]})}\n\n".encode() if asked.get("stream") and status == 200 else body.encode())

    def log_message(self, *_args):
        pass


class SlowModelTest(unittest.TestCase):
    def setUp(self):
        provider_breaker().success("gemini")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Provider)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def first(self, *replies):
        self.server.replies = list(replies)
        return ModelRouter(provider="gemini", api_key="k", base_url=f"http://127.0.0.1:{self.server.server_port}")

    def ask(self, router, stream):
        if stream:
            return "".join(router.stream_complete(messages=[{"role": "user", "content": "x"}]))
        return router.complete(messages=[{"role": "user", "content": "x"}]).content

    def second(self):
        router = mock.Mock(provider="openrouter")
        router.complete.side_effect = lambda **_k: RouterResult(content="dự phòng", model="m", provider="openrouter", task="reason", usage={})
        router.stream_complete.side_effect = lambda **_k: iter(["dự phòng"])
        return router

    def test_a_full_minute_waits_for_the_first_model(self):
        for stream in (False, True):
            with self.subTest(stream=stream), mock.patch("uap.model_router.time.sleep") as sleep:
                self.assertEqual(self.ask(FallbackRouter([self.first((429, MINUTE), (200, OK)), self.second()]), stream), "xong")
                self.assertEqual(sleep.call_count, 1)
                self.assertTrue(11.76 < sleep.call_args[0][0] < 13.5)

    def test_a_long_wait_or_a_full_day_goes_to_the_second_at_once(self):
        for body in (DAY, MINUTE.replace("11.76s", "48.2s")):
            for stream in (False, True):
                with self.subTest(body=body[-60:], stream=stream), mock.patch("uap.model_router.time.sleep") as sleep:
                    self.assertEqual(self.ask(FallbackRouter([self.first((429, body)), self.second()]), stream), "dự phòng")
                    sleep.assert_not_called()

    def test_waiting_happens_once(self):
        with mock.patch("uap.model_router.time.sleep") as sleep:
            self.assertEqual(self.ask(FallbackRouter([self.first((429, MINUTE), (429, MINUTE)), self.second()]), False), "dự phòng")
            self.assertEqual(sleep.call_count, 1)

    def test_a_full_minute_does_not_close_the_provider(self):
        router = self.first(*[(429, MINUTE)] * 6, (200, OK))
        for _ in range(6):
            with self.assertRaises(RuntimeError):
                self.ask(router, False)
        self.assertEqual(self.ask(router, False), "xong")

    def test_signs_of_life_without_an_answer_end(self):
        for stream in (False, True):
            with self.subTest(stream=stream):
                router = self.first((200, "drip"))
                router.answer_within = 0.3
                started = time.monotonic()
                self.assertEqual(self.ask(FallbackRouter([router, self.second()]), stream), "dự phòng")
                self.assertLess(time.monotonic() - started, 2)

    def test_no_new_round_after_a_long_wait(self):
        broken = mock.Mock(provider="gemini")
        broken.complete.side_effect = TimeoutError("timed out")
        router = FallbackRouter([broken])
        router.GIVE_UP_AFTER = -1
        with self.assertRaises(TimeoutError):
            router.complete()
        self.assertEqual(broken.complete.call_count, 1)

    def test_a_chat_does_not_try_every_model_twice(self):
        busy = mock.Mock(provider="gemini", models={})
        busy.stream_complete.side_effect = RuntimeError("router HTTP 429: busy")
        busy.capabilities.return_value = {"tools": True, "contextChars": 24000}
        with TemporaryDirectory() as folder, mock.patch("uap.model_router.time.sleep"), self.assertRaises(RuntimeError):
            NarnaAgent(workspace=folder, router=FallbackRouter([busy])).ask("Chào em", on_token=lambda _t: None)
        busy.complete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
