// Mirrors the backend's API models (backend/app/**/models.py). Keep in step with them.

export type ValueFormat = "money" | "percent" | "rate" | "count" | "number" | "ratio" | "text";

export type SemanticType =
  | "money" | "percent" | "count" | "quantity" | "number" | "score" | "date" | "category" | "boolean"
  | "location" | "identifier" | "text" | "email" | "phone" | "person_name" | "address" | "government_id";

export type Role = "metric" | "dimension" | "time" | "identifier" | "ignore";
export type Sensitivity = "public" | "internal" | "personal" | "highly_sensitive";
export type Aggregation = "sum" | "average" | "rate" | "count_distinct" | "none";

export interface ColumnProfile {
  name: string;
  label: string;
  description: string;
  semantic_type: SemanticType;
  role: Role;
  sensitivity: Sensitivity;
  sensitivity_reason: string;
  aggregation: Aggregation;
  unit: string | null;
  positive_value: string | null;
  synonyms: string[];
  is_main_metric: boolean;
  user_edited: string[];
  stats: { missing_pct: number; unique_count: number; examples: string[] };
}

export interface DatasetProfile {
  domain: string;
  title: string;
  summary: string;
  row_meaning: string;
  main_metric: string | null;
  generated_by: "ai" | "rules";
  columns: ColumnProfile[];
}

export interface Fix {
  id: string;
  kind: string;
  column: string | null;
  safety: "auto" | "proposed";
  applied: boolean;
  done_text: string;
  question: string;
  detail: string;
  affected: number;
  examples: Record<string, string>[];
}

export interface Cleaning {
  fixes: Fix[];
  rows_before: number;
  rows_after: number;
  merges_by: "ai" | "rules" | "none";
  hidden_columns: string[];
  applied_count: number;
  open_questions: number;
}

export interface Fact {
  id: string;
  value: number | null;
  display: string;
  format: ValueFormat;
  label: string;
}

export interface ChartSpec {
  type: "kpi" | "line" | "bar" | "grouped_bar" | "stacked_bar" | "table";
  title: string;
  x: string | null;
  y: string | null;
  series: string | null;
  x_label: string | null;
  y_label: string | null;
  y_format: ValueFormat;
  unit: string | null;
  data: Record<string, unknown>[];
  reference: Record<string, unknown> | null;
  highlight: string[];
  horizontal: boolean;
}

export type FindingKind =
  | "kpi" | "period_change" | "trend" | "seasonality" | "segment_gap" | "concentration" | "mix_shift"
  | "anomaly" | "risk_group" | "driver";

export interface Finding {
  id: string;
  kind: FindingKind;
  title: string;
  explanation: string;
  action: string;
  metric: string | null;
  dimension: string | null;
  segment: string | null;
  facts: Record<string, Fact>;
  impact: number;
  confidence: "high" | "medium";
  chart: ChartSpec | null;
  evidence: Record<string, unknown>;
}

export interface Driver {
  feature: string;
  label: string;
  importance: number;
  summary: string;
  high_group: string;
  high_value: number;
  low_group: string;
  low_value: number;
}

export interface BriefingSection {
  finding_id: string;
  headline: string;
  story: string;
  action: string;
}

export interface Analysis {
  title: string;
  domain: string;
  row_count: number;
  period: { column: string; start: string; end: string; grain: "day" | "week" | "month" } | null;
  findings: Finding[];
  drivers: {
    target: string;
    target_label: string;
    model_score: number;
    score_name: "roc_auc" | "r2";
    drivers: Driver[];
  } | null;
  dashboard: { kpis: ChartSpec[]; charts: ChartSpec[] };
  briefing: { headline: string; summary: string; sections: BriefingSection[]; generated_by: "ai" | "template" };
  timings: Record<string, number>;
  /** What the unanswered questions in "What we fixed" would change. Absent: none open, or an older report. */
  pending_fixes?: PendingFixes | null;
}

export interface PendingFix {
  fix_id: string;
  kind: string;
  question: string;
  /** "-24.7%" or "+1.2 pts"; null when it doesn't move the main number (a merge only regroups). */
  change: string | null;
  change_pct: number;
  rows_change: number;
}

export interface PendingFixes {
  metric: string;
  now: string | null;
  with_fixes: string | null;
  change: string | null;
  change_pct: number;
  rows_now: number;
  rows_with_fixes: number;
  /** Moves the main number enough (≥ 1%) to warn on the headline. */
  noticeable: boolean;
  fixes: PendingFix[];
}

export interface ResultTable {
  columns: { name: string; label: string; format: string; unit: string | null }[];
  rows: string[][];
}

export interface AskResult {
  question: string;
  answer: string;
  generated_by: "ai" | "template" | "declined" | "error";
  interpretation: string;
  sql: string;
  table: ResultTable | null;
  chart: ChartSpec | null;
  follow_ups: string[];
  seconds: number;
}

export interface Usage {
  model: string;
  calls: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  failures: number;
  avg_latency_ms: number;
}
