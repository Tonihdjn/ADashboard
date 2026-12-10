import type { Spec } from "./types";

/** The Overview dashboard: a fixed spec run on the gold data. No LLM, same panels every time.
 * The spec validator allows at most 8 panels. */
export const OVERVIEW_SPEC = {
  title: "Ringkasan Penjualan",
  description: "Gambaran umum penjualan dari seluruh data.",
  panels: [
    { title: "Total Omset", type: "metric", metric: "Total_harga", agg: "sum", options: { format: "currency" } },
    { title: "Jumlah Transaksi", type: "metric", metric: "ID Struk", agg: "nunique", options: { format: "number" } },
    { title: "Produk Terjual", type: "metric", metric: "Jumlah Produk", agg: "sum", options: { format: "number" } },
    { title: "Jumlah Pelanggan", type: "metric", metric: "Nama Pelanggan", agg: "nunique", options: { format: "number" } },
    {
      title: "Tren Omset Bulanan",
      type: "line",
      dimension: "Tanggal & Waktu",
      metric: "Total_harga",
      agg: "sum",
      time_grain: "month",
      options: { format: "currency" },
    },
    {
      title: "Omset per Kategori",
      type: "pie",
      dimension: "Kategori",
      metric: "Total_harga",
      agg: "sum",
      options: { format: "currency" },
    },
    {
      title: "10 Produk Teratas (Omset)",
      type: "bar",
      dimension: "Nama Produk",
      metric: "Total_harga",
      agg: "sum",
      sort: "desc",
      limit: 10,
      options: { format: "currency" },
    },
    {
      title: "Omset per Metode Pembayaran",
      type: "bar",
      dimension: "Metode Pembayaran",
      metric: "Total_harga",
      agg: "sum",
      sort: "desc",
      options: { format: "currency" },
    },
  ],
} as unknown as Spec;
