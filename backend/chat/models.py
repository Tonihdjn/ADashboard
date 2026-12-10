"""Chat model factory. Provider and model come from each request (UI selector)."""
from __future__ import annotations

import os
import re
import threading

from genbi.llm import LLMError, default_model, fallback_targets, resolve_provider

_models: dict[tuple[str, str], object] = {}
_lock = threading.Lock()


def resolve(request: dict) -> tuple[str, str]:
    """(provider, model) for a request dict, falling back to the environment defaults."""
    provider = resolve_provider(request.get("provider"))
    return provider, request.get("model") or default_model(provider)


def _bad_tool_call(exc: Exception) -> bool:
    # Groq validates tool calls server-side and 400s on a malformed one; a new sample usually passes.
    return "tool call validation failed" in str(exc).lower()


def fallback_models(primary) -> list:
    """Chat models from GENBI_FALLBACKS, in order, skipping ``primary`` and any without an API key."""
    models = []
    for target in fallback_targets():
        try:
            model = get_chat_model(*target)
        except LLMError:  # e.g. its key is missing: skip it rather than break the chat
            continue
        if model is not primary and model not in models:
            models.append(model)
    return models


# shortcut: two-language guess from common words, add a language here (or detect it) when users write another one.
_ID_WORDS = {"yang", "dan", "apa", "apakah", "berapa", "untuk", "dengan", "dari", "buatkan", "tampilkan", "ada", "tidak", "saya", "bagaimana", "mengapa", "kenapa", "pada", "ini", "itu"}


def answer_language(question: str) -> str:
    return "Indonesian" if len(set(re.findall(r"[a-z]+", question.lower())) & _ID_WORDS) >= 2 else "English"


def language_middleware():
    """Appends 'answer in <language of the latest user message>' to the system prompt: the
    Indonesian data and context otherwise pull English questions into Indonesian answers."""
    from langchain.agents.middleware import dynamic_prompt

    @dynamic_prompt
    def answer_in_user_language(request) -> str:
        human = next((m for m in reversed(request.state["messages"]) if m.type == "human"), None)
        text = human.content if human is not None and isinstance(human.content, str) else ""
        return f"{request.system_prompt or ''}\n\nWrite your whole answer in {answer_language(text)}, the language of the user's latest message."

    return answer_in_user_language


def agent_middleware(model) -> list:
    """Fallback chain (outer: next model when one errors), then retry on a bad tool call."""
    from langchain.agents.middleware import ModelFallbackMiddleware, ModelRetryMiddleware

    retry = ModelRetryMiddleware(max_retries=2, retry_on=_bad_tool_call, on_failure="error", initial_delay=0.5)
    fallbacks = fallback_models(model)
    return [ModelFallbackMiddleware(*fallbacks), retry] if fallbacks else [retry]


def with_fallback(model, schema=None):
    """``model`` (or its structured output for ``schema``) that moves down the fallback chain on error."""
    primary = model.with_structured_output(schema) if schema else model
    fallbacks = fallback_models(model)
    if not fallbacks:
        return primary
    return primary.with_fallbacks([m.with_structured_output(schema) if schema else m for m in fallbacks])


def mode_models(provider: str) -> dict:
    """Per-mode models for Anthropic (env GENBI_ANTHROPIC_MODEL_<MODE> overrides; "worker" = multitask specialists, synthesizer, verifier); other providers use the request model."""
    if provider != "anthropic":
        return {}
    # shortcut: the model chosen in the UI is ignored for anthropic, upgrade if the UI needs a per-mode choice.
    ids = {"standard": "claude-haiku-4-5-20251001", "deepdive": "claude-sonnet-5", "multitask": "claude-sonnet-5", "worker": "claude-sonnet-4-6"}
    return {m: get_chat_model(provider, os.getenv(f"GENBI_ANTHROPIC_MODEL_{m.upper()}") or d) for m, d in ids.items()}


def get_chat_model(provider: str, model: str):
    with _lock:
        if (provider, model) not in _models:
            _models[(provider, model)] = _make(provider, model)
        return _models[(provider, model)]


def _make(provider: str, model: str):
    from langchain.chat_models import init_chat_model

    if provider == "gemini":
        key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not key:
            raise LLMError(
                "GEMINI_API_KEY is not set. Add GEMINI_API_KEY=... to .env "
                "(get one at https://aistudio.google.com/apikey), or choose the Ollama provider."
            )
        return init_chat_model(model, model_provider="google_genai", temperature=0, google_api_key=key)
    if provider in ("openai", "openai2"):
        from genbi.llm import openai_base_url, openai_key

        return init_chat_model(
            model, model_provider="openai", temperature=0, api_key=openai_key(provider), base_url=openai_base_url(provider)
        )
    if provider == "anthropic":
        from genbi.llm import anthropic_key

        # No temperature: recent Claude models reject some sampling parameters.
        return init_chat_model(model, model_provider="anthropic", api_key=anthropic_key(), max_tokens=4096)
    host = os.getenv("OLLAMA_HOST")
    return init_chat_model(model, model_provider="ollama", temperature=0, **({"base_url": host} if host else {}))
