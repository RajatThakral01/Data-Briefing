import type { Analysis, AskResult, Cleaning, ColumnProfile, DatasetProfile, Usage } from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    public code: string,
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api${path}`, {
      ...init,
      headers: init?.body && !(init.body instanceof FormData) ? { "Content-Type": "application/json", ...init.headers } : init?.headers,
    });
  } catch {
    throw new ApiError("offline", "We can't reach the server right now. Check your connection and try again.", 0);
  }
  if (response.ok) return (await response.json()) as T;
  let code = "error";
  let message = "Something went wrong. Please try again.";
  try {
    const body = await response.json();
    if (body?.error?.message) ({ code, message } = body.error);
    else if (response.status === 422) message = "That request wasn't quite right. Please check what you entered.";
  } catch {
    /* keep the generic message */
  }
  throw new ApiError(code, message, response.status);
}

const json = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export interface Sample {
  id: string;
  title: string;
  description: string;
  filename: string;
  domain: string;
}

export interface Dataset {
  session_id: string;
  filename: string;
  source: string;
  rows: number;
  columns: number;
  expires_in_hours: number;
}

export interface Step {
  name: string;
  label: string;
  done: boolean;
  /** A short fact once the step is done, e.g. "12 columns, 2 private". */
  detail?: string | null;
}

export interface AnalysisStatus {
  state: "idle" | "running" | "done" | "error";
  step: string | null;
  steps: Step[];
  error: string | null;
}

export interface FilterOptions {
  columns: { name: string; label: string; values: string[]; more: boolean }[];
  time: { column: string; label: string; start: string; end: string } | null;
}

export interface FilteredDashboard {
  rows: number;
  total_rows: number;
  kpis: Analysis["dashboard"]["kpis"];
  charts: Analysis["dashboard"]["charts"];
  message: string | null;
}

export interface AuditCall {
  id: number;
  ts: string;
  step: string;
  model: string;
  success: boolean;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  latency_ms: number;
  error: string | null;
}

const ds = (id: string) => `/datasets/${encodeURIComponent(id)}`;

export interface Limits {
  model: string;
  remaining: { files: number | null; analyses: number | null; questions: number | null };
  per_day: { files: number | null; analyses: number | null; questions: number | null };
  ai_available: boolean;
}

export const api = {
  samples: () => request<Sample[]>("/samples"),
  limits: () => request<Limits>("/limits"),
  loadSample: (id: string) => request<Dataset>(`/datasets/samples/${encodeURIComponent(id)}`, { method: "POST" }),
  upload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<Dataset>("/datasets", { method: "POST", body: form });
  },
  dataset: (id: string) => request<Dataset>(ds(id)),
  profile: (id: string) => request<DatasetProfile>(`${ds(id)}/profile`),
  editColumn: (id: string, column: string, changes: Partial<ColumnProfile>) =>
    request<DatasetProfile>(`${ds(id)}/columns/${encodeURIComponent(column)}`, { method: "PATCH", body: JSON.stringify(changes) }),
  cleaning: (id: string) => request<Cleaning>(`${ds(id)}/cleaning`),
  buildCleaning: (id: string) => request<Cleaning>(`${ds(id)}/cleaning`, { method: "POST" }),
  decideFix: (id: string, fixId: string, applied: boolean) =>
    request<Cleaning>(`${ds(id)}/cleaning/${fixId.split("/").map(encodeURIComponent).join("/")}`, {
      method: "PATCH",
      body: JSON.stringify({ applied }),
    }),
  startAnalysis: (id: string) => request<AnalysisStatus>(`${ds(id)}/analysis`, { method: "POST" }),
  status: (id: string) => request<AnalysisStatus>(`${ds(id)}/analysis/status`),
  analysis: (id: string) => request<Analysis>(`${ds(id)}/analysis`),
  eventsUrl: (id: string) => `${API_URL}/api${ds(id)}/analysis/events`,
  ask: (id: string, question: string) => request<AskResult>(`${ds(id)}/ask`, json({ question })),
  conversation: (id: string) => request<{ turns: AskResult[] }>(`${ds(id)}/ask`),
  clearConversation: (id: string) => request<{ turns: AskResult[] }>(`${ds(id)}/ask`, { method: "DELETE" }),
  suggestions: (id: string) => request<{ suggestions: string[] }>(`${ds(id)}/ask/suggestions`),
  filterOptions: (id: string) => request<FilterOptions>(`${ds(id)}/dashboard/filters`),
  dashboard: (id: string, body: { filters: Record<string, string[]>; start?: string; end?: string }) =>
    request<FilteredDashboard>(`${ds(id)}/dashboard`, json(body)),
  usage: (id: string) => request<Usage>(`/usage?session_id=${encodeURIComponent(id)}`),
  audit: (id: string, failuresOnly = false) =>
    request<AuditCall[]>(`/audit?session_id=${encodeURIComponent(id)}&failures_only=${failuresOnly}&limit=100`),
  exportUrl: (id: string, file: "cleaned.csv" | "changes.txt") => `${API_URL}/api${ds(id)}/export/${file}`,
};
