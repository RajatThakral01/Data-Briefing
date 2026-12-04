import { Lightbulb } from "lucide-react";
import type { BriefingSection, Finding, FindingKind } from "@/lib/types";
import { cn } from "@/lib/utils";
import { ChartFrame } from "./ChartFrame";
import { HowWeGotThis } from "./HowWeGotThis";
import { Pill } from "./Pill";

const KIND_LABEL: Record<FindingKind, string> = {
  kpi: "Headline numbers",
  period_change: "Recent change",
  trend: "Trend",
  seasonality: "Seasonal pattern",
  segment_gap: "Gap between groups",
  concentration: "Concentration",
  mix_shift: "Shifting mix",
  anomaly: "Unusual result",
  risk_group: "Group at risk",
  driver: "What drives it",
};

const METHOD: Record<FindingKind, string> = {
  kpi: "Totals and rates over the whole file, compared with the same period a year earlier where there is one.",
  period_change: "The latest full period compared with the one a year before (or the previous one).",
  trend: "A straight-line fit over the full periods; reported only when the direction is steady.",
  seasonality: "The same month stood well above the typical month in at least two different years.",
  segment_gap: "Each group compared with the rest; reported only when the gap is statistically clear and the group has at least 10 rows.",
  concentration: "How much of the total comes from the top few groups.",
  mix_shift: "Each group's share in the first half of the period compared with the second half.",
  anomaly: "A month far outside its neighbours, after allowing for the usual ups and downs.",
  risk_group: "A combination of two groups that stands out from the rest, tested for chance.",
  driver: "A model trained on 70% of the rows and checked on the other 30%; only factors that clearly help are listed.",
};

/** One finding: kind, takeaway, the story, what to do, its chart and the evidence behind it. */
export function FindingCard({
  finding,
  section,
  index,
  className,
}: {
  finding: Finding;
  section?: BriefingSection;
  index?: number;
  className?: string;
}) {
  const facts = Object.values(finding.facts).filter((f) => f.label);
  const headline = section?.headline ?? finding.title;
  const story = section?.story ?? finding.explanation;
  const action = section?.action ?? finding.action;
  return (
    <article className={cn("rounded-card border border-line bg-card", className)} aria-labelledby={`${finding.id}-h`}>
      <div className="p-6">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          {index !== undefined && <span className="tabular text-sm font-semibold text-ink-3">{String(index).padStart(2, "0")}</span>}
          <Pill tone="accent">{KIND_LABEL[finding.kind]}</Pill>
          {finding.confidence === "medium" && <Pill tone="warn">Worth checking</Pill>}
        </div>
        <h3 id={`${finding.id}-h`} className="text-xl font-semibold leading-snug text-ink-1">
          {headline}
        </h3>
        {story && <p className="mt-2 max-w-prose text-ink-2">{story}</p>}
        {action && (
          <p className="mt-4 flex max-w-prose gap-2 rounded-control bg-accent-wash/60 px-3 py-2.5 text-ink-1">
            <Lightbulb aria-hidden className="mt-1 size-4 shrink-0 text-accent" />
            <span>
              <span className="font-medium">What to do: </span>
              {action}
            </span>
          </p>
        )}
      </div>
      {finding.chart && (
        <div className="border-t border-line px-6 pb-2 pt-5">
          <ChartFrame bare spec={finding.chart} height={240} />
        </div>
      )}
      <div className="border-t border-line px-6 py-3">
        <HowWeGotThis>
          <p>{METHOD[finding.kind]}</p>
          {facts.length > 0 && (
            <dl className="mt-3 grid grid-cols-[1fr_auto] gap-x-6 gap-y-1.5">
              {facts.map((f) => (
                <div key={f.id} className="contents">
                  <dt className="text-ink-2">{f.label}</dt>
                  <dd className="tabular text-right font-medium text-ink-1">{f.display}</dd>
                </div>
              ))}
            </dl>
          )}
          <p className="mt-3 text-xs text-ink-3">
            Every number above was calculated from your file by code; the wording was {section ? "written by AI and checked against these numbers" : "written by code"}.
          </p>
        </HowWeGotThis>
      </div>
    </article>
  );
}
