"use client";

import { AlertTriangle, CheckCircle2, FileText, FileUp, Loader2, Sparkles, Trash2, UploadCloud, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import clsx from "clsx";

import {
  Dropzone,
  PreviewCard,
  SchemaCard,
  UploadCta,
  UploadHistory,
} from "@/components/upload";
import { Badge, Card, SectionHeading, buttonClass } from "@/components/ui";
import type { Dataset, FeedUpload, Jenis } from "@/lib/types";
import { api } from "@/lib/api";
import {
  clearDataset,
  loadDataset,
  saveDataset,
  type StoredDataset,
} from "@/lib/storage";

const JENIS_OPTIONS: { value: Jenis | ""; label: string }[] = [
  { value: "", label: "Automatic (from column headers)" },
  { value: "sales", label: "Sales transactions" },
  { value: "produk", label: "Product master" },
  { value: "pelanggan", label: "Customer master" },
  { value: "target", label: "Sales targets" },
];
const HEADERS_HINT: Record<Jenis, string> = {
  sales: "Tanggal & Waktu, ID Struk, Nama Produk, Kategori, Jumlah Produk, Harga Produk (optional: Tipe Penjualan, Nama Pelanggan, Metode Pembayaran)",
  produk: "Nama Produk, Kategori, Harga List (optional: HPP)",
  pelanggan: "Nama Pelanggan (optional: Kontak, Kota, Tanggal Daftar)",
  target: "Periode (e.g. 2026-03), Target Omset (optional: Kategori, Nama Produk; both empty = overall target)",
};
const isFeed = (r: Dataset | FeedUpload): r is FeedUpload => r.jenis !== undefined && r.jenis !== "sales";

type Tab = "csv" | "sop";

// ---- CSV tab -------------------------------------------------------------------

function CsvTab() {
  const [file, setFile] = useState<File | null>(null);
  const [dataset, setDataset] = useState<StoredDataset | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [warning, setWarning] = useState("");
  const [jenis, setJenis] = useState<Jenis | "">("");
  const [feed, setFeed] = useState<FeedUpload | null>(null);
  const [historyKey, setHistoryKey] = useState(0);

  useEffect(() => { setDataset(loadDataset()); }, []);

  const upload = async () => {
    if (!file) return;
    setLoading(true);
    setError("");
    setWarning("");
    try {
      const response = await api.upload(file, jenis || undefined);
      if (isFeed(response)) {
        setFeed(response);
        setHistoryKey((k) => k + 1);
        return;
      }
      setFeed(null);
      const stored: StoredDataset = { ...response, filename: file.name };
      saveDataset(stored);
      setDataset(stored);
      if (response.warning) setWarning(response.warning);
      setHistoryKey((k) => k + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not upload the file.");
      setHistoryKey((k) => k + 1);
    } finally {
      setLoading(false);
    }
  };

  const reset = () => { clearDataset(); setDataset(null); setFeed(null); setFile(null); setError(""); setWarning(""); };

  return (
    <div className="space-y-4">
      <Card className="space-y-2">
        <label className="flex flex-wrap items-center gap-3 text-[12.5px] font-medium">
          File type
          <select value={jenis} onChange={(e) => setJenis(e.target.value as Jenis | "")}
            className="rounded-pill border border-line bg-white px-3 py-1.5 text-[12px]">
            {JENIS_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </label>
        <p className="text-[11.5px] leading-relaxed text-muted">
          {jenis ? `Columns: ${HEADERS_HINT[jenis]}` : "The file type is detected from the column names."}
        </p>
      </Card>

      {warning ? (
        <Card className="border-amber-200 bg-amber-50/70">
          <p className="text-[12px] font-semibold text-amber-800">Pipeline warning</p>
          <p className="mt-0.5 text-[11.5px] text-amber-700">{warning}</p>
        </Card>
      ) : null}

      <section className="grid gap-4 lg:grid-cols-2">
        <div className="flex flex-col gap-4">
          <Dropzone file={file} onFile={setFile} loading={loading} onUpload={upload} />
          {dataset ? (
            <button type="button" onClick={reset} className={buttonClass({ variant: "outline", size: "sm", className: "self-start" })}>
              <Trash2 className="h-3.5 w-3.5" /> Remove data
            </button>
          ) : null}
        </div>
        {feed ? (
          <Card className="space-y-3 overflow-x-auto">
            <div className="flex items-center gap-2">
              <h2 className="text-[15px] font-semibold capitalize">{feed.jenis} data loaded</h2>
              <Badge tone="success">{feed.run.rows_ok} of {feed.run.rows_in} rows valid</Badge>
              {feed.run.rows_rejected ? <Badge tone="neutral">{feed.run.rows_rejected} rejected</Badge> : null}
            </div>
            <table className="w-full text-left text-[11.5px]">
              <thead><tr className="text-muted">
                {Object.keys(feed.preview[0] ?? {}).filter((k) => k !== "row_no" && k !== "extra")
                  .map((k) => <th key={k} className="pb-1 pr-4 font-medium">{k}</th>)}
              </tr></thead>
              <tbody>
                {feed.preview.map((row, i) => (
                  <tr key={i} className="border-t border-line/60">
                    {Object.entries(row).filter(([k]) => k !== "row_no" && k !== "extra")
                      .map(([k, v]) => <td key={k} className="py-1 pr-4">{v === null ? "—" : String(v)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        ) : dataset ? <SchemaCard dataset={dataset} /> : (
          <Card className="flex h-full flex-col items-center justify-center gap-3 px-6 py-12 text-center">
            <AlertTriangle className="h-6 w-6 text-ink/40" />
            <h2 className="text-[15px] font-semibold">No data yet</h2>
            <p className="max-w-xs text-[12px] leading-relaxed text-muted">Upload a CSV to see the schema here.</p>
          </Card>
        )}
      </section>

      {error ? (
        <Card className="border-amber-200 bg-amber-50/70">
          <div className="flex items-start gap-3">
            <AlertTriangle className="mt-0.5 h-4 w-4 text-amber-700" />
            <div>
              <p className="text-[12.5px] font-semibold text-amber-800">Upload failed</p>
              <p className="mt-0.5 text-[11.5px] text-amber-700">{error}</p>
            </div>
          </div>
        </Card>
      ) : null}

      {dataset ? <><PreviewCard dataset={dataset} /><UploadCta /></> : null}

      <UploadHistory refreshKey={historyKey} />
    </div>
  );
}

// ---- SOP tab -------------------------------------------------------------------

function SopTab() {
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState<{ filename: string; pages: number } | null>(null);
  const [historyKey, setHistoryKey] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  const upload = async () => {
    if (!file) return;
    setBusy(true);
    setError("");
    setSuccess(null);
    try {
      const { document } = await api.sopUpload(file);
      setSuccess({ filename: document.filename, pages: document.pages });
      setFile(null);
      setHistoryKey((k) => k + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed.");
      setHistoryKey((k) => k + 1);
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  };

  return (
    <div className="space-y-4">
      <Card className="flex flex-col">
        <SectionHeading
          title="Upload SOP document"
          subtitle="PDF processed automatically, then available in the Chatbot."
          action={<Badge tone="neutral">PDF</Badge>}
        />

        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            const dropped = e.dataTransfer.files?.[0];
            if (dropped) setFile(dropped);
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
          <span className="text-[13.5px] font-semibold">Drag & drop a PDF here</span>
          <span className="text-[11.5px] text-muted">or click to choose a file · max. 50 MB</span>
        </button>

        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,.pdf"
          className="hidden"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
        />

        {file ? (
          <div className="mt-4 flex items-center gap-3 rounded-2xl border border-line bg-white p-3">
            <span className="grid h-9 w-9 place-items-center rounded-full bg-accent-soft text-accent">
              <FileText className="h-4 w-4" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-[12.5px] font-medium">{file.name}</p>
              <p className="text-[10.5px] text-muted">{(file.size / 1024).toFixed(1)} KB</p>
            </div>
            <button type="button" onClick={() => setFile(null)} aria-label="Remove file"
              className="grid h-7 w-7 place-items-center rounded-full text-muted hover:bg-black/[0.05] hover:text-ink">
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        ) : null}

        <button
          type="button"
          onClick={upload}
          disabled={!file || busy}
          className={buttonClass({ variant: "primary", className: "mt-4 w-full" })}
        >
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileUp className="h-4 w-4" />}
          {busy ? "Processing..." : "Upload & process"}
        </button>
      </Card>

      {success ? (
        <Card className="border-green-200 bg-green-50/60">
          <div className="flex items-center gap-3">
            <CheckCircle2 className="h-5 w-5 text-success shrink-0" />
            <div>
              <p className="text-[12.5px] font-semibold text-green-800">{success.filename} uploaded</p>
              <p className="text-[11.5px] text-green-700">{success.pages} page{success.pages !== 1 ? "s" : ""} · indexed and ready in the Chatbot</p>
            </div>
          </div>
        </Card>
      ) : null}

      {error ? (
        <Card className="border-amber-200 bg-amber-50/70">
          <div className="flex items-start gap-3">
            <AlertTriangle className="mt-0.5 h-4 w-4 text-amber-700" />
            <div>
              <p className="text-[12.5px] font-semibold text-amber-800">Upload failed</p>
              <p className="mt-0.5 text-[11.5px] text-amber-700">{error}</p>
            </div>
          </div>
        </Card>
      ) : null}

      <UploadHistory pipeline="sop" refreshKey={historyKey} />
    </div>
  );
}

// ---- Page shell ----------------------------------------------------------------

function UploadPageInner() {
  const params = useSearchParams();
  const [tab, setTab] = useState<Tab>((params.get("tab") as Tab) === "sop" ? "sop" : "csv");

  return (
    <div className="space-y-4">
      <section className="flex flex-wrap items-start justify-between gap-3 px-1 pt-1">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-[28px] font-semibold leading-tight tracking-tight sm:text-[34px]">Upload data</h1>
          </div>
          <p className="mt-1 text-[12.5px] text-muted">Upload sales CSVs and SOP PDFs. Processed automatically, then ready to analyze.</p>
        </div>
        <Badge tone="accent" className="px-3 py-1.5">
          <Sparkles className="h-3.5 w-3.5" /> CSV · PDF
        </Badge>
      </section>

      {/* Sub-tabs */}
      <div className="flex gap-1 rounded-2xl border border-line bg-black/[0.02] p-1 w-fit">
        {(["csv", "sop"] as Tab[]).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className={`rounded-xl px-4 py-1.5 text-[12.5px] font-medium transition-colors ${tab === t ? "bg-white shadow-sm text-ink" : "text-muted hover:text-ink"}`}
          >
            {t === "csv" ? "CSV data" : "SOP documents"}
          </button>
        ))}
      </div>

      {tab === "csv" ? <CsvTab /> : <SopTab />}
    </div>
  );
}

export default function UploadPage() {
  return (
    <Suspense fallback={null}>
      <UploadPageInner />
    </Suspense>
  );
}
