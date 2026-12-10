"""Entry points the API calls: start or continue a conversation, resume after approval,
suggest a mode. One compiled root graph per (provider, model); all share one checkpointer."""
from __future__ import annotations

import threading
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

from langchain_core.messages import HumanMessage
from langgraph.types import Command

from backend import observability
from backend.chat import prompts, sessions
from backend.chat.checkpoint import shared_checkpointer
from backend.chat.config import LIMITS, MODES
from backend.chat.events import history_turns, stream_events
from backend.chat.graphs.root import build_root
from backend.chat.models import get_chat_model, resolve, with_fallback
from backend.chat.schemas import ModeSuggestion

_graphs: dict[tuple[str, str], object] = {}
_lock = threading.Lock()


def get_graph(provider: str, model: str):
    with _lock:
        if (provider, model) not in _graphs:
            _graphs[(provider, model)] = build_root(get_chat_model(provider, model), shared_checkpointer())
        return _graphs[(provider, model)]


def make_config(thread_id: str, mode: str, request: dict) -> dict:
    """``thread_id`` = one conversation. The rest is request context the tools read."""
    provider, model = resolve(request)
    context = {k: request.get(k) for k in ("dataset_id", "source", "index", "user_id")}
    return {
        "configurable": {"thread_id": thread_id, **context, "provider": provider, "model": model},
        "recursion_limit": LIMITS[mode],
        # Langfuse: one trace per turn, grouped by conversation (session) and login (user).
        **observability.run_config(f"chat:{mode}", thread_id, request.get("user_id"), [mode, provider, model]),
    }


def _with_session(events: Iterator[dict], session_id: str) -> Iterator[dict]:
    for event in events:
        if event["type"] == "done":
            event = {**event, "response": {**event["response"], "session_id": session_id}}
        yield event


def _check_owner(thread_id: str, user_id: str) -> None:
    """LookupError unless the conversation is missing (new) or belongs to this user."""
    found = sessions.owner(thread_id)
    if found is not None and found != user_id:
        raise LookupError("Conversation not found.")


def chat(question: str, mode: str, session_id: str | None, request: dict) -> Iterator[dict]:
    if mode not in MODES:
        raise ValueError(f"Unknown mode: {mode}")
    thread_id = session_id or str(uuid.uuid4())
    user_id = request.get("user_id") or "local"
    _check_owner(thread_id, user_id)
    sessions.touch(thread_id, user_id, question)

    def run() -> Iterator[dict]:  # lazy, so a missing API key is reported like any other run error
        config = make_config(thread_id, mode, request)
        graph = get_graph(config["configurable"]["provider"], config["configurable"]["model"])
        # The mode rides on the user's message so the history can label each turn; providers ignore it.
        graph_input = {"mode": mode, "messages": [HumanMessage(question, additional_kwargs={"mode": mode})]}
        yield from _with_session(stream_events(graph, graph_input, config), thread_id)

    return run()


def resume(thread_id: str, action: str, notes: str, request: dict) -> Iterator[dict]:
    """Continue a plan waiting at the approval gate. LookupError (raised now) if none is."""
    if sessions.owner(thread_id) not in (None, request.get("user_id") or "local"):
        raise LookupError("No plan is waiting for approval in this conversation.")
    config = make_config(thread_id, "multitask", request)
    graph = get_graph(config["configurable"]["provider"], config["configurable"]["model"])
    if not graph.get_state(config).next:
        raise LookupError("No plan is waiting for approval in this conversation.")
    events = stream_events(graph, Command(resume={"action": action, "notes": notes}), config)
    return _with_session(events, thread_id)


def list_sessions(user_id: str) -> list[dict]:
    return sessions.list_for(user_id)


def history(thread_id: str, user_id: str) -> list[dict]:
    """The saved turns of one conversation. LookupError if it is not this user's."""
    if sessions.owner(thread_id) != user_id:
        raise LookupError("Conversation not found.")
    return history_turns(_state({"configurable": {"thread_id": thread_id}}))


def _state(config: dict):
    # Any compiled graph reads the shared checkpointer; the provider does not matter for reading.
    with _lock:
        graph = next(iter(_graphs.values()), None)
    if graph is None:
        provider, model = resolve({})
        graph = get_graph(provider, model)
    return graph.get_state(config)


def _saved_turns(thread_id: str) -> list[dict]:
    """Turns of one conversation. Through the graph, not the raw checkpoint: get_state also
    applies pending writes, which is where some finished answers still sit."""
    return history_turns(_state({"configurable": {"thread_id": thread_id}}))


def list_artifacts(user_id: str, limit: int = 50) -> list[dict]:
    """Every turn with artifacts across this user's latest conversations, newest first."""
    mine = sessions.list_for(user_id, limit)

    def load(session: dict) -> list[dict]:
        try:
            return _saved_turns(session["id"])
        except Exception:  # noqa: BLE001 - one unreadable conversation must not hide the rest
            return []

    # A few conversations at a time: each read is a round trip to Postgres.
    with ThreadPoolExecutor(max_workers=4) as pool:
        all_turns = list(pool.map(load, mine))
    out = []
    for session, turns in zip(mine, all_turns):
        for n, turn in reversed(list(enumerate(turns, start=1))):
            artifacts = turn["response"].get("artifacts") or []
            if artifacts:
                out.append(
                    {
                        "session_id": session["id"],
                        "session_title": session["title"],
                        "turn": n,
                        "question": turn["question"],
                        "mode": turn["response"].get("mode"),
                        "updated_at": session["updated_at"],
                        "artifacts": artifacts,
                    }
                )
    return out


def delete_session(thread_id: str, user_id: str) -> None:
    if sessions.owner(thread_id) != user_id:
        raise LookupError("Conversation not found.")
    shared_checkpointer().delete_thread(thread_id)
    sessions.delete(thread_id)


def suggest_mode(question: str, request: dict) -> str:
    try:
        provider, name = resolve(request)
        model = with_fallback(get_chat_model(provider, name), ModeSuggestion)
        config = observability.run_config("suggest-mode", None, request.get("user_id"), ["suggest-mode", provider, name])
        return model.invoke([("system", prompts.SUGGEST_PROMPT), ("user", question)], config=config or None).mode
    except Exception:  # noqa: BLE001 - a failed suggestion must never block the chat
        return "standard"
