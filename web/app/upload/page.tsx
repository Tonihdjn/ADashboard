"use client";

import { AlertTriangle, FileText, Loader2, Sparkles, Trash2, UploadCloud } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import {
  Dropzone,
  PreviewCard,
  SchemaCard,
  UploadCta,
  UploadHistory,
} from "@/components/upload";
import { Badge, Card, buttonClass } from "@/components/ui";
import type { Dataset, FeedUpload, Jenis, SopDoc } from "@/lib/types";
import { api, sopFileUrl } from "@/lib/api";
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

      {feed ? (
        <Card className="space-y-3">
          <div className="flex items-center gap-2">
            <h2 className="text-[15px] font-semibold">{feed.jenis} data loaded</h2>
            <Badge tone="success">{feed.run.rows_ok} of {feed.run.rows_in} rows valid</Badge>
            {feed.run.rows_rejected ? <Badge tone="neutral">{feed.run.rows_rejected} rejected</Badge> : null}
          </div>
          <div className="overflow-x-auto">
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
          </div>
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
        {dataset ? <SchemaCard dataset={dataset} /> : (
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

      <UploadHistory pipeline="sales" refreshKey={historyKey} />
    </div>
  );
}

// ---- SOP tab -------------------------------------------------------------------

function SopTab() {
  const [docs, setDocs] = useState<SopDoc[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [historyKey, setHistoryKey] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  const refresh = async () => {
    try { const { documents } = await api.sopList(); setDocs(documents); setSelected((c) => c ?? documents[0]?.id ?? null); }
    catch (e) { setError(e instanceof Error ? e.message : "The backend did not respond."); }
  };

  useEffect(() => { void refresh(); }, []);

  const upload = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    setError("");
    try {
      const { document } = await api.sopUpload(file);
      await refresh();
      setSelected(document.id);
      setHistoryKey((k) => k + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed.");
      setHistoryKey((k) => k + 1);
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };

  const remove = async (id: string) => {
    if (!window.confirm("Delete this SOP document?")) return;
    try { await api.sopDelete(id); setSelected(null); await refresh(); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not delete."); }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <p className="text-[12.5px] text-muted">Upload SOP PDFs, review them, then ask about them in the Chatbot.</p>
        <div>
          <input ref={input} type="file" accept="application/pdf,.pdf" hidden onChange={(e) => upload(e.target.files?.[0])} />
          <button type="button" disabled={busy} onClick={() => input.current?.click()} className={buttonClass({ variant: "primary" })}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <UploadCloud className="h-4 w-4" />}
            Upload PDF
          </button>
        </div>
      </div>

      {error ? <p className="rounded-2xl bg-red-50 px-3.5 py-2.5 text-[11.5px] text-red-500">{error}</p> : null}

      <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
        <Card className="space-y-2">
          {docs.length === 0 ? (
            <p className="text-[12px] text-muted">No documents yet.</p>
          ) : docs.map((doc) => (
            <div key={doc.id} className={`flex items-center gap-2 rounded-2xl border px-3 py-2.5 ${doc.id === selected ? "border-accent/50 bg-accent-soft" : "border-line"}`}>
              <button type="button" onClick={() => setSelected(doc.id)} className="flex min-w-0 flex-1 items-start gap-2 text-left">
                <FileText className="mt-0.5 h-4 w-4 shrink-0" />
                <span className="min-w-0">
                  <span className="block truncate text-[12px] font-medium">{doc.filename}</span>
                  <Badge tone="neutral">{doc.pages} pages</Badge>
                </span>
              </button>
              <button type="button" aria-label={`Delete ${doc.filename}`} onClick={() => remove(doc.id)} className="text-muted hover:text-red-500">
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
          ))}
        </Card>

        <Card className="p-0">
          {selected ? (
            <iframe key={selected} src={sopFileUrl(selected)} title="SOP review" className="h-[70vh] w-full rounded-3xl" />
          ) : (
            <p className="p-8 text-center text-[12px] text-muted">Select a document to review.</p>
          )}
        </Card>
      </div>

      <UploadHistory pipeline="sop" refreshKey={historyKey} />
    </div>
  );
}

// ---- Page shell ----------------------------------------------------------------

export default function UploadPage() {
  const [tab, setTab] = useState<Tab>("csv");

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
