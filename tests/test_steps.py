import unittest
from langchain_core.messages import AIMessage, ToolMessage

from backend.chat.events import build_steps


class BuildStepsTests(unittest.TestCase):
    def test_input_is_full_json_and_thought_shows_once_per_message(self):
        calls = [
            {"name": "gen_bi", "args": {"query": "omset", "n": 3}, "id": "a"},
            {"name": "db_rag", "args": {"query": "produk"}, "id": "b"},
        ]
        messages = [
            AIMessage("Cek omset dulu.", tool_calls=calls),
            ToolMessage("x" * 3000, tool_call_id="a", name="gen_bi"),
            ToolMessage("ok", tool_call_id="b", name="db_rag"),
        ]
        steps = build_steps(messages)
        self.assertEqual([s["thought"] for s in steps], ["Cek omset dulu.", ""])
        self.assertIn('"n": 3', steps[0]["input"])
        self.assertEqual(len(steps[0]["observation"]), 3000)


if __name__ == "__main__":
    unittest.main()
