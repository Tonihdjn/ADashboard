"""Ingest a sales CSV into OpenSearch for the Gen BI / Dashboards backend.

Usage:
    python etl/ingest_opensearch.py data.csv --index sales-transactions

Optional column mapping (standard name -> CSV column):
    python etl/ingest_opensearch.py data.csv --mapping-json mapping.json

mapping.json example:
    {
      "Tanggal & Waktu": "Date",
      "ID Struk": "Receipt ID",
      "Nama Produk": "Product",
      "Kategori": "Category",
      "Jumlah Produk": "Qty",
      "Harga Produk": "Price"
    }
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prepro import clean_data, fix_column_name

REQUIRED_COLUMNS = [
    "Tanggal & Waktu",
    "ID Struk",
    "Nama Produk",
    "Kategori",
    "Jumlah Produk",
    "Harga Produk",
]


def _mapping_for(df: pd.DataFrame) -> dict:
    properties: dict[str, dict] = {}
    for name in df.columns:
        series = df[name]
        if pd.api.types.is_datetime64_any_dtype(series):
            properties[name] = {"type": "date"}
        elif pd.api.types.is_integer_dtype(series):
            properties[name] = {"type": "long"}
        elif pd.api.types.is_float_dtype(series):
            properties[name] = {"type": "double"}
        elif pd.api.types.is_bool_dtype(series):
            properties[name] = {"type": "boolean"}
        else:
            properties[name] = {"type": "keyword"}
    return {"mappings": {"properties": properties}}


def _clean_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        try:
            return value.item()
        except (ValueError, AttributeError):
            return str(value)
    return value


def _records(df: pd.DataFrame) -> Iterator[dict]:
    for record in df.to_dict("records"):
        yield {key: _clean_value(value) for key, value in record.items()}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ingest sales CSV into OpenSearch"
    )
    parser.add_argument("csv", help="Path to the sales CSV file")
    parser.add_argument(
        "--index",
        default=os.getenv("OPENSEARCH_INDEX", "sales-transactions"),
        help="Target index name (default: sales-transactions)",
    )
    parser.add_argument(
        "--host",
        default=os.getenv("OPENSEARCH_HOST", "http://localhost:9200"),
        help="OpenSearch URL (default: http://localhost:9200)",
    )
    parser.add_argument("--user", default=os.getenv("OPENSEARCH_USER", ""))
    parser.add_argument("--password", default=os.getenv("OPENSEARCH_PASSWORD", ""))
    parser.add_argument(
        "--mapping-json",
        help="Optional JSON file mapping standard column -> CSV column",
    )
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="Delete the index first (destructive)",
    )
    parser.add_argument("--batch-size", type=int, default=1000)
    args = parser.parse_args()

    try:
        from opensearchpy import OpenSearch, helpers
    except ImportError as exc:
        raise SystemExit(
            "The 'opensearch-py' package is not installed. Run: pip install opensearch-py"
        ) from exc

    df = pd.read_csv(args.csv)
    if args.mapping_json:
        mapping = json.loads(
            Path(args.mapping_json).read_text(encoding="utf-8")
        )
        df = fix_column_name(df, mapping)

    missing = [column for column in REQUIRED_COLUMNS if column not in df.columns]
    if missing:
        raise SystemExit(
            "Required columns not found: "
            + ", ".join(missing)
            + ". Use --mapping-json if the CSV column names differ."
        )

    df = clean_data(df)
    df = df.dropna(subset=["Tanggal & Waktu"]).copy()
    if df.empty:
        raise SystemExit("No valid rows after cleaning.")

    # Build the mapping while the datetime dtype is still available.
    mapping_body = _mapping_for(df)

    # OpenSearch/JSON does not understand pandas Timestamp.
    for column in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[column]):
            df[column] = df[column].dt.strftime("%Y-%m-%dT%H:%M:%S")

    client_kwargs: dict[str, Any] = {"hosts": [args.host], "timeout": 60}
    if args.user:
        client_kwargs["http_auth"] = (args.user, args.password)
    if args.host.startswith("https"):
        client_kwargs["use_ssl"] = True
        client_kwargs["verify_certs"] = (
            os.getenv("OPENSEARCH_VERIFY_CERTS", "true").lower() == "true"
        )

    client = OpenSearch(**client_kwargs)

    if args.recreate and client.indices.exists(index=args.index):
        client.indices.delete(index=args.index)
        print(f"Deleted index {args.index}")

    if not client.indices.exists(index=args.index):
        client.indices.create(index=args.index, body=mapping_body)
        print(f"Created index {args.index}")

    actions = (
        {"_index": args.index, "_source": record} for record in _records(df)
    )
    success, errors = helpers.bulk(
        client,
        actions,
        chunk_size=args.batch_size,
        raise_on_error=False,
    )
    print(f"Indexed {success} documents into {args.index}")
    if errors:
        print(f"{len(errors)} document(s) failed. First error: {errors[0]}")
        raise SystemExit(1)
    print("Done.")


if __name__ == "__main__":
    main()
