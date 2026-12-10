"""Supabase Storage (archive of the original uploaded files) over its REST API with ``httpx``.

Objects live in a private bucket (SUPABASE_BUCKET, default "raw-files") that only
the backend service key can reach. The bucket is created by supabase/medallion.sql.
"""
from __future__ import annotations

import os

import httpx

from backend import db


def bucket() -> str:
    return os.getenv("SUPABASE_BUCKET") or "raw-files"


def _request(
    method: str, path: str, *, client: httpx.Client | None = None, headers: dict | None = None, **kw
) -> httpx.Response:
    settings = db.config()
    if settings is None:
        raise db.DatabaseError("SUPABASE_URL / SUPABASE_SERVICE_KEY are not set.")
    url, key = settings
    with db._use(client) as http:
        response = http.request(
            method,
            f"{url}/storage/v1/object/{path}",
            headers={**db._headers(key), **(headers or {})},
            **kw,
        )
    db._raise(response, "Supabase Storage")
    return response


def upload(path: str, data: bytes, content_type: str, *, client: httpx.Client | None = None) -> str:
    _request(
        "POST",
        f"{bucket()}/{path}",
        client=client,
        content=data,
        headers={"Content-Type": content_type, "x-upsert": "true"},
    )
    return path


def download(path: str, *, client: httpx.Client | None = None) -> bytes:
    return _request("GET", f"{bucket()}/{path}", client=client).content


def delete(path: str, *, client: httpx.Client | None = None) -> None:
    # Bulk delete endpoint: succeeds when the object is already gone.
    _request("DELETE", bucket(), client=client, json={"prefixes": [path]})
