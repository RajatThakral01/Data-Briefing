"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Check, FileSpreadsheet, FileText, Loader2, Sparkles, Tags, Target, TrendingUp, Wand2, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ds";
import type { AnalysisStatus, Dataset } from "@/lib/api";
import { plural } from "@/lib/format";
import { cn } from "@/lib/utils";

type NodeState = "done" | "active" | "waiting";

interface FlowNode {
  name: string;
  label: string;
  icon: LucideIcon;
  /** What the step is doing, shown while it runs. */
  doing: string;
  /** Claude helps with this step. */
  ai?: boolean;
  done: boolean;
  detail: string | null;
}

const NODES: Record<string, Omit<FlowNode, "done" | "detail" | "label">> = {
  read: { name: "read", icon: FileSpreadsheet, doing: "Opening the file and counting rows" },
  profile: { name: "profile", icon: Tags, doing: "Naming each column and spotting private data", ai: true },
  cleaning: { name: "cleaning", icon: Wand2, doing: "Fixing spellings, dates, gaps and duplicates", ai: true },
  patterns: { name: "patterns", icon: TrendingUp, doing: "Checking trends, seasons, unusual months and big gaps" },
  drivers: { name: "drivers", icon: Target, doing: "Testing what moves your main number" },
  briefing: { name: "briefing", icon: FileText, doing: "Writing it up in plain language, every number checked", ai: true },
};

/** Live progress drawn as a workflow: each step is a node, and data flows along the line into the step that is running. */
export function ProgressView({ dataset, status, onRetry }: { dataset: Dataset | null; status: AnalysisStatus | null; onRetry: () => void }) {
  const nodes: FlowNode[] = [
    {
      ...NODES.read,
      label: "Read your file",
      done: Boolean(dataset),
      detail: dataset ? plural(dataset.rows, "row") : null,
    },
    ...(status?.steps.length ? status.steps : DEFAULT_STEPS).map((s) => ({
      ...(NODES[s.name] ?? { name: s.name, icon: Sparkles, doing: s.label }),
      label: SHORT_LABEL[s.name] ?? s.label,
      done: s.done,
      detail: s.detail ?? null,
    })),
  ];
  const failed = status?.state === "error";
  const currentIndex = nodes.findIndex((n) => !n.done);
  const current = currentIndex >= 0 ? nodes[currentIndex] : null;
  const stateOf = (i: number): NodeState => (nodes[i].done ? "done" : i === currentIndex && !failed ? "active" : "waiting");
  const finished = nodes.filter((n) => n.done).length;
  const elapsed = useElapsed(!failed && Boolean(current));

  return (
    <main id="main" className="mx-auto max-w-report px-6 pb-24 pt-14">
      <div className="mx-auto max-w-prose text-center">
        <p className="text-xs font-medium uppercase tracking-[0.08em] text-ink-3">{dataset?.filename ?? "Your file"}</p>
        <h1 className="mt-3 text-3xl font-semibold">{failed ? "We hit a problem" : "Working on your briefing"}</h1>
        <p className="mt-3 text-lg text-ink-2">
          {failed ? status?.error : "This usually takes 15 to 45 seconds. You can leave this page open; it updates by itself."}
        </p>
      </div>

      <section aria-label="Progress" className="relative mt-10 overflow-hidden rounded-card border border-line bg-card shadow-sm">
        {/* Run bar, as in a workflow editor */}
        <div className="flex items-center justify-between gap-4 border-b border-line px-5 py-3 text-sm">
          <span className="flex items-center gap-2 font-medium text-ink-1">
            <span
              aria-hidden
              className={cn("size-2 rounded-full", failed ? "bg-bad" : current ? "bg-accent motion-safe:animate-pulse" : "bg-good")}
            />
            {failed ? "Stopped" : current ? "Running" : "Finished"}
          </span>
          <span className="tabular text-ink-3">
            {finished} of {nodes.length} steps{elapsed > 0 ? ` · ${elapsed}s` : ""}
          </span>
        </div>

        <div className="flow-grid px-6 py-10 lg:px-8 lg:pb-10 lg:pt-14">
          <ol className="flex flex-col items-center lg:flex-row lg:items-start">
            {nodes.map((node, i) => (
              <li key={node.name} className="contents">
                {i > 0 && <Edge state={edgeState(stateOf(i - 1), stateOf(i))} />}
                <Node node={node} state={stateOf(i)} failed={failed && i === currentIndex} />
              </li>
            ))}
          </ol>
        </div>

        {/* What is happening now */}
        {!failed && (
          <div className="flex min-h-12 items-center gap-3 border-t border-line bg-page px-5 py-3 text-sm" aria-live="polite">
            {current ? (
              <>
                <Loader2 aria-hidden className="size-4 shrink-0 animate-spin text-accent" />
                <span className="text-ink-2">
                  <span className="font-medium text-ink-1">{current.label}:</span> {current.doing}
                  {current.ai && <span className="text-ink-3"> (with Claude)</span>}
                </span>
              </>
            ) : (
              <>
                <Check aria-hidden className="size-4 shrink-0 text-good" />
                <span className="text-ink-2">All done. Opening your briefing…</span>
              </>
            )}
          </div>
        )}
      </section>

      {failed && (
        <div className="mt-8 flex justify-center gap-2">
          <Button variant="primary" onClick={onRetry}>
            Try again
          </Button>
          <Link href="/" className="inline-flex h-10 items-center rounded-control px-4 text-sm font-medium text-ink-2 hover:bg-subtle">
            Use another file
          </Link>
        </div>
      )}
    </main>
  );
}

