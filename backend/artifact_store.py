"""Supabase tables for artifacts, over PostgREST.

``published_artifacts``: share links (supabase/artifacts.sql).
``chat_artifacts``: artifacts of chat answers, one row per turn (supabase/chat_artifacts.sql).
"""
from __future__ import annotations

from datetime import datetime, timezone

import httpx

from backend import db

TABLE = "published_artifacts"
CHAT_TABLE = "chat_artifacts"


def _call(
    method: str, params: dict | None = None, *, table: str = TABLE, prefer: str | None = None, **kw
) -> httpx.Response:
    settings = db.config()
    if settings is None:
        raise db.DatabaseError("SUPABASE_URL / SUPABASE_SERVICE_KEY are not set.")
    url, key = settings
    with db._use(None) as http:
        response = http.request(
            method, f"{url}/rest/v1/{table}", headers=db._headers(key, prefer), params=params, **kw
        )
    db._raise(response, "Artifacts")
    return response


# --- published share links ---------------------------------------------------------------------


def insert(row: dict) -> None:
    _call("POST", prefer="return=minimal", json=row)


def get(artifact_id: str) -> dict | None:
    rows = _call("GET", {"id": f"eq.{artifact_id}", "select": "*"}).json()
    return rows[0] if rows else None


def record_view(artifact_id: str, views: int) -> None:
    # shortcut: read-then-write, two simultaneous opens can count once; fine for monitoring.
    _call(
        "PATCH",
        {"id": f"eq.{artifact_id}"},
        prefer="return=minimal",
        json={"view_count": views + 1, "last_viewed_at": datetime.now(timezone.utc).isoformat()},
    )


def list_for(owner: str | None, source_id: str | None = None) -> list[dict]:
    params = {
        "select": "id,kind,title,source_id,created_at,expires_at,max_views,view_count,last_viewed_at",
        "owner": f"eq.{owner}" if owner else "is.null",
        "order": "created_at.desc",
    }
    if source_id:
        params["source_id"] = f"eq.{source_id}"
    return _call("GET", params).json()


def update(artifact_id: str, changes: dict) -> None:
    _call("PATCH", {"id": f"eq.{artifact_id}"}, prefer="return=minimal", json=changes)


def delete(artifact_id: str) -> None:
    _call("DELETE", {"id": f"eq.{artifact_id}"}, prefer="return=minimal")


# --- chat artifacts (one row per turn) ---------------------------------------------------------


def save_turn(rows: list[dict]) -> None:
    """Insert or replace turns (same id = same turn answered again, e.g. after a plan approval)."""
    if rows:
        _call("POST", table=CHAT_TABLE, prefer="resolution=merge-duplicates,return=minimal", json=rows)


def list_turns(user_id: str, limit: int = 20, offset: int = 0) -> list[dict]:
    """Cards only: the payload column stays in the database until a card is opened."""
    params = {
        "select": "session_id,turn,question,mode,cards,updated_at",
        "user_id": f"eq.{user_id}",
        "order": "updated_at.desc",
        "limit": limit,
        "offset": offset,
    }
    return _call("GET", params, table=CHAT_TABLE).json()


def get_turn_payload(user_id: str, session_id: str, turn: int) -> list | None:
    params = {"select": "payload", "id": f"eq.{session_id}:{turn}", "user_id": f"eq.{user_id}"}
    rows = _call("GET", params, table=CHAT_TABLE).json()
    return rows[0]["payload"] if rows else None
