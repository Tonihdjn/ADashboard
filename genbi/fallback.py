"""Deterministic fallback planner.

Used when Ollama is unavailable, returns invalid JSON twice, or the user has
not pulled a model yet. It is intentionally simple: keyword matching against
the real column names, then the same validation pipeline as the LLM output.
"""
from __future__ import annotations

from .spec import MAX_PANELS


def _pick(names: dict[str, str], *aliases: str) -> str | None:
    for alias in aliases:
        if alias in names:
            return names[alias]
    return None


def generate_spec(question: str, schema: dict) -> dict:
    q = (question or "").lower()
    names = {
        str(column["name"]).lower(): str(column["name"])
        for column in schema.get("columns", [])
    }

    ts = _pick(names, "tanggal & waktu", "tanggal", "waktu", "timestamp", "date", "datetime")
    revenue = _pick(
        names,
        "total_harga",
        "total harga",
        "omset",
        "revenue",
        "penjualan",
        "pendapatan",
        "total_price",
    )
    quantity = _pick(names, "jumlah produk", "quantity", "qty", "jumlah_produk")
    product = _pick(names, "nama produk", "produk", "product", "nama_produk")
    category = _pick(names, "kategori", "category")
    receipt = _pick(names, "id struk", "struk", "receipt_id", "receipt", "id_struk")
    customer = _pick(names, "nama pelanggan", "pelanggan", "customer", "nama_pelanggan")
    hour = _pick(names, "jam", "hour")
    cluster = _pick(names, "cluster", "segmen", "segment", "segmentation")

    panels: list[dict] = []
    seen: set[tuple] = set()

    def add(panel: dict) -> None:
        key = (
            panel.get("type"),
            panel.get("dimension"),
            panel.get("metric"),
            panel.get("agg"),
            panel.get("series"),
        )
        if key in seen:
            return
        seen.add(key)
        panels.append(panel)

    def metric(title: str, field: str | None, agg: str) -> None:
        add(
            {
                "title": title,
                "type": "metric",
                "dimension": None,
                "metric": field,
                "agg": agg,
                "sort": None,
                "limit": 1,
            }
        )

    def line(title: str, dimension: str, field: str | None, agg: str, grain: str = "day") -> None:
        add(
            {
                "title": title,
                "type": "line",
                "dimension": dimension,
                "metric": field,
                "agg": agg,
                "time_grain": grain,
                "sort": "asc",
                "limit": 5000,
            }
        )

    def bar(title: str, dimension: str, field: str | None, agg: str, limit: int = 10) -> None:
        add(
            {
                "title": title,
                "type": "bar",
                "dimension": dimension,
                "metric": field,
                "agg": agg,
                "sort": "desc",
                "limit": limit,
            }
        )

    def pie(title: str, dimension: str, field: str | None, agg: str) -> None:
        add(
            {
                "title": title,
                "type": "pie",
                "dimension": dimension,
                "metric": field,
                "agg": agg,
                "sort": "desc",
                "limit": 12,
                "options": {"donut": True},
            }
        )

    wants_dashboard = any(
        token in q
        for token in ("dashboard", "dasbor", "laporan", "report", "ringkasan", "summary")
    )
    wants_kpi = any(
        token in q
        for token in ("kpi", "total", "ringkasan", "summary", "metrik", "angka", "overview")
    )
    wants_trend = any(
        token in q
        for token in (
            "tren",
            "trend",
            "harian",
            "per hari",
            "waktu",
            "bulan",
            "minggu",
            "time series",
            "seiring",
            "daily",
            "monthly",
            "weekly",
            "over time",
        )
    )
    wants_top = any(
        token in q
        for token in ("top", "best", "most", "terbanyak", "terlaris", "laris", "ranking", "peringkat", "paling")
    )
    wants_category = "kategori" in q or "category" in q
    wants_product = "produk" in q or "product" in q
    wants_hour = "jam" in q or "hour" in q
    wants_customer = any(
        token in q for token in ("pelanggan", "customer", "cluster", "segmen", "segment")
    )
    wants_transaction = any(
        token in q for token in ("transaksi", "transaction", "struk", "order", "pesanan", "receipt")
    )

    # KPI cards first: they make any dashboard feel intentional.
    if wants_kpi:
        if revenue:
            metric("Total Revenue", revenue, "sum")
        if receipt:
            metric("Number of Transactions", receipt, "nunique")
        if quantity:
            metric("Total Products Sold", quantity, "sum")
        if customer:
            metric("Number of Customers", customer, "nunique")

    if wants_hour and hour:
        add(
            {
                "title": "Average Products per Hour",
                "type": "line",
                "dimension": hour,
                "metric": quantity,
                "agg": "mean" if quantity else "count",
                "time_grain": None,  # hour column is numeric, not datetime
                "sort": "asc",
                "limit": 24,
            }
        )

    if wants_customer and cluster:
        bar("Customers per Cluster", cluster, None, "count")
    elif wants_customer and customer and revenue:
        bar(
            "Top Customers by Revenue",
            customer,
            revenue,
            "sum",
            10 if wants_top else 20,
        )

    if wants_trend and ts:
        if revenue:
            line("Daily Revenue Trend", ts, revenue, "sum", "day")
        elif receipt:
            line("Daily Transactions Trend", ts, receipt, "nunique", "day")
        elif quantity:
            line("Daily Products Sold Trend", ts, quantity, "sum", "day")

    if wants_category and category:
        if revenue:
            pie("Revenue Share by Category", category, revenue, "sum")
        else:
            bar("Transactions per Category", category, None, "count")

    if wants_product and product:
        limit = 10 if wants_top else 20
        if quantity:
            bar(
                "Top Products by Units Sold",
                product,
                quantity,
                "sum",
                limit,
            )
        elif revenue:
            bar("Top Products by Revenue", product, revenue, "sum", limit)

    if wants_transaction and ts:
        if receipt:
            line("Daily Transactions Trend", ts, receipt, "nunique", "day")
        else:
            line("Daily Transactions Trend", ts, None, "count", "day")

    # If the request was vague (or explicitly asked for a dashboard), fill in
    # a sensible default set instead of returning a single lonely chart.
    if wants_dashboard or not panels:
        if ts and revenue:
            line("Daily Revenue Trend", ts, revenue, "sum", "day")
        if product and quantity:
            bar("Top Products by Units Sold", product, quantity, "sum", 10)
        elif product and revenue:
            bar("Top Products by Revenue", product, revenue, "sum", 10)
        if category and revenue:
            pie("Revenue Share by Category", category, revenue, "sum")

    if not panels:
        # Last resort: a readable table. The validator accepts this.
        add(
            {
                "title": "Data Table",
                "type": "table",
                "dimension": None,
                "metric": None,
                "agg": "raw",
                "limit": 100,
            }
        )

    return {
        "title": "Gen BI Dashboard",
        "description": f"Automatic dashboard for the question: {question.strip()[:180]}",
        "panels": panels[:MAX_PANELS],
    }
