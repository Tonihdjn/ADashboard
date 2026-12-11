"""FastAPI wrapper around the existing Gen BI engine.

The Node.js UI talks to these endpoints. The LLM planner, spec validation,
pandas execution, and OpenSearch query building all stay in Python, so the
Streamlit app and the web app share exactly the same logic.

Run from the repository root:

    uvicorn backend.app:app --reload --port 8000
"""
from __future__ import annotations

import contextvars
import json
import os
import queue
import re
import threading
import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import httpx
import pandas as pd
from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi import Path as Path_
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - python-dotenv is optional at runtime
    pass
else:
    load_dotenv()

from backend import artifact_store, auth, db, rag
from backend.chat import service as chat_service
from backend.chat.schemas import EditedStep
from backend.db import jsonable
from genbi import fallback
from genbi.engine import (
    OpenSearchBackend,
    PandasBackend,
    build_schema,
    make_opensearch_client,
    schema_from_opensearch,
)
from genbi.llm import default_model, generate_valid_spec, resolve_provider
from genbi.spec import SpecError, normalize_spec
from pipelines import feeds
from pipelines import sales as sales_pipeline

MAX_DATASETS = 5
DATASETS: OrderedDict[str, pd.DataFrame] = OrderedDict()
DATASET_META: dict[str, dict] = {}

app = FastAPI(title="ADashboard API", version="0.1.0")


@app.exception_handler(db.DatabaseError)
@app.exception_handler(httpx.HTTPError)
def _supabase_down(_request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": f"Supabase is unreachable: {exc}"})

DEFAULT_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000"
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", DEFAULT_ORIGINS).split(",")
    if origin.strip()
]

PUBLIC_PATHS = {"/api/health", "/api/login"}
PUBLIC_GET = re.compile(r"/api/artifacts/[A-Za-z0-9]+")  # published links are meant to be shared


@app.middleware("http")
async def require_login(request: Request, call_next):
    """Every /api route needs the demo login, except health, login, and published links."""
    path = request.url.path
    if not auth.enabled():
        request.state.user = auth.anonymous()
    elif (
        request.method == "OPTIONS"
        or not path.startswith("/api/")
        or path in PUBLIC_PATHS
        or (request.method == "GET" and PUBLIC_GET.fullmatch(path))
    ):
        request.state.user = None
    else:
        header = request.headers.get("authorization", "")
        # ?token= only for plain links (the SOP PDF viewer) that cannot send a header.
        token = header[7:] if header.lower().startswith("bearer ") else request.query_params.get("token", "")
        user = auth.read_token(token)
        if user is None:
            return JSONResponse(status_code=401, content={"detail": "Login required."})
        request.state.user = user
    return await call_next(request)


# Added after require_login so CORS wraps it and 401 responses keep the CORS headers.
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _remember(dataset_id: str, df: pd.DataFrame, meta: dict) -> None:
    """Cache a dataset in memory and keep the metadata in sync."""
    DATASETS[dataset_id] = df
    DATASET_META[dataset_id] = {**meta, "id": dataset_id}
    while len(DATASETS) > MAX_DATASETS:
        evicted, _ = DATASETS.popitem(last=False)
        DATASET_META.pop(evicted, None)


def store_dataset(df: pd.DataFrame, filename: str | None = None) -> str:
    dataset_id = os.urandom(6).hex()
    _remember(
        dataset_id,
        df,
        {
            "filename": filename or "dataset.csv",
            "row_count": int(len(df)),
            "column_count": int(df.shape[1]),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "storage": "memory",
        },
    )
    return dataset_id


GOLD_ID = "gold"
# shortcut: per-process cache, cleared on upload and reloaded after GOLD_TTL seconds, so
# runs loaded elsewhere (CLI, another worker) show up. Push the query to the database
# (or OpenSearch) once the table no longer fits comfortably in memory.
GOLD_TTL = float(os.getenv("GOLD_TTL_SECONDS") or 60)
_gold: pd.DataFrame | None = None
_gold_loaded = 0.0


