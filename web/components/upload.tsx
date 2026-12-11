"use client";

import clsx from "clsx";
import {
  AlertCircle,
  CalendarDays,
  CheckCircle2,
  CheckCircle,
  Clock,
  Columns3,
  FileSpreadsheet,
  FileUp,
  Loader2,
  RefreshCw,
  Sparkles,
  Table2,
  UploadCloud,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { formatCell, formatNumber } from "@/lib/format";
import type { Dataset, IngestRun } from "@/lib/types";
import { uploadHistory } from "@/lib/api";
import { Badge, Card, buttonClass, SectionHeading } from "./ui";

const STANDARD_COLUMNS = [
  "Tanggal & Waktu",
  "ID Struk",
  "Tipe Penjualan",
  "Nama Pelanggan",
  "Nama Produk",
  "Kategori",
  "Jumlah Produk",
  "Harga Produk",
  "Metode Pembayaran",
];

export function Dropzone({
  file,
  onFile,
  loading,
  onUpload,
}: {
  file: File | null;
  onFile: (file: File | null) => void;
  loading: boolean;
  onUpload: () => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  return (
    <Card className="flex h-full flex-col">
      <SectionHeading
        title="Upload sales data"
        subtitle="CSV with the standard ADashboard columns."
        action={<Badge tone="neutral">CSV</Badge>}
      />

      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          const dropped = event.dataTransfer.files?.[0];
          if (dropped) onFile(dropped);
        }}
        className={clsx(
          "mt-5 flex flex-1 flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed px-6 py-10 text-center transition-colors",
          dragging
            ? "border-accent bg-accent-soft/60"
            : "border-line bg-black/[0.015] hover:border-accent/40 hover:bg-accent-soft/30",
        )}
      >
        <span className="grid h-14 w-14 place-items-center rounded-2xl bg-accent text-white shadow-[0_6px_20px_rgba(255,90,31,0.16)]">
          <UploadCloud className="h-6 w-6" />
        </span>
        <span className="text-[13.5px] font-semibold">
          Drag & drop a CSV here
        </span>
        <span className="text-[11.5px] text-muted">
          or click to choose a file Â· max. 50 MB
        </span>
      </button>

      <input
        ref={inputRef}
        type="file"
        accept=".csv,text/csv"
        className="hidden"
        onChange={(event) => onFile(event.target.files?.[0] ?? null)}
      />

      {file ? (
        <div className="mt-4 flex items-center gap-3 rounded-2xl border border-line bg-white p-3">
          <span className="grid h-9 w-9 place-items-center rounded-full bg-accent-soft text-accent">
            <FileSpreadsheet className="h-4 w-4" />
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-[12.5px] font-medium">{file.name}</p>
            <p className="text-[10.5px] text-muted">
              {(file.size / 1024).toFixed(1)} KB
            </p>
          </div>
          <button
            type="button"
            onClick={() => onFile(null)}
            aria-label="Remove file"
            className="grid h-7 w-7 place-items-center rounded-full text-muted hover:bg-black/[0.05] hover:text-ink"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ) : null}

      <button
        type="button"
        onClick={onUpload}
        disabled={!file || loading}
        className={buttonClass({
          variant: "primary",
          className: "mt-4 w-full",
        })}
      >
        {loading ? (
          <Loader2 className="h-4 w-4 animate-spin" />
        ) : (
          <FileUp className="h-4 w-4" />
        )}
        {loading ? "Processing data..." : "Upload & validate"}
      </button>

      <details className="mt-4 rounded-2xl bg-black/[0.02] px-4 py-3">
        <summary className="cursor-pointer text-[11.5px] font-medium text-ink/70">
          Required columns
        </summary>
        <ul className="mt-2 grid grid-cols-1 gap-1 sm:grid-cols-2">
          {STANDARD_COLUMNS.map((column) => (
            <li
              key={column}
              className="flex items-center gap-1.5 text-[11px] text-muted"
            >
              <CheckCircle2 className="h-3 w-3 text-success" />
              {column}
            </li>
          ))}
        </ul>
      </details>
    </Card>
  );
}

