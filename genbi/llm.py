"""LLM-backed planner: natural language -> validated dashboard spec.

Gemini is the default provider (``google-genai``); Ollama is supported as an
optional local provider. Either way, the LLM is treated as an untrusted
planner: its output is parsed, validated against the real schema, and retried
once with the validation errors. If that still fails, the caller can fall back
to :mod:`genbi.fallback`.
"""
from __future__ import annotations

import ast
import json
import logging
import os
import re
from typing import Any

from .spec import SpecError, normalize_spec

logger = logging.getLogger(__name__)

DEFAULT_PROVIDER = "gemini"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_OLLAMA_MODEL = "granite3-dense:2b"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-4-6"
# openai2 = the same OpenAI-compatible API with a second key (OPENAI_API_KEY_2), e.g. another
# Groq account whose quota is still free. OPENAI_BASE_URL_2 defaults to OPENAI_BASE_URL.
PROVIDERS = {"gemini", "ollama", "openai", "openai2", "anthropic"}

# Backwards-compatible alias (the default planner used to be Ollama).
DEFAULT_MODEL = DEFAULT_GEMINI_MODEL

SYSTEM_PROMPT = """You are Gen BI Planner, an expert at turning business questions
(usually English) into a JSON dashboard specification.

Return ONLY a JSON object. No markdown, no comments, no explanation.

JSON shape:
{
  "title": "short dashboard title",
  "description": "one sentence",
  "panels": [
    {
      "title": "short panel title",
      "type": "line|area|bar|pie|scatter|metric|table|heatmap",
      "dimension": "column name or null",
      "metric": "column name or null",
      "agg": "sum|mean|count|nunique|min|max|median|raw",
      "series": "optional column name or null",
      "time_grain": "hour|day|week|month|year or null",
      "filters": [{"field": "column", "op": "eq|neq|gt|gte|lt|lte|in|not_in|contains|between", "value": "..."}, {"field": "date column", "relative": "today|yesterday|last_7_days|last_30_days|this_week|this_month|last_month|this_year"}],
      "sort": "asc|desc|null",
      "limit": 100,
      "options": {"format": "currency|number|percent", "donut": false, "stacked": false, "horizontal": false}
    }
  ]
}

RULES:
- Use ONLY columns from SCHEMA. Use the exact column names.
- Never invent columns, aggregations, or chart types.
- "revenue/sales/income/turnover" -> metric "Total_harga" (or the revenue column), agg "sum".
- "units/quantity/items sold" -> metric "Jumlah Produk", agg "sum".
- "transactions/receipts/orders" -> metric "ID Struk", agg "nunique".
- "customers" -> metric "Nama Pelanggan" (or "ID Struk") with agg "nunique".
- "trend/daily/monthly/over time" -> type "line", dimension the datetime column, time_grain "day" (or "month").
- "top/best selling/ranking" -> type "bar" or "pie", sort "desc", limit 5-10.
- "share/proportion/percentage" -> type "pie".
- "KPI/total/summary" -> type "metric" with dimension null.
- "per hour/by hour" -> dimension the hour column (integer), type "line", sort "asc", limit 24.
- "by day of week/busiest day/per weekday" -> dimension the datetime column, time_grain "weekday", type "bar", sort "desc".
- If the user asks for a dashboard, return 3-6 panels.
- If the user asks for one chart, return 1 panel.
- For scatter: dimension is x, metric is y, agg MUST be "raw".
- For a raw table: dimension null, metric null, agg "raw".
- For pie: do not use series.
- For heatmap: dimension and series are required.
- Filters must be simple field/op/value objects. Dates use ISO "YYYY-MM-DD".
- For a relative period ("today", "yesterday", "last 7 days", "this month", "last month", "this year") use {"field": <date column>, "relative": <name>} instead of dates, so the dashboard stays current. Use fixed dates only when the user names a specific date or month.
- Do not use SQL, PPL, Python, or expressions anywhere."""


