import type {
  ChatArtifact,
  ChatMode,
  ChatResult,
  CategorySummary,
  CustomerRow,
  DailySummary,
  Dataset,
  FeedUpload,
  IngestRun,
  Jenis,
  SopDoc,
  GenerateResponse,
  Health,
  PanelResult,
  PublishInput,
  PublishOptions,
  EditedStep,
  Artifact,
  Spec,
} from "./types";
import { getToken, goToLogin, type User } from "./auth";

const BASE = process.env.NEXT_PUBLIC_API_BASE ?? "";

function withAuth(headers?: HeadersInit): Headers {
  const out = new Headers(headers);
  const token = getToken();
  if (token) out.set("Authorization", `Bearer ${token}`);
  return out;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    cache: "no-store",
    ...init,
    headers: withAuth(init?.headers),
  });
  if (response.status === 401 && path !== "/api/login") goToLogin();
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const data = await response.json();
      if (typeof data?.detail === "string") {
        message = data.detail;
      } else if (data?.detail) {
        message = JSON.stringify(data.detail);
      }
    } catch {
      // keep the status message
    }
    throw new Error(message);
  }
  return (await response.json()) as T;
}

/** POST with ?stream=1: calls onProgress per progress event, resolves with the final response. */
/** The connection dropped (network, proxy timeout) while the backend may still be answering. */
export class StreamLost extends Error {}

