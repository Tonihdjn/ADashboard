"use client";

import Link from "next/link";
import { FileText } from "lucide-react";
import { useEffect, useRef } from "react";

import type { SopAnswer } from "@/lib/types";
import { Markdown } from "./markdown";
import { Badge, Card } from "./ui";

/** ``focus``: the source number a citation pointed at; it is highlighted and scrolled into view. */
export function SopAnswerCard({ answer, sourcesOnly, focus }: { answer: SopAnswer; sourcesOnly?: boolean; focus?: number }) {
  const focused = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    focused.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [focus]);
  return (
    <Card>
      {sourcesOnly ? null : (
        <>
          <div className="flex items-center gap-2">
            <h2 className="text-[17px] font-semibold tracking-tight">SOP answer</h2>
            <Badge tone="accent">RAG</Badge>
          </div>
          <div className="mt-3">
            <Markdown text={answer.answer} />
          </div>
        </>
      )}
      {answer.sources.length > 0 ? (
        <div className={sourcesOnly ? "space-y-2" : "mt-4 space-y-2 border-t border-line/70 pt-4"}>
          <p className="text-[10.5px] uppercase tracking-wide text-muted">Sources</p>
          {answer.sources.map((source) => (
            <Link
              key={source.n}
              id={`source-${source.n}`}
              ref={source.n === focus ? focused : undefined}
              href={`/sop?doc=${source.doc_id}`}
              className={
                "block rounded-2xl border px-3.5 py-2.5 transition-colors hover:border-accent/40 " +
                (source.n === focus ? "border-accent bg-accent-soft/60" : "border-line")
              }
            >
              <span className="flex items-center gap-1.5 text-[11.5px] font-medium">
                <FileText className="h-3.5 w-3.5" />
                [{source.n}] {source.filename} · p. {source.page}
              </span>
              <span className="mt-1 block text-[11px] leading-relaxed text-muted">
                {source.excerpt}
              </span>
            </Link>
          ))}
        </div>
      ) : null}
    </Card>
  );
}
