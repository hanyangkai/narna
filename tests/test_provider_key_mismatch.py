"""A non-OpenRouter key must not be sent to OpenRouter."""

from __future__ import annotations

import json
import tempfile
import unittest
from unittest.mock import patch

from uap.desktop_server import create_app
from uap.model_router import ModelRouter, infer_provider, model_fits_provider
from uap.narna_config import router_from_config, save_narna_config


class InferProviderTests(unittest.TestCase):
    def test_gemini_key_overrides_openrouter_default(self):
        self.assertEqual(infer_provider("AIzaSyFakeGeminiKeyNotReal", "openrouter"), "gemini")

    def test_openai_key_overrides_openrouter_default(self):
        self.assertEqual(infer_provider("sk-proj-fake-openai-key", "openrouter"), "openai")

    def test_openrouter_key_stays_openrouter(self):
        self.assertEqual(infer_provider("sk-or-v1-fake", "openai"), "openrouter")

    def test_ollama_is_not_overridden(self):
        self.assertEqual(infer_provider("AIzaSyFakeGeminiKeyNotReal", "ollama"), "ollama")

    def test_anthropic_key_is_not_treated_as_openai(self):
        self.assertEqual(infer_provider("sk-ant-fake-anthropic-key", "openrouter"), "anthropic")
        self.assertEqual(infer_provider("sk-ant-fake-anthropic-key", "anthropic"), "anthropic")

    def test_gemini_model_does_not_fit_openrouter_default_id(self):
        self.assertFalse(model_fits_provider("gemini", "openai/gpt-4o-mini"))
        self.assertTrue(model_fits_provider("gemini", "gemini-3.5-flash-lite"))


class RouterAlignmentTests(unittest.TestCase):
    def test_gemini_key_with_openrouter_provider_uses_gemini_endpoint(self):
        router = ModelRouter(
            provider="openrouter",
            api_key="AIzaSyFakeGeminiKeyNotReal",
            base_url="https://openrouter.ai/api/v1",
            models={"reason": "openai/gpt-4o-mini"},
        )
        self.assertEqual(router.provider, "gemini")
        self.assertIsNone(router.base_url)
        self.assertEqual(router._resolve_base(), "https://generativelanguage.googleapis.com/v1beta/openai")
        self.assertEqual(router.pick_model("reason"), "gemini-3.5-flash-lite")

    def test_openai_key_with_openrouter_provider_uses_openai(self):
        router = ModelRouter(provider="openrouter", api_key="sk-fake-openai-key")
        self.assertEqual(router.provider, "openai")
        self.assertEqual(router._resolve_base(), "https://api.openai.com/v1")

    def test_complete_posts_gemini_key_to_gemini_not_openrouter(self):
        seen: dict[str, str] = {}

        class FakeResp:
            def read(self):
                return json.dumps(
                    {
                        "model": "gemini-3.5-flash-lite",
                        "choices": [{"message": {"content": "ok"}}],
                        "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                    }
                ).encode()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(req, timeout=90):
            seen["url"] = req.full_url
            seen["auth"] = req.headers.get("Authorization") or req.get_header("Authorization")
            return FakeResp()

        router = ModelRouter(provider="openrouter", api_key="AIzaSyFakeGeminiKeyNotReal")
        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            out = router.complete(messages=[{"role": "user", "content": "hi"}])
        self.assertEqual(out.provider, "gemini")
        self.assertIn("generativelanguage.googleapis.com", seen["url"])
        self.assertNotIn("openrouter.ai", seen["url"])
        self.assertEqual(seen["auth"], "Bearer AIzaSyFakeGeminiKeyNotReal")


class ConfigAlignmentTests(unittest.TestCase):
    def test_saved_gemini_key_with_openrouter_provider(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            save_narna_config(
                {
                    "provider": "openrouter",
                    "apiKey": "AIzaSyFakeGeminiKeyNotReal",
                    "baseUrl": "https://openrouter.ai/api/v1",
                    "model": "openai/gpt-4o-mini",
                },
                td,
            )
            router = router_from_config(td)
            self.assertEqual(router.provider, "gemini")
            self.assertEqual(router.pick_model("reason"), "gemini-3.5-flash-lite")
            self.assertIn("generativelanguage.googleapis.com", router._resolve_base())


class DesktopSaveAlignmentTests(unittest.TestCase):
    def test_desktop_save_rewrites_provider_for_gemini_key(self):
        from fastapi.testclient import TestClient

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            app = create_app(workspace=td)
            client = TestClient(app)
            saved = client.put(
                "/v1/desktop/config",
                json={"provider": "openrouter", "apiKey": "AIzaSyFakeGeminiKeyNotReal"},
            )
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertEqual(saved.json()["provider"], "gemini")
            loaded = client.get("/v1/desktop/config")
            self.assertEqual(loaded.json()["provider"], "gemini")


if __name__ == "__main__":
    unittest.main()
