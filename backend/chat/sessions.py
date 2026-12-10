"""Conversation ownership for the History list: one row per thread_id in chat_sessions.

The messages themselves stay in the LangGraph checkpoint; this table only says whose
conversation it is and what to call it. Without CHAT_DB_URL it is a dict in this process.
"""
from __future__ import annotations

import threading
import time

from backend.chat.checkpoint import shared_pool

_memory: dict[str, dict] = {}
_lock = threading.Lock()


def owner(thread_id: str) -> str | None:
    pool = shared_pool()
    if pool is None:
        return (_memory.get(thread_id) or {}).get("user_id")
    with pool.connection() as conn:
        row = conn.execute("select user_id from public.chat_sessions where id = %s", (thread_id,)).fetchone()
    return row["user_id"] if row else None


def touch(thread_id: str, user_id: str, title: str) -> None:
    """Create the row on the first turn (title = first question); later turns bump updated_at."""
    pool = shared_pool()
    if pool is None:
        with _lock:
            row = _memory.setdefault(thread_id, {"id": thread_id, "user_id": user_id, "title": title[:120]})
            row["updated_at"] = time.time()
        return
    with pool.connection() as conn:
        conn.execute(
            "insert into public.chat_sessions (id, user_id, title) values (%s, %s, %s) "
            "on conflict (id) do update set updated_at = now()",
            (thread_id, user_id, title[:120]),
        )


def list_for(user_id: str, limit: int = 50) -> list[dict]:
    pool = shared_pool()
    if pool is None:
        rows = sorted((r for r in _memory.values() if r["user_id"] == user_id), key=lambda r: -r["updated_at"])
        return [{"id": r["id"], "title": r["title"], "updated_at": r["updated_at"]} for r in rows[:limit]]
    with pool.connection() as conn:
        rows = conn.execute(
            "select id, title, extract(epoch from updated_at)::float8 as updated_at from public.chat_sessions "
            "where user_id = %s order by updated_at desc limit %s",
            (user_id, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def delete(thread_id: str) -> None:
    pool = shared_pool()
    if pool is None:
        _memory.pop(thread_id, None)
        return
    with pool.connection() as conn:
        conn.execute("delete from public.chat_sessions where id = %s", (thread_id,))
