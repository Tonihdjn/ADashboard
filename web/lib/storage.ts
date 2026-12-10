import { api } from "./api";
import type { Dataset } from "./types";

const KEY = "adashboard:dataset";

export type StoredDataset = Dataset & {
  filename?: string;
};

export function saveDataset(dataset: StoredDataset) {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(dataset));
  } catch {
    // storage can be unavailable (private mode); ignore
  }
}

export function loadDataset(): StoredDataset | null {
  try {
    const raw = window.localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as StoredDataset) : null;
  } catch {
    return null;
  }
}

export function clearDataset() {
  try {
    window.localStorage.removeItem(KEY);
  } catch {
    // ignore
  }
}

/** The dataset saved in this browser, else the shared gold table on the backend. */
export async function loadDatasetOrGold(): Promise<StoredDataset | null> {
  const stored = loadDataset();
  if (stored) return stored;
  try {
    const { schema } = await api.schema({});
    return { dataset_id: "gold", filename: "Sales data (gold)", schema, preview: [] };
  } catch {
    return null; // backend down or gold still empty
  }
}

// The conversation open in this browser, so a reload shows it again. The history list and the
// messages come from the backend (chat_sessions + the agent checkpoint).
const CURRENT = "adashboard:chat-current";

export function currentSession(): string | null {
  try {
    return window.localStorage.getItem(CURRENT);
  } catch {
    return null;
  }
}

export function setCurrentSession(id: string | null) {
  try {
    if (id) window.localStorage.setItem(CURRENT, id);
    else window.localStorage.removeItem(CURRENT);
  } catch {
    // ignore
  }
}