import type { Spec } from "./types";

/** The Overview dashboard: a fixed spec run on the gold data. No LLM, same panels every time.
 * The spec validator allows at most 8 panels. */
export const OVERVIEW_SPEC = {
  title: "Sales Overview",
  description: "Overall sales across all data.",
  panels: [
    { title: "Total Revenue", type: "metric", metric: "Total_harga", agg: "sum", options: { format: "currency" } },
    { title: "Number of Transactions", type: "metric", metric: "ID Struk", agg: "nunique", options: { format: "number" } },
    { title: "Products Sold", type: "metric", metric: "Jumlah Produk", agg: "sum", options: { format: "number" } },
    { title: "Number of Customers", type: "metric", metric: "Nama Pelanggan", agg: "nunique", options: { format: "number" } },
    {
      title: "Monthly Revenue Trend",
      type: "line",
      dimension: "Tanggal & Waktu",
      metric: "Total_harga",
      agg: "sum",
      time_grain: "month",
      options: { format: "currency" },
    },
    {
      title: "Revenue by Category",
      type: "pie",
      dimension: "Kategori",
      metric: "Total_harga",
      agg: "sum",
      options: { format: "currency" },
    },
    {
      title: "Top 10 Products (Revenue)",
      type: "bar",
      dimension: "Nama Produk",
      metric: "Total_harga",
      agg: "sum",
      sort: "desc",
      limit: 10,
      options: { format: "currency" },
    },
    {
      title: "Revenue by Payment Method",
      type: "bar",
      dimension: "Metode Pembayaran",
      metric: "Total_harga",
      agg: "sum",
      sort: "desc",
      options: { format: "currency" },
    },
  ],
} as unknown as Spec;
