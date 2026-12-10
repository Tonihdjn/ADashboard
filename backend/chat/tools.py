"""The three tools every mode uses (Gen BI, Document RAG, DB lookup). Built once.

Each returns ``(text, artifact)``: the text goes to the model, the artifact (a dashboard,
SOP sources, or records) rides on the ToolMessage so the UI can render it without the
model ever seeing the raw JSON. The docstrings are routing instructions for the model.

Rules: read-only, output is clipped, errors come back as text (never raised, so one failing
tool cannot kill the run). Request context (dataset, provider, ...) is read from
``config["configurable"]``.
"""
from __future__ import annotations

import json

from langchain_core.runnables import RunnableConfig
from langchain.tools import ToolRuntime
from langchain_core.tools import tool

from backend import rag, records
from backend.chat.config import MAX_TOOL_CHARS

NO_SOP = "No relevant SOP section was found."
SHOWN_ROWS = 15  # rows of each table the model sees; the UI gets the full panel


def _clip(text: str) -> str:
    return text if len(text) <= MAX_TOOL_CHARS else text[:MAX_TOOL_CHARS] + "\n...(truncated)"


def _request(config: RunnableConfig | None) -> dict:
    cfg = (config or {}).get("configurable", {})
    return {k: cfg[k] for k in ("dataset_id", "source", "index", "provider", "model") if cfg.get(k)}


def _fail(exc: Exception) -> tuple[str, None]:
    return f"Error: {getattr(exc, 'detail', exc)}", None


def bi_text(result: dict, chart: bool = True) -> str:
    lines = [f"Dashboard: {result['spec'].get('title', '')}"]
    for item in result["panels"]:
        name = item["panel"].get("title") or item["panel"].get("metric") or item["panel"].get("type")
        if item["kind"] == "metric":
            lines.append(f"- {name}: {item.get('value')}")
        elif item["kind"] == "frame":
            all_rows = item.get("rows") or []
            rows = json.dumps(all_rows[:SHOWN_ROWS], ensure_ascii=False, default=str)
            where = "the chart shown to the user has all of them" if chart else "no chart is shown"
            more = f" (first {SHOWN_ROWS} of {len(all_rows)} rows; {where})" if len(all_rows) > SHOWN_ROWS else ""
            lines.append(f"- {name}{more}: {rows}")
        elif item["kind"] == "error":
            lines.append(f"- {name}: error {item.get('error')}")
    lines.append("A chart of this is shown under your answer." if chart else "No chart is shown: answer in words.")
    return "\n".join(lines)


@tool(response_format="content_and_artifact")
def gen_bi(question: str, config: RunnableConfig, chart: bool = False) -> tuple[str, dict | None]:
    """Analytics on the sales data: aggregations, trends, period comparisons, rankings.
    Use it for questions whose answer is a computed number (total, average, per category
    or month). Do NOT use it to look up the details of one specific record.

    chart: true ONLY when the user asks to see a chart, graph, dashboard or visual
    ("tampilkan", "grafik", "visualisasi", "buat dashboard", "chart"), or when the answer is a
    long series (e.g. a trend over many days or months) that is hard to read as text.
    Leave it false for a single figure, a short ranking, or a narrative/analysis question:
    the numbers come back either way, only the on-screen chart changes."""
    from backend import app as api  # lazy: app imports this package

    try:
        result = api.generate(api.GenerateRequest(question=question, **_request(config)))
    except Exception as exc:  # noqa: BLE001 - reported to the model as text
        return _fail(exc)
    result = {k: v for k, v in result.items() if k != "raw"}
    return _clip(bi_text(result, chart)), ({"kind": "bi", **result} if chart else None)


def _sources_before(runtime) -> int:
    """Highest source number already given this turn, so a second doc_rag call goes on at [4]."""
    messages = ((getattr(runtime, "state", None) or {}).get("messages")) or []
    start = max((i for i, m in enumerate(messages) if getattr(m, "type", "") == "human"), default=-1)
    used = [
        s.get("n", 0)
        for m in messages[start + 1 :]
        if getattr(m, "type", "") == "tool" and isinstance(getattr(m, "artifact", None), dict)
        and m.artifact.get("kind") == "sop"
        for s in m.artifact.get("sources", [])
    ]
    return max(used, default=0)


@tool(response_format="content_and_artifact")
def doc_rag(query: str, runtime: ToolRuntime) -> tuple[str, dict | None]:
    """Search unstructured documents: SOPs, policies, contracts. Returns numbered excerpts
    with the document name and page. Put the number in square brackets right after every
    fact you take from an excerpt, e.g. "... within 5 seconds [1]." Use only the numbers given."""
    try:
        hits = rag.search(query)
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)
    if not hits:
        return NO_SOP, None
    offset = _sources_before(runtime)
    sources = [{**s, "n": s["n"] + offset} for s in rag.sources(hits)]
    text = "\n\n".join(f"[{s['n']}] {h['filename']} p.{h['page']}: {h['text']}" for s, h in zip(sources, hits))
    return _clip(text), {"kind": "sop", "sources": sources}


@tool(response_format="content_and_artifact")
def db_rag(query: str, config: RunnableConfig) -> tuple[str, dict | None]:
    """Explore the data row by row: look up or list records (a receipt and its items,
    products with price and HPP, customers with total spend, the biggest transactions,
    monthly target vs actual per category). Filters and sorts; at most 50 rows. Do NOT use
    it for totals, averages or trends over many rows (use gen_bi), and never add its rows up."""
    try:
        found = records.lookup(query, _request(config))
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)
    return _clip(found["answer"]), {"kind": "db", "table": found["table"], "rows": found["rows"]}


TOOLS = {"bi": gen_bi, "sop": doc_rag, "db": db_rag}
ALL_TOOLS = [gen_bi, doc_rag, db_rag]
