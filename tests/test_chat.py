"""Chatbot graphs (standard, deepdive, multitask) with a scripted chat model."""
import json
import unittest
import uuid
from typing import Any
from unittest import mock

try:
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.messages import AIMessage, SystemMessage
    from langchain_core.outputs import ChatGeneration, ChatResult
    from langchain_core.runnables import RunnableLambda
    from langgraph.checkpoint.memory import InMemorySaver

    from backend import app as backend_app
    from backend.chat import prompts, service
    from backend.chat.config import MAX_REVISIONS
    from backend.chat.graphs.root import build_root
    from backend.chat.schemas import Plan, SpecialistOutput, Verdict
except ImportError:  # pragma: no cover - optional dependencies
    BaseChatModel = None

BI_RESULT = {
    "spec": {"title": "Revenue"},
    "panels": [{"panel": {"title": "Total"}, "kind": "metric", "value": 5}],
    "warning": "",
}


def call(name: str, **args) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{uuid.uuid4().hex[:8]}"}])


def system_of(messages) -> str:
    return next((m.content for m in messages if isinstance(m, SystemMessage)), "")


def has_result(messages) -> bool:
    return any(m.type == "tool" for m in messages)


if BaseChatModel is not None:

    class FakeChat(BaseChatModel):
        """Tool-calling agents run ``handler(messages)``; ``with_structured_output(X)`` runs ``structured[X]``."""

        handler: Any = None
        structured: Any = None

        @property
        def _llm_type(self) -> str:
            return "fake"

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            return ChatResult(generations=[ChatGeneration(message=self.handler(messages))])

        def bind_tools(self, tools, **kwargs):
            return self

        def with_structured_output(self, schema, **kwargs):
            return RunnableLambda(lambda messages: self.structured[schema](messages))


