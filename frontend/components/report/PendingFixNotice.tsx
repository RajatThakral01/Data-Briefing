import { AlertTriangle, Info } from "lucide-react";
import { plural } from "@/lib/format";
import type { Fix, PendingFixes } from "@/lib/types";

/** "Revenue" -> "revenue", but "MRR" stays "MRR". */
function phrase(metric: string): string {
  return metric.slice(0, 2) === metric.slice(0, 2).toUpperCase() ? metric : metric[0].toLowerCase() + metric.slice(1);
}

/**
 * Above the KPI cards: what the unanswered questions in "What we fixed" would change. The figures were
 * measured by the backend when the report was built; the list follows the live toggles, so a fix the
 * reader turns on disappears (the report is then marked out of date until it is updated).
 */
export function PendingFixNotice({ pending, fixes }: { pending: PendingFixes | null | undefined; fixes: Fix[] }) {
  if (!pending) return null;
  const stillOpen = new Set(fixes.filter((f) => f.safety === "proposed" && !f.applied).map((f) => f.id));
  const open = pending.fixes.filter((f) => stillOpen.has(f.fix_id));
  if (open.length === 0) return null;
  const unchanged = open.length === pending.fixes.length; // the measured total still applies
  const moving = open.filter((f) => f.change).sort((a, b) => b.change_pct - a.change_pct);
  const regrouping = open.length - moving.length;
  const metric = phrase(pending.metric);

  if (!pending.noticeable || moving.length === 0) {
    return (
      <p className="mt-6 flex max-w-prose items-start gap-2 text-sm text-ink-3" role="note">
        <Info aria-hidden className="mt-0.5 size-4 shrink-0" />
        <span>
          {plural(open.length, "question")} in What we fixed {open.length === 1 ? "is" : "are"} still open. They don’t change{" "}
          {metric}, but may group some values differently.{" "}
          <a href="#fixes" className="font-medium text-accent hover:underline">
            Review them
          </a>
        </span>
      </p>
    );
  }

  return (
    <div className="mt-6 max-w-3xl rounded-card border border-warn/30 bg-warn-wash p-4 text-sm text-ink-1 sm:p-5" role="status">
      <p className="flex items-start gap-2 font-semibold text-warn">
        <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0" />
        Answer {plural(open.length, "question")} in What we fixed before relying on these numbers
      </p>
      {unchanged && pending.now && pending.with_fixes && (
        <p className="mt-2 text-ink-2">
          With the suggested fixes, {metric} would be <b className="font-semibold text-ink-1">{pending.with_fixes}</b> instead of{" "}
          <b className="font-semibold text-ink-1">{pending.now}</b>
          {pending.change && ` (${pending.change})`}
          {pending.rows_with_fixes !== pending.rows_now &&
            `, from ${plural(pending.rows_with_fixes, "row")} instead of ${pending.rows_now.toLocaleString("en-US")}`}
          . This briefing doesn’t include them yet.
        </p>
      )}
      <ul className="mt-3 space-y-1.5 text-ink-2">
        {moving.map((f) => (
          <li key={f.fix_id} className="flex items-start gap-2">
            <span aria-hidden className="mt-[0.45rem] size-1.5 shrink-0 rounded-full bg-warn" />
            <span>
              {f.question} <span className="tabular whitespace-nowrap font-medium text-ink-1">{pending.metric} {f.change}</span>
            </span>
          </li>
        ))}
        {regrouping > 0 && (
          <li className="pl-3.5 text-ink-3">
            and {plural(regrouping, "more question")} that only {regrouping === 1 ? "groups" : "group"} values differently
          </li>
        )}
      </ul>
      <a
        href="#fixes"
        className="mt-4 inline-flex h-8 items-center rounded-control border border-line-strong bg-card px-3 text-sm font-medium text-ink-1 hover:bg-subtle print:hidden"
      >
        Review the fixes
      </a>
    </div>
  );
}
