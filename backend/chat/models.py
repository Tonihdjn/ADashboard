"""Chat model factory. Provider and model come from each request (UI selector)."""
from __future__ import annotations

import os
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
    host = os.getenv("OLLAMA_HOST")
    return init_chat_model(model, model_provider="ollama", temperature=0, **({"base_url": host} if host else {}))