def get_gold() -> pd.DataFrame:
    global _gold, _gold_loaded
    if _gold is None or time.monotonic() - _gold_loaded > GOLD_TTL:
        try:
            _gold = sales_pipeline.load_gold()
            _gold_loaded = time.monotonic()
        except Exception as exc:  # noqa: BLE001 - surface Supabase failures
            raise HTTPException(
                status_code=502, detail=f"Supabase is unreachable: {exc}"
            ) from exc
    if _gold.empty:
        raise HTTPException(
            status_code=404,
            detail="The sales data (gold) is still empty. Upload a CSV on the Upload page.",
        )
    return _gold


def get_dataset(dataset_id: str | None) -> pd.DataFrame:
    if dataset_id and dataset_id in DATASETS:
        return DATASETS[dataset_id]

    if dataset_id in (None, "", GOLD_ID) and db.is_enabled():
        return get_gold()

    if dataset_id and db.is_enabled():
        try:
            loaded = db.load_dataset(dataset_id)
        except Exception as exc:  # noqa: BLE001 - surface Supabase failures
            raise HTTPException(
                status_code=502, detail=f"Supabase is unreachable: {exc}"
            ) from exc
        if loaded is not None:
            frame, meta = loaded
            _remember(dataset_id, frame, {**meta, "storage": "supabase"})
            return frame

    raise HTTPException(
        status_code=404,
        detail=(
            "Dataset not found. Upload a CSV on the Upload page "
            "or through the /api/upload endpoint first."
        ),
    )


def resolve_backend(
    dataset_id: str | None,
    source: str,
    index: str | None,
):
    if source == "opensearch":
        client = make_opensearch_client()
        target_index = index or os.getenv("OPENSEARCH_INDEX", "sales-transactions")
        schema = schema_from_opensearch(client, target_index)
        return None, schema, OpenSearchBackend(client, target_index, schema)

    df = get_dataset(dataset_id)
    schema = build_schema(df)
    return df, schema, PandasBackend(df)


def serialize_panel(panel: dict, result) -> dict:
    payload: dict[str, Any] = {"panel": panel, "kind": result.kind}
    if result.kind == "metric":
        payload["value"] = jsonable(result.value)
        return payload

    frame = result.frame
    if frame is None:
        return payload

    if result.kind == "heatmap":
        payload["matrix"] = {
            "index": [str(value) for value in frame.index],
            "columns": [str(value) for value in frame.columns],
            "values": [
                [jsonable(value) for value in row] for row in frame.values.tolist()
            ],
        }
        return payload

    payload["rows"] = [
        {str(key): jsonable(value) for key, value in row.items()}
        for row in frame.to_dict("records")
    ]
    payload["columns"] = [str(column) for column in frame.columns]
    return payload


def run_panels(spec: dict, backend) -> list[dict]:
    panels = []
    for panel in spec["panels"]:
        try:
            result = backend.run(panel)
        except Exception as exc:  # noqa: BLE001 - report per panel
            panels.append(
                {
                    "panel": panel,
                    "kind": "error",
                    "error": f"The panel failed to run: {exc}",
                }
            )
            continue
        panels.append(serialize_panel(panel, result))
    return panels


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------


class GenerateRequest(BaseModel):
    question: str = Field(min_length=1)
    dataset_id: str | None = None
    source: Literal["csv", "opensearch"] = "csv"
    index: str | None = None
    provider: str | None = None
    model: str | None = None


class RunRequest(BaseModel):
    spec: dict
    dataset_id: str | None = None
    source: Literal["csv", "opensearch"] = "csv"
    index: str | None = None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@app.get("/api/health")
def health() -> dict:
    provider = (os.getenv("GENBI_PROVIDER") or "gemini").strip().lower()
    try:
        provider = resolve_provider(provider)
        model = default_model(provider)
    except Exception:  # noqa: BLE001 - health must never fail
        provider, model = "gemini", "gemini-2.5-flash"
    return {
        "status": "ok",
        "provider": provider,
        "model": model,
        "gemini_key": bool(
            os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        ),
    }


