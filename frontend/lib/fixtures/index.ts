// Real API responses for the retail sample, saved by backend/scripts/export_fixtures.py.
// Used by the style guide and mock report only; the app itself calls the API.
import raw from "./retail_sales.json";
import type { Analysis, AskResult, Cleaning, DatasetProfile, Usage } from "../types";

export interface Fixture {
  dataset: { session_id: string; filename: string; rows: number; columns: number } & Record<string, unknown>;
  profile: DatasetProfile;
  cleaning: Cleaning;
  analysis: Analysis;
  suggestions: string[];
  answers: AskResult[];
  usage: Usage;
}

export const retail = raw as unknown as Fixture;
