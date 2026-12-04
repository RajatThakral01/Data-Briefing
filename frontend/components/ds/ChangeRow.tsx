import { ArrowRight, Check, CircleHelp } from "lucide-react";
import type { Fix } from "@/lib/types";
import { cn } from "@/lib/utils";

/** One cleaning change: what was done (or is suggested), how many rows, an example, and a switch to undo. */
export function ChangeRow({
  fix,
  onToggle,
  pending = false,
  className,
}: {
  fix: Fix;
  onToggle?: (applied: boolean) => void;
  pending?: boolean;
  className?: string;
}) {
  const asking = fix.safety === "proposed" && !fix.applied;
  const example = fix.examples[0];
  const before = example?.before;
  const after = example?.after;
  return (
    <div className={cn("flex items-start gap-4 py-4", className)}>
      <span
        aria-hidden
        className={cn(
          "mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full",
          fix.applied ? "bg-good-wash text-good" : asking ? "bg-warn-wash text-warn" : "bg-subtle text-ink-3",
        )}
      >
        {asking ? <CircleHelp className="size-4" /> : <Check className="size-4" />}
      </span>
      <div className="min-w-0 flex-1">
        <p className="font-medium text-ink-1">{asking ? fix.question : fix.done_text}</p>
        <p className="mt-0.5 text-sm text-ink-2">{fix.detail}</p>
        {before !== undefined && after !== undefined && (
          <p className="mt-2 inline-flex max-w-full flex-wrap items-center gap-2 break-all rounded-control bg-subtle px-2.5 py-1 font-mono text-xs text-ink-2">
            <span className="line-through decoration-ink-3/60">{before || "(empty)"}</span>
            <ArrowRight aria-hidden className="size-3.5 text-ink-3" />
            <span className="text-ink-1">{after || "(empty)"}</span>
          </p>
        )}
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1">
        <span className="tabular text-sm text-ink-3">{fix.affected.toLocaleString("en-US")} rows</span>
        {onToggle && (
          <label className="inline-flex cursor-pointer items-center gap-2 text-sm text-ink-2">
            <span>{fix.applied ? "Applied" : "Off"}</span>
            <input
              type="checkbox"
              role="switch"
              checked={fix.applied}
              disabled={pending}
              onChange={(e) => onToggle(e.target.checked)}
              className="peer sr-only"
            />
            <span
              aria-hidden
              className={cn(
                "relative h-5 w-9 rounded-full transition-colors peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-accent",
                fix.applied ? "bg-accent" : "bg-line-strong",
              )}
            >
              <span className={cn("absolute top-0.5 size-4 rounded-full bg-white shadow transition-transform", fix.applied ? "translate-x-[18px]" : "translate-x-0.5")} />
            </span>
          </label>
        )}
      </div>
    </div>
  );
}
