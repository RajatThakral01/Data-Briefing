import type { AuditCall, Dataset, FilteredDashboard, FilterOptions } from "@/lib/api";
import type { Analysis, AskResult, Cleaning, ColumnProfile, DatasetProfile, Usage } from "@/lib/types";

export interface ReportData {
  dataset: Dataset;
  profile: DatasetProfile;
  cleaning: Cleaning;
  analysis: Analysis;
}

/** What the report can do. The live page calls the API; the style-guide mock replays saved answers. */
export interface ReportActions {
  ask: (question: string) => Promise<AskResult>;
  conversation: () => Promise<AskResult[]>;
  clearConversation: () => Promise<void>;
  suggestions: () => Promise<string[]>;
  decideFix: (fixId: string, applied: boolean) => Promise<Cleaning>;
  /** Save a column correction. The cleaning plan depends on the profile, so rebuild it afterwards. */
  editColumn: (name: string, changes: Partial<ColumnProfile>) => Promise<DatasetProfile>;
  rebuildCleaning: () => Promise<Cleaning>;
  /** Re-run the analysis with the user's changes. Rejects (and keeps the report up) if it can't start. */
  update: () => Promise<void>;
  filterOptions: () => Promise<FilterOptions>;
  dashboard: (body: { filters: Record<string, string[]>; start?: string; end?: string }) => Promise<FilteredDashboard>;
  usage: () => Promise<Usage>;
  audit: (failuresOnly: boolean) => Promise<AuditCall[]>;
  exportUrl: (file: "cleaned.csv" | "changes.txt") => string | null;
}