class LLMError(RuntimeError):
    """Raised when the LLM cannot produce a valid spec."""

    def __init__(self, message: str, raw: str = ""):
        super().__init__(message)
        self.raw = raw


def _examples(schema: dict) -> str:
    names = {
        str(column["name"]).lower(): str(column["name"])
        for column in schema.get("columns", [])
    }

    def pick(*aliases: str) -> str | None:
        for alias in aliases:
            if alias in names:
                return names[alias]
        return None

    ts = pick("tanggal & waktu", "timestamp", "tanggal", "date")
    revenue = pick("total_harga", "total harga", "omset", "revenue", "penjualan")
    quantity = pick("jumlah produk", "quantity", "qty")
    product = pick("nama produk", "product", "produk")
    category = pick("kategori", "category")
    receipt = pick("id struk", "receipt_id", "struk")
    hour = pick("jam", "hour")

    if not (ts and revenue):
        return ""

    example_one = {
        "title": "Sales Overview",
        "description": "Daily revenue, top products, and category share.",
        "panels": [
            {
                "title": "Daily Revenue",
                "type": "line",
                "dimension": ts,
                "metric": revenue,
                "agg": "sum",
                "time_grain": "day",
                "sort": "asc",
                "limit": 5000,
            },
            {
                "title": "Top Products",
                "type": "bar",
                "dimension": product or category,
                "metric": quantity or revenue,
                "agg": "sum",
                "sort": "desc",
                "limit": 8,
            },
            {
                "title": "Revenue by Category",
                "type": "pie",
                "dimension": category or product,
                "metric": revenue,
                "agg": "sum",
                "sort": "desc",
                "limit": 12,
                "options": {"donut": True, "format": "currency"},
            },
        ],
    }
    examples = [example_one]

    kpi_panels = [
        {
            "title": "Total Revenue",
            "type": "metric",
            "dimension": None,
            "metric": revenue,
            "agg": "sum",
            "options": {"format": "currency"},
        }
    ]
    if receipt:
        kpi_panels.append(
            {
                "title": "Transactions",
                "type": "metric",
                "dimension": None,
                "metric": receipt,
                "agg": "nunique",
            }
        )
    examples.append(
        {
            "title": "KPI Summary",
            "description": "Headline numbers.",
            "panels": kpi_panels,
        }
    )

    if hour:
        examples.append(
            {
                "title": "Hourly Activity",
                "description": "Average quantity by hour of day.",
                "panels": [
                    {
                        "title": "Average Quantity per Hour",
                        "type": "line",
                        "dimension": hour,
                        "metric": quantity,
                        "agg": "mean" if quantity else "count",
                        "sort": "asc",
                        "limit": 24,
                    }
                ],
            }
        )

    return "\n\n".join(
        "EXAMPLE:\n" + json.dumps(example, ensure_ascii=False, indent=2)
        for example in examples
    )


def _build_user_prompt(question: str, schema: dict) -> str:
    schema_text = json.dumps(schema, ensure_ascii=False, indent=2)
    examples = _examples(schema)
    parts = [
        "SCHEMA:",
        schema_text,
    ]
    if examples:
        parts.extend(["", examples])
    parts.extend(
        [
            "",
            "QUESTION:",
            question.strip(),
            "",
            "Return ONLY the JSON object.",
        ]
    )
    return "\n".join(parts)


def _response_content(response: Any) -> str:
    if isinstance(response, dict):
        message = response.get("message") or {}
        if isinstance(message, dict):
            return str(message.get("content") or "")
        return str(getattr(message, "content", "") or "")
    message = getattr(response, "message", None)
    if message is not None:
        if isinstance(message, dict):
            return str(message.get("content") or "")
        return str(getattr(message, "content", "") or "")
    return str(response)


def _ollama_client():
    try:
        import ollama
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise LLMError(
            "The 'ollama' package is not installed. Run: pip install ollama"
        ) from exc

    host = os.getenv("OLLAMA_HOST")
    try:
        return ollama.Client(host=host) if host else ollama.Client()
    except Exception as exc:  # pragma: no cover
        raise LLMError(f"Could not create the Ollama client: {exc}") from exc


