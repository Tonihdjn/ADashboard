export type ColumnType = "numeric" | "categorical" | "datetime";

export type SchemaColumn = {
  name: string;
  type: ColumnType;
  sample?: unknown[];
};

export type Schema = {
  row_count?: number | null;
  columns: SchemaColumn[];
  date_range?: { min: string; max: string } | null;
};

export type PanelOptions = {
  format?: "currency" | "number" | "percent";
  donut?: boolean;
  stacked?: boolean;
  horizontal?: boolean;
  show_legend?: boolean;
};

export type Panel = {
  title?: string;
  description?: string;
  type:
    | "line"
    | "area"
    | "bar"
    | "pie"
    | "scatter"
    | "metric"
    | "table"
    | "heatmap";
  dimension: string | null;
  metric: string | null;
  series?: string | null;
  agg: string;
  time_grain?: string | null;
  filters?: unknown[]; // {field, op, value} or {field, relative: "this_month"}
  sort?: "asc" | "desc" | null;
  limit?: number;
  options?: PanelOptions;
};

export type Spec = {
  title: string;
  description?: string;
  panels: Panel[];
};

export type PanelResult = {
  panel: Panel;
  kind: "metric" | "frame" | "heatmap" | "raw" | "error";
  error?: string;
  value?: number | string | null;
  rows?: Record<string, unknown>[];
  columns?: string[];
  matrix?: {
    index: string[];
    columns: string[];
    values: (number | null)[][];
  };
};

export type GenerateResponse = {
  spec: Spec;
  panels: PanelResult[];
  warning?: string;
  raw?: string;
  provider?: string;
  model?: string;
};

export type Dataset = {
  jenis?: "sales";
  dataset_id: string;
  schema: Schema;
  preview: Record<string, unknown>[];
  warning?: string;
  storage?: string;
  run?: RunStats | null;
};

export type Jenis = "sales" | "produk" | "pelanggan" | "target";

export type RunStats = {
  run_id: string;
  rows_in: number;
  rows_ok: number;
  rows_rejected: number;
  rows_new: number;
};

/** Result of uploading a master or target file (no dashboard dataset is created). */
export type FeedUpload = {
  jenis: Exclude<Jenis, "sales">;
  run: RunStats;
  preview: Record<string, unknown>[];
};

export type Health = {
  status: string;
  provider: string;
  model: string;
  gemini_key: boolean;
};

export type SopDoc = {
  id: string;
  filename: string;
  pages: number;
  size: number;
  chars: number;
  uploaded_at: number;
};

export type IngestRun = {
  id: string;
  pipeline: "sales" | "produk" | "pelanggan" | "target" | "sop" | string;
  source_file: string;
  file_path: string | null;
  status: "pending" | "success" | "failed" | string;
  started_at: string;
  finished_at: string | null;
  rows_in: number | null;
  rows_ok: number | null;
  rows_rejected: number | null;
  rows_new: number | null;
  error: string | null;
};

export type SopSource = {
  n: number;
  doc_id: string;
  filename: string;
  page: number;
  score: number;
  excerpt: string;
};

export type SopAnswer = {
  mode: "sop";
  answer: string;
  sources: SopSource[];
  warning?: string;
};

export type Artifact =
  // "live" is only ever sent when publishing; reading one returns kind "bi" with live: true.
  | { kind: "bi"; title: string; payload: GenerateResponse; live?: boolean; refreshed_at?: string }
  | { kind: "sop"; title: string; payload: SopAnswer };

export type PublishInput =
  | Omit<Extract<Artifact, { kind: "bi" | "sop" }>, "live" | "refreshed_at">
  | { kind: "live"; title: string; payload: { spec: Spec; dataset_id?: string | null } };

/** What the share manager adds when publishing: how long the link lasts and the card it came from. */
export type PublishOptions = { ttl_days?: number | null; expires_at?: string; max_views?: number; source_id?: string };

export type PlanStep = {
  id: number;
  specialist: "bi" | "sop" | "db";
  task: string;
  depends_on: number[];
  data_access: string[];
};

/** A step as edited by the user before approving; depends_on counts steps by position (1-based). */
export type EditedStep = { specialist: PlanStep["specialist"]; task: string; depends_on: number[] };

export type Plan = {
  goal: string;
  steps: PlanStep[];
  estimated_cost: string;
  status: "pending_approval" | "approved" | "rejected";
  versions?: { goal: string; steps: PlanStep[] }[]; // earlier versions, only when the plan was revised or edited
};

export type ReactStep = {
  thought: string;
  action: "bi" | "sop" | "db" | "finish";
  input?: string;
  observation?: string;
  status?: "ok" | "partial" | "failed";
};

export type ChatMode = "standard" | "deepdive" | "multitask";

/** What a tool returned for the UI (the model only saw a text summary). */
export type ChatArtifact =
  | ({ kind: "bi" } & GenerateResponse)
  | { kind: "sop"; sources: SopSource[] }
  | { kind: "db"; table: string; rows: Record<string, unknown>[] };

/** One chat turn. A multitask plan that needs approval comes back as "pending_approval". */
export type ChatResult = {
  // incomplete: a saved turn with no final answer yet (still running, or it was cut off).
  status: "done" | "pending_approval" | "incomplete";
  mode: ChatMode;
  session_id: string;
  answer?: string;
  plan?: Plan;
  steps?: ReactStep[];
  artifacts?: ChatArtifact[];
  results?: { step: number; specialist: string; status: "ok" | "partial" | "failed"; steps?: ReactStep[] }[];
  verdict?: { verdict: "pass" | "revise" | "fail"; issues: string[] };
};
export type CustomerRow = {
  id_pelanggan: string;
  nama_pelanggan: string;
  kontak: string | null;
  kota: string | null;
  tanggal_daftar: string | null;
  jumlah_transaksi: number;
  total_belanja: number;
  pertama_beli: string | null;
  terakhir_beli: string | null;
};

export type CategorySummary = {
  kategori: string;
  jumlah_produk: number;
  total_omset: number;
};

export type DailySummary = {
  tanggal: string;
  nominal_transaksi: number;
  banyak_transaksi: number;
};