@app.post("/api/upload")
def upload(
    file: UploadFile = File(...),  # noqa: B008
    jenis: Literal["sales", "produk", "pelanggan", "target"] | None = None,
) -> dict:
    """Run an ingestion pipeline (bronze -> silver -> gold); the feed is detected unless ``jenis``.

    Only sales has the in-memory fallback below; the master and target feeds need Supabase.

    Without Supabase, or when the pipeline cannot reach it, the cleaned upload
    is kept in memory for this process so local development keeps working.
    """
    global _gold
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="The file must be a CSV.")
    data = file.file.read(sales_pipeline.MAX_CSV_BYTES + 1)
    if len(data) > sales_pipeline.MAX_CSV_BYTES:
        raise HTTPException(status_code=413, detail="The CSV is too large (max 50 MB).")

    try:
        kind = jenis or feeds.detect(feeds.headers_of(data)) or "sales"
    except sales_pipeline.PipelineError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if kind != "sales":
        if not db.is_enabled():
            raise HTTPException(
                status_code=400,
                detail="Uploading product, customer, and target masters needs Supabase (SUPABASE_URL and SUPABASE_SERVICE_KEY).",
            )
        try:
            result = feeds.ingest(file.filename, data, kind)
        except sales_pipeline.PipelineError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        preview = result.pop("preview")
        return {"jenis": kind, "run": result, "preview": preview, "storage": "supabase", "warning": ""}

    run, warning = None, ""
    if db.is_enabled():
        try:
            run = sales_pipeline.run(file.filename, data)
        except sales_pipeline.PipelineError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 - degrade to memory
            warning = (
                f"The ingestion pipeline failed: {exc}. "
                "The data is only kept temporarily in memory."
            )

    if run is not None:
        _gold = None
        uploaded = run.pop("frame")
        df, dataset_id, storage = get_gold(), GOLD_ID, "supabase"
    else:
        try:
            uploaded, _rows_in = sales_pipeline.clean(data)
        except sales_pipeline.PipelineError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        df, storage = uploaded, "memory"
        dataset_id = store_dataset(df, file.filename)

    preview = [
        {str(key): jsonable(value) for key, value in row.items()}
        for row in uploaded.head(8).to_dict("records")
    ]
    return {
        "jenis": "sales",
        "dataset_id": dataset_id,
        "schema": build_schema(df),
        "preview": preview,
        "storage": storage,
        "warning": warning,
        "run": run,
    }


@app.get("/api/upload/history")
def upload_history(pipeline: str | None = None, limit: int = 20) -> dict:
    """Recent ingest runs from ``ingest_runs``, newest first. ``pipeline`` filters by type."""
    if not db.is_enabled():
        return {"runs": []}
    limit = max(1, min(limit, 100))
    params: dict = {"select": "*", "order": "started_at.desc", "limit": str(limit)}
    if pipeline:
        params["pipeline"] = f"eq.{pipeline}"
    url, key = db.config()
    with db._use(None) as http:
        resp = http.get(
            f"{url}/rest/v1/ingest_runs",
            headers=db._headers(key),
            params=params,
        )
        db._raise(resp, "Listing ingest runs")
        rows = resp.json()
    return {"runs": rows}


@app.get("/api/customers")
def customers(limit: int = 100, offset: int = 0) -> dict:
    """Customers from ``dim_pelanggan``, sorted by total spend."""
    if not db.is_enabled():
        return {"customers": [], "total": 0}
    limit = max(1, min(limit, 500))
    url, key = db.config()
    with db._use(None) as http:
        resp = http.get(
            f"{url}/rest/v1/dim_pelanggan",
            headers={**db._headers(key), "Prefer": "count=exact"},
            params={
                "select": "id_pelanggan,nama_pelanggan,kontak,kota,tanggal_daftar,jumlah_transaksi,total_belanja,pertama_beli,terakhir_beli",
                "order": "total_belanja.desc",
                "limit": str(limit),
                "offset": str(offset),
            },
        )
        db._raise(resp, "Fetching customers")
        total = int(resp.headers.get("content-range", "*/0").split("/")[-1] or 0)
    return {"customers": resp.json(), "total": total}


