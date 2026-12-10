"""Langfuse run config: off without keys, session/user/tags in metadata when on."""
import os
import unittest
from unittest import mock

from backend import observability


class ObservabilityTests(unittest.TestCase):
    def test_off_without_keys(self):
        with mock.patch.dict(os.environ, {"LANGFUSE_PUBLIC_KEY": "", "LANGFUSE_SECRET_KEY": ""}):
            self.assertEqual(observability.run_config("chat:standard", "t1", "demo", ["standard"]), {})

    def test_on_sets_session_user_and_tags(self):
        handler = object()
        with mock.patch.object(observability, "callbacks", return_value=[handler]):
            config = observability.run_config("chat:standard", "t1", "demo", ["standard", "", "openai"])
        self.assertEqual(config["callbacks"], [handler])
        self.assertEqual(config["run_name"], "chat:standard")
        self.assertEqual(
            config["metadata"],
            {"langfuse_tags": ["standard", "openai"], "langfuse_session_id": "t1", "langfuse_user_id": "demo"},
        )
