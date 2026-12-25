from __future__ import annotations

import os
import unittest
from unittest import mock

from uap import web_search
from uap.agent_tools import tool_web_search
from uap.web_search import SearchLimit

PAGE = {"results": [{"title": "Giá vải cotton", "url": "https://example.com/vai", "content": "Cotton 2 chiều\n 120.000đ/kg"}]}


class WebSearchTest(unittest.TestCase):
    def setUp(self):
        web_search._cache.clear()
        web_search._resting.clear()
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("TAVILY_API_KEY", None)
        os.environ.pop("EXA_API_KEY", None)

    def test_works_without_a_key_and_remembers_the_result(self):
        with mock.patch.object(web_search, "_request", return_value=PAGE) as request:
            found = tool_web_search({"query": "giá vải  cotton"})
            again = tool_web_search({"query": "Giá vải cotton"})
        self.assertTrue(found["ok"])
        self.assertEqual(found["hits"][0]["url"], "https://example.com/vai")
        self.assertEqual(found["hits"][0]["snippet"], "Cotton 2 chiều 120.000đ/kg")
        self.assertEqual(again, found)
        self.assertEqual(request.call_count, 1)
        headers = request.call_args.kwargs["headers"]
        self.assertEqual(headers["X-Tavily-Access-Mode"], "keyless")
        self.assertNotIn("Authorization", headers)

    def test_a_limit_moves_on_to_the_next_source(self):
        os.environ["TAVILY_API_KEY"] = "t"
        os.environ["EXA_API_KEY"] = "e"
        asked: list[str] = []

        def request(url, **_kwargs):
            asked.append(url)
            if "tavily" in url:
                raise SearchLimit("HTTP 429")
            return {"results": [{"title": "A", "url": "https://example.com/a", "highlights": ["x", "y"]}]}

        with mock.patch.object(web_search, "_request", side_effect=request):
            self.assertEqual(tool_web_search({"query": "one"})["source"], "exa")
            self.assertEqual(tool_web_search({"query": "two"})["hits"][0]["snippet"], "x y")
        self.assertEqual([("tavily" in url) for url in asked], [True, False, False])

    def test_nothing_found_is_not_a_success(self):
        with mock.patch.object(web_search, "_request", return_value={"RelatedTopics": []}):
            found = tool_web_search({"query": "giá vải"})
        self.assertFalse(found["ok"])
        self.assertEqual(found["code"], "no_results")
        self.assertEqual(web_search._cache, {})
        self.assertFalse(tool_web_search({"query": " "})["ok"])


if __name__ == "__main__":
    unittest.main()