@app.get("/api/reports/summary")
def reports_summary() -> dict:
    """Aggregate data for the reports page: category breakdown + daily totals."""
    if not db.is_enabled():
        return {"categories": [], "daily": []}
    url, key = db.config()
    with db._use(None) as http:
        r_cat = http.get(
            f"{url}/rest/v1/gold_ringkasan_kategori",
            headers=db._headers(key),
            params={"select": "kategori,jumlah_produk,total_omset", "order": "total_omset.desc"},
        )
        db._raise(r_cat, "Fetching category summary")
        r_daily = http.get(
            f"{url}/rest/v1/gold_penjualan_harian",
            headers=db._headers(key),
            params={"select": "tanggal,nominal_transaksi,banyak_transaksi", "order": "tanggal.asc"},
        )
        db._raise(r_daily, "Fetching daily summary")
    return {"categories": r_cat.json(), "daily": r_daily.json()}


@app.get("/api/schema")
def schema(
    dataset_id: str | None = None,
    source: Literal["csv", "opensearch"] = "csv",
    index: str | None = None,
) -> dict:
    _df, schema_body, _backend = resolve_backend(dataset_id, source, index)
    return {"schema": schema_body}


@app.post("/api/genbi/generate")
def generate(request: GenerateRequest) -> dict:
    _df, schema_body, backend = resolve_backend(
        request.dataset_id, request.source, request.index
    )
    provider = resolve_provider(request.provider)
    model = request.model or default_model(provider)

    warning = ""
    raw = ""
    try:
        spec, raw = generate_valid_spec(
            request.question,
            schema_body,
            model=model,
            provider=provider,
        )
    except Exception as exc:  # noqa: BLE001 - always fall back to a dashboard
        try:
            spec = normalize_spec(
                fallback.generate_spec(request.question, schema_body),
                schema_body,
            )
        except SpecError as fallback_error:
            raise HTTPException(
                status_code=422,
                detail=f"Could not build a dashboard: {fallback_error}",
            ) from fallback_error
        warning = (
            "The LLM failed; the dashboard was built by the rule-based generator. "
            f"Details: {exc}"
        )
        raw = str(getattr(exc, "raw", ""))

    return {
        "spec": spec,
        "panels": run_panels(spec, backend),
        "warning": warning,
        "raw": raw,
        "provider": provider,
        "model": model,
    }


@app.post("/api/genbi/run")
def run(request: RunRequest) -> dict:
    _df, schema_body, backend = resolve_backend(
        request.dataset_id, request.source, request.index
    )
    try:
        spec = normalize_spec(request.spec, schema_body)
    except SpecError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {"spec": spec, "panels": run_panels(spec, backend)}

# ---------------------------------------------------------------------------
# SOP documents + chat (RAG or Gen BI)
# ---------------------------------------------------------------------------


class ChatRequest(GenerateRequest):
    mode: Literal["standard", "deepdive", "multitask"] = "standard"
    # Omit to start a new conversation; send the returned id to continue it.
    session_id: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class PlanDecision(BaseModel):
    action: Literal["approve", "revise", "reject"]
    notes: str = Field(default="", max_length=1000)
    # Edited plan steps; only an approval may carry them (1 to 5 steps).
    steps: list[EditedStep] | None = Field(default=None, min_length=1, max_length=5)
    # The same request context as the chat turn that produced the plan.
    dataset_id: str | None = None
    source: Literal["csv", "opensearch"] = "csv"
    index: str | None = None
    provider: str | None = None
    model: str | None = None

@app.get("/api/sop")
def sop_list() -> dict:
    return {"documents": rag.list_docs()}


@app.post("/api/sop")
def sop_upload(file: UploadFile = File(...)) -> dict:  # noqa: B008
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="The file must be a PDF.")
    data = file.file.read(rag.MAX_PDF_BYTES + 1)
    try:
        return {"document": rag.add_pdf(file.filename, data)}
    except rag.RagError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/sop/{doc_id}/file")
