"""Hosted free LLM selection for Ask/agent."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from uap.hosted_free import hosted_free_available, hosted_free_router
from uap.model_router import FallbackRouter, ModelRouter, RouterResult


_CLEAR = {
    "NANA_GEMINI_API_KEY": "",
    "GEMINI_API_KEY": "",
    "GOOGLE_API_KEY": "",
    "UAP_GEMINI_API_KEY": "",
    "NANA_OPENROUTER_API_KEY": "",
    "NANA_SHOP_LLM_MODEL": "",
    "NANA_OPENROUTER_MODEL": "",
    "OPENROUTER_API_KEY": "",
    "UAP_OPENROUTER_API_KEY": "",
}


class HostedFreeRouterTests(unittest.TestCase):
    def test_gemini_openai_compat_defaults(self):
        router = ModelRouter(provider="gemini", api_key="gem-key")
        self.assertEqual(router._resolve_base(), "https://generativelanguage.googleapis.com/v1beta/openai")
        self.assertEqual(router._resolve_key(), "gem-key")
        self.assertEqual(router.pick_model("reason"), "gemini-3.5-flash-lite")

    def test_no_key_means_unavailable(self):
        with patch.dict(os.environ, _CLEAR, clear=False):
            self.assertFalse(hosted_free_available())
            self.assertIsNone(hosted_free_router())

    def test_gemini_key_builds_hosted_router(self):
        env = {**_CLEAR, "NANA_GEMINI_API_KEY": "free-gemini"}
        with patch.dict(os.environ, env, clear=False):
            router = hosted_free_router()
            self.assertIsNotNone(router)
            assert router is not None
            self.assertEqual(router.provider, "gemini")
            self.assertTrue(router.hosted_free)
            self.assertEqual(router.api_key, "free-gemini")
            self.assertEqual(router.pick_model("cheap"), "gemini-3.5-flash-lite")

    def test_google_api_key_alias_builds_hosted_router(self):
        env = {**_CLEAR, "GOOGLE_API_KEY": "google-gemini"}
        with patch.dict(os.environ, env, clear=False):
            router = hosted_free_router()
            self.assertIsNotNone(router)
            assert router is not None
            self.assertEqual(router.provider, "gemini")
            self.assertEqual(router.api_key, "google-gemini")

    def test_openrouter_company_key_is_not_used(self):
        env = {**_CLEAR, "OPENROUTER_API_KEY": "paid-company", "UAP_OPENROUTER_API_KEY": "paid-uap"}
        with patch.dict(os.environ, env, clear=False):
            self.assertFalse(hosted_free_available())
            self.assertIsNone(hosted_free_router())

    def test_gemini_then_openrouter_fallback(self):
        env = {
            **_CLEAR,
            "NANA_GEMINI_API_KEY": "free-gemini",
            "NANA_OPENROUTER_API_KEY": "free-or",
        }
        with patch.dict(os.environ, env, clear=False):
            router = hosted_free_router()
            self.assertIsInstance(router, FallbackRouter)
            assert isinstance(router, FallbackRouter)
            self.assertEqual([r.provider for r in router.routers], ["gemini", "openrouter"])
            self.assertEqual(router.routers[1].pick_model("reason"), "openrouter/free")

    def test_fallback_uses_second_router_when_first_raises(self):
        first = ModelRouter(provider="mock")
        second = ModelRouter(provider="mock")

        def boom(**_kwargs):
            raise RuntimeError("quota")

        def ok(**_kwargs):
            return RouterResult(
                content="live free answer",
                model="openrouter/free",
                provider="openrouter",
                task="reason",
                usage={"promptTokens": 1, "completionTokens": 1},
            )

        first.complete = boom  # type: ignore[method-assign]
        second.complete = ok  # type: ignore[method-assign]
        router = FallbackRouter([first, second])
        out = router.complete(messages=[{"role": "user", "content": "hi"}], task="reason")
        self.assertEqual(out.content, "live free answer")
        self.assertEqual(router.provider, "openrouter")

    def test_mock_answer_hides_internal_context(self):
        router = ModelRouter(provider="mock")
        out = router.complete(
            messages=[
                {
                    "role": "user",
                    "content": "MEMORY.md:\nsecret notes\n\nUser question:\nViết một câu chào",
                }
            ],
            task="reason",
        )
        self.assertIn("Viết một câu chào", out.content)
        self.assertNotIn("MEMORY.md", out.content)
        self.assertNotIn("secret notes", out.content)


if __name__ == "__main__":
    unittest.main()
