"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, Lock, XCircle } from "lucide-react";
import { SlideOver } from "@/components/ds";
import { api, type AuditCall, type Limits } from "@/lib/api";
import type { Usage } from "@/lib/types";
import type { FileSettings } from "./AppShell";

const STEP_LABEL: Record<string, string> = {
  column_intelligence: "Understanding columns",
  cleaning_merges: "Spotting duplicate names",
  briefing: "Writing the briefing",
  briefing_retry: "Writing the briefing (retry)",
  ask_sql: "Ask AI: writing the query",
  ask_sql_retry: "Ask AI: fixing the query",
  ask_answer: "Ask AI: writing the answer",
  ask_answer_retry: "Ask AI: rewriting the answer",
};

const ALLOWANCE: [keyof Limits["remaining"], string][] = [
  ["files", "New files"],
  ["analyses", "Report runs"],
  ["questions", "Questions"],
];

/** One Settings panel for the whole app: the AI and today's allowance always, the open file's AI use when there is one. */
export function SettingsPanel({ open, onClose, file }: { open: boolean; onClose: () => void; file: FileSettings | null }) {
  const [limits, setLimits] = useState<Limits | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [calls, setCalls] = useState<AuditCall[] | null>(null);
  const [failuresOnly, setFailuresOnly] = useState(false);

  useEffect(() => {
    if (!open) return;
    api.limits().then(setLimits).catch(() => setLimits(null));
  }, [open]);
  useEffect(() => {
    if (!open || !file) return;
    file.usage().then(setUsage).catch(() => setUsage(null));
  }, [open, file]);
  useEffect(() => {
    if (!open || !file) return;
    file.audit(failuresOnly).then(setCalls).catch(() => setCalls([]));
  }, [open, failuresOnly, file]);

  return (
    <SlideOver
      open={open}
      onClose={onClose}
      title="Settings"
      description={file ? "The AI, privacy and limits, and the AI's work on this file." : "The AI, privacy and limits."}
    >
      <section aria-labelledby="ai-h">
        <h3 id="ai-h" className="text-sm font-semibold">
          AI
        </h3>
        {limits ? (
          <dl className="mt-3 grid grid-cols-[1fr_auto] gap-y-2 text-sm">
            <dt className="text-ink-2">Model</dt>
            <dd className="font-medium">{limits.model}</dd>
            <dt className="text-ink-2">Status</dt>
            <dd className={limits.ai_available ? "font-medium text-good" : "font-medium text-warn"}>
              {limits.ai_available ? "On" : "Resting until tomorrow"}
            </dd>
          </dl>
        ) : (
          <p className="mt-2 text-sm text-ink-3">Loading…</p>
        )}
        {limits && !limits.ai_available && (
          <p className="mt-2 text-sm text-ink-2">
            This demo has a daily AI allowance. You still get every number, chart and check, with a simpler written briefing.
          </p>
        )}
      </section>

      {limits && (
        <section aria-labelledby="allowance-h" className="mt-8">
          <h3 id="allowance-h" className="text-sm font-semibold">
            Your allowance today
          </h3>
          <dl className="mt-3 grid grid-cols-[1fr_auto] gap-y-2 text-sm">
            {ALLOWANCE.map(([kind, label]) => (
              <div key={kind} className="contents">
                <dt className="text-ink-2">{label}</dt>
                <dd className="tabular font-medium">
                  {limits.per_day[kind] === null ? "No limit" : `${limits.remaining[kind]} of ${limits.per_day[kind]} left`}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      )}

      {file && (
        <>
          <section aria-labelledby="usage-h" className="mt-8">
            <h3 id="usage-h" className="text-sm font-semibold">
              AI usage for this file
            </h3>
            {usage ? (
              <dl className="mt-3 grid grid-cols-[1fr_auto] gap-y-2 text-sm">
                <dt className="text-ink-2">AI calls</dt>
                <dd className="tabular font-medium">{usage.calls}</dd>
                <dt className="text-ink-2">Tokens in / out</dt>
                <dd className="tabular font-medium">
                  {usage.input_tokens.toLocaleString("en-US")} / {usage.output_tokens.toLocaleString("en-US")}
                </dd>
                <dt className="text-ink-2">Cost</dt>
                <dd className="tabular font-medium">${usage.cost_usd.toFixed(4)}</dd>
                <dt className="text-ink-2">Failed calls</dt>
                <dd className="tabular font-medium">{usage.failures}</dd>
                <dt className="text-ink-2">Average wait</dt>
                <dd className="tabular font-medium">{(usage.avg_latency_ms / 1000).toFixed(1)} s</dd>
              </dl>
            ) : (
              <p className="mt-2 text-sm text-ink-3">Loading…</p>
            )}
          </section>

          <section aria-labelledby="audit-h" className="mt-8">
            <div className="flex items-center justify-between gap-2">
              <h3 id="audit-h" className="text-sm font-semibold">
                Audit log
              </h3>
              <label className="inline-flex items-center gap-2 text-sm text-ink-2">
                <input type="checkbox" className="size-4 accent-[var(--accent)]" checked={failuresOnly} onChange={(e) => setFailuresOnly(e.target.checked)} />
                Failures only
              </label>
            </div>
            <p className="mt-1 text-xs text-ink-3">Every call to the AI for this file: when, what for, and how it went.</p>
            <ul className="mt-3 divide-y divide-line rounded-control border border-line text-sm">
              {calls?.length === 0 && <li className="px-3 py-3 text-ink-3">{failuresOnly ? "No failed calls." : "No AI calls yet."}</li>}
              {calls?.map((c) => (
                <li key={c.id} className="flex items-start gap-2.5 px-3 py-2.5">
                  {c.success ? (
                    <CheckCircle2 aria-label="Succeeded" className="mt-0.5 size-4 shrink-0 text-good" />
                  ) : (
                    <XCircle aria-label="Failed" className="mt-0.5 size-4 shrink-0 text-bad" />
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="font-medium text-ink-1">{STEP_LABEL[c.step] ?? c.step}</p>
                    <p className="text-xs text-ink-3">
                      {new Date(c.ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })} ·{" "}
                      {(c.latency_ms / 1000).toFixed(1)} s · {(c.input_tokens + c.output_tokens).toLocaleString("en-US")} tokens · ${c.cost_usd.toFixed(4)}
                    </p>
                    {c.error && <p className="mt-1 text-xs text-bad">{c.error}</p>}
                  </div>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}

      <section aria-labelledby="privacy-h" className="mt-8">
        <h3 id="privacy-h" className="text-sm font-semibold">
          Privacy
        </h3>
        <ul className="mt-3 space-y-2 text-sm text-ink-2">
          <li className="flex gap-2">
            <Lock aria-hidden className="mt-0.5 size-4 shrink-0 text-ink-3" />
            Sample values from personal columns are masked before anything is sent to the AI (a***@gmail.com).
          </li>
          <li className="flex gap-2">
            <Lock aria-hidden className="mt-0.5 size-4 shrink-0 text-ink-3" />
            In Ask AI, names, emails and IDs are replaced with labels like “Customer 0042”, and private numbers are only shown as averages or totals over
            at least 10 rows.
          </li>
        </ul>
        {file && file.privateColumns.length > 0 && (
          <p className="mt-3 text-sm">
            <span className="text-ink-2">Private columns in this file: </span>
            <span className="font-medium">{file.privateColumns.join(", ")}</span>
          </p>
        )}
      </section>

      <section aria-labelledby="limits-h" className="mt-8">
        <h3 id="limits-h" className="text-sm font-semibold">
          Limits
        </h3>
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-ink-2">
          <li>Files up to 20 MB. In Excel files, the sheet with the most data is used.</li>
          <li>Questions up to 500 characters; each answer looks at up to 200 result rows.</li>
          <li>Files and their analysis are deleted {file?.expiresInHours ?? 24} hours after upload.</li>
        </ul>
      </section>
    </SlideOver>
  );
}
