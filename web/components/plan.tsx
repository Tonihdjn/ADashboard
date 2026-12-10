"use client";

import { Check, ListPlus, Loader2, Pencil, SquarePen, Trash2, X } from "lucide-react";
import { useState } from "react";

import type { EditedStep, Plan } from "@/lib/types";
import { Badge, Card, buttonClass } from "./ui";

const MAX_STEPS = 5; // the backend plan limit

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
  onDecide: (action: "approve" | "revise" | "reject", notes?: string, steps?: EditedStep[]) => void;
}) {
  const [revising, setRevising] = useState(false);
  const [notes, setNotes] = useState("");
  // Editing: a draft of the steps the user can change before approving (at most MAX_STEPS).
  const [draft, setDraft] = useState<EditedStep[] | null>(null);
  const startEdit = () => setDraft(plan.steps.map((s) => ({ specialist: s.specialist, task: s.task, depends_on: [...s.depends_on] })));
  const change = (i: number, patch: Partial<EditedStep>) => setDraft((d) => d!.map((s, n) => (n === i ? { ...s, ...patch } : s)));
  // Removing a step drops the links to it and renumbers the ones after it.
  const remove = (i: number) =>
    setDraft((d) =>
      d!
        .filter((_, n) => n !== i)
        .map((s) => ({ ...s, depends_on: s.depends_on.filter((x) => x !== i + 1).map((x) => (x > i + 1 ? x - 1 : x)) })),
    );
  const toggleDep = (i: number, dep: number) =>
    change(i, { depends_on: draft![i]!.depends_on.includes(dep) ? draft![i]!.depends_on.filter((x) => x !== dep) : [...draft![i]!.depends_on, dep].sort() });
  const draftValid = !!draft && draft.length > 0 && draft.every((s) => s.task.trim());

  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-[17px] font-semibold tracking-tight">Plan</h2>
        <Badge tone={plan.status === "rejected" ? "neutral" : "accent"}>
          {open ? "Waiting for approval" : plan.status === "rejected" ? "Rejected" : "Approved"}
        </Badge>
      </div>
      <p className="mt-2 text-[13px] leading-relaxed">{plan.goal}</p>

      {open && draft ? (
        <ol className="mt-3 space-y-2">
          {draft.map((step, i) => (
            <li key={i} className="space-y-2 rounded-2xl border border-accent/40 bg-white px-3.5 py-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[11px] font-medium text-muted">Step {i + 1}</span>
                <select
                  value={step.specialist}
                  onChange={(e) => change(i, { specialist: e.target.value as EditedStep["specialist"] })}
                  aria-label={`Specialist of step ${i + 1}`}
                  className="rounded-pill border border-line bg-white px-2.5 py-1 text-[11.5px]"
                >
                  {Object.entries(SPECIALIST_LABEL).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
                {i > 0 ? (
                  <span className="flex flex-wrap items-center gap-2 text-[10.5px] text-muted">
                    after step
                    {draft.slice(0, i).map((_, d) => (
                      <label key={d} className="flex items-center gap-1">
                        <input type="checkbox" checked={step.depends_on.includes(d + 1)} onChange={() => toggleDep(i, d + 1)} />
                        {d + 1}
                      </label>
                    ))}
                  </span>
                ) : null}
                <button
                  type="button"
                  onClick={() => remove(i)}
                  disabled={busy || draft.length === 1}
                  aria-label={`Remove step ${i + 1}`}
                  className="ml-auto text-muted hover:text-red-600 disabled:opacity-40"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
              <textarea
                value={step.task}
                onChange={(e) => change(i, { task: e.target.value })}
                rows={2}
                maxLength={500}
                aria-label={`Task of step ${i + 1}`}
                placeholder="What should this step find out?"
                className="w-full resize-none rounded-2xl border border-line bg-black/[0.015] px-3.5 py-2 text-[12.5px] outline-none focus:border-accent/50"
              />
            </li>
          ))}
          {draft.length < MAX_STEPS ? (
            <li>
              <button
                type="button"
                onClick={() => setDraft((d) => [...d!, { specialist: "bi", task: "", depends_on: [] }])}
                className={buttonClass({ variant: "outline", size: "sm" })}
              >
                <ListPlus className="h-3.5 w-3.5" /> Add step
              </button>
            </li>
          ) : null}
        </ol>
      ) : (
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
      )}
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
              disabled={busy || (!!draft && !draftValid)}
              onClick={() =>
                draft
                  ? onDecide("approve", "", draft.map((s) => ({ ...s, task: s.task.trim() })))
                  : onDecide("approve")
              }
              className={buttonClass({ variant: "primary", size: "sm" })}
            >
              <Check className="h-3.5 w-3.5" /> {draft ? "Approve edited plan" : "Approve"}
            </button>
            {draft ? (
              <button
                type="button"
                disabled={busy}
                onClick={() => setDraft(null)}
                className={buttonClass({ variant: "outline", size: "sm" })}
              >
                Cancel edit
              </button>
            ) : revising ? (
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
              <>
                <button
                  type="button"
                  disabled={busy}
                  onClick={startEdit}
                  className={buttonClass({ variant: "outline", size: "sm" })}
                >
                  <SquarePen className="h-3.5 w-3.5" /> Edit steps
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setRevising(true)}
                  className={buttonClass({ variant: "outline", size: "sm" })}
                >
                  <Pencil className="h-3.5 w-3.5" /> Revise
                </button>
              </>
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