async function stream<T>(path: string, body: unknown, onProgress?: (text: string) => void): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}?stream=1`, {
      method: "POST",
      cache: "no-store",
      headers: withAuth({ "Content-Type": "application/json" }),
      body: JSON.stringify(body),
    });
  } catch (err) {
    throw new StreamLost(err instanceof Error ? err.message : "The connection failed.");
  }
  if (response.status === 401) goToLogin();
  if (!response.ok || !response.body) {
    let message = `${response.status} ${response.statusText}`;
    let fromBackend = false;
    try {
      const data = await response.json();
      if (typeof data?.detail === "string") {
        message = data.detail;
        fromBackend = true;
      }
    } catch {
      // keep the status message
    }
    // A 5xx without a backend detail comes from the proxy in between, not from the agent.
    if (!fromBackend && response.status >= 500) throw new StreamLost(message);
    throw new Error(message);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    let chunk: ReadableStreamReadResult<Uint8Array>;
    try {
      chunk = await reader.read();
    } catch (err) {
      throw new StreamLost(err instanceof Error ? err.message : "The connection was lost.");
    }
    const { done, value } = chunk;
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() ?? "";
    for (const part of parts) {
      if (!part.startsWith("data: ")) continue;
      const event = JSON.parse(part.slice(6));
      if (event.type === "progress") onProgress?.(event.text);
      else if (event.type === "error") throw new Error(event.detail);
      else if (event.type === "done") return event.response as T;
    }
  }
  throw new StreamLost("The connection was lost before the answer finished.");
}

// A plain link cannot send a header, so the PDF viewer passes the token in the query.
export const sopFileUrl = (id: string) => `${BASE}/api/sop/${id}/file?token=${encodeURIComponent(getToken())}`;

export const uploadHistory = (pipeline?: string) =>
  request<{ runs: IngestRun[] }>(`/api/upload/history${pipeline ? `?pipeline=${pipeline}` : ""}`);

export const fetchCustomers = (limit = 100, offset = 0) =>
  request<{ customers: CustomerRow[]; total: number }>(`/api/customers?limit=${limit}&offset=${offset}`);

export const fetchReportsSummary = () =>
  request<{ categories: CategorySummary[]; daily: DailySummary[] }>("/api/reports/summary");

export type SessionSummary = { id: string; title: string; updated_at: number };
export type SessionTurn = { question: string; response: ChatResult };
/** One chat turn that produced artifacts (dashboards, SOP sources, records). */
/** A share link: when it expires, whether it is still valid, and how often it was opened. */
export type PublishedArtifact = {
  id: string;
  kind: "bi" | "sop" | "live";
  title: string;
  source_id: string | null;
  created_at: string;
  expires_at: string | null;
  expired: boolean;
  /** Opened as often as the cap allows. */
  exhausted: boolean;
  max_views: number | null;
  view_count: number;
  last_viewed_at: string | null;
};

export type ArtifactTurn = {
  session_id: string;
  turn: number;
  question: string;
  mode?: ChatMode;
  updated_at: number;
  /** The cards of this turn; the full artifacts load when a card is opened (chatArtifact). */
  cards: { kind: "bi" | "sources" | "records"; title: string; subtitle: string }[];
};

export const api = {
  login: (username: string, password: string) =>
    request<{ token: string; user: User }>("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    }),

  me: () => request<{ user: User; auth: boolean }>("/api/me"),

  chatArtifacts: (offset = 0, limit = 20) =>
    request<{ turns: ArtifactTurn[]; has_more: boolean }>(`/api/chat/artifacts?limit=${limit}&offset=${offset}`),
  chatArtifact: (sessionId: string, turn: number) =>
    request<{ artifacts: ChatArtifact[] }>(`/api/chat/artifacts/${sessionId}/${turn}`),

  sessions: () => request<{ sessions: SessionSummary[] }>("/api/chat/sessions"),

  session: (id: string) => request<{ id: string; turns: SessionTurn[] }>(`/api/chat/sessions/${id}`),

  deleteSession: (id: string) => request<{ deleted: string }>(`/api/chat/sessions/${id}`, { method: "DELETE" }),

  chat: (
    input: {
      question: string;
      mode: ChatMode;
      session_id?: string | null;
      dataset_id?: string | null;
      provider?: string;
      model?: string;
    },
    onProgress?: (text: string) => void,
  ) => stream<ChatResult>("/api/chat", input, onProgress),

  /** Continue a multitask plan that is waiting for approval. */
  resume: (
    sessionId: string,
    decision: {
      action: "approve" | "revise" | "reject";
      notes?: string;
      /** Edited plan steps; only sent with an approval. */
      steps?: EditedStep[];
      dataset_id?: string | null;
      provider?: string;
      model?: string;
    },
    onProgress?: (text: string) => void,
  ) => stream<ChatResult>(`/api/chat/${sessionId}/resume`, decision, onProgress),

  suggestMode: (input: { question: string; dataset_id?: string | null; provider?: string; model?: string }) =>
    request<{ mode: ChatMode }>("/api/suggest-mode", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    }),
  publish: (input: PublishInput & PublishOptions) =>
    request<{ id: string }>("/api/artifacts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    }),

  published: () => request<{ artifacts: PublishedArtifact[] }>("/api/artifacts"),

  /** Only the fields that are present change: expires_at null = never expires, max_views null = no cap. */
  updateLimits: (id: string, limits: { expires_at?: string | null; max_views?: number | null }) =>
    request<{ id: string }>(`/api/artifacts/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(limits),
    }),

  unpublish: (id: string) => request<{ deleted: string }>(`/api/artifacts/${id}`, { method: "DELETE" }),

  artifact: (id: string) => request<Artifact>(`/api/artifacts/${id}`),

  sopList: () => request<{ documents: SopDoc[] }>("/api/sop"),

  sopUpload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ document: SopDoc }>("/api/sop", { method: "POST", body: form });
  },

  sopText: (id: string) =>
    request<{ pages: { page: number; text: string }[] }>(`/api/sop/${id}/text`),

  sopDelete: (id: string) =>
    request<{ deleted: string }>(`/api/sop/${id}`, { method: "DELETE" }),

  health: () => request<Health>("/api/health"),

  upload: (file: File, jenis?: Jenis) => {
    const form = new FormData();
    form.append("file", file);
    return request<Dataset | FeedUpload>(`/api/upload${jenis ? `?jenis=${jenis}` : ""}`, {
      method: "POST",
      body: form,
    });
  },

  generate: (input: {
    question: string;
    dataset_id?: string | null;
    source?: "csv" | "opensearch";
    index?: string | null;
    provider?: string;
    model?: string;
  }) =>
    request<GenerateResponse>("/api/genbi/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    }),

  run: (input: {
    spec: Spec;
    dataset_id?: string | null;
    source?: "csv" | "opensearch";
    index?: string | null;
  }) =>
    request<{ panels: PanelResult[]; warning?: string }>("/api/genbi/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    }),

  schema: (input: { dataset_id?: string | null; source?: "csv" | "opensearch"; index?: string | null }) => {
    const params = new URLSearchParams();
    if (input.dataset_id) params.set("dataset_id", input.dataset_id);
    if (input.source) params.set("source", input.source);
    if (input.index) params.set("index", input.index);
    return request<{ schema: import("./types").Schema }>(
      `/api/schema?${params.toString()}`,
    );
  },
};
