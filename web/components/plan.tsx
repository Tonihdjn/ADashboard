"use client";

import { Check, Loader2, Pencil, X } from "lucide-react";
import { useState } from "react";

import type { Plan } from "@/lib/types";
import { Badge, Card, buttonClass } from "./ui";

const SPECIALIST_LABEL: Record<string, string> = {
  bi: "Gen BI",
  sop: "SOP/Doc",
  db: "DB",
};

export function PlanCard({
  plan,
  open,
  busy,
  onDecide,
}: {
  plan: Plan;
  open: boolean;
  busy: boolean;
  onDecide: (action: "approve" | "revise" | "reject", notes?: string) => void;
}) {
  const [revising, setRevising] = useState(false);
  const [notes, setNotes] = useState("");

  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-[17px] font-semibold tracking-tight">Plan</h2>
        <Badge tone={plan.status === "rejected" ? "neutral" : "accent"}>
          {open ? "Waiting for approval" : plan.status === "rejected" ? "Rejected" : "Approved"}
        </Badge>
      </div>
      <p className="mt-2 text-[13px] leading-relaxed">{plan.goal}</p>

      <ol className="mt-3 space-y-2">
        {plan.steps.map((step) => (
          <li key={step.id} className="rounded-2xl border border-line bg-black/[0.015] px-3.5 py-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-medium text-muted">Step {step.id}</span>
              <Badge tone="neutral">{SPECIALIST_LABEL[step.specialist] ?? step.specialist}</Badge>
              {step.depends_on.length > 0 ? (
                <span className="text-[10.5px] text-muted">
                  after step {step.depends_on.join(", ")}
                </span>
              ) : null}
            </div>
            <p className="mt-1 text-[12.5px]">{step.task}</p>
            <p className="mt-0.5 text-[10.5px] text-muted">Access: {step.data_access.join(", ")}</p>
          </li>
        ))}
      </ol>
      <p className="mt-2 text-[10.5px] text-muted">Estimated cost: {plan.estimated_cost}</p>

      {open ? (
        <div className="mt-4 space-y-3 border-t border-line/70 pt-4">
          {revising ? (
            <textarea
              value={notes}
              onChange={(event) => setNotes(event.target.value)}
              rows={2}
              placeholder="What should change in this plan?"
              className="w-full resize-none rounded-2xl border border-line bg-black/[0.015] px-3.5 py-2.5 text-[12.5px] outline-none focus:border-accent/50"
            />
          ) : null}
          <div className="flex flex-wrap items-center gap-2">
            {busy ? <Loader2 className="h-4 w-4 animate-spin text-muted" /> : null}
            <button
              type="button"
              disabled={busy}
              onClick={() => onDecide("approve")}
              className={buttonClass({ variant: "primary", size: "sm" })}
            >
              <Check className="h-3.5 w-3.5" /> Approve
            </button>
            {revising ? (
              <button
                type="button"
                disabled={busy || !notes.trim()}
                onClick={() => {
                  onDecide("revise", notes);
                  setNotes("");
                  setRevising(false);
                }}
                className={buttonClass({ variant: "dark", size: "sm" })}
              >
                Send revision
              </button>
            ) : (
              <button
                type="button"
                disabled={busy}
                onClick={() => setRevising(true)}
                className={buttonClass({ variant: "outline", size: "sm" })}
              >
                <Pencil className="h-3.5 w-3.5" /> Revise
              </button>
            )}
            <button
              type="button"
              disabled={busy}
              onClick={() => onDecide("reject")}
              className={buttonClass({ variant: "ghost", size: "sm" })}
            >
              <X className="h-3.5 w-3.5" /> Reject
            </button>
          </div>
        </div>
      ) : null}
    </Card>
  );
}
