"""Ingestion pipelines: bronze (raw staging) -> silver (clean rows) -> gold (served data)."""
from __future__ import annotations

from datetime import datetime, timezone

import httpx

from backend import db


def insert(http: httpx.Client, table: str, rows: list[dict], *, params: dict | None = None,
           prefer: str = "return=minimal") -> httpx.Response:
    url, key = db.config()
    response = http.post(
        f"{url}/rest/v1/{table}", headers=db._headers(key, prefer), params=params, json=rows
    )
    db._raise(response, f"Saving {table}")
    return response


def select(http: httpx.Client, table: str, params: dict) -> list[dict]:
    url, key = db.config()
    response = http.get(f"{url}/rest/v1/{table}", headers=db._headers(key), params=params)
    db._raise(response, f"Fetching {table}")
    return response.json()


def select_all(http: httpx.Client, table: str, params: dict) -> list[dict]:
    """``select`` with pagination; ``params`` must include a stable ``order``."""
    rows: list[dict] = []
    while True:
        batch = select(http, table, {**params, "limit": db.PAGE_SIZE, "offset": len(rows)})
        rows.extend(batch)
        if len(batch) < db.PAGE_SIZE:
            return rows


def remove(http: httpx.Client, table: str, params: dict) -> None:
    url, key = db.config()
    response = http.delete(
        f"{url}/rest/v1/{table}", headers=db._headers(key, "return=minimal"), params=params
    )
    db._raise(response, f"Deleting {table}")


def rpc(http: httpx.Client, name: str, args: dict):
    """Call a Postgres function through PostgREST and return its JSON result."""
    url, key = db.config()
    response = http.post(f"{url}/rest/v1/rpc/{name}", headers=db._headers(key), json=args)
    db._raise(response, f"Running {name}")
    return response.json()


def start_run(http: httpx.Client, run_id: str, pipeline: str, source_file: str, file_path: str) -> None:
    insert(http, "ingest_runs", [{
        "id": run_id, "pipeline": pipeline, "source_file": source_file, "file_path": file_path,
    }])


def finish_run(http: httpx.Client, run_id: str, **fields) -> None:
    url, key = db.config()
    response = http.patch(
        f"{url}/rest/v1/ingest_runs",
        headers=db._headers(key, "return=minimal"),
        params={"id": f"eq.{run_id}"},
        json={**fields, "finished_at": datetime.now(timezone.utc).isoformat()},
    )
    db._raise(response, "Updating ingest_runs")
