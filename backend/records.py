"""DB specialist: look up individual records in the gold tables (read-only).

The LLM never writes SQL. It picks one table from ``TABLES`` and filters on the columns
listed there; ``build_query`` rejects everything else and caps the result at MAX_ROWS.
Aggregations and charts belong to the Gen BI specialist, not here. Customer contact
details (``kontak``) are not in any column list, so they are never returned.
"""
from __future__ import annotations

import json
import re
from datetime import date

from backend import db
from backend.chat.models import resolve
from genbi.llm import _chat
from pipelines import select

MAX_ROWS = 50
TIMESTAMPS = {"tanggal_waktu", "pertama_beli", "terakhir_beli"}
TABLES = {
    "transaksi": {
        "from": "gold_transaksi_detail",
        "about": "one row per receipt",
        "columns": ["id_struk", "tanggal_waktu", "tipe_penjualan", "nama_pelanggan", "kota",
                    "metode_pembayaran", "jumlah_item", "jumlah_produk", "total_harga"],
        "text": ["id_struk", "tipe_penjualan", "nama_pelanggan", "kota", "metode_pembayaran"],
        "range": ["tanggal_waktu", "jumlah_item", "jumlah_produk", "total_harga"],
        "order": "tanggal_waktu.desc",
    },
    "item": {
        "from": "fact_item_transaksi",
        "about": "the contents of each receipt, one row per product",
        "columns": ["id_struk", "tanggal_waktu", "nama_produk", "kategori", "jumlah_produk",
                    "harga_produk", "total_harga"],
        "text": ["id_struk", "nama_produk", "kategori"],
        "range": ["tanggal_waktu", "jumlah_produk", "harga_produk", "total_harga"],
        "order": "tanggal_waktu.desc",
    },
    "produk": {
        "from": "dim_produk",
        "about": "product master: category, last selling price, list price, HPP (cost)",
        "columns": ["nama_produk", "kategori", "harga_satuan", "harga_list", "hpp"],
        "text": ["nama_produk", "kategori"],
        "range": ["harga_satuan", "harga_list", "hpp"],
        "order": "nama_produk.asc",
    },
    "pelanggan": {
        "from": "dim_pelanggan",
        "about": "customer master: city, number of transactions, total spend",
        "columns": ["nama_pelanggan", "kota", "tanggal_daftar", "jumlah_transaksi", "total_belanja",
                    "pertama_beli", "terakhir_beli"],
        "text": ["nama_pelanggan", "kota"],
        "range": ["tanggal_daftar", "jumlah_transaksi", "total_belanja", "pertama_beli", "terakhir_beli"],
        "order": "total_belanja.desc",
    },
    "target": {
        "from": "gold_target_vs_aktual",
        "about": "monthly revenue target vs actual; empty kategori and nama_produk = overall target",
        "columns": ["periode", "kategori", "nama_produk", "target_omset", "aktual_omset", "pencapaian_persen"],
        "text": ["kategori", "nama_produk"],
        "range": ["periode", "target_omset", "aktual_omset", "pencapaian_persen"],
        "order": "periode.desc",
    },
}


def _prompt() -> str:
    lines = [
        "You turn the TASK into one record lookup. Pick one table and filters. "
        "Only look up specific records; never sum or average. Use only these tables and columns:"
    ]
    for name, t in TABLES.items():
        lines.append(f"- {name} ({t['about']}): columns {', '.join(t['columns'])}")
        lines.append(f"  text filters (contains): {', '.join(t['text'])}; number/date filters: {', '.join(t['range'])}")
    lines.append(
        f"Today is {date.today().isoformat()}. Write dates as YYYY-MM-DD. A number/date filter may be a "
        'single value or {"gte": ..., "lte": ...}. Reply with JSON ONLY: {"table":"transaksi","where":{"column":"value"},'
        '"order":"column.desc","limit":20}. "order" and "limit" are optional (limit is at most 50).'
    )
    return "\n".join(lines)

def _value(value) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError("a filter value must be text or a number")
    return re.sub(r"[*%]", "", str(value)).strip()[:100]


def build_query(plan: dict) -> tuple[str, dict]:
    """Validate an LLM plan. Returns (table name, PostgREST params); ValueError if not allowed."""
    table = plan.get("table")
    if table not in TABLES:
        raise ValueError(f"unknown table: {table}")
    spec = TABLES[table]
    params: dict = {"select": ",".join(spec["columns"])}
    where = plan.get("where") or {}
    if not isinstance(where, dict):
        raise ValueError("where must be an object")
    for column, cond in where.items():
        if column in spec["text"]:
            params[column] = f"ilike.*{_value(cond)}*"
        elif column in spec["range"]:
            ops = cond if isinstance(cond, dict) else {"eq": cond}
            found = []
            for op, value in ops.items():
                if op not in ("eq", "gte", "lte"):
                    raise ValueError(f"operator not allowed: {op}")
                value = _value(value)
                if op == "lte" and column in TIMESTAMPS and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                    value += "T23:59:59"  # a bare date would end at 00:00 and skip that whole day
                found.append(f"{op}.{value}")
            params[column] = found[0] if len(found) == 1 else found
        else:
            raise ValueError(f"column cannot be filtered: {column}")
    order = plan.get("order") or spec["order"]
    column, _, direction = str(order).partition(".")
    if column not in spec["columns"] or direction not in ("asc", "desc"):
        raise ValueError(f"invalid order: {order}")
    params["order"] = f"{column}.{direction}"
    try:
        limit = int(plan.get("limit") or 20)
    except (TypeError, ValueError) as exc:
        raise ValueError("limit must be a number") from exc
    params["limit"] = max(1, min(limit, MAX_ROWS))
    return table, params


def _format(table: str, rows: list[dict], limit: int) -> str:
    if not rows:
        return f"No matching records in table {table}."
    head = f"{len(rows)} records from table {table}" + (f" (limited to {limit})" if len(rows) >= limit else "") + ":"
    body = [", ".join(f"{k}={v}" for k, v in row.items() if v is not None) for row in rows]
    return "\n".join([head, *(f"- {line}" for line in body)])


def lookup(task: str, request: dict) -> dict:
    """Find the records ``task`` asks for. Raises on an invalid plan or a database error."""
    if not db.is_enabled():
        raise db.DatabaseError("SUPABASE_URL / SUPABASE_SERVICE_KEY are not set.")
    provider, model = resolve(request)
    raw = _chat(
        [{"role": "system", "content": _prompt()}, {"role": "user", "content": task}],
        model,
        force_json=True,
        provider=provider,
    )
    table, params = build_query(json.loads(raw[raw.find("{") : raw.rfind("}") + 1]))
    with db._use(None) as http:
        rows = select(http, TABLES[table]["from"], params)
    return {"table": table, "rows": rows, "answer": _format(table, rows, params["limit"])}
