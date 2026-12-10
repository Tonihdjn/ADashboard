"use client";

import {
  Check,
  BookOpen,
  Database,
  Copy,
  History,
  LayoutDashboard,
  Loader2,
  Plus,
  SendHorizonal,
  Share2,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { EXAMPLES, PanelGrid, SpecViewer } from "@/components/genbi";
import { ArtifactPanel, mergeDashboards } from "@/components/artifacts";
import { Markdown } from "@/components/markdown";
import { PlanCard } from "@/components/plan";
import { RecordsCard } from "@/components/records";
import { SopAnswerCard } from "@/components/sop";
import { Badge, Card, buttonClass } from "@/components/ui";
import { api, StreamLost, type SessionSummary } from "@/lib/api";
import { currentSession, loadDatasetOrGold, setCurrentSession, type StoredDataset } from "@/lib/storage";
import type { ChatMode, ChatResult, EditedStep, GenerateResponse, Plan, PublishInput, ReactStep, SopAnswer, Spec } from "@/lib/types";

const DEFAULT_MODELS: Record<string, string> = {
  gemini: "gemma-4-31b-it",
  ollama: "granite3-dense:2b",
  openai: "genfity/claude-sonnet-4.6",
  anthropic: "claude-sonnet-4-6",
};

type Message =
  | { role: "user"; text: string }
  | {
      role: "assistant";
      bi?: GenerateResponse;
      sop?: SopAnswer;
      notice?: string;
      link?: string;
      text?: string;
      issues?: string[];
      mode?: ChatMode; // which mode wrote this reply, shown as a badge
      steps?: ReactStep[];
      db?: { table: string; rows: Record<string, unknown>[] };
      sourcesOnly?: boolean; // show only the sources; the answer is already in the text above
      suggest?: { mode: "deepdive" | "multitask"; question: string };
      plan?: Plan;
      ran?: { plan: Plan; results: NonNullable<ChatResult["results"]> }; // the plan as run, shown with the final answer
  planOpen?: boolean;
      planBusy?: boolean;
    };

type Mode = ChatMode;

const MODES: { id: Mode; label: string; hint: string; ready: boolean }[] = [
  { id: "standard", label: "Standard", hint: "Answers directly", ready: true },
  { id: "multitask", label: "Multitask", hint: "Drafts a plan, asks for approval, then runs it", ready: true },
  { id: "deepdive", label: "Deepdive", hint: "Digs step by step: Thought, Action, Observation", ready: true },
];

/** Thought, action, input and output per tool call (Deep Dive and each multitask step). */
function StepList({ steps }: { steps: ReactStep[] }) {
  return (
    <ol className="mt-3 space-y-3">
      {steps.map((s, i) => (
        <li key={i} className="space-y-1">
          {s.thought ? <p><span className="text-muted">Thought:</span> {s.thought}</p> : null}
          {s.action !== "finish" ? (
            <>
              <p><span className="text-muted">Action:</span> {s.action}{s.status === "failed" ? " (failed)" : ""}</p>
              {s.input ? (
                <div>
                  <span className="text-muted">Input</span>
                  <pre className="mt-0.5 max-h-40 overflow-auto whitespace-pre-wrap rounded-lg bg-black/[0.04] p-2 font-mono text-[11px]">{s.input}</pre>
                </div>
              ) : null}
              <div>
                <span className="text-muted">Output</span>
                <pre className="mt-0.5 max-h-56 overflow-auto whitespace-pre-wrap rounded-lg bg-black/[0.04] p-2 font-mono text-[11px]">{s.observation}</pre>
              </div>
            </>
          ) : null}
        </li>
      ))}
    </ol>
  );
}

/** The plan as run. v1, v2, ... buttons appear only when the plan was revised or edited. */
function RanPlan({ ran }: { ran: NonNullable<Extract<Message, { role: "assistant" }>["ran"]> }) {
  const versions = [...(ran.plan.versions ?? []), ran.plan];
  const [shown, setShown] = useState(versions.length - 1);
  const plan = versions[shown] ?? ran.plan;
  const latest = shown === versions.length - 1;
  return (
    <details className="rounded-2xl border border-line bg-white px-4 py-3 text-[12px]">
      <summary className="cursor-pointer font-medium">Plan ({ran.plan.steps.length} steps)</summary>
      {versions.length > 1 ? (
        <div className="mt-2 flex gap-1">
          {versions.map((_, i) => (
            <button
              key={i}
              type="button"
              aria-pressed={i === shown}
              onClick={() => setShown(i)}
              className={`rounded-md border px-2 py-0.5 ${i === shown ? "border-accent text-accent" : "border-line text-muted"}`}
            >
              v{i + 1}
            </button>
          ))}
        </div>
      ) : null}
      <p className="mt-2">{plan.goal}</p>
      <ol className="mt-2 space-y-2">
        {plan.steps.map((s) => {
          const result = latest ? ran.results.find((r) => r.step === s.id) : undefined; // only the last version ran
          return (
            <li key={s.id}>
              <span className="text-muted">{s.id}. {s.specialist}{s.depends_on.length ? ` (after ${s.depends_on.join(", ")})` : ""}</span> {s.task}
              {result ? ` [${result.status}]` : ""}
              {result?.steps?.length ? (
                <details className="ml-4 mt-1">
                  <summary className="cursor-pointer text-muted">Steps taken ({result.steps.length})</summary>
                  <StepList steps={result.steps} />
                </details>
              ) : null}
            </li>
          );
        })}
      </ol>
    </details>
  );
}

function PublishButton({
  message,
  datasetId,
  sourceId,
  onPublished,
}: {
  message: Extract<Message, { role: "assistant" }>;
  datasetId?: string | null;
  sourceId?: string;
  onPublished: (link: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  // live: the link re-runs the spec on current data; snapshot: the numbers as they are now.
  const publish = async (live: boolean) => {
    setBusy(true);
    setError("");
    try {
      const body: PublishInput = !message.bi
        ? { kind: "sop", title: "SOP answer", payload: message.sop! }
        : live
          ? { kind: "live", title: message.bi.spec.title, payload: { spec: message.bi.spec, dataset_id: datasetId } }
          : { kind: "bi", title: message.bi.spec.title, payload: message.bi };
      const { id } = await api.publish({ ...body, source_id: sourceId });
      onPublished(`${window.location.origin}/a/${id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not publish.");
    } finally {
      setBusy(false);
    }
  };

  if (message.link) {
    return (
      <div className="flex flex-wrap items-center gap-2 text-[11.5px]">
        <a
          href={message.link}
          target="_blank"
          rel="noreferrer"
          className="max-w-full truncate text-accent underline"
        >
          {message.link}
        </a>
        <button
          type="button"
          onClick={() => {
            void api.unpublish(message.link!.split("/").pop()!).catch(() => undefined);
            onPublished("");
          }}
          className={buttonClass({ variant: "outline", size: "sm" })}
        >
          Remove link
        </button>
        <button
          type="button"
          onClick={() => {
            void navigator.clipboard.writeText(message.link!);
            setCopied(true);
          }}
          className={buttonClass({ variant: "outline", size: "sm" })}
        >
          {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
          {copied ? "Copied" : "Copy link"}
        </button>
      </div>
    );
  }

  return (
    <div className="flex items-center gap-2">
      <button
        type="button"
        onClick={() => void publish(!!message.bi)}
        disabled={busy}
        className={buttonClass({ variant: "outline", size: "sm" })}
        title={message.bi ? "The link runs this dashboard on the latest data every time it is opened" : undefined}
      >
        {busy ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
        ) : (
          <Share2 className="h-3.5 w-3.5" />
        )}
        {message.bi ? "Publish (live)" : "Publish artifact"}
      </button>
      {message.bi ? (
        <button
          type="button"
          onClick={() => void publish(false)}
          disabled={busy}
          className={buttonClass({ variant: "outline", size: "sm" })}
          title="Angka dibekukan seperti sekarang"
        >
          Snapshot
        </button>
      ) : null}
      {error ? <span className="text-[11px] text-red-600">{error}</span> : null}
    </div>
  );
}

/** After a dropped stream, wait for the backend to finish and save turn ``turn`` (1-based) of the
 * conversation. ``ready`` decides when the saved reply is final. Null after ~10 minutes. */
async function awaitSavedTurn(
  sessionId: string,
  turn: number,
  ready: (r: ChatResult) => boolean,
): Promise<ChatResult | null> {
  for (let attempt = 0; attempt < 150; attempt++) {
    await new Promise((r) => setTimeout(r, 4000));
    try {
      const { turns } = await api.session(sessionId);
      const saved = turns[turn - 1]?.response;
      if (saved && ready(saved)) return { ...saved, session_id: sessionId };
    } catch {
      // backend restarting or not reachable yet: keep waiting
    }
  }
  return null;
}

/** One turn of the chatbot as chat messages. Dashboards and SOP sources stay publishable. */
function resultMessages(result: ChatResult): Message[] {
  if (result.status === "pending_approval") {
    return [{ role: "assistant", plan: result.plan, planOpen: true }];
  }
  const issues = result.verdict && result.verdict.verdict !== "pass" ? result.verdict.issues : undefined;
  const out: Message[] = [{ role: "assistant", text: result.answer ?? "", steps: result.steps, issues, mode: result.mode, ran: result.plan ? { plan: result.plan, results: result.results ?? [] } : undefined }];
  const seen = new Set<number>();
  const sources = (result.artifacts ?? [])
    .flatMap((a) => (a.kind === "sop" ? a.sources : []))
    .filter((s) => !seen.has(s.n) && !!seen.add(s.n))
    .sort((a, b) => a.n - b.n);
  const dashboards = (result.artifacts ?? []).flatMap((a) => (a.kind === "bi" ? [a as GenerateResponse] : []));
  if (dashboards.length) {
    const bi = mergeDashboards(dashboards);
    out.push({ role: "assistant", bi, notice: bi.warning });
  }
  for (const artifact of result.artifacts ?? []) {
    // A lookup that found nothing is already said in the answer; no empty card for it.
    if (artifact.kind === "db" && artifact.rows.length) out.push({ role: "assistant", db: { table: artifact.table, rows: artifact.rows } });
  }
  if (sources.length) {
    out.push({
      role: "assistant",
      sop: { mode: "sop", answer: result.answer ?? "", sources },
      sourcesOnly: true,
    });
  }
  return out;
}
export default function ChatPage() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [mode, setMode] = useState<Mode>("standard");
  const [question, setQuestion] = useState("");
  const [provider, setProvider] = useState("gemini");
  const [model, setModel] = useState(DEFAULT_MODELS.gemini);
  const [loading, setLoading] = useState(false);
  const [dataset, setDataset] = useState<StoredDataset | null>(null);
  // Chat memory lives on the backend per session; "New conversation" drops it.
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [history, setHistory] = useState<SessionSummary[]>([]);
  const [historyError, setHistoryError] = useState("");
  const [showHistory, setShowHistory] = useState(false);
  // The artifact open in the side panel: a dashboard, or the sources (with the cited one highlighted).
  const [panel, setPanel] = useState<{ index: number; kind: "bi" | "sources" | "records"; focus?: number } | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const [progress, setProgress] = useState<string[]>([]);

  const refreshHistory = () =>
    api
      .sessions()
      .then((r) => {
        setHistory(r.sessions);
        setHistoryError("");
      })
      .catch((err) => setHistoryError(err instanceof Error ? err.message : "Could not load the history."));

  // Bumped by every open and send, so a slow load cannot overwrite what the user did since.
  const viewSeq = useRef(0);

  // Rebuild the chat from the saved turns; each turn renders exactly like a live reply.
  const openSession = async (id: string | null) => {
    const seq = ++viewSeq.current;
    setShowHistory(false);
    setPanel(null);
    setCurrentSession(id);
    setSessionId(id);
    if (!id) return setMessages([]);
    try {
      const { turns } = await api.session(id);
      if (seq !== viewSeq.current) return;
      setMessages(turns.flatMap((t) => [{ role: "user", text: t.question } as Message, ...resultMessages(t.response)]));
    } catch {
      if (seq !== viewSeq.current) return;
      setCurrentSession(null); // deleted or not ours: start fresh
      setSessionId(null);
      setMessages([]);
    }
  };

  useEffect(() => {
    // The history used to be copied into localStorage; it lives on the backend now.
    try {
      window.localStorage.removeItem("adashboard:chat-sessions");
    } catch {
      // ignore
    }
    void refreshHistory();
    const last = currentSession();
    if (last) void openSession(last);
    void loadDatasetOrGold().then(setDataset);
    api
      .health()
      .then((data) => {
        if (data.provider in DEFAULT_MODELS) {
          setProvider(data.provider);
          setModel(data.model || DEFAULT_MODELS[data.provider]);
        }
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, loading]);

  const send = useCallback(
    async (text: string, forceMode?: Mode) => {
      const asked = text.trim();
      if (!asked || loading) return;
      const active = forceMode ?? mode;
      viewSeq.current++; // a pending history load must not replace this new turn
      const onProgress = (line: string) => setProgress((prev) => [...prev, line]);
      setQuestion("");
      setProgress([]);
      setMessages((prev) => [...prev, { role: "user", text: asked }]);
      setLoading(true);
      try {
        // Only Standard asks the LLM for a mode hint; it runs alongside the answer.
        const hint =
          active === "standard"
            ? api
                .suggestMode({ question: asked, dataset_id: dataset?.dataset_id, provider, model })
                .then((r) => r.mode)
                .catch(() => "standard" as const)
            : Promise.resolve("standard" as const);
        // The id is chosen here, so the turn can still be fetched if the stream drops.
        const id = sessionId ?? crypto.randomUUID();
        const turn = messages.filter((m) => m.role === "user").length + 1;
        let result: ChatResult;
        try {
          result = await api.chat(
            { question: asked, mode: active, session_id: id, dataset_id: dataset?.dataset_id, provider, model },
            onProgress,
          );
        } catch (err) {
          if (!(err instanceof StreamLost)) throw err;
          setSessionId(id);
          setCurrentSession(id);
          setProgress(["The connection dropped; waiting for the answer from the server..."]);
          const saved = await awaitSavedTurn(id, turn, (r) => r.status !== "incomplete");
          if (!saved) throw err;
          result = saved;
        }
        setSessionId(result.session_id);
        setCurrentSession(result.session_id);
        void refreshHistory();
        const suggested = await hint;
        const messagesOut = resultMessages(result);
        if (suggested !== "standard" && messagesOut[0]) {
          messagesOut[0] = { ...messagesOut[0], suggest: { mode: suggested, question: asked } } as Message;
        }
        setMessages((prev) => [...prev, ...messagesOut]);      } catch (error) {
        const reason = error instanceof Error ? error.message : "The backend did not respond";
        setMessages((prev) => [...prev, { role: "assistant", text: `**The answer failed:** ${reason}` }]);
      } finally {
        setLoading(false);
        setProgress([]);
      }
    },
    [dataset?.dataset_id, loading, messages, mode, model, provider, sessionId],
  );

  const decide = async (index: number, plan: Plan, action: "approve" | "revise" | "reject", notes = "", steps?: EditedStep[]) => {
    if (!sessionId) return;
    patch(index, { planBusy: true });
    setProgress([]);
    try {
      let result: ChatResult;
      try {
        result = await api.resume(
          sessionId,
          { action, notes, steps, dataset_id: dataset?.dataset_id, provider, model },
          (line) => setProgress((prev) => [...prev, line]),
        );
      } catch (err) {
        if (!(err instanceof StreamLost)) throw err;
        setProgress(["The connection dropped; waiting for the answer from the server..."]);
        const turn = messages.slice(0, index + 1).filter((m) => m.role === "user").length;
        const before = JSON.stringify(plan);
        // Done for approve/reject; for revise, a NEW plan waiting for approval.
        const saved = await awaitSavedTurn(sessionId, turn, (r) =>
          action === "revise" ? r.status === "pending_approval" && JSON.stringify(r.plan) !== before : r.status === "done",
        );
        if (!saved) throw err;
        result = saved;
      }
      setProgress([]);
      // A revised plan asks again: the new plan card replaces the old one. Otherwise the card
      // closes with the final status (approved or rejected).
      const closed = result.status === "pending_approval" ? plan : (result.plan ?? plan);
      setMessages((prev) => [
        ...prev.map((m, i) =>
          i === index && m.role === "assistant" ? { ...m, plan: closed, planOpen: false, planBusy: false } : m,
        ),
        ...resultMessages(result),
      ]);
    } catch (error) {
      setProgress([]);
      patch(index, { planOpen: false, planBusy: false });
      setMessages((prev) => [
        ...prev,
        { role: "assistant", text: error instanceof Error ? error.message : "Could not process the decision." },
      ]);
    }
  };
  // A citation [n] in a reply opens the sources card of the same turn, with [n] highlighted.
  const openCitation = (index: number, n: number) => {
    for (let i = index + 1; i < messages.length; i++) {
      const m = messages[i]!;
      if (m.role === "user") break;
      if (m.sop?.sources.some((s) => s.n === n)) return setPanel({ index: i, kind: "sources", focus: n });
    }
  };
  // The Artifacts card a message becomes: <session>:<turn>:<kind>, turn = user messages up to it.
  const sourceIdOf = (index: number, kind: "bi" | "sources") =>
    sessionId ? `::` : undefined;

  const patch = (index: number, change: Partial<Extract<Message, { role: "assistant" }>>) =>
    setMessages((prev) =>
      prev.map((m, i) => (i === index && m.role === "assistant" ? { ...m, ...change } : m)),
    );

  const rerun = async (index: number, spec: Spec) => {
    try {
      const response = await api.run({ spec, dataset_id: dataset?.dataset_id, source: "csv" });
      setMessages((prev) =>
        prev.map((m, i) =>
          i === index && m.role === "assistant" && m.bi
            // A rerun changes the content, so any earlier link is stale.
            ? { ...m, link: undefined, notice: response.warning, bi: { ...m.bi, spec, panels: response.panels } }
            : m,
        ),
      );
    } catch (error) {
      patch(index, { notice: error instanceof Error ? error.message : "Could not run the spec." });
    }
  };

  return (
    <div className="flex min-h-[calc(100vh-9rem)] flex-col gap-4">
      <section className="flex flex-wrap items-start justify-between gap-3 px-1 pt-1">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-[28px] font-semibold leading-tight tracking-tight sm:text-[34px]">
              Chatbot
            </h1>
            <Badge tone="accent">
              <Sparkles className="h-3 w-3" /> AI
            </Badge>
          </div>
          <p className="mt-1 text-[12.5px] text-muted">
            Ask about your data or SOPs. Results can be published as a link.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowHistory((v) => !v)}
            aria-expanded={showHistory}
            className={buttonClass({ variant: "outline", size: "sm" })}
          >
            <History className="h-3.5 w-3.5" />
            History{history.length ? ` (${history.length})` : ""}
          </button>
          <button
            type="button"
            onClick={() => void openSession(null)}
            className={buttonClass({ variant: "outline", size: "sm" })}
          >
            <Plus className="h-3.5 w-3.5" />
            New conversation
          </button>
        </div>
      </section>

      {showHistory ? (
        <Card className="space-y-1 px-3 py-3">
          {historyError ? (
            <p className="px-2 py-1 text-[12px] text-red-600">{historyError}</p>
          ) : history.length === 0 ? (
            <p className="px-2 py-1 text-[12px] text-muted">No saved conversations yet.</p>
          ) : (
            history.map((s) => (
              <div
                key={s.id}
                className={
                  "flex items-center gap-2 rounded-xl px-2 py-1.5 " + (s.id === sessionId ? "bg-accent/10" : "hover:bg-black/[0.03]")
                }
              >
                <button type="button" onClick={() => void openSession(s.id)} className="min-w-0 flex-1 text-left">
                  <span className="block truncate text-[12.5px] font-medium">{s.title}</span>
                  <span className="block text-[10.5px] text-muted">{new Date(s.updated_at * 1000).toLocaleString()}</span>
                </button>
                <button
                  type="button"
                  aria-label={`Delete conversation: ${s.title}`}
                  onClick={() => {
                    if (!window.confirm(`Delete "${s.title}"? This also removes the agent memory.`)) return;
                    void api
                      .deleteSession(s.id)
                      .then(() => {
                        if (s.id === sessionId) void openSession(null);
                        return refreshHistory();
                      })
                      .catch((err) => setHistoryError(err instanceof Error ? err.message : "Could not delete."));
                  }}
                  className="rounded-lg p-1.5 text-muted hover:bg-red-50 hover:text-red-600"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))
          )}
        </Card>
      ) : null}

      <div className="flex flex-wrap items-center gap-2 px-1" role="radiogroup" aria-label="Mode">
        {MODES.map((m) => (
          <button
            key={m.id}
            type="button"
            role="radio"
            aria-checked={mode === m.id}
            disabled={!m.ready}
            title={m.hint}
            onClick={() => setMode(m.id)}
            className={
              "rounded-pill border px-3.5 py-1.5 text-[12px] font-medium transition-colors " +
              (mode === m.id
                ? "border-ink bg-ink text-white"
                : "border-line bg-white text-ink/70 hover:border-accent/40 disabled:cursor-not-allowed disabled:opacity-50")
            }
          >
            {m.label}
            {m.ready ? "" : " (soon)"}
          </button>
        ))}
        <span className="text-[11px] text-muted">{MODES.find((m) => m.id === mode)?.hint}</span>
      </div>

      <div className="flex-1 space-y-4">
        {messages.length === 0 ? (
          <Card className="flex flex-col items-center gap-4 px-6 py-12 text-center">
            <h2 className="text-[16px] font-semibold">What would you like to ask?</h2>
            <div className="flex max-w-2xl flex-wrap justify-center gap-2">
              {EXAMPLES.map((example) => (
                <button
                  key={example}
                  type="button"
                  onClick={() => void send(example)}
                  className="max-w-full truncate rounded-pill border border-line bg-white px-3 py-1.5 text-[11.5px] text-ink/70 transition-colors hover:border-accent/40 hover:text-accent"
                >
                  {example}
                </button>
              ))}
            </div>
          </Card>
        ) : null}

        {messages.map((message, index) =>
          message.role === "user" ? (
            <div key={index} className="flex justify-end">
              <p className="max-w-[80%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-ink px-4 py-2.5 text-[13px] leading-relaxed text-white">
                {message.text}
              </p>
            </div>
          ) : (
            <div
              key={index}
              // Artifact cards of one reply (dashboard, sources) sit next to each other.
              className={
                (message.bi || message.sourcesOnly || message.db) && message.text === undefined && !message.notice
                  ? "mr-3 inline-block w-full align-top sm:w-[340px]"
                  : "space-y-3"
              }
            >
              {message.notice ? (
                <p className="rounded-2xl bg-amber-50 px-3.5 py-2.5 text-[11.5px] leading-relaxed text-amber-700">
                  {message.notice}
                </p>
              ) : null}
              {message.plan ? (
                <PlanCard
                  plan={message.plan}
                  open={!!message.planOpen}
                  busy={!!message.planBusy}
                  onDecide={(action, notes, steps) => void decide(index, message.plan!, action, notes, steps)}
                />
              ) : null}
              {message.suggest ? (
                <button
                  type="button"
                  onClick={() => {
                    setMode(message.suggest!.mode);
                    void send(message.suggest!.question, message.suggest!.mode);
                  }}
                  className="text-[11.5px] text-accent underline"
                >
                  This question looks complex. Try {MODES.find((m) => m.id === message.suggest!.mode)?.label}?
                </button>
              ) : null}
              {message.ran ? <RanPlan ran={message.ran} /> : null}
              {message.steps?.length ? (
                <details open className="rounded-2xl border border-line bg-white px-4 py-3 text-[12px]">
                  <summary className="cursor-pointer font-medium">Steps taken ({message.steps.length})</summary>
                  <StepList steps={message.steps} />
                </details>
              ) : null}
              {message.text !== undefined ? (
                <Card>
                  <Markdown text={message.text} onCite={(n) => openCitation(index, n)} />
                  {message.mode ? (
                    <div className="mt-3 flex justify-end">
                      <span className="rounded-pill bg-black/[0.04] px-2.5 py-0.5 text-[10.5px] font-medium text-muted">
                        {MODES.find((m) => m.id === message.mode)?.label ?? message.mode}
                      </span>
                    </div>
                  ) : null}
                  {message.issues?.length ? (
                    <ul className="mt-3 list-disc space-y-1 rounded-2xl bg-amber-50 py-2.5 pl-7 pr-3.5 text-[11.5px] text-amber-700">
                      {message.issues.map((issue) => (
                        <li key={issue}>{issue}</li>
                      ))}
                    </ul>
                  ) : null}
                </Card>
              ) : null}
              {message.sop && message.sourcesOnly ? (
                <button
                  type="button"
                  onClick={() => setPanel({ index, kind: "sources" })}
                  aria-haspopup="dialog"
                  className="flex w-full max-w-lg items-center gap-3 rounded-2xl border border-line bg-white px-4 py-3 text-left shadow-card transition-colors hover:border-accent/40"
                >
                  <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent">
                    <BookOpen className="h-5 w-5" />
                  </span>
                  <span className="min-w-0">
                    <span className="line-clamp-2 text-[13.5px] font-semibold">
                      {[...new Set(message.sop.sources.map((s) => s.filename.replace(/\.pdf$/i, "")))].join(" · ")}
                    </span>
                    <span className="block text-[11.5px] text-muted">
                      Sources · {message.sop.sources.length} citations · click to open
                    </span>
                  </span>
                </button>
              ) : message.sop ? (
                <SopAnswerCard answer={message.sop} />
              ) : null}
              {message.db ? (
                <button
                  type="button"
                  onClick={() => setPanel({ index, kind: "records" })}
                  aria-haspopup="dialog"
                  className="flex w-full max-w-lg items-center gap-3 rounded-2xl border border-line bg-white px-4 py-3 text-left shadow-card transition-colors hover:border-accent/40"
                >
                  <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent">
                    <Database className="h-5 w-5" />
                  </span>
                  <span className="min-w-0">
                    <span className="line-clamp-2 text-[13.5px] font-semibold">Records · {message.db.table}</span>
                    <span className="block text-[11.5px] text-muted">
                      Data · {message.db.rows.length} rows · click to open
                    </span>
                  </span>
                </button>
              ) : null}
              {message.bi ? (
                <button
                  type="button"
                  onClick={() => setPanel({ index, kind: "bi" })}
                  aria-haspopup="dialog"
                  className="flex w-full max-w-lg items-center gap-3 rounded-2xl border border-line bg-white px-4 py-3 text-left shadow-card transition-colors hover:border-accent/40"
                >
                  <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent">
                    <LayoutDashboard className="h-5 w-5" />
                  </span>
                  <span className="min-w-0">
                    <span className="line-clamp-2 text-[13.5px] font-semibold" title={message.bi.spec.title}>
                      {message.bi.spec.title}
                    </span>
                    <span className="block text-[11.5px] text-muted">
                      Dashboard · {message.bi.panels.length} {message.bi.panels.length === 1 ? "panel" : "panels"}{message.link ? " · Published" : ""} · click to open
                    </span>
                  </span>
                </button>
              ) : null}
              {message.sop && !message.bi && !message.sourcesOnly ? (
                <PublishButton
                  message={message}
                  datasetId={dataset?.dataset_id}
                  sourceId={sourceIdOf(index, "sources")}
                  onPublished={(link) => patch(index, { link })}
                />
              ) : null}
            </div>
          ),
        )}

        {loading || progress.length ? (
          <div className="space-y-1 text-[12px] text-muted">
            <p className="flex items-center gap-2">
              <Loader2 className="h-4 w-4 animate-spin" /> {progress.length ? "Progress" : "Preparing the answer..."}
            </p>
            {progress.map((line, i) => (
              <p key={i} className="whitespace-pre-wrap pl-6">{line}</p>
            ))}
          </div>
        ) : null}
        <div ref={bottom} />
      </div>

      <form
        onSubmit={(event) => {
          event.preventDefault();
          void send(question);
        }}
        className="sticky bottom-3 rounded-3xl border border-line bg-white p-3 shadow-sm"
      >
        <div className="flex items-end gap-2">
          <textarea
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                void send(question);
              }
            }}
            rows={2}
            placeholder="Type a question... (Enter to send, Shift+Enter for a new line)"
            className="min-h-[44px] flex-1 resize-none bg-transparent px-2 py-2 text-[13px] leading-relaxed outline-none placeholder:text-muted"
          />
          <button
            type="submit"
            disabled={loading || !question.trim()}
            aria-label="Send"
            className={buttonClass({ variant: "primary" })}
          >
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <SendHorizonal className="h-4 w-4" />
            )}
          </button>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-2 border-t border-line/70 pt-2 text-[11px] text-muted">
          <select
            value={provider}
            onChange={(event) => {
              setProvider(event.target.value);
              setModel(DEFAULT_MODELS[event.target.value] ?? "");
            }}
            aria-label="Provider"
            className="rounded-pill border border-line bg-white px-2.5 py-1 outline-none"
          >
            <option value="gemini">Gemini</option>
            <option value="ollama">Ollama</option>
            <option value="openai">OpenAI-compatible</option>
            <option value="anthropic">Anthropic (Claude)</option>
          </select>
          <input
            value={model}
            onChange={(event) => setModel(event.target.value)}
            aria-label="Model"
            className="w-48 rounded-pill border border-line bg-white px-2.5 py-1 outline-none focus:border-accent/50"
          />
          <span className="ml-auto truncate">
            {dataset
              ? `Dataset: ${dataset.filename ?? dataset.dataset_id}`
              : "No dataset yet"}
          </span>
        </div>
      </form>
      {panel ? (() => {
        const message = messages[panel.index];
        if (!message || message.role !== "assistant") return null;
        if (panel.kind === "records") {
          if (!message.db) return null;
          return (
            <ArtifactPanel title={`Records · ${message.db.table}`} kind="records" onClose={() => setPanel(null)}>
              <RecordsCard table={message.db.table} rows={message.db.rows} />
            </ArtifactPanel>
          );
        }
        if (panel.kind === "sources") {
          if (!message.sop) return null;
          return (
            <ArtifactPanel title="Sources" kind="sources" onClose={() => setPanel(null)}>
              <SopAnswerCard answer={message.sop} sourcesOnly focus={panel.focus} />
              <PublishButton
                message={message}
                datasetId={dataset?.dataset_id}
                sourceId={sourceIdOf(panel.index, "sources")}
                onPublished={(link) => patch(panel.index, { link })}
              />
            </ArtifactPanel>
          );
        }
        if (!message.bi) return null;
        const bi = message.bi;
        const openDashboard = panel.index;
        return (
          <ArtifactPanel title={bi.spec.title} kind="bi" onClose={() => setPanel(null)}>
            {bi.spec.description ? <p className="text-[11.5px] text-muted">{bi.spec.description}</p> : null}
            {message.notice ? (
              <p className="rounded-2xl bg-amber-50 px-4 py-3 text-[11.5px] leading-relaxed text-amber-700">{message.notice}</p>
            ) : null}
            <PublishButton
              message={message}
              datasetId={dataset?.dataset_id}
              sourceId={sourceIdOf(openDashboard, "bi")}
              onPublished={(link) => patch(openDashboard, { link })}
            />
            <PanelGrid panels={bi.panels} />
            <SpecViewer result={bi} onRerun={(spec) => void rerun(openDashboard, spec)} />
          </ArtifactPanel>
        );
      })() : null}
    </div>
  );
}