def sop_file(doc_id: str) -> Response:
    found = rag.pdf_file(doc_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    filename, data = found  # filename is sanitized to [A-Za-z0-9._-] on upload
    return Response(
        data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )

@app.get("/api/sop/{doc_id}/text")
def sop_text(doc_id: str) -> dict:
    pages = rag.doc_text(doc_id)
    if pages is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return {"pages": pages}


@app.delete("/api/sop/{doc_id}")
def sop_delete(doc_id: str) -> dict:
    if not rag.delete(doc_id):
        raise HTTPException(status_code=404, detail="Document not found.")
    return {"deleted": doc_id}


SSE_KEEPALIVE = 15  # seconds between keep-alive comments on a quiet stream


def _respond(events, stream: bool):
    """SSE when ?stream=1 (progress events, then done), otherwise just the final response."""
    if not stream:
        try:
            return list(events)[-1]["response"]
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001 - e.g. the chat model or its API key
            raise HTTPException(status_code=502, detail=f"The chat failed: {exc}"[:400]) from exc

    def sse():
        # The agent runs in its own thread so this generator can send keep-alive comments while
        # a model call is slow: Railway's edge drops requests that send no bytes for ~60 s, and
        # Vercel's proxy wants a first byte within 2 minutes. The run also finishes (and is saved)
        # if the browser disconnects, so the UI can recover the answer from the history.
        updates: queue.Queue = queue.Queue()
        context = contextvars.copy_context()

        def run():
            try:
                for event in events:
                    updates.put(("event", event))
            except Exception as exc:  # noqa: BLE001 - the 200 header is already sent
                updates.put(("error", exc))
            finally:
                updates.put(("end", None))

        threading.Thread(target=context.run, args=(run,), daemon=True).start()
        yield ": open\n\n"
        while True:
            try:
                kind, item = updates.get(timeout=SSE_KEEPALIVE)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if kind == "end":
                return
            if kind == "error":
                error = {"type": "error", "detail": str(getattr(item, "detail", item))[:400]}
                yield f"data: {json.dumps(error)}\n\n"
            else:
                yield f"data: {json.dumps(item, default=str)}\n\n"

    # no-transform/X-Accel-Buffering: proxies and gzip must not hold events back until the end.
    return StreamingResponse(
        sse(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


@app.post("/api/login")
def login(body: LoginRequest) -> dict:
    if not auth.enabled():
        return {"token": "", "user": auth.anonymous()}
    user = auth.check_password(body.username, body.password)
    if user is None:
        time.sleep(1)  # slows down password guessing
        raise HTTPException(status_code=401, detail="Wrong username or password.")
    return {"token": auth.issue_token(user), "user": user}


@app.get("/api/me")
def me(http: Request) -> dict:
    return {"user": http.state.user, "auth": auth.enabled()}


@app.get("/api/chat/sessions")
def chat_sessions(http: Request) -> dict:
    return {"sessions": chat_service.list_sessions(http.state.user["username"])}


@app.get("/api/chat/artifacts")
def chat_artifacts(http: Request, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)) -> dict:
    """Artifacts (dashboards, SOP sources, records) from this user's conversations, per turn."""
    # One extra row tells whether another page follows.
    rows = _store_call(artifact_store.list_turns, http.state.user["username"], limit + 1, offset)
    turns = [{**r, "updated_at": datetime.fromisoformat(r["updated_at"]).timestamp()} for r in rows[:limit]]
    return {"turns": turns, "has_more": len(rows) > limit}


@app.get("/api/chat/artifacts/{session_id}/{turn}")
def chat_artifact_payload(session_id: str, turn: int, http: Request) -> dict:
    """The full artifacts of one turn, loaded when its card is opened."""
    payload = _store_call(artifact_store.get_turn_payload, http.state.user["username"], session_id, turn)
    if payload is None:
        raise HTTPException(status_code=404, detail="Artifact not found.")
    return {"artifacts": payload}


SESSION_ID = r"^[A-Za-z0-9_-]{1,64}$"


@app.get("/api/chat/sessions/{thread_id}")
def chat_session(http: Request, thread_id: str = Path_(pattern=SESSION_ID)) -> dict:
    try:
        return {"id": thread_id, "turns": chat_service.history(thread_id, http.state.user["username"])}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/api/chat/sessions/{thread_id}")
def chat_session_delete(http: Request, thread_id: str = Path_(pattern=SESSION_ID)) -> dict:
    try:
        chat_service.delete_session(thread_id, http.state.user["username"])
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"deleted": thread_id}


@app.post("/api/chat")
def chat(request: ChatRequest, http: Request, stream: bool = False):
    """One endpoint for the three modes (chatbot/ package). A multitask plan that needs
    approval comes back with status "pending_approval"; continue it with /resume."""
    fields = request.model_dump(exclude={"question", "mode", "session_id"})
    fields["user_id"] = http.state.user["username"]  # from the login, never from the body
    try:
        events = chat_service.chat(request.question, request.mode, request.session_id, fields)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _respond(events, stream)


@app.post("/api/chat/{thread_id}/resume")
def chat_resume(
    decision: PlanDecision,
    http: Request,
    thread_id: str = Path_(pattern=r"^[A-Za-z0-9_-]{1,64}$"),
    stream: bool = False,
):
    if decision.action == "revise" and not decision.notes.strip():
        raise HTTPException(status_code=422, detail="A revision note is required.")
    if decision.steps and decision.action != "approve":
        raise HTTPException(status_code=422, detail="Only an approval can carry edited steps.")
    context = decision.model_dump(exclude={"action", "notes", "steps"})
    context["user_id"] = http.state.user["username"]
    # depends_on counts steps by their 1-based position in the list; the client ids are ignored.
    steps = [{**s.model_dump(), "id": n} for n, s in enumerate(decision.steps, start=1)] if decision.steps else None
    try:
        events = chat_service.resume(thread_id, decision.action, decision.notes, context, steps)
    except LookupError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - e.g. the model cannot be created (missing API key)
        raise HTTPException(status_code=502, detail=f"The chat failed: {exc}"[:400]) from exc
    return _respond(events, stream)


@app.post("/api/suggest-mode")
def suggest_mode(request: GenerateRequest, http: Request) -> dict:
    """LLM guess at the best mode; the UI calls it only while Standard is selected."""
    fields = {**request.model_dump(exclude={"question"}), "user_id": http.state.user["username"]}
    return {"mode": chat_service.suggest_mode(request.question, fields)}

# ---------------------------------------------------------------------------
# Published artifacts (read-only share links)
# ---------------------------------------------------------------------------

# kind "bi"/"sop" store a snapshot of the answer. kind "live" stores only the spec: opening
# the link validates the spec again and runs it on current data (cached LIVE_TTL seconds).
# The link can only run its own spec, never a query of the caller's choosing.
# Every published link is a row in Supabase (supabase/artifacts.sql): we can list what is
# shared, when it expires and how often it was opened.
MAX_ARTIFACT_BYTES = 2_000_000
ARTIFACT_ID = r"^[0-9a-f]{16}$"
DEFAULT_TTL_DAYS = int(os.getenv("ARTIFACT_TTL_DAYS") or 7)
LIVE_TTL = float(os.getenv("LIVE_TTL_SECONDS") or 60)
_live_cache: dict[str, tuple[float, dict]] = {}


def _expired(row: dict) -> bool:
    return bool(row.get("expires_at")) and datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc)


