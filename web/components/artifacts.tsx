"use client";

import { BookOpen, Database, LayoutDashboard, X } from "lucide-react";
import { useEffect, useRef } from "react";

import type { GenerateResponse } from "@/lib/types";
import { Badge } from "./ui";

export type ArtifactKind = "bi" | "sources" | "records";

/** Side panel for one artifact (dashboard or sources). Esc, the backdrop, or the close button closes it. */
export function ArtifactPanel({
  title,
  kind,
  onClose,
  children,
}: {
  title: string;
  kind: ArtifactKind;
  onClose: () => void;
  children: React.ReactNode;
}) {
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    close.current?.focus();
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <button type="button" aria-label="Close panel" className="absolute inset-0 bg-black/20" onClick={onClose} tabIndex={-1} />
      <section
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="relative flex h-full w-full max-w-[920px] flex-col bg-canvas shadow-float sm:w-[min(920px,92vw)]"
      >
        <header className="flex items-center gap-3 border-b border-line bg-surface px-5 py-3.5">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent">
            {kind === "bi" ? (
              <LayoutDashboard className="h-[18px] w-[18px]" />
            ) : kind === "records" ? (
              <Database className="h-[18px] w-[18px]" />
            ) : (
              <BookOpen className="h-[18px] w-[18px]" />
            )}
          </span>
          <h2 className="min-w-0 flex-1 truncate text-[15px] font-semibold tracking-tight">{title}</h2>
          {kind === "bi" ? <Badge tone="accent">AI generated</Badge> : <Badge tone="neutral">{kind === "records" ? "DB" : "RAG"}</Badge>}
          <button
            ref={close}
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="grid h-9 w-9 place-items-center rounded-full text-ink/60 hover:bg-black/[0.05] hover:text-ink"
          >
            <X className="h-[18px] w-[18px]" />
          </button>
        </header>
        <div className="flex-1 space-y-4 overflow-y-auto p-5">{children}</div>
      </section>
    </div>
  );
}

/** Every BI result of one turn as ONE dashboard: the panels side by side, in call order. */
export function mergeDashboards(parts: GenerateResponse[]): GenerateResponse {
  if (parts.length === 1) return parts[0]!;
  const titles = parts.map((p) => p.spec.title).filter(Boolean);
  return {
    ...parts[0]!,
    spec: {
      ...parts[0]!.spec,
      title: titles.join(" · ") || "Dashboard",
      description: titles.join(" · "),
      panels: parts.flatMap((p) => p.spec.panels),
    },
    panels: parts.flatMap((p) => p.panels),
    warning: parts.map((p) => p.warning).filter(Boolean).join(" ") || undefined,
  };
}