def _ollama_chat(messages: list[dict], model: str, force_json: bool = True) -> str:
    client = _ollama_client()
    kwargs = {
        "model": model,
        "messages": messages,
        "options": {"temperature": 0},
    }
    if force_json:
        kwargs["format"] = "json"
    try:
        response = client.chat(**kwargs)
    except TypeError:
        # Older ollama-python versions do not accept format="json".
        kwargs.pop("format", None)
        response = client.chat(**kwargs)
    except Exception as exc:  # pragma: no cover - network/model errors
        raise LLMError(
            f"Ollama did not respond. Make sure the Ollama server is running and model '{model}' has been pulled. Details: {exc}"
        ) from exc
    return _response_content(response)


# ---------------------------------------------------------------------------
# Provider selection
# ---------------------------------------------------------------------------


def resolve_provider(provider: str | None = None) -> str:
    """Return a valid provider name, using GENBI_PROVIDER as the default."""
    value = (
        provider or os.getenv("GENBI_PROVIDER") or DEFAULT_PROVIDER
    ).strip().lower()
    if value not in PROVIDERS:
        raise LLMError(
            f"Unknown LLM provider '{value}'. Choose from: {sorted(PROVIDERS)}."
        )
    return value


def default_model(provider: str | None = None) -> str:
    """Default model for a provider, overridable from the environment."""
    name = resolve_provider(provider)
    if name == "gemini":
        return os.getenv("GENBI_GEMINI_MODEL") or DEFAULT_GEMINI_MODEL
    if name in ("openai", "openai2"):
        return os.getenv("GENBI_OPENAI_MODEL") or DEFAULT_OPENAI_MODEL
    if name == "anthropic":
        return os.getenv("GENBI_ANTHROPIC_MODEL") or DEFAULT_ANTHROPIC_MODEL
    return (
        os.getenv("GENBI_OLLAMA_MODEL")
        or os.getenv("GENBI_MODEL")
        or DEFAULT_OLLAMA_MODEL
    )


# ---------------------------------------------------------------------------
# Gemini provider (google-genai SDK)
# ---------------------------------------------------------------------------

_CLIENTS: dict[str, Any] = {}


def _gemini_api_key() -> str:
    return (
        os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
    ).strip()


def _gemini_sdk():
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise LLMError(
            "The 'google-genai' package is not installed. Run: pip install google-genai"
        ) from exc
    return genai, types


def _gemini_client(api_key: str):
    client = _CLIENTS.get(api_key)
    if client is not None:
        return client
    genai, _types = _gemini_sdk()
    try:
        client = genai.Client(api_key=api_key)
    except Exception as exc:  # pragma: no cover - depends on SDK
        raise LLMError(f"Could not create the Gemini client: {exc}") from exc
    _CLIENTS[api_key] = client
    return client


def _gemini_chat(messages: list[dict], model: str, force_json: bool = True) -> str:
    api_key = _gemini_api_key()
    if not api_key:
        raise LLMError(
            "GEMINI_API_KEY is not set. Add GEMINI_API_KEY=... to .env "
            "(get one at https://aistudio.google.com/apikey)."
        )

    _genai, types = _gemini_sdk()

    system_parts = [
        str(message.get("content") or "")
        for message in messages
        if message.get("role") == "system"
    ]
    contents = []
    for message in messages:
        role = message.get("role")
        if role == "system":
            continue
        text = str(message.get("content") or "")
        if not text:
            continue
        contents.append(
            {
                "role": "model" if role == "assistant" else "user",
                "parts": [{"text": text}],
            }
        )

    config = types.GenerateContentConfig(
        temperature=0,
        response_mime_type="application/json" if force_json else "text/plain",
        system_instruction="\n\n".join(system_parts) or None,
    )

    try:
        response = _gemini_client(api_key).models.generate_content(
            model=model,
            contents=contents,
            config=config,
        )
    except LLMError:
        raise
    except Exception as exc:  # pragma: no cover - network/model errors
        raise LLMError(
            "Gemini did not respond. Check GEMINI_API_KEY, the quota, and "
            f"model '{model}'. Details: {exc}"
        ) from exc

    text = getattr(response, "text", None)
    if not text:
        raise LLMError("Gemini returned an empty response.")
    return str(text)


