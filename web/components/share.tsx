"use client";

import { Check, Copy, Loader2, Settings2, Share2, Trash2 } from "lucide-react";
import { useState } from "react";

import { api, type PublishedArtifact } from "@/lib/api";
import type { GenerateResponse, PublishInput, SopSource } from "@/lib/types";
import { Card, buttonClass } from "./ui";

export const fmtDate = (iso: string) =>
  new Date(iso).toLocaleString("en-US", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

/** Preset lifetimes in hours; "custom" picks a date and time, "never" has no expiry. */
const PRESETS: { value: string; label: string; hours?: number }[] = [
  { value: "1h", label: "1 hour", hours: 1 },
  { value: "1d", label: "1 day", hours: 24 },
  { value: "7d", label: "7 days", hours: 24 * 7 },
  { value: "30d", label: "30 days", hours: 24 * 30 },
  { value: "custom", label: "Pick a date..." },
  { value: "never", label: "No expiry" },
];

/** <input type="datetime-local"> wants local time as YYYY-MM-DDTHH:mm. */
const toLocalInput = (iso: string) => {
  const d = new Date(iso);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
};

type Limits = { expiry: string; custom: string; maxViews: string };

/** The expiry as an ISO string, null for "never", or an error message. */
function expiryOf(limits: Limits): { iso: string | null } | { error: string } {
  if (limits.expiry === "never") return { iso: null };
  if (limits.expiry === "custom") {
    const when = new Date(limits.custom);
    if (!limits.custom || Number.isNaN(when.getTime())) return { error: "Pick an expiry date and time." };
    if (when.getTime() <= Date.now()) return { error: "The expiry must be in the future." };
    return { iso: when.toISOString() };
  }
  const hours = PRESETS.find((p) => p.value === limits.expiry)?.hours ?? 24 * 7;
  return { iso: new Date(Date.now() + hours * 3600_000).toISOString() };
}

/** null = no cap, a positive whole number = the cap, undefined = invalid. */
function maxViewsOf(text: string): number | null | undefined {
  if (!text.trim()) return null;
  const n = Number(text);
  return Number.isInteger(n) && n >= 1 ? n : undefined;
}

function LimitFields({ value, onChange }: { value: Limits; onChange: (next: Limits) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-[11.5px] text-muted">
      <label className="flex items-center gap-1.5">
        Valid for
        <select
          value={value.expiry}
          onChange={(e) => onChange({ ...value, expiry: e.target.value })}
          className="rounded-pill border border-line bg-white px-2.5 py-1 text-[11.5px] text-ink"
        >
          {PRESETS.map((p) => (
            <option key={p.value} value={p.value}>
              {p.label}
            </option>
          ))}
        </select>
      </label>
      {value.expiry === "custom" ? (
        <input
          type="datetime-local"
          value={value.custom}
          onChange={(e) => onChange({ ...value, custom: e.target.value })}
          aria-label="Expiry date"
          className="rounded-pill border border-line bg-white px-2.5 py-1 text-[11.5px] text-ink"
        />
      ) : null}
      <label className="flex items-center gap-1.5">
        Max views
        <input
          type="number"
          min={1}
          step={1}
          value={value.maxViews}
          onChange={(e) => onChange({ ...value, maxViews: e.target.value })}
          placeholder="no limit"
          className="w-28 rounded-pill border border-line bg-white px-2.5 py-1 text-[11.5px] text-ink"
        />
      </label>
    </div>
  );
}

/** Publish an artifact card and manage its share links: copy, expiry, view cap, revoke. */
export function ShareManager({
  sourceId,
  bi,
  sources,
  datasetId,
  links,
  onChange,
}: {
  sourceId: string;
  bi?: GenerateResponse;
  sources?: SopSource[];
  datasetId?: string | null;
  links: PublishedArtifact[];
  onChange: () => void;
}) {
  const [limits, setLimits] = useState<Limits>({ expiry: "7d", custom: "", maxViews: "" });
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState<Limits>({ expiry: "never", custom: "", maxViews: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState("");

  const publish = async (live: boolean) => {
    const expiry = expiryOf(limits);
    const maxViews = maxViewsOf(limits.maxViews);
    if ("error" in expiry) return setError(expiry.error);
    if (maxViews === undefined) return setError("Max views must be a whole number, 1 or more.");
    setBusy(true);
    setError("");
    try {
      const body: PublishInput = bi
        ? live
          ? { kind: "live", title: bi.spec.title, payload: { spec: bi.spec, dataset_id: datasetId } }
          : { kind: "bi", title: bi.spec.title, payload: bi }
        : { kind: "sop", title: "SOP answer", payload: { mode: "sop", answer: "", sources: sources ?? [] } };
      await api.publish({
        ...body,
        source_id: sourceId,
        ...(expiry.iso ? { expires_at: expiry.iso } : { ttl_days: null }),
        ...(maxViews ? { max_views: maxViews } : {}),
      });
      onChange();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not publish.");
    } finally {
      setBusy(false);
    }
  };

  const startEdit = (l: PublishedArtifact) => {
    setError("");
    setDraft({
      expiry: l.expires_at ? "custom" : "never",
      custom: l.expires_at ? toLocalInput(l.expires_at) : "",
      maxViews: l.max_views ? String(l.max_views) : "",
    });
    setEditing(l.id);
  };

  const saveEdit = async (id: string) => {
    const expiry = expiryOf(draft);
    const maxViews = maxViewsOf(draft.maxViews);
    if ("error" in expiry) return setError(expiry.error);
    if (maxViews === undefined) return setError("Max views must be a whole number, 1 or more.");
    setError("");
    try {
      await api.updateLimits(id, { expires_at: expiry.iso, max_views: maxViews });
      setEditing(null);
      onChange();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save.");
    }
  };

  const revoke = async (id: string) => {
    if (!window.confirm("Revoke this link? Anyone who has it will no longer be able to open it.")) return;
    try {
      await api.unpublish(id);
      onChange();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not remove the link.");
    }
  };

  const copy = (id: string) => {
    void navigator.clipboard.writeText(`${window.location.origin}/a/${id}`);
    setCopied(id);
  };

  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="mr-auto flex items-center gap-2 text-[13px] font-semibold">
          <Share2 className="h-4 w-4 text-accent" />
          Share
        </h3>
        <button type="button" onClick={() => void publish(!!bi)} disabled={busy} className={buttonClass({ variant: "outline", size: "sm" })}>
          {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Share2 className="h-3.5 w-3.5" />}
          {bi ? "Publish (live)" : "Publish"}
        </button>
        {bi ? (
          <button
            type="button"
            onClick={() => void publish(false)}
            disabled={busy}
            className={buttonClass({ variant: "outline", size: "sm" })}
            title="Freezes the numbers as they are now"
          >
            Snapshot
          </button>
        ) : null}
      </div>
      <LimitFields value={limits} onChange={setLimits} />
      {error ? <p className="text-[11.5px] text-red-600">{error}</p> : null}
      {links.length === 0 ? (
        <p className="text-[11.5px] text-muted">No links for this artifact yet.</p>
      ) : (
        <ul className="divide-y divide-line text-[12px]">
          {links.map((l) => {
            const dead = l.expired || l.exhausted;
            return (
              <li key={l.id} className="space-y-2 py-2">
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                  <a href={`/a/${l.id}`} target="_blank" rel="noreferrer" className="min-w-0 max-w-full truncate text-accent underline">
                    {`${typeof window === "undefined" ? "" : window.location.origin}/a/${l.id}`}
                  </a>
                  <span className="text-[10.5px] text-muted">{l.kind === "live" ? "Live" : "Snapshot"}</span>
                  <span className="text-muted">{l.expires_at ? `Expires ${fmtDate(l.expires_at)}` : "No expiry date"}</span>
                  <span className="text-muted">
                    Viewed {l.view_count}
                    {l.max_views ? ` / ${l.max_views}` : l.view_count === 1 ? " time" : " times"}
                  </span>
                  <span className={dead ? "text-red-600" : "text-emerald-600"}>
                    {l.expired ? "Expired" : l.exhausted ? "Limit reached" : "Active"}
                  </span>
                  <span className="ml-auto flex items-center gap-2">
                    <button type="button" onClick={() => copy(l.id)} aria-label="Copy link" className="text-muted hover:text-ink">
                      {copied === l.id ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                    </button>
                    <button
                      type="button"
                      onClick={() => (editing === l.id ? setEditing(null) : startEdit(l))}
                      aria-label="Set expiry and view limit"
                      aria-expanded={editing === l.id}
                      className="text-muted hover:text-ink"
                    >
                      <Settings2 className="h-4 w-4" />
                    </button>
                    <button type="button" onClick={() => void revoke(l.id)} aria-label="Revoke link" className="text-muted hover:text-red-600">
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </span>
                </div>
                {editing === l.id ? (
                  <div className="flex flex-wrap items-center gap-3 rounded-xl bg-black/[0.03] px-3 py-2">
                    <LimitFields value={draft} onChange={setDraft} />
                    <button type="button" onClick={() => void saveEdit(l.id)} className={buttonClass({ variant: "outline", size: "sm" })}>
                      Save
                    </button>
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
