"""Sales CSV pipeline.

file    the original CSV, archived in Supabase Storage ``raw-files/sales/<run_id>_<name>.csv``
bronze  ``bronze_sales``: every row exactly as uploaded (all text)
silver  ``silver_sales``: typed, validated rows of every run; ``silver_rejected_rows``
        holds the rows that failed, with the reason
gold    ``dim_produk``, ``dim_pelanggan``, ``fact_transaksi``, ``fact_item_transaksi`` and the
        aggregate tables, built in SQL by ``refresh_gold_sales`` (supabase/medallion.sql).
        The view ``gold_sales`` keeps the flat shape the dashboard and Gen BI read.

Every run is logged in ``ingest_runs``. Usage:

    python -m pipelines.sales data/dummy_penjualan.csv
    python -m pipelines.sales --rerun <run_id>     # rebuild silver and gold from bronze
"""
from __future__ import annotations

import argparse
import io
import re
import uuid

import httpx
import pandas as pd

from backend import db, storage
from backend.db import jsonable
from pipelines import finish_run, insert, remove, rpc, select, select_all, start_run
from prepro import clean_data

REQUIRED_COLUMNS = [
    "Tanggal & Waktu",
    "ID Struk",
    "Nama Produk",
    "Kategori",
    "Jumlah Produk",
    "Harga Produk",
]
# CSV header -> bronze/silver column. Any other header lands in the ``extra`` jsonb.
BRONZE = {
    "Tanggal & Waktu": "tanggal_waktu",
    "ID Struk": "id_struk",
    "Tipe Penjualan": "tipe_penjualan",
    "Nama Pelanggan": "nama_pelanggan",
    "Nama Produk": "nama_produk",
    "Kategori": "kategori",
    "Jumlah Produk": "jumlah_produk",
    "Harga Produk": "harga_produk",
    "Metode Pembayaran": "metode_pembayaran",
}
SILVER = {**BRONZE, "Total_harga": "total_harga", "Jam": "jam"}
OPTIONAL_TEXT = ("tipe_penjualan", "nama_pelanggan", "kategori", "metode_pembayaran")
# View ``gold_sales`` column -> frame header. The other headers come back in ``extra``.
COLUMNS = {
    "Tanggal & Waktu": "tanggal_waktu",
    "ID Struk": "id_struk",
    "Nama Produk": "nama_produk",
    "Kategori": "kategori",
    "Jumlah Produk": "jumlah_produk",
    "Harga Produk": "harga_produk",
    "Total_harga": "total_harga",
    "Jam": "jam",
}
MAX_CSV_BYTES = 50 * 1024 * 1024


class PipelineError(ValueError):
    """Invalid input; the message is safe to show to the user."""


def read_raw(data: bytes) -> pd.DataFrame:
    """CSV bytes -> frame of untouched strings (empty cells stay '')."""
    try:
        return pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False)
    except Exception as exc:  # noqa: BLE001 - surface parse errors
        raise PipelineError(f"The CSV could not be read: {exc}") from exc


def bronze_rows(raw: pd.DataFrame, run_id: str, filename: str, mapping: dict = BRONZE) -> list[dict]:
    return [
        {
            "run_id": run_id,
            "row_no": row_no,
            "source_file": filename,
            **{mapping[h]: v for h, v in record.items() if h in mapping},
            "extra": {h: v for h, v in record.items() if h not in mapping},
        }
        for row_no, record in enumerate(raw.to_dict("records"), start=1)
    ]


def raw_frame(rows: list[dict], mapping: dict = BRONZE) -> pd.DataFrame:
    """Bronze rows -> the CSV-shaped frame (original headers, plus ``row_no``)."""
    names = {column: header for header, column in mapping.items()}
    frame = pd.DataFrame(
        [
            {**{h: r.get(c) for c, h in names.items()}, **(r.get("extra") or {}), "row_no": r["row_no"]}
            for r in rows
        ]
    )
    # A header the CSV never had is None on every row: drop it so it counts as missing.
    return frame.dropna(axis=1, how="all")


