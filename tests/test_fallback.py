"""Fallback chain: GENBI_FALLBACKS parsing, order, and the error when every model fails."""
import os
import unittest
from unittest import mock

from genbi import llm

CHAIN = {"GENBI_FALLBACKS": "openai2:qwen/qwen3.8-27b, gemini:gemma-4-31b-it"}


class FallbackTests(unittest.TestCase):
    def test_targets_parse_in_order(self):
        with mock.patch.dict(os.environ, CHAIN):
            self.assertEqual(llm.fallback_targets(), [("openai2", "qwen/qwen3.8-27b"), ("gemini", "gemma-4-31b-it")])
        with mock.patch.dict(os.environ, {"GENBI_FALLBACKS": ""}):
            self.assertEqual(llm.fallback_targets(), [])

    def test_chat_walks_the_chain_until_one_answers(self):
        calls = []

        def once(messages, model, force_json, name):
            calls.append((name, model))
            if name != "gemini":
                raise llm.LLMError(f"{model} rate limited")
            return "ok"

        with mock.patch.dict(os.environ, CHAIN), mock.patch.object(llm, "_chat_once", once):
            self.assertEqual(llm._chat([], "qwen/qwen3.8-27b", provider="openai"), "ok")
        self.assertEqual(calls, [("openai", "qwen/qwen3.8-27b"), ("openai2", "qwen/qwen3.8-27b"), ("gemini", "gemma-4-31b-it")])

    def test_all_failing_reports_every_model(self):
        def once(messages, model, force_json, name):
            raise llm.LLMError(f"{model} down")

        with mock.patch.dict(os.environ, CHAIN), mock.patch.object(llm, "_chat_once", once):
            with self.assertRaises(llm.LLMError) as ctx:
                llm._chat([], "qwen/qwen3.8-27b", provider="openai")
        for model in ("openai/qwen/qwen3.8-27b", "openai2/qwen/qwen3.8-27b", "gemma-4-31b-it"):
            self.assertIn(model, str(ctx.exception))

    def test_openai2_uses_the_second_key_and_shares_the_base_url(self):
        env = {"OPENAI_API_KEY": "k1", "OPENAI_API_KEY_2": "k2", "OPENAI_BASE_URL": "https://api.groq.com/openai/v1/"}
        with mock.patch.dict(os.environ, env):
            os.environ.pop("OPENAI_BASE_URL_2", None)
            self.assertEqual((llm.openai_key("openai"), llm.openai_key("openai2")), ("k1", "k2"))
            self.assertEqual(llm.openai_base_url("openai2"), "https://api.groq.com/openai/v1")
            self.assertEqual(llm.resolve_provider("openai2"), "openai2")
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY_2": ""}):
            with self.assertRaisesRegex(llm.LLMError, "OPENAI_API_KEY_2"):
                llm.openai_key("openai2")

    def test_no_chain_keeps_the_original_error(self):
        def once(messages, model, force_json, name):
            raise llm.LLMError("primary down")

        with mock.patch.dict(os.environ, {"GENBI_FALLBACKS": ""}), mock.patch.object(llm, "_chat_once", once):
            with self.assertRaisesRegex(llm.LLMError, "^primary down$"):
                llm._chat([], "m", provider="openai")
