"use client";

import { BarChart3, Download, FileText, TrendingUp } from "lucide-react";
import { useEffect, useState } from "react";

import { Badge, Card, SectionHeading, buttonClass } from "@/components/ui";
import { formatCurrency } from "@/lib/format";
import { fetchReportsSummary } from "@/lib/api";
import type { CategorySummary, DailySummary } from "@/lib/types";

function RevenueSparkline({ daily }: { daily: DailySummary[] }) {
  if (daily.length === 0) return <p className="text-[12px] text-muted">No data yet.</p>;
  const max = Math.max(...daily.map((d) => d.nominal_transaksi));
  const last30 = daily.slice(-30);
  return (
    <div className="mt-3 flex h-16 items-end gap-0.5">
      {last30.map((d) => (
        <div
          key={d.tanggal}
          title={`${d.tanggal}: ${formatCurrency(d.nominal_transaksi, true)}`}
          className="flex-1 rounded-sm bg-accent/70 hover:bg-accent transition-colors"
          style={{ height: `${Math.max(4, (d.nominal_transaksi / max) * 100)}%` }}
        />
      ))}
    </div>
  );
}

export default function ReportsPage() {
  const [categories, setCategories] = useState<CategorySummary[]>([]);
  const [daily, setDaily] = useState<DailySummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchReportsSummary()
      .then(({ categories: cats, daily: d }) => { setCategories(cats); setDaily(d); })
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load report data."))
      .finally(() => setLoading(false));
  }, []);

  const totalOmset = categories.reduce((s, c) => s + c.total_omset, 0);
  const totalTx = daily.reduce((s, d) => s + d.banyak_transaksi, 0);

  return (
    <div className="space-y-4">
      <section className="flex flex-wrap items-end justify-between gap-3 px-1 pt-1">
        <div>
          <h1 className="text-[28px] font-semibold leading-tight tracking-tight sm:text-[34px]">
            Reports
          </h1>
          <p className="mt-1 text-[12.5px] text-muted">
            Ready-to-download report summaries for performance reviews.
          </p>
        </div>
        <div className="flex gap-2">
          <button type="button" className={buttonClass({ variant: "outline", size: "sm" })}>
            <FileText className="h-3.5 w-3.5" /> PDF
          </button>
          <button type="button" className={buttonClass({ variant: "dark", size: "sm" })}>
            <Download className="h-3.5 w-3.5" /> Export
          </button>
        </div>
      </section>

      {error ? (
        <Card className="border-amber-200 bg-amber-50/70">
          <p className="text-[12px] text-amber-700">{error}</p>
        </Card>
      ) : null}

      {/* KPI row */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[
          { label: "Total Revenue", value: formatCurrency(totalOmset), sub: `${daily.length} days of data` },
          { label: "Total Transactions", value: totalTx.toLocaleString(), sub: "all time" },
          { label: "Categories", value: String(categories.length), sub: "product categories" },
          {
            label: "Avg Daily Revenue",
            value: daily.length ? formatCurrency(totalOmset / daily.length, true) : "—",
            sub: "last recorded period",
          },
        ].map((kpi) => (
          <Card key={kpi.label} className="flex flex-col gap-1">
            <p className="text-[11px] uppercase tracking-wide text-muted">{kpi.label}</p>
            <p className="text-[22px] font-semibold leading-tight">
              {loading ? <span className="text-muted">…</span> : kpi.value}
            </p>
            <p className="text-[11px] text-muted">{kpi.sub}</p>
          </Card>
        ))}
      </div>

      <div className="grid gap-4 xl:grid-cols-12">
        {/* Revenue sparkline */}
        <Card className="xl:col-span-8">
          <SectionHeading
            title="Daily Revenue (last 30 days)"
            subtitle={loading ? "Loading…" : `${daily.length} days total`}
            action={<Badge tone="neutral"><TrendingUp className="h-3 w-3" /> Trend</Badge>}
          />
          {loading ? (
            <p className="mt-4 text-[12px] text-muted">Loading…</p>
          ) : (
            <RevenueSparkline daily={daily} />
          )}
        </Card>

        {/* Category breakdown */}
        <Card className="xl:col-span-4">
          <SectionHeading title="Category Contribution" subtitle="By total revenue." />
          {loading ? (
            <p className="mt-4 text-[12px] text-muted">Loading…</p>
          ) : categories.length === 0 ? (
            <p className="mt-4 text-[12px] text-muted">No data yet. Upload sales data first.</p>
          ) : (
            <ul className="mt-4 space-y-3">
              {categories.map((cat) => (
                <li key={cat.kategori}>
                  <div className="flex items-center justify-between text-[11.5px]">
                    <span className="inline-flex items-center gap-1.5 text-ink/70">
                      <BarChart3 className="h-3 w-3 text-accent" />
                      {cat.kategori}
                    </span>
                    <span className="font-medium">{formatCurrency(cat.total_omset, true)}</span>
                  </div>
                  <div className="mt-1.5 h-1.5 overflow-hidden rounded-pill bg-black/[0.05]">
                    <div
                      className="h-full rounded-pill bg-accent"
                      style={{ width: `${totalOmset ? (cat.total_omset / totalOmset) * 100 : 0}%` }}
                    />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {/* Available reports list */}
      <Card>
        <SectionHeading title="Available Reports" action={<Badge tone="accent"><TrendingUp className="h-3 w-3" /> Auto</Badge>} />
        <ul className="mt-4 space-y-3">
          {["Monthly Sales Report", "Product Category Report", "Payment Method Report", "Top Customers Report"].map((item) => (
            <li key={item} className="flex items-center justify-between rounded-2xl border border-line/80 px-3 py-2.5">
              <span className="inline-flex items-center gap-2 text-[12px]">
                <span className="grid h-7 w-7 place-items-center rounded-full bg-accent-soft text-accent">
                  <BarChart3 className="h-3.5 w-3.5" />
                </span>
                {item}
              </span>
              <span className="text-[10.5px] text-muted">XLSX</span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
