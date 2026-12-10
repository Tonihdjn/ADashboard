import { BarChart3, Download, FileText, Sparkles } from "lucide-react";

import { RevenueChart } from "@/components/charts";
import { Badge, Card, buttonClass } from "@/components/ui";
import { formatCurrency } from "@/lib/format";
import { mockCategories } from "@/lib/mock";

export default function ReportsPage() {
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
            <FileText className="h-3.5 w-3.5" />
            PDF
          </button>
          <button type="button" className={buttonClass({ variant: "dark", size: "sm" })}>
            <Download className="h-3.5 w-3.5" />
            Export
          </button>
        </div>
      </section>

      <div className="grid gap-4 xl:grid-cols-12">
        <div className="xl:col-span-8">
          <RevenueChart />
        </div>
        <div className="space-y-4 xl:col-span-4">
          <Card>
            <div className="flex items-center justify-between">
              <h2 className="text-[13.5px] font-semibold">Available Reports</h2>
              <Badge tone="accent">
                <Sparkles className="h-3 w-3" /> Auto
              </Badge>
            </div>
            <ul className="mt-4 space-y-3">
              {[
                "Monthly Sales Report",
                "Product Category Report",
                "Payment Method Report",
                "Top Customers Report",
              ].map((item) => (
                <li
                  key={item}
                  className="flex items-center justify-between rounded-2xl border border-line/80 px-3 py-2.5"
                >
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
          <Card>
            <h2 className="text-[13.5px] font-semibold">Category Contribution</h2>
            <ul className="mt-4 space-y-3">
              {mockCategories.map((category) => (
                <li key={category.name}>
                  <div className="flex items-center justify-between text-[11.5px]">
                    <span className="text-ink/70">{category.name}</span>
                    <span className="font-medium">
                      {formatCurrency(category.amount, true)}
                    </span>
                  </div>
                  <div className="mt-1.5 h-1.5 overflow-hidden rounded-pill bg-black/[0.05]">
                    <div
                      className="h-full rounded-pill bg-accent"
                      style={{ width: `${category.value}%` }}
                    />
                  </div>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}
