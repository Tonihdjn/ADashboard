"use client";

import { use, useEffect, useState } from "react";

import { PanelGrid } from "@/components/genbi";
import { SopAnswerCard } from "@/components/sop";
import { Badge, Card } from "@/components/ui";
import { api } from "@/lib/api";
import type { Artifact } from "@/lib/types";

export default function ArtifactPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [artifact, setArtifact] = useState<Artifact | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .artifact(id)
      .then(setArtifact)
      .catch((err) => setError(err instanceof Error ? err.message : "Gagal memuat."));
  }, [id]);

  if (error) return <Card className="text-[13px] text-muted">{error}</Card>;
  if (!artifact) return <p className="px-1 text-[12px] text-muted">Memuat...</p>;

  return (
    <div className="space-y-4">
      <section className="px-1 pt-1">
        <div className="flex items-center gap-2">
          <h1 className="text-[28px] font-semibold leading-tight tracking-tight sm:text-[34px]">
            {artifact.title}
          </h1>
          <Badge tone={artifact.kind === "bi" && artifact.live ? "success" : "neutral"}>
            {artifact.kind === "bi" && artifact.live ? "Live" : "Snapshot"}
          </Badge>
        </div>
        {artifact.kind === "bi" && artifact.live && artifact.refreshed_at ? (
          <p className="mt-1 text-[11.5px] text-muted">
            Data per {new Date(artifact.refreshed_at).toLocaleString("id-ID")}. Muat ulang halaman untuk memperbarui.
          </p>
        ) : null}
        {artifact.kind === "bi" && artifact.payload.spec.description ? (
          <p className="mt-1 text-[12.5px] text-muted">{artifact.payload.spec.description}</p>
        ) : null}
      </section>
      {artifact.kind === "bi" ? (
        <PanelGrid panels={artifact.payload.panels} />
      ) : (
        <SopAnswerCard answer={artifact.payload} />
      )}
    </div>
  );
}