def _exhausted(row: dict) -> bool:
    return row.get("max_views") is not None and row["view_count"] >= row["max_views"]


def _check_expiry(when: datetime) -> datetime:
    """A chosen expiry must be in the future and within a year."""
    when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    if when <= now or when > now + timedelta(days=365):
        raise HTTPException(status_code=422, detail="The expiry must be in the future, within 365 days.")
    return when


def _store_call(fn, *args):
    try:
        return fn(*args)
    except db.DatabaseError as exc:
        raise HTTPException(status_code=503, detail=f"Artifact storage unavailable: {exc}"[:400]) from exc


class ArtifactRequest(BaseModel):
    kind: Literal["bi", "sop", "live"]
    title: str = Field(max_length=200)
    payload: dict
    ttl_days: int | None = Field(default=DEFAULT_TTL_DAYS, ge=1, le=365)  # null = never expires
    expires_at: datetime | None = None  # a chosen moment; wins over ttl_days
    max_views: int | None = Field(default=None, ge=1, le=1_000_000)  # null = no cap
    source_id: str | None = Field(default=None, max_length=200)  # the chat card it came from


@app.post("/api/artifacts")
def publish_artifact(request: ArtifactRequest, http: Request) -> dict:
    if request.kind == "live":
        spec = request.payload.get("spec")
        if not isinstance(spec, dict) or not isinstance(spec.get("panels"), list):
            raise HTTPException(status_code=422, detail="A live artifact needs a spec with panels.")
        # Keep only what is needed to run it; results are never stored.
        request.payload = {"spec": spec, "dataset_id": request.payload.get("dataset_id")}
    data = request.model_dump_json(exclude={"ttl_days", "expires_at", "max_views", "source_id"})
    if len(data.encode()) > MAX_ARTIFACT_BYTES:
        raise HTTPException(status_code=413, detail="The artifact is too large.")
    artifact_id = os.urandom(8).hex()
    if request.expires_at:
        expires = _check_expiry(request.expires_at)
    else:
        expires = datetime.now(timezone.utc) + timedelta(days=request.ttl_days) if request.ttl_days else None
    _store_call(artifact_store.insert, {
        "id": artifact_id,
        "owner": (http.state.user or {}).get("username"),
        "kind": request.kind,
        "title": request.title,
        "source_id": request.source_id,
        "max_views": request.max_views,
        "data": json.loads(data),
        "expires_at": expires.isoformat() if expires else None,
    })
    return {"id": artifact_id, "expires_at": expires.isoformat() if expires else None}