def clean_frame(raw: pd.DataFrame) -> pd.DataFrame:
    """Raw strings -> typed rows. Rows that fail validation are simply absent from the result."""
    missing = [c for c in REQUIRED_COLUMNS if c not in raw.columns]
    if missing:
        raise PipelineError(
            "Required columns not found: "
            + ", ".join(missing)
            + ". Rename the CSV columns to match the standard schema."
        )
    try:
        df = clean_data(raw.copy())
    except Exception as exc:  # noqa: BLE001 - surface cleaning errors
        raise PipelineError(f"Could not clean the data: {exc}") from exc
    for column in ("ID Struk", "Nama Produk"):
        df[column] = df[column].map(lambda v: (str(v).strip() or None) if pd.notna(v) else None)
    # Gold key and money columns must be present, otherwise the row is rejected.
    return df.dropna(subset=["Tanggal & Waktu", "ID Struk", "Nama Produk", "Harga Produk"]).copy()


def clean(data: bytes) -> tuple[pd.DataFrame, int]:
    """CSV bytes -> cleaned frame, without a database. Returns ``(frame, rows_in)``."""
    raw = read_raw(data)
    df = clean_frame(raw)
    if df.empty:
        raise PipelineError("No valid rows after cleaning.")
    return df, len(raw)


def _reason(row: dict) -> str:
    if not str(row["ID Struk"]).strip():
        return "ID Struk is empty"
    if not str(row["Nama Produk"]).strip():
        return "Nama Produk is empty"
    quantity = pd.to_numeric(row["Jumlah Produk"], errors="coerce")
    if pd.isna(quantity):
        return "Jumlah Produk is not a number"
    if quantity < 0:
        return "Jumlah Produk is negative"
    price = pd.to_numeric(re.sub(r"[^0-9.]", "", str(row["Harga Produk"]).replace(",", "")), errors="coerce")
    if pd.isna(price):
        return "Harga Produk is invalid"
    return "Tanggal & Waktu is invalid"  # the only check left in clean_data


def reject_rows(raw: pd.DataFrame, df: pd.DataFrame, run_id: str) -> list[dict]:
    lost = raw.loc[~raw.index.isin(df.index)]
    return [
        {
            "run_id": run_id,
            "row_no": int(record["row_no"]),
            "reason": _reason(record),
            "raw": {k: v for k, v in record.items() if k != "row_no"},
        }
        for record in lost.to_dict("records")
    ]


def to_rows(df: pd.DataFrame, run_id: str) -> list[dict]:
    extras = [c for c in df.columns if c not in SILVER and c != "row_no"]
    rows = []
    for record in df.to_dict("records"):
        row = {SILVER[k]: jsonable(record.get(k)) for k in SILVER}
        for column in OPTIONAL_TEXT:  # blank -> NULL
            row[column] = (str(row[column]).strip() or None) if row[column] is not None else None
        row["jam"] = int(row["jam"])
        rows.append(
            {
                **row,
                "run_id": run_id,
                "row_no": int(record["row_no"]),
                "extra": {k: jsonable(record[k]) for k in extras},
            }
        )
    return rows


