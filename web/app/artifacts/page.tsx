"use client";

import { BookOpen, Database, LayoutDashboard, Loader2, MessageSquare, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { ArtifactPanel, mergeDashboards, type ArtifactKind } from "@/components/artifacts";
import { PanelGrid } from "@/components/genbi";
import { RecordsCard } from "@/components/records";
import { SopAnswerCard } from "@/components/sop";
import { Card, buttonClass } from "@/components/ui";
import { api, type ArtifactTurn } from "@/lib/api";
import { setCurrentSession } from "@/lib/storage";
import type { GenerateResponse, SopSource } from "@/lib/types";

/** One card on this page: the artifacts of one kind from one chat turn. */
type Item = {
  key: string;
  kind: ArtifactKind;
  title: string;
  subtitle: string;
  turn: ArtifactTurn;
  bi?: GenerateResponse;
  sources?: SopSource[];
  records?: { table: string; rows: Record<string, unknown>[] }[];
};

const GROUPS: { kind: ArtifactKind; label: string; icon: typeof LayoutDashboard; empty: string }[] = [
  { kind: "bi", label: "Dashboard", icon: LayoutDashboard, empty: "Belum ada dashboard. Minta grafik atau dashboard di Chatbot." },
  { kind: "sources", label: "Sumber SOP", icon: BookOpen, empty: "Belum ada kutipan SOP. Tanyakan sesuatu tentang SOP di Chatbot." },
  { kind: "records", label: "Records", icon: Database, empty: "Belum ada data record. Tanyakan detail struk, produk, atau pelanggan." },
];

const MODE_LABEL: Record<string, string> = { standard: "Standard", multitask: "Multitask", deepdive: "Deepdive" };

/** Same grouping as a chat reply: all dashboards of a turn merged, sources de-duplicated. */
function itemsOf(turn: ArtifactTurn): Item[] {
  const base = `${turn.session_id}:${turn.turn}`;
  const items: Item[] = [];
  const dashboards = turn.artifacts.flatMap((a) => (a.kind === "bi" ? [a as GenerateResponse] : []));
  if (dashboards.length) {
    const bi = mergeDashboards(dashboards);
    items.push({ key: `${base}:bi`, kind: "bi", title: bi.spec.title, subtitle: `${bi.panels.length} panel`, turn, bi });
  }
  const seen = new Set<number>();
  const sources = turn.artifacts
    .flatMap((a) => (a.kind === "sop" ? a.sources : []))
    .filter((s) => !seen.has(s.n) && !!seen.add(s.n))
    .sort((a, b) => a.n - b.n);
  if (sources.length) {
    const docs = [...new Set(sources.map((s) => s.filename.replace(/\.pdf$/i, "")))];
    items.push({ key: `${base}:sop`, kind: "sources", title: docs.join(" · "), subtitle: `${sources.length} kutipan`, turn, sources });
  }
  const records = turn.artifacts.flatMap((a) => (a.kind === "db" && a.rows.length ? [{ table: a.table, rows: a.rows }] : []));
  if (records.length) {
    const rows = records.reduce((n, r) => n + r.rows.length, 0);
    items.push({
      key: `${base}:db`,
      kind: "records",
      title: `Records · ${[...new Set(records.map((r) => r.table))].join(", ")}`,
      subtitle: `${rows} baris`,
      turn,
      records,
    });
  }
  return items;
}

export default function ArtifactsPage() {
  const [turns, setTurns] = useState<ArtifactTurn[] | null>(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<Item | null>(null);

  useEffect(() => {
    api
      .chatArtifacts()
      .then((r) => setTurns(r.turns))
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load the artifacts."));
  }, []);

  const items = useMemo(() => {
    const all = (turns ?? []).flatMap(itemsOf);
    const q = query.trim().toLowerCase();
    return q ? all.filter((i) => `${i.title} ${i.turn.question}`.toLowerCase().includes(q)) : all;
  }, [turns, query]);

  const openInChat = (item: Item) => {
    setCurrentSession(item.turn.session_id);
    window.location.assign("/chat");
  };

  return (
    <div className="space-y-5">
      <section className="flex flex-wrap items-start justify-between gap-3 px-1 pt-1">
        <div>
          <h1 className="text-[28px] font-semibold leading-tight tracking-tight sm:text-[34px]">Artifacts</h1>
          <p className="mt-1 text-[12.5px] text-muted">Semua dashboard, sumber SOP, dan data dari percakapan Chatbot.</p>
        </div>
        <label className="flex w-full max-w-xs items-center gap-2 rounded-pill border border-line bg-white px-3.5 py-2 text-[12.5px] sm:w-72">
          <Search className="h-4 w-4 text-muted" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Cari judul atau pertanyaan..."
            aria-label="Cari artifact"
            className="min-w-0 flex-1 bg-transparent outline-none"
          />
        </label>
      </section>

      {error ? (
        <Card className="text-[12.5px] text-red-600">{error}</Card>
      ) : turns === null ? (
        <Card className="flex items-center gap-3 py-8">
          <Loader2 className="h-5 w-5 animate-spin text-accent" />
          <p className="text-[13px]">Memuat artifacts...</p>
        </Card>
      ) : (
        GROUPS.map((group) => {
          const list = items.filter((i) => i.kind === group.kind);
          const Icon = group.icon;
          return (
            <section key={group.kind} className="space-y-3" aria-labelledby={`group-${group.kind}`}>
              <h2 id={`group-${group.kind}`} className="flex items-center gap-2 px-1 text-[15px] font-semibold tracking-tight">
                <Icon className="h-4 w-4 text-accent" />
                {group.label}
                <span className="rounded-pill bg-black/[0.05] px-2 py-0.5 text-[11px] font-medium text-muted">{list.length}</span>
              </h2>
              {list.length === 0 ? (
                <p className="px-1 text-[12px] text-muted">{query ? "Tidak ada yang cocok dengan pencarian." : group.empty}</p>
              ) : (
                <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                  {list.map((item) => (
                    <button
                      key={item.key}
                      type="button"
                      onClick={() => setOpen(item)}
                      aria-haspopup="dialog"
                      className="flex items-start gap-3 rounded-2xl border border-line bg-white px-4 py-3 text-left shadow-card transition-colors hover:border-accent/40"
                    >
                      <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent">
                        <Icon className="h-5 w-5" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="line-clamp-2 text-[13.5px] font-semibold">{item.title}</span>
                        <span className="mt-0.5 line-clamp-1 block text-[11.5px] text-ink/60" title={item.turn.question}>
                          “{item.turn.question}”
                        </span>
                        <span className="mt-1 block text-[10.5px] text-muted">
                          {item.subtitle}
                          {item.turn.mode ? ` · ${MODE_LABEL[item.turn.mode] ?? item.turn.mode}` : ""} ·{" "}
                          {new Date(item.turn.updated_at * 1000).toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" })}
                        </span>
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </section>
          );
        })
      )}

      {open ? (
        <ArtifactPanel title={open.title} kind={open.kind} onClose={() => setOpen(null)}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="min-w-0 text-[11.5px] text-muted">Dari: “{open.turn.question}”</p>
            <button type="button" onClick={() => openInChat(open)} className={buttonClass({ variant: "outline", size: "sm" })}>
              <MessageSquare className="h-3.5 w-3.5" />
              Buka di chat
            </button>
          </div>
          {open.bi ? (
            <>
              {open.bi.spec.description ? <p className="text-[11.5px] text-muted">{open.bi.spec.description}</p> : null}
              <PanelGrid panels={open.bi.panels} />
            </>
          ) : null}
          {open.sources ? <SopAnswerCard answer={{ mode: "sop", answer: "", sources: open.sources }} sourcesOnly /> : null}
          {open.records?.map((r, i) => <RecordsCard key={i} table={r.table} rows={r.rows} />)}
        </ArtifactPanel>
      ) : null}
    </div>
  );
}
