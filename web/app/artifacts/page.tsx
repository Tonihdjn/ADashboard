"use client";

import { BookOpen, Database, LayoutDashboard, Link2, Loader2, MessageSquare, Search } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { ArtifactPanel, mergeDashboards, type ArtifactKind } from "@/components/artifacts";
import { PanelGrid } from "@/components/genbi";
import { RecordsCard } from "@/components/records";
import { SopAnswerCard } from "@/components/sop";
import { ShareManager } from "@/components/share";
import { Card, buttonClass } from "@/components/ui";
import { api, type ArtifactTurn, type PublishedArtifact } from "@/lib/api";
import { loadDatasetOrGold, setCurrentSession } from "@/lib/storage";
import type { ChatArtifact, GenerateResponse, SopSource } from "@/lib/types";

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
  { kind: "bi", label: "Dashboard", icon: LayoutDashboard, empty: "No dashboards yet. Ask for a chart or dashboard in Chatbot." },
  { kind: "sources", label: "SOP sources", icon: BookOpen, empty: "No SOP citations yet. Ask something about the SOP in Chatbot." },
  { kind: "records", label: "Records", icon: Database, empty: "No records yet. Ask about receipts, products, or customers." },
];

const MODE_LABEL: Record<string, string> = { standard: "Standard", multitask: "Multitask", deepdive: "Deepdive" };

/** The cards of a turn, straight from the database: no artifact content yet. */
function cardsOf(turn: ArtifactTurn): Item[] {
  return turn.cards.map((c) => ({ key: `${turn.session_id}:${turn.turn}:${c.kind}`, kind: c.kind, title: c.title, subtitle: c.subtitle, turn }));
}