@unittest.skipIf(BaseChatModel is None, "langchain not installed")
class ChatFixture(unittest.TestCase):
    def setUp(self):
        self.calls = []  # (role, text) log of what ran
        self.plan = Plan.model_validate(
            {
                "goal": "compare",
                "steps": [
                    {"id": 1, "specialist": "bi", "task": "revenue"},
                    {"id": 2, "specialist": "sop", "task": "policy", "depends_on": []},
                ],
            }
        )
        self.verdicts = [Verdict(verdict="pass")]
        self.fail_specialist = None
        self.no_tool_specialist = None  # answers without ever calling its tool
        self.model = FakeChat(handler=self.handler, structured={
            Plan: lambda m: self.plan,
            Verdict: lambda m: self.verdicts.pop(0) if len(self.verdicts) > 1 else self.verdicts[0],
        })
        for patch in (
            mock.patch.object(backend_app, "generate", return_value=BI_RESULT),
            mock.patch.object(service, "get_chat_model", lambda provider, model: self.model),
            mock.patch.object(service, "mode_models", lambda provider: {}),  # never real per-mode models (paid API)
            mock.patch.object(service, "_graphs", {}),
            mock.patch.object(service, "shared_checkpointer", lambda: self.saver),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.saver = InMemorySaver()

    def handler(self, messages):
        system = system_of(messages)
        done = has_result(messages)
        if system.startswith(prompts.STANDARD_PROMPT):  # the language rule is appended at run time
            self.calls.append("standard")
            return AIMessage("Total is 5.") if done else call("gen_bi", question="total revenue", chart=True)
        if system.startswith(prompts.DEEPDIVE_PROMPT):
            self.calls.append("deepdive")
            if done:
                return AIMessage("Found it.")
            return AIMessage("Checking revenue first.", tool_calls=call("gen_bi", question="revenue").tool_calls)
        for name, prompt, tool in (("bi", prompts.BI_PROMPT, "gen_bi"), ("sop", prompts.SOP_PROMPT, "doc_rag")):
            if system.startswith(prompt):
                self.calls.append(f"specialist:{name}")
                if self.fail_specialist == name:
                    raise RuntimeError("model down")
                if not done and self.no_tool_specialist != name:
                    return call(tool, **({"question": "q", "chart": True} if name == "bi" else {"query": "q"}))
                out = SpecialistOutput(answer=f"{name} answer", sources=[name], confidence=0.9, status="ok")
                return call("SpecialistOutput", **out.model_dump())
        if system.startswith(prompts.SYNTH_PROMPT):
            return AIMessage("combined")
        return AIMessage("?")

    def run_events(self, gen):
        events = list(gen)
        self.assertEqual(events[-1]["type"], "done")
        return [e["text"] for e in events if e["type"] == "progress"], events[-1]["response"]

    def ask(self, mode, question="how much?", session=None):
        return self.run_events(service.chat(question, mode, session, {"provider": "ollama", "model": "m"}))



@unittest.skipIf(BaseChatModel is None, "langchain not installed")
class ChatGraphTests(ChatFixture):
    def test_bi_text_tells_the_model_when_a_table_is_cut(self):
        from backend.chat.tools import SHOWN_ROWS, bi_text

        rows = [{"day": i, "n": i} for i in range(SHOWN_ROWS + 5)]
        text = bi_text({"spec": {"title": "T"}, "panels": [{"panel": {"title": "Trend"}, "kind": "frame", "rows": rows}]})
        self.assertIn(f"first {SHOWN_ROWS} of {SHOWN_ROWS + 5} rows", text)
        self.assertIn(f'"day": {SHOWN_ROWS - 1}', text)
        self.assertNotIn(f'"day": {SHOWN_ROWS}', text)
    def test_standard_answers_with_tool_and_keeps_the_dashboard_as_artifact(self):
        progress, response = self.ask("standard")
        self.assertEqual((response["status"], response["answer"]), ("done", "Total is 5."))
        [artifact] = response["artifacts"]
        self.assertEqual((artifact["kind"], artifact["spec"]["title"]), ("bi", "Revenue"))
        self.assertIn("Using gen_bi: total revenue", progress)
        self.assertEqual([s["action"] for s in response["steps"]], ["bi"])

    def test_deepdive_without_chart_answers_in_words_and_shows_no_dashboard(self):
        # Deep Dive calls gen_bi without chart: the numbers reach the model, the UI gets no dashboard.
        _, response = self.ask("deepdive")
        self.assertEqual(response["artifacts"], [])
        self.assertEqual([s["action"] for s in response["steps"]], ["bi"])
        self.assertIn("No chart is shown", response["steps"][0]["observation"])

    def test_deepdive_streams_its_reasoning_sentence(self):
        progress, response = self.ask("deepdive")
        self.assertEqual(response["answer"], "Found it.")
        self.assertIn("Checking revenue first.", progress)
        self.assertEqual(response["steps"][0]["thought"], "Checking revenue first.")

    def test_switching_mode_keeps_the_conversation(self):
        _, first = self.ask("standard", "how much?")
        self.ask("deepdive", "why?", first["session_id"])
        graph = service.get_graph("ollama", "m")
        messages = graph.get_state(service.make_config(first["session_id"], "standard", {"provider": "ollama", "model": "m"})).values["messages"]
        self.assertEqual([m.type for m in messages].count("human"), 2)

    def test_multitask_waits_for_approval_then_runs_once(self):
        _, pending = self.ask("multitask", "compare")
        self.assertEqual(pending["status"], "pending_approval")
        self.assertEqual(len(pending["plan"]["steps"]), 2)
        self.assertFalse([c for c in self.calls if c.startswith("specialist")])  # nothing ran yet

        # a new graph object on the same checkpointer: the paused run survives
        service._graphs.clear()
        progress, done = self.run_events(service.resume(pending["session_id"], "approve", "", {"provider": "ollama", "model": "m"}))
        self.assertEqual((done["status"], done["answer"]), ("done", "combined"))
        # each specialist asks the model twice per run: call the tool, then report; one run each
        self.assertEqual((self.calls.count("specialist:bi"), self.calls.count("specialist:sop")), (2, 2))
        self.assertEqual(done["plan"]["status"], "approved")
        self.assertEqual({r["status"] for r in done["results"]}, {"ok"})
        self.assertIn("Step 1 (bi): ok", progress)

    def test_approval_with_edited_steps_runs_the_edited_plan(self):
        _, pending = self.ask("multitask", "compare")
        edited = [
            {"id": 1, "specialist": "sop", "task": "only the SOP part", "depends_on": []},
            {"id": 2, "specialist": "bi", "task": "then the numbers", "depends_on": [1, 2, 9]},  # self and unknown ids are dropped
        ]
        _, done = self.run_events(service.resume(pending["session_id"], "approve", "", {"provider": "ollama", "model": "m"}, edited))
        steps = done["plan"]["steps"]
        self.assertEqual([(s["id"], s["specialist"], s["depends_on"]) for s in steps], [(1, "sop", []), (2, "bi", [1])])
        self.assertEqual(steps[0]["task"], "only the SOP part")
        self.assertEqual(done["plan"]["status"], "approved")
        self.assertEqual({r["step"] for r in done["results"]}, {1, 2})

    def test_reject_runs_no_specialist(self):
        _, pending = self.ask("multitask")
        _, done = self.run_events(service.resume(pending["session_id"], "reject", "", {}))
        self.assertEqual(done["plan"]["status"], "rejected")
        self.assertIn("rejected", done["answer"])
        self.assertFalse([c for c in self.calls if c.startswith("specialist")])

    def test_revise_replans_with_notes_and_asks_again(self):
        _, pending = self.ask("multitask")
        seen = []
        original = self.model.structured[Plan]
        self.model.structured[Plan] = lambda m: (seen.append([x.content for x in m]), original(m))[1]
        _, again = self.run_events(service.resume(pending["session_id"], "revise", "add Q3", {}))
        self.assertEqual(again["status"], "pending_approval")
        self.assertTrue(any("REVISION NOTE: add Q3" in c for c in seen[-1]))

    def test_single_step_plan_is_auto_approved(self):
        self.plan = Plan.model_validate({"goal": "g", "steps": [{"id": 1, "specialist": "bi", "task": "revenue"}]})
        _, done = self.ask("multitask")
        self.assertEqual((done["status"], done["answer"]), ("done", "bi answer"))  # one step: no synthesizer call
        self.assertEqual(done["artifacts"][0]["kind"], "bi")

    def test_failed_specialist_is_reported_not_fatal(self):
        self.fail_specialist = "sop"
        _, pending = self.ask("multitask")
        _, done = self.run_events(service.resume(pending["session_id"], "approve", "", {}))
        self.assertEqual({r["specialist"]: r["status"] for r in done["results"]}, {"bi": "ok", "sop": "failed"})
        self.assertEqual(done["answer"], "combined")

    def test_specialist_that_skips_its_tool_is_asked_again_then_failed(self):
        self.no_tool_specialist = "sop"
        _, pending = self.ask("multitask")
        _, done = self.run_events(service.resume(pending["session_id"], "approve", "", {}))
        self.assertEqual({r["specialist"]: r["status"] for r in done["results"]}, {"bi": "ok", "sop": "failed"})
        self.assertEqual(self.calls.count("specialist:sop"), 2)  # first try plus one nudge

    def test_verifier_revise_reruns_only_flagged_steps_with_a_limit(self):
        self.verdicts = [Verdict(verdict="revise", issues=["bad number"], redo_step_ids=[1, 99])]
        _, pending = self.ask("multitask")
        _, done = self.run_events(service.resume(pending["session_id"], "approve", "", {}))
        # step 1 runs once plus MAX_REVISIONS reruns; step 2 and the unknown id 99 are never rerun
        self.assertEqual(self.calls.count("specialist:bi"), 2 * (1 + MAX_REVISIONS))
        self.assertEqual(self.calls.count("specialist:sop"), 2)
        self.assertIn("did not fully pass verification", done["answer"])

    def test_results_do_not_leak_into_the_next_question(self):
        _, pending = self.ask("multitask")
        _, first = self.run_events(service.resume(pending["session_id"], "approve", "", {}))
        self.calls.clear()
        _, pending = self.ask("multitask", "again?", first["session_id"])
        _, second = self.run_events(service.resume(first["session_id"], "approve", "", {}))
        self.assertEqual(len(second["results"]), 2)


@unittest.skipIf(BaseChatModel is None, "langchain not installed")
class ChatApiTests(ChatFixture):
    """The HTTP layer on top of the same scripted model."""

    def setUp(self):
        super().setUp()
        from fastapi.testclient import TestClient

        self.client = TestClient(backend_app.app)
        self.body = {"question": "how much?", "provider": "ollama", "model": "m"}

    def test_json_and_stream_responses(self):
        done = self.client.post("/api/chat", json={**self.body, "mode": "standard"}).json()
        self.assertEqual((done["status"], done["answer"], done["mode"]), ("done", "Total is 5.", "standard"))
        self.assertTrue(done["session_id"])
        text = self.client.post("/api/chat?stream=1", json={**self.body, "mode": "deepdive"}).text
        events = [json.loads(line[6:]) for line in text.split("\n\n") if line.startswith("data: ")]
        self.assertIn("Checking revenue first.", [e["text"] for e in events if e["type"] == "progress"])
        self.assertEqual(events[-1]["response"]["answer"], "Found it.")

    def test_approval_over_http(self):
        pending = self.client.post("/api/chat", json={**self.body, "mode": "multitask"}).json()
        self.assertEqual(pending["status"], "pending_approval")
        url = f"/api/chat/{pending['session_id']}/resume"
        self.assertEqual(self.client.post(url, json={"action": "revise"}).status_code, 422)  # note required
        done = self.client.post(url, json={"action": "approve", "provider": "ollama", "model": "m"}).json()
        self.assertEqual((done["status"], done["answer"]), ("done", "combined"))
        # decided: nothing is waiting any more
        self.assertEqual(self.client.post(url, json={"action": "approve"}).status_code, 409)
        self.assertEqual(self.client.post("/api/chat/never-started/resume", json={"action": "approve"}).status_code, 409)

    def test_edited_steps_are_validated_over_http(self):
        _, pending = self.ask("multitask", "compare")
        url = f"/api/chat/{pending['session_id']}/resume"
        too_many = [{"specialist": "bi", "task": f"t{n}"} for n in range(6)]
        self.assertEqual(self.client.post(url, json={"action": "approve", "steps": too_many}).status_code, 422)
        self.assertEqual(self.client.post(url, json={"action": "approve", "steps": [{"specialist": "bi", "task": "   "}]}).status_code, 422)
        self.assertEqual(self.client.post(url, json={"action": "approve", "steps": [{"specialist": "x", "task": "t"}]}).status_code, 422)
        only_approve = {"action": "reject", "steps": [{"specialist": "bi", "task": "t"}]}
        self.assertEqual(self.client.post(url, json=only_approve).status_code, 422)
        edited = {"action": "approve", "provider": "ollama", "model": "m", "steps": [{"specialist": "bi", "task": "just revenue"}]}
        done = self.client.post(url, json=edited).json()
        self.assertEqual([s["task"] for s in done["plan"]["steps"]], ["just revenue"])

    def test_model_failure_is_a_clean_502(self):
        self.model.handler = lambda messages: (_ for _ in ()).throw(RuntimeError("no api key"))
        response = self.client.post("/api/chat", json=self.body)
        self.assertEqual(response.status_code, 502)
        self.assertIn("no api key", response.json()["detail"])

    def test_missing_gemini_key_is_a_clear_502_on_chat_and_resume(self):
        import os

        from backend.chat import models

        env = {k: v for k, v in os.environ.items() if k not in ("GEMINI_API_KEY", "GOOGLE_API_KEY")}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(service, "get_chat_model", models.get_chat_model), mock.patch.object(models, "_models", {}):
            chat = self.client.post("/api/chat", json={"question": "hi", "provider": "gemini"})
            resume = self.client.post("/api/chat/abc/resume", json={"action": "approve", "provider": "gemini"})
        for response in (chat, resume):
            self.assertEqual(response.status_code, 502)
            self.assertIn("GEMINI_API_KEY", response.json()["detail"])
    def test_suggest_mode(self):
        from backend.chat.schemas import ModeSuggestion

        self.model.structured[ModeSuggestion] = lambda m: ModeSuggestion(mode="deepdive")
        self.assertEqual(self.client.post("/api/suggest-mode", json={"question": "why?"}).json(), {"mode": "deepdive"})
        self.model.structured[ModeSuggestion] = lambda m: (_ for _ in ()).throw(RuntimeError("x"))
        self.assertEqual(self.client.post("/api/suggest-mode", json={"question": "why?"}).json(), {"mode": "standard"})

if __name__ == "__main__":
    unittest.main()


class TextOfTests(unittest.TestCase):
    def test_reads_strings_and_text_blocks_and_skips_thinking(self):
        from langchain_core.messages import AIMessage

        from backend.chat.graphs.multitask import text_of

        gemma = AIMessage(content=[{"type": "thinking", "thinking": "secret plan"}, "Ya, ada ", "57 transaksi."])
        self.assertEqual(text_of(gemma), "Ya, ada 57 transaksi.")
        blocks = AIMessage(content=[{"type": "text", "text": "Total "}, {"type": "reasoning", "text": "x"}, {"text": "Rp 1"}])
        self.assertEqual(text_of(blocks), "Total Rp 1")
        self.assertEqual(text_of(AIMessage(content="plain")), "plain")