def openai_key(provider: str = "openai") -> str:
    """API key for ``openai`` (OPENAI_API_KEY) or ``openai2`` (OPENAI_API_KEY_2)."""
    var = "OPENAI_API_KEY_2" if provider == "openai2" else "OPENAI_API_KEY"
    key = (os.getenv(var) or "").strip()
    if not key:
        raise LLMError(f"{var} is not set. Add it to .env or the platform variables.")
    return key


def openai_base_url(provider: str = "openai") -> str:
    """OpenAI-compatible base URL (``.../v1``), accepting a full ``/chat/completions`` URL too."""
    second = os.getenv("OPENAI_BASE_URL_2") if provider == "openai2" else None
    url = (second or os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1").strip().rstrip("/")
    return url.removesuffix("/chat/completions")


def _openai_chat(messages: list[dict], model: str, force_json: bool = True, provider: str = "openai") -> str:
    import httpx

    key = openai_key(provider)
    body = {"model": model, "messages": messages, "temperature": 0}
    try:
        for use_json in (force_json, False):
            payload = {**body, **({"response_format": {"type": "json_object"}} if use_json else {})}
            resp = httpx.post(
                f"{openai_base_url(provider)}/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json=payload,
                timeout=120,
            )
            # Some gateways reject response_format; retry once without it.
            if resp.status_code == 400 and use_json:
                continue
            resp.raise_for_status()
            break
        text = resp.json()["choices"][0]["message"]["content"]
    except Exception as exc:  # pragma: no cover - network/model errors
        raise LLMError(f"OpenAI-compatible API failed for model {model!r}. Details: {exc}") from exc
    if not text:
        raise LLMError("The model returned an empty response.")
    return str(text)


def anthropic_key() -> str:
    key = (os.getenv("ANTHROPIC_API_KEY") or "").strip()
    if not key:
        raise LLMError("ANTHROPIC_API_KEY is not set. Add ANTHROPIC_API_KEY=... to .env (console.anthropic.com).")
    return key


def _anthropic_chat(messages: list[dict], model: str, force_json: bool = True) -> str:
    import httpx

    # force_json is unused: the Messages API has no JSON mode, the prompt asks for JSON and parse_json copes.
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    body = {
        "model": model,
        "max_tokens": 4096,
        "messages": [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] != "system"],
        **({"system": system} if system else {}),
    }
    try:
        resp = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": anthropic_key(), "anthropic-version": "2023-06-01"},
            json=body,
            timeout=120,
        )
        resp.raise_for_status()
        text = "".join(b.get("text", "") for b in resp.json()["content"] if b.get("type") == "text")
    except LLMError:
        raise
    except Exception as exc:  # pragma: no cover - network/model errors
        raise LLMError(f"Anthropic API failed for model {model!r}. Details: {exc}") from exc
    if not text:
        raise LLMError("The model returned an empty response.")
    return text


def _chat_once(
    messages: list[dict],
    model: str,
    force_json: bool,
    name: str,
) -> str:
    if not os.getenv("LANGFUSE_PUBLIC_KEY"):
        return _chat_raw(messages, model, force_json, name)
    # Langfuse: record this direct call (dashboard spec, record lookup) as a generation.
    from langfuse import get_client

    with get_client().start_as_current_observation(
        as_type="generation", name=f"genbi:{name}", model=model, input=messages
    ) as generation:
        try:
            text = _chat_raw(messages, model, force_json, name)
        except LLMError as exc:
            generation.update(level="ERROR", status_message=str(exc)[:500])
            raise
        generation.update(output=text)
        return text


