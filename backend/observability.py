"""Langfuse tracing for every agent. Off unless the keys are set:

    LANGFUSE_PUBLIC_KEY=pk-lf-...
    LANGFUSE_SECRET_KEY=sk-lf-...
    LANGFUSE_BASE_URL=https://cloud.langfuse.com   # or your region / self-hosted URL

LangChain/LangGraph runs (all modes, the Multi Task nodes, mode suggestion) are traced by
one CallbackHandler passed in the run config; the trace gets the conversation as session,
the login as user, and the mode as tag through the config metadata. Direct LLM calls in
genbi/llm.py (dashboard spec, record lookup) are recorded as generations there.
"""
from __future__ import annotations

import logging
import os
import threading

logger = logging.getLogger(__name__)
_handler = None
_lock = threading.Lock()


def enabled() -> bool:
    return bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))


def callbacks() -> list:
    """[CallbackHandler] when Langfuse is configured, else []. One handler serves all runs."""
    global _handler
    if not enabled():
        return []
    with _lock:
        if _handler is None:
            try:
                from langfuse.langchain import CallbackHandler

                _handler = CallbackHandler()
            except Exception as exc:  # noqa: BLE001 - tracing must never break the chat
                logger.warning("Langfuse is configured but could not start: %s", exc)
                return []
        return [_handler]


def run_config(name: str, session_id: str | None, user_id: str | None, tags: list[str]) -> dict:
    """The callbacks + metadata part of a LangChain run config (empty when tracing is off)."""
    handlers = callbacks()
    if not handlers:
        return {}
    metadata = {"langfuse_tags": [t for t in tags if t]}
    if session_id:
        metadata["langfuse_session_id"] = session_id
    if user_id:
        metadata["langfuse_user_id"] = user_id
    return {"callbacks": handlers, "metadata": metadata, "run_name": name}
