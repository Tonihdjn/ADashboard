"""SOP PDF pipeline.

file    raw PDF archived in Supabase Storage ``raw-files/sop/<doc_id>.pdf``
silver  ``sop_documents`` (metadata) + ``silver_sop_pages`` (text per page);
        the TF-IDF fallback is built from here
gold    ``sop_chunks``: chunks with Gemini embeddings for vector search

``doc_id`` is the sha1 of the PDF bytes, so the same file is stored once.
Uploading it again only retries gold when its vectors are missing (for
example after GEMINI_API_KEY was added). Every new file is logged in
``ingest_runs``. Usage:

    python -m pipelines.sop                 # every PDF in SOP_DIR (data/sop)
    python -m pipelines.sop a.pdf docs/     # files and/or folders
"""
from __future__ import annotations

import argparse
import uuid
from datetime import datetime
from pathlib import Path

import httpx

from backend import db, rag, storage
from pipelines import finish_run, insert, remove, select, select_all, start_run

DOC_FIELDS = "id,filename,pages,size,chars,bronze_path,created_at"


def _doc(row: dict) -> dict:
    created = row.get("created_at")
    return {
        "id": row["id"],
        "filename": row["filename"],
        "pages": row["pages"],
        "size": row.get("size") or 0,
        "chars": row.get("chars") or 0,
        "uploaded_at": datetime.fromisoformat(created).timestamp() if created else 0,
    }


def gold(http: httpx.Client, doc_id: str, filename: str, pages: list[dict]) -> int:
    """Embed silver pages into ``sop_chunks``. Returns the number of chunks."""
    chunks = [
        {"page": p["page"], "text": text} for p in pages for text in rag.chunk_text(p["text"])
    ]
    vectors = rag.embed([c["text"] for c in chunks], "RETRIEVAL_DOCUMENT")
    try:
        for start in range(0, len(chunks), rag.EMBED_BATCH):
            insert(http, "sop_chunks", [
                {
                    "doc_id": doc_id,
                    "filename": filename,
                    "page": c["page"],
                    "chunk_index": start + i,
                    "content": c["text"],
                    "embedding": rag.literal(v),
                }
                for i, (c, v) in enumerate(
                    zip(chunks[start : start + rag.EMBED_BATCH], vectors[start:], strict=False)
                )
            ])
    except Exception:
        # Partial chunks would make the next retry think gold is done.
        remove(http, "sop_chunks", {"doc_id": f"eq.{doc_id}"})
        raise
    return len(chunks)


def _try_gold(http: httpx.Client, doc_id: str, filename: str, pages: list[dict]) -> tuple[str, str, int]:
    """Returns ``(indexed, warning, chunks)``. Never fails the upload."""
    if not rag.vector_enabled():
        return "tfidf", "", 0
    if select(http, "sop_chunks", {"doc_id": f"eq.{doc_id}", "select": "id", "limit": 1}):
        return "vector", "", 0
    try:
        return "vector", "", gold(http, doc_id, filename, pages)
    except Exception as exc:  # noqa: BLE001 - silver is enough for keyword search
        return "tfidf", f"Could not build vectors, falling back to keyword search. Details: {exc}", 0