def _chat_raw(
    messages: list[dict],
    model: str,
    force_json: bool,
    name: str,
) -> str:
    if name == "gemini":
        return _gemini_chat(messages, model, force_json)
    if name in ("openai", "openai2"):
        return _openai_chat(messages, model, force_json, name)
    if name == "anthropic":
        return _anthropic_chat(messages, model, force_json)
    return _ollama_chat(messages, model, force_json)


def fallback_targets() -> list[tuple[str, str]]:
    """Models to try in order when the primary fails: GENBI_FALLBACKS="provider:model,provider:model"."""
    targets = []
    for item in (os.getenv("GENBI_FALLBACKS") or "").split(","):
        provider, _, model = item.strip().partition(":")
        if provider.strip():
            name = resolve_provider(provider.strip())
            targets.append((name, model.strip() or default_model(name)))
    return targets


def _chat(
    messages: list[dict],
    model: str,
    force_json: bool = True,
    provider: str | None = None,
) -> str:
    """One LLM call; on failure (quota, outage, bad key) try each fallback model in order."""
    name = resolve_provider(provider)
    try:
        return _chat_once(messages, model, force_json, name)
    except LLMError as exc:
        errors = [f"{name}/{model}: {exc}"]
        for fb_name, fb_model in fallback_targets():
            if (fb_name, fb_model) == (name, model):
                continue
            logger.warning("LLM failed (%s), trying fallback %s/%s", errors[-1][:200], fb_name, fb_model)
            try:
                return _chat_once(messages, fb_model, force_json, fb_name)
            except LLMError as fb_exc:
                errors.append(f"{fb_name}/{fb_model}: {fb_exc}")
        if len(errors) == 1:
            raise
        raise LLMError("All models failed. " + " | ".join(e[:300] for e in errors)) from exc


def parse_json(text: str) -> Any:
    """Parse JSON from a model that may wrap it in markdown or add commas."""
    if not isinstance(text, str):
        raise TypeError("Output LLM bukan teks.")
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("No JSON object found in the LLM output.")
    payload = cleaned[start : end + 1]
    # Common small-model mistake: trailing commas.
    payload = re.sub(r",\s*([}\]])", r"\1", payload)
    try:
        return json.loads(payload)
    except json.JSONDecodeError:
        # Some models emit Python-style single quotes.
        try:
            return ast.literal_eval(payload)
        except (ValueError, SyntaxError) as exc:
            raise ValueError(f"Invalid JSON: {exc}") from exc


def _repair_prompt(question: str, schema: dict, raw: str, error: str) -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": _build_user_prompt(question, schema)},
        {"role": "assistant", "content": raw},
        {
            "role": "user",
            "content": (
                "The previous JSON was invalid: "
                f"{error}\n"
                "Fix it and return ONLY a valid JSON object. "
                "Do not add any explanation."
            ),
        },
    ]


def generate_valid_spec(
    question: str,
    schema: dict,
    model: str | None = None,
    provider: str | None = None,
) -> tuple[dict, str]:
    """Ask the configured LLM for a spec and validate it.

    Uses Gemini by default (or Ollama when ``provider="ollama"``), with one
    repair attempt before raising :class:`LLMError`.

    Returns:
        (normalized_spec, raw_model_output)
    """
    name = resolve_provider(provider)
    model = model or default_model(name)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": _build_user_prompt(question, schema)},
    ]
    raw = _chat(messages, model, provider=name)
    try:
        return normalize_spec(parse_json(raw), schema), raw
    except (SpecError, TypeError, ValueError) as first_error:
        repaired_raw = _chat(
            _repair_prompt(question, schema, raw, str(first_error)),
            model,
            provider=name,
        )
        try:
            return normalize_spec(parse_json(repaired_raw), schema), repaired_raw
        except (SpecError, TypeError, ValueError) as second_error:
            raise LLMError(
                f"The LLM did not produce a valid spec after 2 attempts: {second_error}",
                raw=repaired_raw,
            ) from second_error
