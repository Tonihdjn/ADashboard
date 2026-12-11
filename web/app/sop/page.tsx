"use client";

import { FileText, Trash2, UploadCloud } from "lucide-react";
import Link from "next/link";
import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";

import { Badge, Card, buttonClass } from "@/components/ui";
import { api, sopFileUrl } from "@/lib/api";
import type { SopDoc } from "@/lib/types";

function SopPage() {
  const params = useSearchParams();
  const [docs, setDocs] = useState<SopDoc[]>([]);
  const [selected, setSelected] = useState<string | null>(params.get("doc"));
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      const { documents } = await api.sopList();
      setDocs(documents);
      setSelected((current) => current ?? documents[0]?.id ?? null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The backend did not respond.");
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  const remove = async (id: string) => {
    if (!window.confirm("Delete this SOP document?")) return;
    try {
      await api.sopDelete(id);
      setSelected(null);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not delete.");
    }
  };

  return (
    <div className="space-y-4">
      <section className="flex flex-wrap items-center justify-between gap-3 px-1 pt-1">
        <div>
          <h1 className="text-[28px] font-semibold leading-tight tracking-tight sm:text-[34px]">
            SOP documents
          </h1>
          <p className="mt-1 text-[12.5px] text-muted">
            Review SOP PDFs and ask about them in the Chatbot.
          </p>
        </div>
        <Link
          href="/upload?tab=sop"
          className={buttonClass({ variant: "primary" })}
        >
          <UploadCloud className="h-4 w-4" />
          Upload PDF
        </Link>
      </section>

      {error ? (
        <p className="rounded-2xl bg-red-50 px-3.5 py-2.5 text-[11.5px] text-red-500">{error}</p>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-[300px_1fr]">
        <Card className="space-y-2">
          {docs.length === 0 ? (
            <p className="text-[12px] text-muted">No documents yet.</p>
          ) : (
            docs.map((doc) => (
              <div
                key={doc.id}
                className={`flex items-center gap-2 rounded-2xl border px-3 py-2.5 ${
                  doc.id === selected ? "border-accent/50 bg-accent-soft" : "border-line"
                }`}
              >
                <button
                  type="button"
                  onClick={() => setSelected(doc.id)}
                  className="flex min-w-0 flex-1 items-start gap-2 text-left"
                >
                  <FileText className="mt-0.5 h-4 w-4 shrink-0" />
                  <span className="min-w-0">
                    <span className="block truncate text-[12px] font-medium">{doc.filename}</span>
                    <Badge tone="neutral">{doc.pages} pages</Badge>
                  </span>
                </button>
                <button
                  type="button"
                  aria-label={`Delete ${doc.filename}`}
                  onClick={() => remove(doc.id)}
                  className="text-muted hover:text-red-500"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))
          )}
        </Card>

        <Card className="p-0">
          {selected ? (
            <iframe
              key={selected}
              src={sopFileUrl(selected)}
              title="SOP review"
              className="h-[75vh] w-full rounded-3xl"
            />
          ) : (
            <p className="p-8 text-center text-[12px] text-muted">
              Select a document to review.
            </p>
          )}
        </Card>
      </div>
    </div>
  );
}

export default function Page() {
  return (
    <Suspense fallback={null}>
      <SopPage />
    </Suspense>
  );
}
