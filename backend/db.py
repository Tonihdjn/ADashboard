"""Supabase persistence for uploaded datasets.

The backend talks to Supabase through its PostgREST API with ``httpx``, so no
extra SDK is required. Tables are created by ``supabase/schema.sql``.

Configuration (server-side only):

    SUPABASE_URL=https://xxxx.supabase.co
    SUPABASE_SERVICE_KEY=eyJ...

The service role key bypasses RLS and must never reach the browser. When the
variables are missing, the API falls back to the in-memory store so local
development keeps working without Supabase.
"""
from __future__ import annotations

import math
import os
import re
from contextlib import contextmanager
from datetime import date, datetime
from typing import Any, Iterator

import httpx
import pandas as pd

PAGE_SIZE = 1000
CHUNK_SIZE = 500
TIMEOUT = 30.0

_UUID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


class DatabaseError(RuntimeError):
    """Raised when Supabase rejects a request."""


def config() -> tuple[str, str] | None:
    url = (os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
    key = (
        os.getenv("SUPABASE_SERVICE_KEY")
        or os.getenv("SUPABASE_KEY")
        or os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        or ""
    ).strip()
    if not url or not key:
        return None
    return url, key


def is_enabled() -> bool:
    return config() is not None


def is_uuid(value: str) -> bool:
    return bool(_UUID.match(value or ""))


@contextmanager
def _use(client: httpx.Client | None) -> Iterator[httpx.Client]:
    if client is not None:
        yield client
        return
    with httpx.Client(timeout=TIMEOUT) as created:
        yield created


def _headers(key: str, prefer: str | None = None) -> dict[str, str]:
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer
    return headers


def _raise(response: httpx.Response, action: str) -> None:
    if response.status_code < 400:
        return
    detail = response.text.strip().replace("\n", " ")[:300]
    raise DatabaseError(f"{action} failed ({response.status_code}): {detail}")


def jsonable(value: Any) -> Any:
    """Convert pandas/numpy values into JSON-safe Python values."""
    if value is None:
        return None
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(item) for item in value]
    item = getattr(value, "item", None)
    if callable(item):
        try:
            return jsonable(item())
        except (ValueError, AttributeError):
            return str(value)
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def records_to_frame(records: list[dict], columns: list[dict]) -> pd.DataFrame:
    """Rebuild the cleaned DataFrame from JSONB payloads."""
    frame = pd.DataFrame(records)
    if frame.empty:
        names = [column["name"] for column in columns]
        return pd.DataFrame(columns=names)

    for column in columns:
        name = column.get("name")
        if name not in frame.columns:
            continue
        if column.get("type") == "datetime":
            frame[name] = pd.to_datetime(frame[name], errors="coerce")
        elif column.get("type") == "numeric":
            frame[name] = pd.to_numeric(frame[name], errors="coerce")

    ordered = [column["name"] for column in columns if column["name"] in frame.columns]
    extras = [name for name in frame.columns if name not in ordered]
    return frame[ordered + extras]


def save_dataset(
    df: pd.DataFrame,
    filename: str,
    schema: dict,
    *,
    client: httpx.Client | None = None,
) -> str:
    """Insert a dataset and its rows, returning the Supabase UUID."""
    settings = config()
    if settings is None:
        raise DatabaseError("SUPABASE_URL / SUPABASE_SERVICE_KEY are not set.")
    url, key = settings

    metadata = {
        "filename": filename or "dataset.csv",
        "row_count": int(len(df)),
        "column_count": int(df.shape[1]),
        "columns": jsonable(schema.get("columns", [])),
        "date_range": jsonable(schema.get("date_range")),
    }

    with _use(client) as http:
        response = http.post(
            f"{url}/rest/v1/datasets",
            headers=_headers(key, "return=representation"),
            json=metadata,
        )
        _raise(response, "Saving dataset metadata")
        dataset_id = response.json()[0]["id"]

        try:
            records = df.to_dict("records")
            for start in range(0, len(records), CHUNK_SIZE):
                chunk = [
                    {
                        "dataset_id": dataset_id,
                        "row_index": index,
                        "payload": jsonable(row),
                    }
                    for index, row in enumerate(
                        records[start : start + CHUNK_SIZE], start=start
                    )
                ]
                inserted = http.post(
                    f"{url}/rest/v1/dataset_rows",
                    headers=_headers(key, "return=minimal"),
                    json=chunk,
                )
                _raise(inserted, "Saving dataset rows")
        except Exception:
            # Cascade delete removes any rows already inserted.
            http.delete(
                f"{url}/rest/v1/datasets",
                headers=_headers(key, "return=minimal"),
                params={"id": f"eq.{dataset_id}"},
            )
            raise

    return str(dataset_id)


def load_dataset(
    dataset_id: str,
    *,
    client: httpx.Client | None = None,
) -> tuple[pd.DataFrame, dict] | None:
    """Fetch a dataset by id, or ``None`` when it does not exist."""
    settings = config()
    if settings is None:
        raise DatabaseError("SUPABASE_URL / SUPABASE_SERVICE_KEY are not set.")
    if not is_uuid(dataset_id):
        return None
    url, key = settings

    with _use(client) as http:
        response = http.get(
            f"{url}/rest/v1/datasets",
            headers=_headers(key),
            params={"id": f"eq.{dataset_id}", "select": "*", "limit": 1},
        )
        _raise(response, "Fetching dataset metadata")
        rows = response.json()
        if not rows:
            return None
        meta = rows[0]

        records: list[dict] = []
        offset = 0
        while True:
            page = http.get(
                f"{url}/rest/v1/dataset_rows",
                headers=_headers(key),
                params={
                    "dataset_id": f"eq.{dataset_id}",
                    "select": "payload",
                    "order": "row_index.asc",
                    "limit": PAGE_SIZE,
                    "offset": offset,
                },
            )
            _raise(page, "Fetching dataset rows")
            batch = page.json()
            records.extend(item.get("payload", {}) for item in batch)
            if len(batch) < PAGE_SIZE:
                break
            offset += PAGE_SIZE

    frame = records_to_frame(records, meta.get("columns") or [])
    meta["storage"] = "supabase"
    return frame, meta


def list_datasets(
    *, client: httpx.Client | None = None, limit: int = 50
) -> list[dict]:
    settings = config()
    if settings is None:
        raise DatabaseError("SUPABASE_URL / SUPABASE_SERVICE_KEY are not set.")
    url, key = settings

    with _use(client) as http:
        response = http.get(
            f"{url}/rest/v1/datasets",
            headers=_headers(key),
            params={
                "select": "id,filename,row_count,column_count,created_at",
                "order": "created_at.desc",
                "limit": limit,
            },
        )
        _raise(response, "Listing datasets")
        return response.json()


def delete_dataset(
    dataset_id: str,
    *,
    client: httpx.Client | None = None,
) -> bool:
    settings = config()
    if settings is None:
        raise DatabaseError("SUPABASE_URL / SUPABASE_SERVICE_KEY are not set.")
    if not is_uuid(dataset_id):
        return False
    url, key = settings

    with _use(client) as http:
        response = http.delete(
            f"{url}/rest/v1/datasets",
            headers=_headers(key, "return=representation"),
            params={"id": f"eq.{dataset_id}", "select": "id"},
        )
        _raise(response, "Menghapus dataset")
        return bool(response.json())
