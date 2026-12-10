"use client";

import { AlertTriangle, Sparkles, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";

import {
  Dropzone,
  PreviewCard,
  SchemaCard,
  UploadCta,
} from "@/components/upload";
import { Badge, Card, buttonClass } from "@/components/ui";
import type { Dataset, FeedUpload, Jenis } from "@/lib/types";

const JENIS_OPTIONS: { value: Jenis | ""; label: string }[] = [
  { value: "", label: "Automatic (from column headers)" },
  { value: "sales", label: "Sales transactions" },
  { value: "produk", label: "Product master" },
  { value: "pelanggan", label: "Customer master" },
  { value: "target", label: "Sales targets" },
];
// The sales response also carries a "run" key, so the feed is told apart by jenis.
const isFeed = (r: Dataset | FeedUpload): r is FeedUpload => r.jenis !== undefined && r.jenis !== "sales";
const HEADERS_HINT: Record<Jenis, string> = {
  sales: "Tanggal & Waktu, ID Struk, Nama Produk, Kategori, Jumlah Produk, Harga Produk (optional: Tipe Penjualan, Nama Pelanggan, Metode Pembayaran)",
  produk: "Nama Produk, Kategori, Harga List (optional: HPP)",
  pelanggan: "Nama Pelanggan (optional: Kontak, Kota, Tanggal Daftar)",
  target: "Periode (e.g. 2026-03), Target Omset (optional: Kategori, Nama Produk; both empty = overall target)",
};
import { api } from "@/lib/api";
import {
  clearDataset,
  loadDataset,
  saveDataset,
  type StoredDataset,
} from "@/lib/storage";

export default function UploadPage() {
  const [file, setFile] = useState<File | null>(null);
  const [dataset, setDataset] = useState<StoredDataset | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [jenis, setJenis] = useState<Jenis | "">("");
  const [feed, setFeed] = useState<FeedUpload | null>(null);

  useEffect(() => {
    setDataset(loadDataset());
  }, []);

  const upload = async () => {
    if (!file) return;
    setLoading(true);
    setError("");
    try {
      const response = await api.upload(file, jenis || undefined);
      if (isFeed(response)) {
        setFeed(response);
        return;
      }
      setFeed(null);
      const stored: StoredDataset = { ...response, filename: file.name };
      saveDataset(stored);
      setDataset(stored);
    } catch (uploadError) {
      setError(
        uploadError instanceof Error
          ? uploadError.message
          : "Could not upload the file.",
      );
    } finally {
      setLoading(false);
    }
  };

  const reset = () => {
    clearDataset();
    setDataset(null);
    setFeed(null);
    setFile(null);
    setError("");
  };

  return (
    <div className="space-y-4">
      <section className="flex flex-wrap items-start justify-between gap-3 px-1 pt-1">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-[28px] font-semibold leading-tight tracking-tight sm:text-[34px]">
              Upload data
            </h1>
            {dataset ? (
              <Badge tone="success">Ready</Badge>
            ) : null}
          </div>
          <p className="mt-1 text-[12.5px] text-muted">
            Upload a sales CSV. The data is cleaned automatically, then ready
            to analyze in the dashboard and Chatbot.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge tone="accent" className="px-3 py-1.5">
            <Sparkles className="h-3.5 w-3.5" />
            CSV · pandas
          </Badge>
          {dataset ? (
            <button
              type="button"
              onClick={reset}
              className={buttonClass({ variant: "outline", size: "sm" })}
            >
              <Trash2 className="h-3.5 w-3.5" />
              Remove data
            </button>
          ) : null}
        </div>
      </section>

      <Card className="space-y-2">
        <label className="flex flex-wrap items-center gap-3 text-[12.5px] font-medium">
          File type
          <select
            value={jenis}
            onChange={(event) => setJenis(event.target.value as Jenis | "")}
            className="rounded-pill border border-line bg-white px-3 py-1.5 text-[12px]"
          >
            {JENIS_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <p className="text-[11.5px] leading-relaxed text-muted">
          {jenis ? `Columns: ${HEADERS_HINT[jenis]}` : "The file type is detected from the column names. Pick one manually if it is not detected."}
        </p>
      </Card>

      {feed ? (
        <Card className="space-y-3">
          <div className="flex items-center gap-2">
            <h2 className="text-[15px] font-semibold">{feed.jenis} data loaded</h2>
            <Badge tone="success">
              {feed.run.rows_ok} of {feed.run.rows_in} rows valid
            </Badge>
            {feed.run.rows_rejected ? <Badge tone="neutral">{feed.run.rows_rejected} rejected</Badge> : null}
          </div>
          <p className="text-[11.5px] text-muted">
            Rejected rows and the reasons are in the silver_rejected_rows table (run {feed.run.run_id}).
          </p>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[11.5px]">
              <thead>
                <tr className="text-muted">
                  {Object.keys(feed.preview[0] ?? {})
                    .filter((key) => key !== "row_no" && key !== "extra")
                    .map((key) => (
                      <th key={key} className="pr-4 pb-1 font-medium">{key}</th>
                    ))}
                </tr>
              </thead>
              <tbody>
                {feed.preview.map((row, index) => (
                  <tr key={index} className="border-t border-line/60">
                    {Object.entries(row)
                      .filter(([key]) => key !== "row_no" && key !== "extra")
                      .map(([key, value]) => (
                        <td key={key} className="py-1 pr-4">{value === null ? "-" : String(value)}</td>
                      ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      ) : null}

      <section className="grid gap-4 lg:grid-cols-2">
        <Dropzone
          file={file}
          onFile={setFile}
          loading={loading}
          onUpload={upload}
        />

        {dataset ? (
          <SchemaCard dataset={dataset} />
        ) : (
          <Card className="flex h-full flex-col items-center justify-center gap-3 px-6 py-12 text-center">
            <span className="grid h-14 w-14 place-items-center rounded-2xl bg-black/[0.04] text-ink/40">
              <AlertTriangle className="h-6 w-6" />
            </span>
            <h2 className="text-[15px] font-semibold">No data yet</h2>
            <p className="max-w-xs text-[12px] leading-relaxed text-muted">
              Upload a CSV to see the schema, column types, and a data preview
              here.
            </p>
          </Card>
        )}
      </section>

      {error ? (
        <Card className="border-amber-200 bg-amber-50/70">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-start gap-3">
              <span className="grid h-9 w-9 place-items-center rounded-full bg-amber-100 text-amber-700">
                <AlertTriangle className="h-4 w-4" />
              </span>
              <div>
                <p className="text-[12.5px] font-semibold text-amber-800">The upload failed</p>
                <p className="mt-0.5 max-w-xl text-[11.5px] leading-relaxed text-amber-700">{error}</p>
              </div>
            </div>
          </div>
        </Card>
      ) : null}

      {dataset ? (
        <>
          <PreviewCard dataset={dataset} />
          <UploadCta />
        </>
      ) : null}
    </div>
  );
}