function Node({ node, state, failed }: { node: FlowNode; state: NodeState; failed: boolean }) {
  const Icon = node.icon;
  return (
    <div className="flex w-40 shrink-0 flex-col items-center text-center">
      <div className="relative">
        {state === "active" && <span aria-hidden className="node-pulse absolute inset-0 rounded-2xl motion-reduce:hidden" />}
        <div
          className={cn(
            "relative flex size-20 items-center justify-center rounded-2xl border-2 bg-card transition-colors duration-300",
            failed
              ? "border-bad text-bad"
              : state === "done"
                ? "border-good text-good"
                : state === "active"
                  ? "border-accent text-accent shadow-[0_6px_20px_-6px_rgba(43,95,217,0.45)]"
                  : "border-dashed border-line-strong text-ink-3",
          )}
        >
          <Icon aria-hidden className="size-8" strokeWidth={1.75} />
          {/* Ports, as on a workflow node */}
          <span aria-hidden className={cn("absolute -left-[5px] top-1/2 hidden size-2 -translate-y-1/2 rounded-full border-2 bg-card lg:block", portColor(state))} />
          <span aria-hidden className={cn("absolute -right-[5px] top-1/2 hidden size-2 -translate-y-1/2 rounded-full border-2 bg-card lg:block", portColor(state))} />
          {state === "done" && (
            <span className="absolute -right-2 -top-2 flex size-6 items-center justify-center rounded-full bg-good text-white ring-2 ring-card">
              <Check aria-hidden className="size-3.5" strokeWidth={3} />
            </span>
          )}
          {state === "active" && (
            <span className="absolute -right-2 -top-2 flex size-6 items-center justify-center rounded-full bg-accent text-white ring-2 ring-card">
              <Loader2 aria-hidden className="size-3.5 animate-spin" strokeWidth={3} />
            </span>
          )}
          {node.ai && (
            <span
              className={cn(
                "absolute -bottom-2 left-1/2 flex -translate-x-1/2 items-center gap-0.5 rounded-full px-1.5 py-px text-[10px] font-semibold uppercase tracking-wide ring-2 ring-card",
                state === "waiting" ? "bg-subtle text-ink-3" : "bg-accent-wash text-accent",
              )}
            >
              <Sparkles aria-hidden className="size-2.5" />
              AI
            </span>
          )}
        </div>
      </div>
      {/* Labels sit on a card-coloured chip so the dot grid doesn't run into the text. */}
      <p className="mt-4 text-sm leading-5">
        <span className={cn("rounded bg-card px-1.5 py-0.5 text-sm font-medium leading-5", state === "waiting" ? "text-ink-3" : "text-ink-1")}>
          {node.label}
          <span className="sr-only">{state === "done" ? " (done)" : state === "active" ? " (in progress)" : " (waiting)"}</span>
        </span>
      </p>
      <p className="mt-1.5 min-h-5 text-xs leading-5">
        {(state === "done" && node.detail) || state === "active" ? (
          <span className="tabular rounded bg-card px-1.5 py-0.5 text-xs text-ink-3">
            {state === "done" ? node.detail : "Working…"}
          </span>
        ) : null}
      </p>
    </div>
  );
}

type EdgeState = "done" | "flowing" | "waiting";

function edgeState(from: NodeState, to: NodeState): EdgeState {
  if (from === "done" && to === "done") return "done";
  if (from === "done" && to === "active") return "flowing";
  return "waiting";
}

/** The line between two nodes: horizontal from md up, vertical on small screens. */
function Edge({ state }: { state: EdgeState }) {
  return (
    <div aria-hidden className="relative h-10 w-0.5 shrink-0 lg:-mx-10 lg:mt-10 lg:h-0.5 lg:w-auto lg:min-w-16 lg:flex-1">
      <span
        className={cn(
          "absolute inset-0 rounded-full",
          state === "done" && "bg-good opacity-60",
          state === "waiting" && "flow-dashed",
          state === "flowing" && "flow-moving",
        )}
      />
      {state === "flowing" && (
        <>
          <span className="flow-packet motion-reduce:hidden" />
          <span className="flow-packet motion-reduce:hidden [animation-delay:0.7s]" />
        </>
      )}
    </div>
  );
}

function portColor(state: NodeState) {
  return state === "done" ? "border-good" : state === "active" ? "border-accent" : "border-line-strong";
}

function useElapsed(running: boolean) {
  const [start] = useState(() => Date.now());
  const [now, setNow] = useState(start);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [running]);
  return Math.floor((now - start) / 1000);
}

const SHORT_LABEL: Record<string, string> = {
  profile: "Understand columns",
  cleaning: "Clean the data",
  patterns: "Find patterns",
  drivers: "Find drivers",
  briefing: "Write the briefing",
};

const DEFAULT_STEPS = [
  { name: "profile", label: "Understanding your columns", done: false, detail: null },
  { name: "cleaning", label: "Cleaning your data", done: false, detail: null },
  { name: "patterns", label: "Looking for patterns", done: false, detail: null },
  { name: "drivers", label: "Finding what drives the results", done: false, detail: null },
  { name: "briefing", label: "Writing your briefing", done: false, detail: null },
];
