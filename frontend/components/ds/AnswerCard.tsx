"use client";

import { CircleSlash, Pin, TriangleAlert } from "lucide-react";
import type { AskResult } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Button } from "./Button";
import { ChartFrame } from "./ChartFrame";
import { DataTable } from "./DataTable";
import { HowWeGotThis } from "./HowWeGotThis";
import { Skeleton } from "./Skeleton";

const NUMERIC = new Set(["money", "percent", "rate", "count", "number"]);

/** One Ask AI turn: the question, the answer, its table or chart, follow-ups and the query behind it. */
export function AnswerCard({
  result,
  onFollowUp,
  onPin,
  className,
}: {
  result: AskResult;
  onFollowUp?: (q: string) => void;
  onPin?: () => void;
  className?: string;
}) {
  const declined = result.generated_by === "declined";
  const failed = result.generated_by === "error";
  const table = result.table;
  const showTable = table && table.rows.length > 1 && !result.chart;
  return (
    <article className={cn("rounded-card border border-line bg-card", className)}>
      <div className="p-6">
        <p className="text-sm font-medium text-ink-3">{result.question}</p>
        <div className={cn("mt-2 flex gap-2.5", (declined || failed) && "rounded-control p-3", declined && "bg-subtle", failed && "bg-bad-wash")}>
          {declined && <CircleSlash aria-hidden className="mt-1 size-4 shrink-0 text-ink-3" />}
          {failed && <TriangleAlert aria-hidden className="mt-1 size-4 shrink-0 text-bad" />}
          <p className="text-lg leading-relaxed text-ink-1">{result.answer}</p>
        </div>
        {result.chart && <ChartFrame bare className="mt-5" spec={result.chart} height={240} />}
        {showTable && (
          <DataTable
            className="mt-5"
            caption={result.interpretation}
            columns={table.columns.map((c) => ({ key: c.name, label: c.label, numeric: NUMERIC.has(c.format) }))}
            rows={table.rows}
            maxRows={10}
          />
        )}
        {result.follow_ups.length > 0 && onFollowUp && (
          <div className="mt-5 flex flex-wrap gap-2">
            {result.follow_ups.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => onFollowUp(q)}
                className="rounded-full border border-line px-3 py-1.5 text-sm text-ink-2 transition-colors hover:border-accent hover:text-accent"
              >
                {q}
              </button>
            ))}
          </div>
        )}
      </div>
      {result.sql && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-6 py-3">
          <HowWeGotThis label="Show the query">
            {result.interpretation && <p className="mb-2">{result.interpretation}.</p>}
            <pre className="overflow-x-auto whitespace-pre-wrap break-words rounded-control bg-card p-3 font-mono text-xs text-ink-1">{result.sql}</pre>
            <p className="mt-2 text-xs text-ink-3">
              Ran on your cleaned data in a locked-down sandbox · {result.seconds.toFixed(1)} s ·{" "}
              {result.generated_by === "ai" ? "numbers in the answer checked against the result" : "answer written by code"}
            </p>
          </HowWeGotThis>
          {onPin && (
            <Button variant="ghost" size="sm" onClick={onPin}>
              <Pin aria-hidden className="size-4" /> Pin to dashboard
            </Button>
          )}
        </div>
      )}
    </article>
  );
}

export function AnswerSkeleton({ question }: { question: string }) {
  return (
    <div className="rounded-card border border-line bg-card p-6" aria-live="polite" aria-busy>
      <p className="text-sm font-medium text-ink-3">{question}</p>
      <p className="sr-only">Working out the answer…</p>
      <Skeleton className="mt-3 h-5 w-4/5" />
      <Skeleton className="mt-2 h-5 w-3/5" />
      <Skeleton className="mt-5 h-40 w-full" />
    </div>
  );
}
