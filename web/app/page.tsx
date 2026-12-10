"use client";

import { Loader2, RefreshCw, Sparkles, UploadCloud } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { PanelGrid } from "@/components/genbi";
import { Card, buttonClass } from "@/components/ui";
import { api } from "@/lib/api";
import { getUser } from "@/lib/auth";
import { OVERVIEW_SPEC } from "@/lib/overview";
import type { PanelResult } from "@/lib/types";

export default function OverviewPage() {
  const [panels, setPanels] = useState<PanelResult[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [name, setName] = useState("");

  // A fixed spec on the shared gold data: real numbers, no LLM call.
  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await api.run({ spec: OVERVIEW_SPEC, dataset_id: "gold", source: "csv" });
      setPanels(response.panels);
      if (response.warning) setError(response.warning);
    } catch (err) {
      setPanels(null);
      setError(err instanceof Error ? err.message : "Could not load the dashboard.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    setName(getUser()?.name ?? "");
    void load();
  }, [load]);

  return (
    <div className="space-y-4">
      <section className="flex flex-wrap items-start justify-between gap-4 px-1 pt-1">
        <div>
          <h1 className="text-[28px] font-semibold leading-tight tracking-tight sm:text-[34px]">
            {name ? `Halo, ${name}` : "Overview"}
          </h1>
          <p className="mt-1 text-[12.5px] text-muted">Ringkasan penjualan dari seluruh data yang sudah diunggah.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            className={buttonClass({ variant: "outline", size: "sm" })}
          >
            <RefreshCw className={loading ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"} />
            Muat ulang
          </button>
          <Link href="/chat" className={buttonClass({ variant: "primary", size: "sm" })}>
            <Sparkles className="h-3.5 w-3.5" />
            Tanya Chatbot
          </Link>
        </div>
      </section>

      {loading && !panels ? (
        <Card className="flex items-center gap-3 py-10">
          <Loader2 className="h-5 w-5 animate-spin text-accent" />
          <p className="text-[13px] font-semibold">Memuat ringkasan penjualan...</p>
        </Card>
      ) : panels ? (
        <>
          <PanelGrid panels={panels} />
          {error ? (
            <p className="rounded-2xl bg-amber-50 px-4 py-3 text-[11.5px] leading-relaxed text-amber-700">{error}</p>
          ) : null}
        </>
      ) : (
        <Card className="flex flex-col items-center justify-center gap-3 px-6 py-14 text-center">
          <span className="grid h-14 w-14 place-items-center rounded-2xl bg-accent-soft text-accent">
            <UploadCloud className="h-6 w-6" />
          </span>
          <h2 className="text-[16px] font-semibold">Belum ada data untuk ditampilkan</h2>
          <p className="max-w-md text-[12px] leading-relaxed text-muted">{error}</p>
          <div className="flex gap-2">
            <Link href="/upload" className={buttonClass({ variant: "primary", size: "sm" })}>
              <UploadCloud className="h-3.5 w-3.5" />
              Unggah data
            </Link>
            <button type="button" onClick={() => void load()} className={buttonClass({ variant: "outline", size: "sm" })}>
              Coba lagi
            </button>
          </div>
        </Card>
      )}
    </div>
  );
}
