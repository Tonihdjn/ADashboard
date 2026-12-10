"""Master and target feeds: produk, pelanggan, target.

Same layers as the sales pipeline (pipelines/sales.py):

file    the original CSV in Storage ``raw-files/<jenis>/<run_id>_<name>.csv``
bronze  ``bronze_<jenis>``: rows as uploaded, all text
silver  ``silver_<jenis>``: typed rows; failed rows go to ``silver_rejected_rows``
gold    ``refresh_gold_<jenis>`` (supabase/medallion.sql) upserts ``dim_produk``,
        ``dim_pelanggan`` or ``fact_target``. Re-uploading a master updates it.

``ingest`` is the single entry point: it picks the feed from the CSV headers unless told.

    python -m pipelines.feeds data/dummy_produk.csv
    python -m pipelines.feeds data/dummy_target.csv --jenis target
    python -m pipelines.feeds --rerun <run_id>
"""
from __future__ import annotations

import argparse
import io
import re
import uuid
from dataclasses import dataclass

import httpx
import pandas as pd

from backend import db, storage
from pipelines import insert, remove, rpc, select, start_run
from pipelines import sales
from pipelines.sales import PipelineError, chunks, read_raw, settle


@dataclass(frozen=True)
class Feed:
    columns: dict[str, tuple[str, str]]  # CSV header -> (column, kind: text | num | date | month)
    required: tuple[str, ...]  # headers; a row without a valid value in each is rejected


FEEDS = {
    "produk": Feed(
        {
            "Nama Produk": ("nama_produk", "text"),
            "Kategori": ("kategori", "text"),
            "Harga List": ("harga_list", "num"),
            "HPP": ("hpp", "num"),
        },
        ("Nama Produk", "Kategori", "Harga List"),
    ),
    "pelanggan": Feed(
        {
            "Nama Pelanggan": ("nama_pelanggan", "text"),
            "Kontak": ("kontak", "text"),
            "Kota": ("kota", "text"),
            "Tanggal Daftar": ("tanggal_daftar", "date"),
        },
        ("Nama Pelanggan",),
    ),
    # Periode is any date or YYYY-MM; it is stored as the first day of that month.
    "target": Feed(
        {
            "Periode": ("periode", "month"),
            "Kategori": ("kategori", "text"),
            "Nama Produk": ("nama_produk", "text"),
            "Target Omset": ("target_omset", "num"),
        },
        ("Periode", "Target Omset"),
    ),
}
JENIS = ["sales", *FEEDS]
_HEADERS = {"sales": set(sales.BRONZE), **{name: set(feed.columns) for name, feed in FEEDS.items()}}


def headers_of(data: bytes) -> list[str]:
    try:
        return list(pd.read_csv(io.BytesIO(data), nrows=0).columns)
    except Exception as exc:  # noqa: BLE001 - surface parse errors
        raise PipelineError(f"The CSV could not be read: {exc}") from exc


def detect(headers: list[str]) -> str | None:
    """The feed that owns the most of the given headers; None when unclear or a tie.

    Only headers that belong to a single feed count ("Nama Produk" is in three).
    """
    given = set(headers)
    score = {
        name: len((own - set().union(*(h for n, h in _HEADERS.items() if n != name))) & given)
        for name, own in _HEADERS.items()
    }
    best = max(score.values())
    winners = [name for name, s in score.items() if s == best]
    return winners[0] if best > 0 and len(winners) == 1 else None


def _typed(feed: Feed, raw: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=raw.index)
    for header, (column, kind) in feed.columns.items():
        s = raw[header] if header in raw.columns else pd.Series("", index=raw.index)
        s = s.astype("string").str.strip()
        s = s.where(s != "")
        if kind == "num":
            s = pd.to_numeric(s.str.replace(",", "", regex=False).str.replace(r"[^0-9.\-]", "", regex=True), errors="coerce")
        elif kind in ("date", "month"):
            s = pd.to_datetime(s, errors="coerce", format="mixed")  # "2026-03" and "2026-03-17" in one file
            if kind == "month":
                s = s.dt.to_period("M").dt.to_timestamp()
        out[column] = s
    return out


def _py(value, kind: str):
    if pd.isna(value):
        return None
    if kind == "num":
        return float(value)
    if kind in ("date", "month"):
        return value.strftime("%Y-%m-%d")
    return str(value)


def clean(name: str, raw: pd.DataFrame) -> tuple[list[dict], list[tuple[int, str]]]:
    """Raw frame (with ``row_no``) -> (valid silver rows without run_id, [(row_no, reason)])."""
    feed = FEEDS[name]
    missing = [h for h in feed.required if h not in raw.columns]
    if missing:
        raise PipelineError(f"Required columns not found: {', '.join(missing)}.")
    typed = _typed(feed, raw)
    extras = [c for c in raw.columns if c not in feed.columns and c != "row_no"]
    rows, rejected = [], []
    for i in raw.index:
        bad = next((h for h in feed.required if pd.isna(typed.at[i, feed.columns[h][0]])), None)
        row_no = int(raw.at[i, "row_no"])
        if bad:
            rejected.append((row_no, f"{bad} is empty or invalid"))
            continue
        rows.append(
            {
                **{c: _py(typed.at[i, c], k) for c, k in feed.columns.values()},
                "row_no": row_no,
                "extra": {k: raw.at[i, k] for k in extras},
            }
        )
    return rows, rejected


