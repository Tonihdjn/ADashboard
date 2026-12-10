"use client";

import clsx from "clsx";
import {
  Code2,
  Download,
  Loader2,
  Sparkles,
  Wand2,
} from "lucide-react";
import { useState } from "react";

import { formatValue } from "@/lib/format";
import type { GenerateResponse, PanelResult, Spec } from "@/lib/types";
import { Badge, Card, buttonClass, SectionHeading } from "./ui";
import { PanelChart } from "./charts";

export const EXAMPLES = [
  "Create a dashboard with the daily revenue trend, top 5 products, and revenue share by category",
  "Show KPIs for total revenue, number of transactions, and average spend per receipt",
  "Analyze peak hours: average products per hour and the daily transaction trend",
  "Customer segmentation by cluster",
  "What is the refund time limit in the SOP?",
];

export function MetricPanelCard({ result }: { result: PanelResult }) {
  const panel = result.panel;
  const value = formatValue(result.value, panel.options?.format);
  return (
    <Card className="flex min-h-[130px] flex-col justify-between">
      <div className="flex items-start justify-between gap-2">
        <p className="text-[12px] text-ink/60">{panel.title}</p>
        <Badge tone="neutral">{panel.agg}</Badge>
      </div>
      <p className="mt-4 text-[28px] font-semibold leading-none tracking-tight">
        {value}
      </p>
      <p className="mt-2 text-[10.5px] text-muted">
        {panel.metric ? `${panel.metric} · ${panel.agg}` : "row count"}
      </p>
    </Card>
  );
}

export function PanelCard({ result }: { result: PanelResult }) {
  const panel = result.panel;
  const meta = [panel.type, panel.agg, panel.dimension, panel.metric].filter(
    Boolean,
  );
  return (
    <Card className="flex w-full flex-col">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="text-[13.5px] font-semibold tracking-tight">
            {panel.title ?? "Panel"}
          </h3>
          <p className="mt-0.5 text-[10.5px] text-muted">
            {meta.join(" · ")}
          </p>
        </div>
        <Badge tone="accent">{panel.type}</Badge>
      </div>
      <div className="mt-4 flex-1">
        {result.kind === "error" ? (
          <div className="grid h-[180px] place-items-center rounded-2xl bg-red-50 px-4 text-center text-[11.5px] leading-relaxed text-red-500">
            {result.error ?? "The panel failed to run."}
          </div>
        ) : (
          <PanelChart result={result} />
        )}
      </div>
    </Card>
  );
}

// Tailwind needs literal class names: KPI columns by how many KPIs there are.
const METRIC_COLS: Record<number, string> = {
  1: "sm:grid-cols-2 xl:grid-cols-4",
  2: "sm:grid-cols-2",
  3: "sm:grid-cols-3",
  4: "sm:grid-cols-2 xl:grid-cols-4",
};

/** Full row for panels that need width (tables, heatmaps, long series); half for the rest. */
function isWide(item: PanelResult): boolean {
  const rows = item.rows?.length ?? 0;
  switch (item.panel.type) {
    case "table":
    case "heatmap":
      return true;
    case "line":
    case "area":
      return rows > 12;
    case "bar":
      return rows > 10;
    default:
      return false;
  }
}

export function PanelGrid({ panels }: { panels: PanelResult[] }) {
  const metrics = panels.filter((item) => item.kind === "metric");
  const charts = panels.filter((item) => item.kind !== "metric");
  const wide = charts.map(isWide);
  // An odd number of half-width panels would leave a hole: the last one takes the full row.
  const halves = wide.filter((w) => !w).length;
  if (halves % 2 === 1) wide[wide.lastIndexOf(false)] = true;

  return (
    <div className="space-y-4">
      {metrics.length > 0 ? (
        <div className={clsx("grid gap-4", METRIC_COLS[Math.min(metrics.length, 4)])}>
          {metrics.map((item, index) => (
            <MetricPanelCard key={`metric-${index}`} result={item} />
          ))}
        </div>
      ) : null}
      {charts.length > 0 ? (
        <div className="grid grid-flow-row-dense gap-4 lg:grid-cols-2">
          {charts.map((item, index) => (
            <div key={`panel-${index}`} className={clsx("flex", wide[index] && "lg:col-span-2")}>
              <PanelCard result={item} />
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export function SpecViewer({
  result,
  onRerun,
}: {
  result: GenerateResponse;
  onRerun?: (spec: Spec) => void;
}) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(() =>
    JSON.stringify(result.spec, null, 2),
  );

  const download = () => {
    const blob = new Blob([JSON.stringify(result.spec, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "genbi-dashboard.json";
    anchor.click();
    URL.revokeObjectURL(url);
  };

  return (
    <Card className="p-0">
      <div className="flex flex-wrap items-center gap-2 px-5 py-4">
        <button
          type="button"
          onClick={() => setOpen((value) => !value)}
          className={buttonClass({ variant: "ghost", size: "sm" })}
        >
          <Code2 className="h-3.5 w-3.5" />
          {open ? "Hide spec" : "View spec JSON"}
        </button>
        <button
          type="button"
          onClick={download}
          className={buttonClass({ variant: "outline", size: "sm" })}
        >
          <Download className="h-3.5 w-3.5" />
          Download
        </button>
        {result.provider ? (
          <span className="ml-auto text-[10.5px] text-muted">
            {result.provider} · {result.model}
          </span>
        ) : null}
      </div>
      {open ? (
        <div className="border-t border-line/70 px-5 pb-5 pt-4">
          <textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            rows={18}
            spellCheck={false}
            className="w-full resize-y rounded-2xl border border-line bg-black/[0.015] p-4 font-mono text-[11px] leading-relaxed outline-none focus:border-accent/50"
          />
          {onRerun ? (
            <div className="mt-3 flex justify-end">
              <button
                type="button"
                onClick={() => {
                  try {
                    onRerun(JSON.parse(draft) as Spec);
                  } catch {
                    // invalid JSON: keep the editor open
                  }
                }}
                className={buttonClass({ variant: "dark", size: "sm" })}
              >
                Run the edited spec
              </button>
            </div>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}
