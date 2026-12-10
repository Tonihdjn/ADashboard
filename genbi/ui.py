"""Streamlit page for Gen BI."""
from __future__ import annotations

import hashlib
import json
import os

import pandas as pd
import streamlit as st

from . import fallback
from .charts import render_panel
from .engine import (
    OpenSearchBackend,
    PandasBackend,
    build_schema,
    make_opensearch_client,
    schema_from_opensearch,
)
from .llm import (
    DEFAULT_PROVIDER,
    default_model,
    generate_valid_spec,
)
from .spec import SpecError, normalize_spec

EXAMPLES = [
    "Create a sales dashboard: daily revenue trend, top 5 products, and revenue share by category",
    "Show KPIs for total revenue, number of transactions, and average spend per receipt",
    "Analyze peak hours: average products per hour and the daily transaction trend",
    "Customer segmentation by cluster",
]


def _env_provider() -> str:
    provider = (os.getenv("GENBI_PROVIDER") or DEFAULT_PROVIDER).strip().lower()
    return provider if provider in {"gemini", "ollama"} else DEFAULT_PROVIDER


def _init_state(df: pd.DataFrame | None) -> None:
    provider = _env_provider()
    defaults = {
        "genbi_prompt": "",
        "genbi_spec": None,
        "genbi_question": "",
        "genbi_raw": "",
        "genbi_error": "",
        "genbi_schema": None,
        "genbi_schema_key": None,
        "genbi_index": os.getenv("OPENSEARCH_INDEX", "sales-transactions"),
        "genbi_provider": "Gemini" if provider == "gemini" else "Ollama",
        "genbi_gemini_model": default_model("gemini"),
        "genbi_ollama_model": default_model("ollama"),
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value
    if "genbi_source" not in st.session_state:
        st.session_state["genbi_source"] = (
            "CSV upload" if df is not None else "OpenSearch"
        )


def _backend_and_schema(source: str, df: pd.DataFrame | None):
    if source == "OpenSearch":
        index = (st.session_state.genbi_index or "").strip()
        if not index:
            raise RuntimeError("The OpenSearch index name is empty.")
        client = make_opensearch_client()
        key = ("opensearch", index)
        if (
            st.session_state.get("genbi_schema_key") != key
            or not st.session_state.get("genbi_schema")
        ):
            st.session_state.genbi_schema = schema_from_opensearch(client, index)
            st.session_state.genbi_schema_key = key
        schema = st.session_state.genbi_schema
        return OpenSearchBackend(client, index, schema), schema

    if df is None:
        raise RuntimeError("No CSV has been uploaded yet.")
    key = ("csv", id(df), len(df))
    if (
        st.session_state.get("genbi_schema_key") != key
        or not st.session_state.get("genbi_schema")
    ):
        st.session_state.genbi_schema = build_schema(df)
        st.session_state.genbi_schema_key = key
    return PandasBackend(df), st.session_state.genbi_schema


def _render_sidebar(df: pd.DataFrame | None) -> str:
    with st.sidebar:
        st.divider()
        st.subheader("Gen BI")
        st.radio(
            "Data source",
            ["CSV upload", "OpenSearch"],
            key="genbi_source",
        )
        if st.session_state.genbi_source == "OpenSearch":
            st.text_input(
                "OpenSearch index",
                key="genbi_index",
                help="The index loaded by the ETL, e.g. sales-transactions.",
            )
        st.radio(
            "LLM provider",
            ["Gemini", "Ollama"],
            key="genbi_provider",
            help="Gemini is the default. Use Ollama to run a local model.",
        )
        if st.session_state.genbi_provider == "Gemini":
            st.text_input(
                "Gemini model",
                key="genbi_gemini_model",
                help="Examples: gemini-2.5-flash, gemini-2.5-pro.",
            )
            if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
                st.caption("⚠️ GEMINI_API_KEY is not set in .env / the environment.")
        else:
            st.text_input(
                "Ollama model",
                key="genbi_ollama_model",
                help="Examples: granite3-dense:2b, qwen2.5:7b, llama3.1:8b.",
            )
        if st.button("Refresh schema", width="stretch"):
            st.session_state.genbi_schema = None
            st.session_state.genbi_schema_key = None
            st.rerun()
    return st.session_state.genbi_source


def _generate(
    question: str,
    source: str,
    df: pd.DataFrame | None,
) -> None:
    st.session_state.genbi_error = ""
    st.session_state.genbi_raw = ""
    provider = (st.session_state.get("genbi_provider") or "Gemini").lower()
    model = (
        st.session_state.get("genbi_gemini_model")
        if provider == "gemini"
        else st.session_state.get("genbi_ollama_model")
    )
    try:
        _, schema = _backend_and_schema(source, df)
        try:
            spec, raw = generate_valid_spec(
                question, schema, model=model, provider=provider
            )
            st.session_state.genbi_raw = raw
        except Exception as exc:  # noqa: BLE001 - LLM/network/model errors
            st.session_state.genbi_raw = getattr(exc, "raw", "")
            # Keep the demo alive when Ollama is not running.
            spec = normalize_spec(fallback.generate_spec(question, schema), schema)
            st.session_state.genbi_error = (
                "The LLM failed; the dashboard was built by the rule-based generator. "
                f"Details: {exc}"
            )
        st.session_state.genbi_spec = spec
        st.session_state.genbi_question = question
    except Exception as exc:  # noqa: BLE001 - surface any backend/schema error
        st.session_state.genbi_spec = None
        st.session_state.genbi_error = str(exc)


def _render_spec(
    spec: dict,
    source: str,
    df: pd.DataFrame | None,
) -> None:
    try:
        backend, schema = _backend_and_schema(source, df)
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not set up the backend: {exc}")
        return

    st.header(spec.get("title") or "Gen BI Dashboard")
    if spec.get("description"):
        st.caption(spec["description"])
    if st.session_state.genbi_question:
        st.caption(f"Question: {st.session_state.genbi_question}")

    panels = spec.get("panels", [])
    if len(panels) == 1:
        grid = [st.container()]
    else:
        grid = st.columns(2)

    for i, panel in enumerate(panels):
        with grid[i % len(grid)]:
            st.markdown(f"#### {panel.get('title', f'Panel {i + 1}')}")
            meta = [panel["type"], panel["agg"]]
            if panel.get("dimension"):
                meta.append(panel["dimension"])
            if panel.get("metric"):
                meta.append(panel["metric"])
            st.caption(" · ".join(meta))
            try:
                result = backend.run(panel)
                render_panel(panel, result)
            except Exception as exc:  # noqa: BLE001
                st.error(f"The panel failed to render: {exc}")

    with st.expander("Spec JSON (editable)"):
        spec_digest = hashlib.md5(
            json.dumps(spec, sort_keys=True).encode("utf-8")
        ).hexdigest()[:12]
        with st.form(f"genbi_edit_form_{spec_digest}"):
            edited = st.text_area(
                "Spec",
                value=json.dumps(spec, indent=2, ensure_ascii=False),
                height=320,
            )
            apply_edit = st.form_submit_button(
                "Apply edit", width="stretch"
            )
        if apply_edit:
            try:
                new_spec = normalize_spec(json.loads(edited), schema)
                st.session_state.genbi_spec = new_spec
                st.rerun()
            except (json.JSONDecodeError, SpecError) as exc:
                st.error(f"Invalid spec: {exc}")
        st.download_button(
            "Download spec",
            data=json.dumps(spec, indent=2, ensure_ascii=False),
            file_name="genbi_dashboard.json",
            mime="application/json",
            width="stretch",
        )

    if st.session_state.genbi_raw:
        with st.expander("Raw output LLM"):
            st.code(st.session_state.genbi_raw)

    if st.button("Clear dashboard", key="genbi_clear"):
        st.session_state.genbi_spec = None
        st.session_state.genbi_raw = ""
        st.session_state.genbi_error = ""
        st.session_state.genbi_question = ""
        st.rerun()


def render_page(df: pd.DataFrame | None = None) -> None:
    _init_state(df)
    st.title("✨ Gen BI — Automated Dashboard")
    st.caption(
        "Ask in natural language. The LLM drafts a dashboard spec, the spec is "
        "strictly validated, then charts are rendered automatically from CSV or OpenSearch."
    )

    source = _render_sidebar(df)

    st.markdown("**Example questions**")
    example_columns = st.columns(2)
    for i, example in enumerate(EXAMPLES):
        if example_columns[i % 2].button(
            example,
            key=f"genbi_example_{i}",
            width="stretch",
        ):
            st.session_state.genbi_prompt = example
            st.rerun()

    with st.form("genbi_form"):
        question = st.text_area(
            "Question / dashboard instruction",
            key="genbi_prompt",
            height=100,
            placeholder=(
                "Example: Create a dashboard with the daily revenue trend, top 5 products, "
                "and revenue share by category"
            ),
        )
        submitted = st.form_submit_button(
            "Generate dashboard", type="primary", width="stretch"
        )

    if submitted:
        clean_question = (question or "").strip()
        if not clean_question:
            st.warning("Type a question first.")
        else:
            with st.spinner("Building the dashboard..."):
                _generate(clean_question, source, df)

    if st.session_state.genbi_error:
        st.warning(st.session_state.genbi_error)

    spec = st.session_state.genbi_spec
    if not spec:
        st.info("No dashboard yet. Pick an example or type a question above.")
        with st.expander("How does Gen BI work?"):
            st.markdown(
                """
1. **LLM planner** (Ollama or Gemini) turns the question into a JSON spec.
2. **Validator** only allows safe columns, aggregations, charts, and filters.
3. **Backend** runs the spec on pandas (CSV) or OpenSearch (query DSL).
4. **Renderer** draws line/bar/pie/scatter/metric/table/heatmap panels.

The LLM never executes code. Every query is built from the validated spec,
so prompt injection cannot run SQL/PPL/Python.
"""
            )
        return

    st.divider()
    _render_spec(spec, source, df)
