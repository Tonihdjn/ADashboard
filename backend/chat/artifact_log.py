"""Record the artifacts of each finished chat turn in Supabase (table chat_artifacts).

The Artifacts page lists cards from this table. ``python -m backend.chat.artifact_log`` copies
the conversations that already exist (safe to run again: a turn is replaced, never duplicated).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from backend import artifact_store

log = logging.getLogger(__name__)
SEP = " \u00b7 "


def cards_of(artifacts: list[dict]) -> list[dict]:
    """The cards the page shows for one turn: dashboards merged into one, SOP sources, records."""
    cards = []
    dashboards = [a for a in artifacts if a.get("kind") == "bi"]
    if dashboards:
        titles = [t for t in ((a.get("spec") or {}).get("title") for a in dashboards) if t]
        panels = sum(len(a.get("panels") or []) for a in dashboards)
        cards.append({"kind": "bi", "title": SEP.join(titles) or "Dashboard", "subtitle": f"{panels} {'panel' if panels == 1 else 'panels'}"})
    sources = {s["n"]: s for a in artifacts if a.get("kind") == "sop" for s in a.get("sources") or []}
    if sources:
        docs = list(dict.fromkeys(s["filename"].removesuffix(".pdf") for s in sources.values()))
        cards.append({"kind": "sources", "title": SEP.join(docs), "subtitle": f"{len(sources)} {'citation' if len(sources) == 1 else 'citations'}"})
    records = [a for a in artifacts if a.get("kind") == "db" and a.get("rows")]
    if records:
        tables = list(dict.fromkeys(a["table"] for a in records))
        cards.append(
            {"kind": "records", "title": f"Records{SEP}{', '.join(tables)}", "subtitle": f"{sum(len(a['rows']) for a in records)} rows"}
        )
    return cards


def turn_row(user_id: str, session_id: str, turn: int, question: str, mode: str | None, artifacts: list[dict],
             updated_at: float | None = None) -> dict:
    when = datetime.fromtimestamp(updated_at, timezone.utc) if updated_at else datetime.now(timezone.utc)
    return {
        "id": f"{session_id}:{turn}",
        "user_id": user_id,
        "session_id": session_id,
        "turn": turn,
        "question": question,
        "mode": mode,
        "cards": cards_of(artifacts),
        "payload": artifacts,
        "updated_at": when.isoformat(),
    }


def record(user_id: str, session_id: str, turn: int, question: str, mode: str | None, artifacts: list[dict]) -> None:
    """Never raises: a storage hiccup must not lose the answer the user is waiting for."""
    if not artifacts:
        return
    try:
        artifact_store.save_turn([turn_row(user_id, session_id, turn, question, mode, artifacts)])
    except Exception:  # noqa: BLE001
        log.warning("Could not record the artifacts of %s turn %s", session_id, turn, exc_info=True)


def backfill() -> int:
    """Copy every existing conversation's artifacts into the table. Returns the turns written."""
    from backend.chat import service
    from backend.chat.checkpoint import shared_pool

    pool = shared_pool()
    if pool is None:
        raise RuntimeError("CHAT_DB_URL is not set: there is no stored conversation to copy.")
    with pool.connection() as conn:
        sessions = conn.execute(
            "select id, user_id, extract(epoch from updated_at)::float8 as updated_at from public.chat_sessions"
        ).fetchall()
    written = 0
    for s in sessions:
        try:
            turns = service._saved_turns(s["id"])
        except Exception:  # noqa: BLE001 - one unreadable conversation must not stop the rest
            log.warning("Skipped %s", s["id"], exc_info=True)
            continue
        rows = [
            turn_row(s["user_id"], s["id"], n, t["question"], t["response"].get("mode"), t["response"]["artifacts"], s["updated_at"])
            for n, t in enumerate(turns, start=1)
            if t["response"].get("artifacts")
        ]
        artifact_store.save_turn(rows)
        written += len(rows)
    return written


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    print(f"{backfill()} turns copied")
