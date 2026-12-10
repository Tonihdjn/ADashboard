"""Turn LangGraph streams and checkpoint state into the events and responses the UI uses.

Events: ``{"type": "progress", "text"}`` while running, then one ``{"type": "done",
"response"}``. The response is either a finished turn or a plan waiting for approval.
"""
from __future__ import annotations

import json
from collections.abc import Iterator

from backend.chat import artifact_log
from backend.chat.graphs.multitask import SPECIALISTS, artifacts_of, text_of

ACTION = {"gen_bi": "bi", "doc_rag": "sop", "db_rag": "db"}


def _brief(args: dict) -> str:
    for value in args.values():
        if isinstance(value, str):
            return value[:200]
    return ""


def progress_lines(node: str, update: dict | None) -> list[str]:
    """One-line progress messages for a node update (create_agent nodes are model/tools)."""
    if not update:
        return []
    if node == "model":
        message = update["messages"][-1]
        lines = []
        reason = text_of(message).strip()
        if getattr(message, "tool_calls", None):
            if reason:  # Deep Dive writes one sentence of reasoning before each call
                lines.append(reason[:300])
            lines += [f"Using {c['name']}: {_brief(c['args'])}" for c in message.tool_calls]
        return lines
    if node == "tools":
        return [f"Got a result from {m.name}" for m in update["messages"]]
    if node == "planner":
        return [f"Plan drafted: {len(update['plan']['steps'])} step(s)"]
    if node in SPECIALISTS:
        return [f"Step {r['step_id']} ({node}): {r['status']}" for r in update.get("results", [])]
    if node == "synthesizer":
        return ["Answer drafted"]
    if node == "verifier":
        return [f"Answer checked: {update['verdict']['verdict']}"]
    return []


def turn_messages(messages: list) -> list:
    """Messages added since the user's latest message."""
    for i in range(len(messages) - 1, -1, -1):
        if messages[i].type == "human":
            return messages[i + 1 :]
    return messages


def build_steps(messages: list) -> list[dict]:
    """Thought, action, observation per tool call (the Deep Dive panel in the UI)."""
    results = {m.tool_call_id: m for m in messages if m.type == "tool"}
    steps = []
    for message in messages:
        for n, call in enumerate(getattr(message, "tool_calls", None) or []):
            result = results.get(call["id"])
            content = text_of(result) if result else ""
            steps.append(
                {
                    "thought": text_of(message).strip() if n == 0 else "",  # one thought per model message
                    "action": ACTION.get(call["name"], call["name"]),
                    "input": json.dumps(call["args"], ensure_ascii=False, indent=2, default=str)[:2000],
                    "observation": content[:4000],
                    "status": "failed" if content.startswith("Error:") else "ok",
                }
            )
    return steps


def tidy_answer(text: str) -> str:
    # Some models double-escape structured output, so "\n" arrives as two characters.
    return text.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", "  ").strip()


def history_turns(state) -> list[dict]:
    """A saved conversation as [{question, response}], each response shaped like a chat reply."""
    messages = state.values.get("messages", []) if state else []
    starts = [i for i, m in enumerate(messages) if m.type == "human"]
    turns = []
    for n, start in enumerate(starts):
        segment = messages[start + 1 : starts[n + 1] if n + 1 < len(starts) else len(messages)]
        final = next((m for m in reversed(segment) if m.type == "ai" and not m.tool_calls), None)
        extra = final.additional_kwargs if final else {}
        response = {
            # incomplete: no final message yet (still running, or cut off by a reload or crash).
            "status": "done" if final else "incomplete",
            "mode": messages[start].additional_kwargs.get("mode"),
            "answer": tidy_answer(text_of(final)) if final else "_The answer did not finish. Ask again._",
            "steps": build_steps(segment),
            "artifacts": artifacts_of(segment) + extra.get("artifacts", []),
            **{k: extra[k] for k in ("plan", "verdict", "results") if k in extra},
        }
        turns.append({"question": text_of(messages[start]), "response": response})
    # A multitask plan still waiting at the approval gate: show it as the last turn's reply.
    pending = [i.value for t in (state.tasks if state else ()) for i in t.interrupts]
    if turns and pending and isinstance(pending[0], dict) and "plan" in pending[0]:
        turns[-1]["response"] = {"status": "pending_approval", "mode": "multitask", "plan": pending[0]["plan"]}
    return turns


def done_response(values: dict) -> dict:
    messages = turn_messages(values["messages"])
    final = next((m for m in reversed(messages) if m.type == "ai" and not m.tool_calls), None)
    extra = final.additional_kwargs if final else {}
    response = {
        "status": "done",
        "mode": values["mode"],
        "answer": tidy_answer(text_of(final)) if final else "",
        "steps": build_steps(messages),
        "artifacts": artifacts_of(messages) + extra.get("artifacts", []),
    }
    response.update({k: extra[k] for k in ("plan", "verdict", "results") if k in extra})
    return response


def stream_events(graph, graph_input, config: dict) -> Iterator[dict]:
    """Run (or resume) the graph, yielding progress, then the final response."""
    waiting = None
    for _namespace, _mode, data in graph.stream(graph_input, config, stream_mode=["updates"], subgraphs=True):
        for node, update in data.items():
            if node == "__interrupt__":
                waiting = update[0].value
                continue
            for line in progress_lines(node, update):
                yield {"type": "progress", "text": line}
    if waiting is not None:
        yield {"type": "done", "response": {"status": "pending_approval", "mode": "multitask", "plan": waiting["plan"]}}
    else:
        values = graph.get_state(config).values
        response = done_response(values)
        humans = [m for m in values["messages"] if m.type == "human"]
        cfg = config.get("configurable", {})
        if humans and cfg.get("thread_id"):
            artifact_log.record(
                cfg.get("user_id") or "local", cfg["thread_id"], len(humans), text_of(humans[-1]),
                response["mode"], response["artifacts"],
            )
        yield {"type": "done", "response": response}
