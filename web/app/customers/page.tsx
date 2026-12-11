"use client";

import { Mail, MapPin, Phone, Users } from "lucide-react";
import { useEffect, useState } from "react";

import { Badge, Card, SectionHeading, buttonClass } from "@/components/ui";
import { formatCurrency } from "@/lib/format";
import { fetchCustomers } from "@/lib/api";
import type { CustomerRow } from "@/lib/types";

function segment(row: CustomerRow): "Loyal" | "Regular" | "New" {
  if (row.jumlah_transaksi >= 20) return "Loyal";
  if (row.jumlah_transaksi >= 5) return "Regular";
  return "New";
}

function fmtDate(iso: string | null) {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString("id-ID", { day: "2-digit", month: "short", year: "numeric" });
}

export default function CustomersPage() {
  const [customers, setCustomers] = useState<CustomerRow[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchCustomers(100, 0)
      .then(({ customers: rows, total: t }) => { setCustomers(rows); setTotal(t); })
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load customers."))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="space-y-4">
      <section className="flex flex-wrap items-end justify-between gap-3 px-1 pt-1">
        <div>
          <h1 className="text-[28px] font-semibold leading-tight tracking-tight sm:text-[34px]">
            Customers
          </h1>
          <p className="mt-1 text-[12.5px] text-muted">
            Customer segmentation by purchase frequency and spend.
          </p>
        </div>
        <Badge tone="accent" className="px-3 py-1.5">
          <Users className="h-3.5 w-3.5" />
          {total !== null ? `${total.toLocaleString()} customers` : "—"}
        </Badge>
      </section>

      {error ? (
        <Card className="border-amber-200 bg-amber-50/70">
          <p className="text-[12px] text-amber-700">{error}</p>
        </Card>
      ) : null}

      <Card>
        <SectionHeading
          title="Customer List"
          subtitle="Sorted by total spend."
          action={
            <button type="button" className={buttonClass({ variant: "outline", size: "sm" })}>
              Export
            </button>
          }
        />
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[720px] text-left text-[12px]">
            <thead>
              <tr className="border-b border-line text-[10px] uppercase tracking-wide text-muted">
                <th className="py-2.5 font-medium">Customer</th>
                <th className="py-2.5 font-medium">Contact</th>
                <th className="py-2.5 font-medium">City</th>
                <th className="py-2.5 font-medium">Orders</th>
                <th className="py-2.5 font-medium">Total Spend</th>
                <th className="py-2.5 font-medium">Last Purchase</th>
                <th className="py-2.5 font-medium">Segment</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-[12px] text-muted">Loading…</td>
                </tr>
              ) : customers.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-[12px] text-muted">
                    No customers yet. Upload a pelanggan CSV or sales data first.
                  </td>
                </tr>
              ) : customers.map((c, index) => {
                const seg = segment(c);
                return (
                  <tr key={c.id_pelanggan} className="border-b border-line/60">
                    <td className="py-3">
                      <span className="inline-flex items-center gap-2.5">
                        <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-black/[0.05] text-[10px] font-semibold">
                          {String(index + 1).padStart(2, "0")}
                        </span>
                        <span className="font-medium">{c.nama_pelanggan}</span>
                      </span>
                    </td>
                    <td className="py-3 text-ink/60">
                      {c.kontak ? (
                        <span className="inline-flex items-center gap-1.5 text-[10.5px]">
                          <Phone className="h-3 w-3" /> {c.kontak}
                        </span>
                      ) : "—"}
                    </td>
                    <td className="py-3 text-ink/60">
                      {c.kota ? (
                        <span className="inline-flex items-center gap-1.5 text-[10.5px]">
                          <MapPin className="h-3 w-3" /> {c.kota}
                        </span>
                      ) : "—"}
                    </td>
                    <td className="py-3">{c.jumlah_transaksi.toLocaleString()}</td>
                    <td className="py-3 font-medium">{formatCurrency(c.total_belanja)}</td>
                    <td className="py-3 text-ink/60 text-[10.5px]">{fmtDate(c.terakhir_beli)}</td>
                    <td className="py-3">
                      <Badge tone={seg === "Loyal" ? "success" : seg === "Regular" ? "accent" : "neutral"}>
                        {seg}
                      </Badge>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