export function SchemaCard({ dataset }: { dataset: Dataset }) {
  return (
    <Card className="flex h-full flex-col">
      <SectionHeading
        title="Detected schema"
        subtitle={`${formatNumber(dataset.schema.row_count ?? 0)} rows Â· ${dataset.schema.columns.length} columns`}
        action={
          dataset.schema.date_range ? (
            <Badge tone="neutral">
              <CalendarDays className="h-3 w-3" />
              {dataset.schema.date_range.min.slice(0, 10)} â€”{" "}
              {dataset.schema.date_range.max.slice(0, 10)}
            </Badge>
          ) : null
        }
      />
      <div className="mt-4 max-h-[360px] overflow-auto rounded-2xl border border-line">
        <table className="w-full text-left text-[11.5px]">
          <thead className="sticky top-0 bg-white/95 backdrop-blur">
            <tr className="border-b border-line text-[10px] uppercase tracking-wide text-muted">
              <th className="px-3 py-2.5 font-medium">Column</th>
              <th className="px-3 py-2.5 font-medium">Type</th>
            </tr>
          </thead>
          <tbody>
            {dataset.schema.columns.map((column) => (
              <tr key={column.name} className="border-b border-line/60">
                <td className="px-3 py-2 font-medium">{column.name}</td>
                <td className="px-3 py-2">
                  <Badge
                    tone={
                      column.type === "numeric"
                        ? "success"
                        : column.type === "datetime"
                          ? "accent"
                          : "neutral"
                    }
                  >
                    {column.type}
                  </Badge>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

export function PreviewCard({ dataset }: { dataset: Dataset }) {
  const columns = dataset.schema.columns
    .map((column) => column.name)
    .slice(0, 7);
  const rows = dataset.preview.slice(0, 8);

  return (
    <Card>
      <SectionHeading
        title="Preview data"
        subtitle="The first eight rows after cleaning."
        action={
          <Badge tone="neutral">
            <Columns3 className="h-3 w-3" />
            {dataset.schema.columns.length} columns
          </Badge>
        }
      />
      <div className="mt-4 overflow-x-auto">
        <table className="w-full min-w-[640px] text-left text-[11.5px]">
          <thead>
            <tr className="border-b border-line text-[10px] uppercase tracking-wide text-muted">
              {columns.map((column) => (
                <th key={column} className="whitespace-nowrap px-2 py-2 font-medium">
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index} className="border-b border-line/60">
                {columns.map((column) => (
                  <td
                    key={column}
                    className="max-w-[180px] truncate px-2 py-2 text-ink/70"
                  >
                    {formatCell(row[column])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

export function UploadCta() {
  return (
    <Card className="relative overflow-hidden border-transparent bg-gradient-to-br from-[#111111] to-[#2b2b2b] text-white">
      <div className="pointer-events-none absolute -right-10 -top-16 h-48 w-48 rounded-full bg-accent/30 blur-2xl" />
      <div className="relative flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-[10.5px] uppercase tracking-wide text-white/50">
            Data ready
          </p>
          <h3 className="mt-1 text-[17px] font-semibold">
            Continue to the dashboard or Chatbot
          </h3>
          <p className="mt-1 max-w-md text-[11.5px] leading-relaxed text-white/60">
            The data has been cleaned. Generate visualizations automatically from a
            question, or open the sales dashboard.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a href="/chat" className={buttonClass({ variant: "primary" })}>
            <Sparkles className="h-4 w-4" />
            Open Chatbot
          </a>
          <a
            href="/"
            className={buttonClass({
              variant: "outline",
              className: "border-white/20 bg-white/5 text-white hover:bg-white/10",
            })}
          >
            <Table2 className="h-4 w-4" />
            Dashboard
          </a>
        </div>
      </div>
    </Card>
  );
}

function fmtDate(iso: string) {
  return new Date(iso).toLocaleString("en-US", { day: "2-digit", month: "short", year: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function RunRow({ run }: { run: IngestRun }) {
  const ok = run.status === "success";
  const pending = run.status === "pending" || run.finished_at === null;
  return (
    <tr className="border-t border-line/60 text-[11.5px]">
      <td className="py-2 pr-3 font-mono text-[11px] text-muted">{run.source_file}</td>
      <td className="py-2 pr-3 capitalize text-muted">{run.pipeline}</td>
      <td className="py-2 pr-3">
        {pending ? (
          <span className="flex items-center gap-1 text-muted"><Clock className="h-3 w-3" /> Running…</span>
        ) : ok ? (
          <span className="flex items-center gap-1 text-success"><CheckCircle className="h-3 w-3" /> Done</span>
        ) : (
          <span className="flex items-center gap-1 text-red-500"><AlertCircle className="h-3 w-3" /> Failed</span>
        )}
      </td>
      <td className="py-2 pr-3 text-muted">{run.started_at ? fmtDate(run.started_at) : "—"}</td>
      <td className="py-2 pr-3">
        {run.rows_in != null ? (
          <span>
            {formatNumber(run.rows_ok ?? 0)} / {formatNumber(run.rows_in)} rows
            {(run.rows_rejected ?? 0) > 0 && (
              <span className="ml-1 text-amber-600">({run.rows_rejected} rejected)</span>
            )}
          </span>
        ) : "—"}
      </td>
      {run.error ? (
        <td className="py-2 pr-3 max-w-[220px] truncate text-red-500" title={run.error}>{run.error}</td>
      ) : (
        <td className="py-2 pr-3 text-muted">{run.rows_new != null ? `${formatNumber(run.rows_new)} new gold rows` : "—"}</td>
      )}
    </tr>
  );
}

export function UploadHistory({ pipeline, refreshKey }: { pipeline?: string; refreshKey?: number }) {
  const [runs, setRuns] = useState<IngestRun[]>([]);
  const [loading, setLoading] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const { runs: r } = await uploadHistory(pipeline);
      setRuns(r);
    } catch {
      // silently ignore if backend unavailable
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { void load(); }, [pipeline, refreshKey]);  // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <Card className="mt-4">
      <div className="flex items-center justify-between">
        <SectionHeading title="Upload history" subtitle="Last 20 runs stored in Supabase." />
        <button type="button" onClick={load} disabled={loading} className="text-muted hover:text-ink" aria-label="Refresh">
          <RefreshCw className={clsx("h-3.5 w-3.5", loading && "animate-spin")} />
        </button>
      </div>
      {runs.length === 0 ? (
        <p className="mt-3 text-[12px] text-muted">{loading ? "Loading…" : "No runs yet."}</p>
      ) : (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left">
            <thead>
              <tr className="text-[11px] text-muted">
                <th className="pb-1.5 pr-3 font-medium">File</th>
                <th className="pb-1.5 pr-3 font-medium">Pipeline</th>
                <th className="pb-1.5 pr-3 font-medium">Status</th>
                <th className="pb-1.5 pr-3 font-medium">Started</th>
                <th className="pb-1.5 pr-3 font-medium">Rows</th>
                <th className="pb-1.5 pr-3 font-medium">Result</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => <RunRow key={r.id} run={r} />)}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