def from_rows(rows: list[dict]) -> pd.DataFrame:
    """``gold_sales`` rows -> the frame shape Gen BI and the dashboard already use."""
    names = {v: k for k, v in COLUMNS.items()}
    if not rows:
        return pd.DataFrame(columns=list(COLUMNS))
    base = pd.DataFrame([{names[c]: r[c] for c in names} for r in rows])
    extra = pd.DataFrame([r.get("extra") or {} for r in rows])
    frame = pd.concat([base, extra], axis=1)
    frame["Tanggal & Waktu"] = pd.to_datetime(frame["Tanggal & Waktu"], errors="coerce")
    for column in ("Jumlah Produk", "Harga Produk", "Total_harga", "Jam"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame


def chunks(rows: list[dict]):
    for start in range(0, len(rows), db.CHUNK_SIZE):
        yield rows[start : start + db.CHUNK_SIZE]


def _silver_and_gold(http: httpx.Client, run_id: str, raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    df = clean_frame(raw)
    for chunk in chunks(reject_rows(raw, df, run_id)):
        insert(http, "silver_rejected_rows", chunk)
    if df.empty:
        raise PipelineError("No valid rows after cleaning.")
    for chunk in chunks(to_rows(df, run_id)):
        insert(http, "silver_sales", chunk)
    rows_new = rpc(http, "refresh_gold_sales", {"p_run": run_id})
    return df, {
        "rows_in": len(raw),
        "rows_ok": len(df),
        "rows_rejected": len(raw) - len(df),
        "rows_new": rows_new,
    }


def settle(http: httpx.Client, run_id: str, work) -> tuple[pd.DataFrame, dict]:
    """Run ``work`` and record the outcome in ``ingest_runs``."""
    try:
        df, stats = work()
    except Exception as exc:
        # Bronze stays; the run can be rebuilt with --rerun.
        finish_run(http, run_id, status="failed", error=str(exc)[:1000])
        raise
    finish_run(http, run_id, status="success", **stats)
    return df, stats


def run(filename: str, data: bytes, *, client: httpx.Client | None = None) -> dict:
    """Archive the file, then load bronze -> silver -> gold."""
    if db.config() is None:
        raise db.DatabaseError("SUPABASE_URL / SUPABASE_SERVICE_KEY are not set.")
    if len(data) > MAX_CSV_BYTES:
        raise PipelineError("The CSV is too large (max 50 MB).")
    run_id = str(uuid.uuid4())

    def load(http: httpx.Client):
        raw = read_raw(data)
        rows = bronze_rows(raw, run_id, filename)
        for chunk in chunks(rows):
            insert(http, "bronze_sales", chunk)
        return _silver_and_gold(http, run_id, raw_frame(rows))

    with db._use(client) as http:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", filename or "sales.csv")[-80:]
        file_path = storage.upload(f"sales/{run_id}_{safe}", data, "text/csv", client=http)
        start_run(http, run_id, "sales", filename, file_path)
        df, stats = settle(http, run_id, lambda: load(http))
    return {"run_id": run_id, "file_path": file_path, **stats, "frame": df}


def reprocess(run_id: str, *, client: httpx.Client | None = None) -> dict:
    """Rebuild silver and gold of an earlier run from its bronze rows."""
    if db.config() is None:
        raise db.DatabaseError("SUPABASE_URL / SUPABASE_SERVICE_KEY are not set.")

    def rebuild(http: httpx.Client):
        columns = ",".join(["row_no", *BRONZE.values(), "extra"])
        rows = select_all(http, "bronze_sales", {"run_id": f"eq.{run_id}", "select": columns, "order": "row_no.asc"})
        remove(http, "silver_sales", {"run_id": f"eq.{run_id}"})
        remove(http, "silver_rejected_rows", {"run_id": f"eq.{run_id}"})
        return _silver_and_gold(http, run_id, raw_frame(rows))

    with db._use(client) as http:
        if not select(http, "ingest_runs", {"id": f"eq.{run_id}", "pipeline": "eq.sales", "select": "id"}):
            raise PipelineError(f"Run {run_id} not found.")
        _, stats = settle(http, run_id, lambda: rebuild(http))
    return {"run_id": run_id, **stats}


def load_gold(*, client: httpx.Client | None = None) -> pd.DataFrame:
    columns = ",".join([*COLUMNS.values(), "extra"])
    with db._use(client) as http:
        return from_rows(select_all(http, "gold_sales", {"select": columns, "order": "id.asc"}))


def main(argv: list[str] | None = None) -> int:
    from pathlib import Path

    from dotenv import load_dotenv

    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("csv", nargs="?", type=Path)
    parser.add_argument("--rerun", metavar="RUN_ID")
    args = parser.parse_args(argv)
    if args.rerun:
        result = reprocess(args.rerun)
    elif args.csv:
        result = run(args.csv.name, args.csv.read_bytes())
        result.pop("frame")
    else:
        parser.error("provide a CSV file or --rerun RUN_ID")
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
