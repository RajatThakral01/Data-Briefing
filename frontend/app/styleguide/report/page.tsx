"use client";

import { useMemo } from "react";
import type { ReportActions } from "@/components/report/actions";
import { ReportView } from "@/components/report/ReportView";
import { retail } from "@/lib/fixtures";
import type { AskResult } from "@/lib/types";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** The real report component, fed with saved API output and demo actions (no server needed). */
export default function MockReport() {
  const actions = useMemo<ReportActions>(() => {
    let asked = 0;
    return {
      ask: async (question) => {
        await wait(900);
        const saved = retail.answers.find((r) => r.question === question) ?? retail.answers[asked++ % retail.answers.length];
        return { ...saved, question } as AskResult;
      },
      conversation: async () => [],
      clearConversation: async () => undefined,
      suggestions: async () => retail.suggestions,
      decideFix: async (fixId, applied) => {
        await wait(200);
        return { ...retail.cleaning, fixes: retail.cleaning.fixes.map((f) => (f.id === fixId ? { ...f, applied } : f)) };
      },
      editColumn: async (name, changes) => ({
        ...retail.profile,
        columns: retail.profile.columns.map((c) => (c.name === name ? { ...c, ...changes, user_edited: Object.keys(changes) } : c)),
      }),
      rebuildCleaning: async () => retail.cleaning,
      update: async () => window.alert("In the real app this re-runs the analysis."),
      filterOptions: async () => ({ columns: [], time: null }),
      dashboard: async () => ({ rows: 0, total_rows: 0, kpis: [], charts: [], message: null }),
      usage: async () => retail.usage,
      audit: async () => [],
      exportUrl: () => null,
    };
  }, []);

  const data = useMemo(
    () => ({
      dataset: { ...retail.dataset, source: "sample", expires_in_hours: 24 } as never,
      profile: retail.profile,
      cleaning: retail.cleaning,
      analysis: retail.analysis,
    }),
    [],
  );
  return <ReportView data={data} actions={actions} />;
}
