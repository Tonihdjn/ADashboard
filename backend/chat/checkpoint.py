"""One checkpointer for every graph, so Postgres gets a single connection pool."""
from __future__ import annotations

import os

_saver = None


def _make():
    url = os.getenv("CHAT_DB_URL")
    if not url:
        from langgraph.checkpoint.memory import InMemorySaver

        return InMemorySaver()  # lost on restart; set CHAT_DB_URL (Supabase connection string)
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    # prepare_threshold=None disables prepared statements (Supabase's transaction pooler rejects them).
    # check + keepalives: Supabase drops idle connections; detect dead ones fast instead of hanging.
    pool = ConnectionPool(
        url,
        kwargs={
            "autocommit": True,
            "prepare_threshold": None,
            "row_factory": dict_row,
            "connect_timeout": 10,
            "keepalives": 1,
            "keepalives_idle": 30,
            "keepalives_interval": 10,
            "keepalives_count": 3,
        },
        check=ConnectionPool.check_connection,
        max_idle=60,
        open=True,
    )
    saver = PostgresSaver(pool)
    saver.setup()  # creates the checkpoint tables once
    with pool.connection() as conn:
        conn.execute(SESSIONS_DDL)
    global _pool
    _pool = pool
    return saver


# Who owns which conversation (thread_id), for the History list. Same DDL in supabase/schema.sql.
SESSIONS_DDL = """
create table if not exists public.chat_sessions (
    id text primary key,
    user_id text not null,
    title text not null default '',
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
create index if not exists chat_sessions_user_idx on public.chat_sessions (user_id, updated_at desc);
alter table public.chat_sessions enable row level security;
"""
_pool = None


def shared_pool():
    """The Postgres pool behind the checkpointer, or None when memory is in-process."""
    shared_checkpointer()
    return _pool


def shared_checkpointer():
    global _saver
    if _saver is None:
        _saver = _make()
    return _saver