def run(filename: str, data: bytes, *, client: httpx.Client | None = None) -> dict:
    rag.check_pdf(data)
    doc_id, name = rag.doc_id_of(data), rag.safe_name(filename)

    with db._use(client) as http:
        existing = select(http, "sop_documents", {"id": f"eq.{doc_id}", "select": DOC_FIELDS})
        if existing:
            pages = _pages(http, doc_id)
            indexed, warning, _ = _try_gold(http, doc_id, existing[0]["filename"], pages)
            rag.reset()
            return {**_doc(existing[0]), "indexed": indexed, "warning": warning, "skipped": True}

        run_id = str(uuid.uuid4())
        bronze_path = storage.upload(f"sop/{doc_id}.pdf", data, "application/pdf", client=http)
        start_run(http, run_id, "sop", name, bronze_path)
        try:
            texts = rag.extract_pages(data)
            pages = [{"page": n, "text": t} for n, t in enumerate(texts, start=1) if t]
            if not pages:
                raise rag.RagError("The PDF has no text (it may be a scan).")
            row = {
                "id": doc_id, "filename": name, "pages": len(texts), "size": len(data),
                "chars": sum(len(t) for t in texts), "bronze_path": bronze_path,
            }
            insert(http, "sop_documents", [row])
            try:
                insert(http, "silver_sop_pages", [{"doc_id": doc_id, **p} for p in pages])
            except Exception:
                remove(http, "sop_documents", {"id": f"eq.{doc_id}"})  # cascades pages
                raise
        except Exception as exc:
            # Bronze stays; uploading the same file again retries.
            finish_run(http, run_id, status="failed", error=str(exc)[:1000])
            raise

        indexed, warning, chunks = _try_gold(http, doc_id, name, pages)
        finish_run(
            http, run_id,
            status="failed" if warning else "success",
            rows_in=len(texts), rows_ok=len(pages), rows_rejected=len(texts) - len(pages),
            rows_new=chunks, error=warning or None,
        )
    rag.reset()
    return {
        **_doc({**row, "created_at": datetime.now().astimezone().isoformat()}),
        "indexed": indexed, "warning": warning, "run_id": run_id,
    }


def _pages(http: httpx.Client, doc_id: str) -> list[dict]:
    return select_all(http, "silver_sop_pages", {
        "doc_id": f"eq.{doc_id}", "select": "page,text", "order": "page.asc",
    })


def load_silver(*, client: httpx.Client | None = None) -> tuple[list[dict], dict[str, list[dict]]]:
    """Documents and their page text, in the shape ``rag`` indexes."""
    with db._use(client) as http:
        docs = select_all(http, "sop_documents", {"select": DOC_FIELDS, "order": "created_at.asc,id.asc"})
        rows = select_all(http, "silver_sop_pages", {
            "select": "doc_id,page,text", "order": "doc_id.asc,page.asc",
        })
    pages: dict[str, list[dict]] = {}
    for r in rows:
        pages.setdefault(r["doc_id"], []).append({"page": r["page"], "text": r["text"]})
    return [_doc(d) for d in docs], pages


def _find(http: httpx.Client, doc_id: str) -> dict | None:
    found = select(http, "sop_documents", {"id": f"eq.{doc_id}", "select": "filename,bronze_path"})
    return found[0] if found else None


def pdf(doc_id: str, *, client: httpx.Client | None = None) -> tuple[str, bytes] | None:
    with db._use(client) as http:
        doc = _find(http, doc_id)
        return (doc["filename"], storage.download(doc["bronze_path"], client=http)) if doc else None


def delete(doc_id: str, *, client: httpx.Client | None = None) -> bool:
    """Remove bronze, silver and gold. Bronze goes first, so a storage error
    leaves the document listed and the delete can be retried."""
    with db._use(client) as http:
        doc = _find(http, doc_id)
        if doc is None:
            return False
        storage.delete(doc["bronze_path"], client=http)
        remove(http, "sop_documents", {"id": f"eq.{doc_id}"})  # cascades pages and chunks
    return True


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="*", type=Path, help="PDFs or folders (default SOP_DIR)")
    args = parser.parse_args(argv)
    if not db.is_enabled():
        print("Set SUPABASE_URL and SUPABASE_SERVICE_KEY first (GEMINI_API_KEY for vectors).")
        return 1
    files = [
        f for p in (args.paths or [rag.sop_dir()])
        for f in (sorted(p.glob("*.pdf")) if p.is_dir() else [p])
    ]
    failed = 0
    for path in files:
        try:
            doc = run(path.name, path.read_bytes())
        except Exception as exc:  # noqa: BLE001 - report and continue with the next file
            failed += 1
            print(f"{path.name}: failed, {exc}")
            continue
        state = "already present" if doc.get("skipped") else "loaded"
        print(f"{path.name}: {state}, {doc['indexed']} {doc['warning']}".rstrip())
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