/** Same grouping as a chat reply: all dashboards of a turn merged, sources de-duplicated. */
function itemsOf(turn: ArtifactTurn & { artifacts: ChatArtifact[] }): Item[] {
  const base = `${turn.session_id}:${turn.turn}`;
  const items: Item[] = [];
  const dashboards = turn.artifacts.flatMap((a) => (a.kind === "bi" ? [a as GenerateResponse] : []));
  if (dashboards.length) {
    const bi = mergeDashboards(dashboards);
    items.push({ key: `${base}:bi`, kind: "bi", title: bi.spec.title, subtitle: `${bi.panels.length} ${bi.panels.length === 1 ? "panel" : "panels"}`, turn, bi });
  }
  const seen = new Set<number>();
  const sources = turn.artifacts
    .flatMap((a) => (a.kind === "sop" ? a.sources : []))
    .filter((s) => !seen.has(s.n) && !!seen.add(s.n))
    .sort((a, b) => a.n - b.n);
  if (sources.length) {
    const docs = [...new Set(sources.map((s) => s.filename.replace(/\.pdf$/i, "")))];
    items.push({ key: `${base}:sop`, kind: "sources", title: docs.join(" · "), subtitle: `${sources.length} citations`, turn, sources });
  }
  const records = turn.artifacts.flatMap((a) => (a.kind === "db" && a.rows.length ? [{ table: a.table, rows: a.rows }] : []));
  if (records.length) {
    const rows = records.reduce((n, r) => n + r.rows.length, 0);
    items.push({
      key: `${base}:db`,
      kind: "records",
      title: `Records · ${[...new Set(records.map((r) => r.table))].join(", ")}`,
      subtitle: `${rows} rows`,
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
  const [loadingKey, setLoadingKey] = useState("");
  const [datasetId, setDatasetId] = useState<string | null>(null);
  const [shared, setShared] = useState<PublishedArtifact[]>([]);

  // Infinite scroll: the first page loads now, the next one when the bottom sentinel comes into view.
  const [hasMore, setHasMore] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const busy = useRef(false);
  const turnCount = useRef(0);
  const sentinel = useRef<HTMLDivElement>(null);

  const loadMore = useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    setLoadingMore(true);
    try {
      const r = await api.chatArtifacts(turnCount.current);
      setTurns((prev) => {
        const seen = new Set((prev ?? []).map((x) => `${x.session_id}:${x.turn}`));
        const next = [...(prev ?? []), ...r.turns.filter((x) => !seen.has(`${x.session_id}:${x.turn}`))];
        turnCount.current = next.length;
        return next;
      });
      setHasMore(r.has_more);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load the artifacts.");
      setHasMore(false);
    } finally {
      busy.current = false;
      setLoadingMore(false);
    }
  }, []);

  useEffect(() => {
    const el = sentinel.current;
    if (!el || !hasMore || error) return;
    const observer = new IntersectionObserver((entries) => entries[0]?.isIntersecting && void loadMore(), {
      rootMargin: "400px",
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [hasMore, error, loadMore, turns]);

  useEffect(() => {
    void loadMore();
  }, [loadMore]);

  useEffect(() => {
    void loadDatasetOrGold().then((d) => setDatasetId(d?.dataset_id ?? null));
  }, []);

  const loadShared = () => api.published().then((r) => setShared(r.artifacts)).catch(() => setShared([]));
  useEffect(() => {
    void loadShared();
  }, []);

  const linksOf = (sourceId: string) => shared.filter((l) => l.source_id === sourceId);

  const items = useMemo(() => {
    const all = (turns ?? []).flatMap(cardsOf);
    const q = query.trim().toLowerCase();
    return q ? all.filter((i) => `${i.title} ${i.turn.question}`.toLowerCase().includes(q)) : all;
  }, [turns, query]);

  // Cards come from the database without their content; fetch the turn's artifacts on click.
  const openItem = async (item: Item) => {
    setLoadingKey(item.key);
    try {
      const { artifacts } = await api.chatArtifact(item.turn.session_id, item.turn.turn);
      setOpen(itemsOf({ ...item.turn, artifacts }).find((i) => i.kind === item.kind) ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open the artifact.");
    } finally {
      setLoadingKey("");
    }
  };

  const openInChat = (item: Item) => {
    setCurrentSession(item.turn.session_id);
    window.location.assign("/chat");
  };

  return (
    <div className="space-y-5">
      <section className="flex flex-wrap items-start justify-between gap-3 px-1 pt-1">
        <div>
          <h1 className="text-[28px] font-semibold leading-tight tracking-tight sm:text-[34px]">Artifacts</h1>
          <p className="mt-1 text-[12.5px] text-muted">All dashboards, SOP sources, and data from Chatbot conversations.</p>
        </div>
        <label className="flex w-full max-w-xs items-center gap-2 rounded-pill border border-line bg-white px-3.5 py-2 text-[12.5px] sm:w-72">
          <Search className="h-4 w-4 text-muted" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by title or question..."
            aria-label="Search artifacts"
            className="min-w-0 flex-1 bg-transparent outline-none"
          />
        </label>
      </section>

      {error ? (
        <Card className="text-[12.5px] text-red-600">{error}</Card>
      ) : turns === null ? (
        <Card className="flex items-center gap-3 py-8">
          <Loader2 className="h-5 w-5 animate-spin text-accent" />
          <p className="text-[13px]">Loading artifacts...</p>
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
                hasMore ? null : <p className="px-1 text-[12px] text-muted">{query ? "Nothing matches your search." : group.empty}</p>
              ) : (
                <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                  {list.map((item) => (
                    <button
                      key={item.key}
                      type="button"
                      onClick={() => openItem(item)}
                      aria-haspopup="dialog"
                      aria-busy={loadingKey === item.key}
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
                          {new Date(item.turn.updated_at * 1000).toLocaleDateString("en-US", { day: "numeric", month: "short", year: "numeric" })}
                        </span>
                        {linksOf(item.key).length ? (
                          <span className="mt-1 flex items-center gap-1 text-[10.5px] text-accent">
                            <Link2 className="h-3 w-3" />
                            {linksOf(item.key).filter((l) => !l.expired && !l.exhausted).length} active link(s)
                          </span>
                        ) : null}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </section>
          );
        })
      )}

      {turns !== null && !error ? (
        <div ref={sentinel} className="flex h-10 items-center justify-center text-[11.5px] text-muted">
          {loadingMore ? <Loader2 className="h-4 w-4 animate-spin text-accent" /> : hasMore ? null : "You have reached the end."}
        </div>
      ) : null}

      {open ? (
        <ArtifactPanel title={open.title} kind={open.kind} onClose={() => setOpen(null)}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="min-w-0 text-[11.5px] text-muted">From: “{open.turn.question}”</p>
            <button type="button" onClick={() => openInChat(open)} className={buttonClass({ variant: "outline", size: "sm" })}>
              <MessageSquare className="h-3.5 w-3.5" />
              Open in chat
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
          {open.kind !== "records" ? (
            <ShareManager
              sourceId={open.key}
              bi={open.bi}
              sources={open.sources}
              datasetId={datasetId}
              links={linksOf(open.key)}
              onChange={() => void loadShared()}
            />
          ) : null}
        </ArtifactPanel>
      ) : null}
    </div>
  );
}