@app.get("/api/artifacts")
def list_published_artifacts(http: Request, source_id: str | None = None) -> dict:
    """The links this user shared: expiry, status and how often each was opened."""
    rows = _store_call(artifact_store.list_for, (http.state.user or {}).get("username"), source_id)
    return {"artifacts": [{**row, "expired": _expired(row), "exhausted": _exhausted(row)} for row in rows]}


@app.get("/api/artifacts/{artifact_id}")
def get_artifact(artifact_id: str = Path_(pattern=ARTIFACT_ID)):
    row = _store_call(artifact_store.get, artifact_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Artifact not found.")
    if _expired(row):
        raise HTTPException(status_code=410, detail="This link has expired.")
    if _exhausted(row):
        raise HTTPException(status_code=410, detail="This link reached its view limit.")
    _store_call(artifact_store.record_view, artifact_id, row["view_count"])
    artifact = row["data"]
    if artifact["kind"] != "live":
        return artifact
    # A live artifact is served in the same shape as a "bi" snapshot, with fresh panels.
    cached = _live_cache.get(artifact_id)
    if cached is None or time.monotonic() - cached[0] > LIVE_TTL:
        payload = artifact["payload"]
        _df, schema_body, backend = resolve_backend(payload.get("dataset_id"), "csv", None)
        try:
            spec = normalize_spec(payload["spec"], schema_body)
        except SpecError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        result = {
            "kind": "bi",
            "title": artifact["title"],
            "live": True,
            "refreshed_at": datetime.now(timezone.utc).isoformat(),
            "payload": {"spec": spec, "panels": run_panels(spec, backend)},
        }
        cached = _live_cache[artifact_id] = (time.monotonic(), result)
    return cached[1]


class LimitsRequest(BaseModel):
    expires_at: datetime | None = None  # null = never expires
    max_views: int | None = Field(default=None, ge=1, le=1_000_000)  # null = no cap


@app.patch("/api/artifacts/{artifact_id}")
def update_artifact_limits(request: LimitsRequest, http: Request, artifact_id: str = Path_(pattern=ARTIFACT_ID)) -> dict:
    """Change when a link expires and how often it may be opened. Only fields that are sent change."""
    row = _store_call(artifact_store.get, artifact_id)
    if row is None or row["owner"] != (http.state.user or {}).get("username"):
        raise HTTPException(status_code=404, detail="Artifact not found.")
    changes = {}
    if "expires_at" in request.model_fields_set:
        changes["expires_at"] = _check_expiry(request.expires_at).isoformat() if request.expires_at else None
    if "max_views" in request.model_fields_set:
        changes["max_views"] = request.max_views
    if changes:
        _store_call(artifact_store.update, artifact_id, changes)
    return {"id": artifact_id, **changes}


@app.delete("/api/artifacts/{artifact_id}")
def unpublish_artifact(artifact_id: str = Path_(pattern=ARTIFACT_ID)) -> dict:
    _store_call(artifact_store.delete, artifact_id)
    _live_cache.pop(artifact_id, None)
    return {"deleted": artifact_id}