def _silver_and_gold(http: httpx.Client, name: str, run_id: str, raw: pd.DataFrame) -> tuple[list[dict], dict]:
    rows, rejected = clean(name, raw)
    lost = raw.set_index("row_no", drop=False)
    for chunk in chunks([
        {"run_id": run_id, "row_no": n, "reason": why, "raw": {k: v for k, v in lost.loc[n].items() if k != "row_no"}}
        for n, why in rejected
    ]):
        insert(http, "silver_rejected_rows", chunk)
    if not rows:
        raise PipelineError("No valid rows after cleaning.")
    for chunk in chunks([{**r, "run_id": run_id} for r in rows]):
        insert(http, f"silver_{name}", chunk)
    applied = rpc(http, f"refresh_gold_{name}", {"p_run": run_id})
    return rows, {
        "rows_in": len(raw),
        "rows_ok": len(rows),
        "rows_rejected": len(rejected),
        "rows_new": applied,
    }


def _mapping(name: str) -> dict[str, str]:
    return {header: column for header, (column, _) in FEEDS[name].columns.items()}


def run(name: str, filename: str, data: bytes, *, client: httpx.Client | None = None) -> dict:
    if db.config() is None:
        raise db.DatabaseError("SUPABASE_URL / SUPABASE_SERVICE_KEY are not set.")
    if len(data) > sales.MAX_CSV_BYTES:
        raise PipelineError("The CSV is too large (max 50 MB).")
    run_id = str(uuid.uuid4())
    mapping = _mapping(name)

    def load(http: httpx.Client):
        raw = read_raw(data)
        rows = sales.bronze_rows(raw, run_id, filename, mapping)
        for chunk in chunks(rows):
            insert(http, f"bronze_{name}", chunk)
        return _silver_and_gold(http, name, run_id, sales.raw_frame(rows, mapping))

    with db._use(client) as http:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", filename or f"{name}.csv")[-80:]
        file_path = storage.upload(f"{name}/{run_id}_{safe}", data, "text/csv", client=http)
        start_run(http, run_id, name, filename, file_path)
        rows, stats = settle(http, run_id, lambda: load(http))
    return {"run_id": run_id, "file_path": file_path, **stats, "preview": rows[:8]}


def ingest(filename: str, data: bytes, jenis: str | None = None, *, client: httpx.Client | None = None) -> dict:
    """Load one CSV. ``jenis`` is sales | produk | pelanggan | target; None = detect, else sales."""
    if jenis is not None and jenis not in JENIS:
        raise PipelineError(f"Unknown file type: {jenis}.")
    jenis = jenis or detect(headers_of(data)) or "sales"
    result = sales.run(filename, data, client=client) if jenis == "sales" else run(jenis, filename, data, client=client)
    return {"jenis": jenis, **result}


def reprocess(run_id: str, *, client: httpx.Client | None = None) -> dict:
    """Rebuild silver and gold of any earlier run from its bronze rows."""
    with db._use(client) as http:
        found = select(http, "ingest_runs", {"id": f"eq.{run_id}", "select": "pipeline"})
    if not found or found[0]["pipeline"] not in JENIS:
        raise PipelineError(f"Run {run_id} not found.")
    name = found[0]["pipeline"]
    if name == "sales":
        return {"jenis": name, **sales.reprocess(run_id, client=client)}

    mapping = _mapping(name)

    def rebuild(http: httpx.Client):
        columns = ",".join(["row_no", *mapping.values(), "extra"])
        rows = sales.select_all(http, f"bronze_{name}", {"run_id": f"eq.{run_id}", "select": columns, "order": "row_no.asc"})
        remove(http, f"silver_{name}", {"run_id": f"eq.{run_id}"})
        remove(http, "silver_rejected_rows", {"run_id": f"eq.{run_id}"})
        return _silver_and_gold(http, name, run_id, sales.raw_frame(rows, mapping))

    with db._use(client) as http:
        _, stats = settle(http, run_id, lambda: rebuild(http))
    return {"jenis": name, "run_id": run_id, **stats}


def main(argv: list[str] | None = None) -> int:
    from pathlib import Path

    from dotenv import load_dotenv

    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("csv", nargs="?", type=Path)
    parser.add_argument("--jenis", choices=JENIS)
    parser.add_argument("--rerun", metavar="RUN_ID")
    args = parser.parse_args(argv)
    if args.rerun:
        result = reprocess(args.rerun)
    elif args.csv:
        result = ingest(args.csv.name, args.csv.read_bytes(), args.jenis)
        result.pop("frame", None)
        result.pop("preview", None)
    else:
        parser.error("provide a CSV file or --rerun RUN_ID")
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
