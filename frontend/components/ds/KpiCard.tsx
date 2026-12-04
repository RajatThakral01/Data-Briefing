import type { ChartSpec } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Sparkline } from "./Chart";
import { Delta, type DeltaValue } from "./Delta";

const shortMonth = (text: string) =>
  text.replace(/\b(January|February|March|April|June|July|August|September|October|November|December)\b/g, (m) => m.slice(0, 3));

interface KpiReference {
  display?: string;
  delta?: (DeltaValue & { latest: string; compared_with: string }) | null;
}

/** Label, big number, change vs a named period (arrow + sign + colour), and a sparkline. */
export function KpiCard({
  spec,
  main = false,
  note = "Whole file",
  className,
}: {
  spec: ChartSpec;
  main?: boolean;
  note?: string;
  className?: string;
}) {
  const ref = (spec.reference ?? {}) as KpiReference;
  const values = spec.data.map((d) => (typeof d.value === "number" ? d.value : null));
  return (
    <div className={cn("flex flex-col justify-between gap-4 rounded-card border border-line bg-card p-5", main && "shadow-[inset_0_3px_0_var(--accent)]", className)}>
      <p className="text-sm font-medium text-ink-2">{spec.title}</p>
      <p className="text-kpi font-semibold text-ink-1">{ref.display ?? "–"}</p>
      <div className="flex items-end justify-between gap-3">
        {ref.delta ? (
          <div className="min-w-0">
            <Delta delta={ref.delta} />
            <p className="mt-0.5 text-xs text-ink-3">
              {shortMonth(ref.delta.latest)} vs {shortMonth(ref.delta.compared_with)}
            </p>
          </div>
        ) : (
          <p className="text-xs text-ink-3">{note}</p>
        )}
        <Sparkline values={values} />
      </div>
    </div>
  );
}
