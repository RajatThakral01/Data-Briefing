import { MessageSquareText, Sparkles } from "lucide-react";
import { Delta, type DeltaValue } from "@/components/ds/Delta";
import { retail } from "@/lib/fixtures";

// A server component: it reads the saved real result for the retail sample when the page is built, so the
// 100 KB fixture never reaches the browser, and every number shown is one the app really produced.

interface Kpi {
  title: string;
  display: string;
  delta: DeltaValue;
  points: number[];
}

const kpis: Kpi[] = retail.analysis.dashboard.kpis.slice(0, 3).map((k) => {
  const ref = k.reference as { display: string; delta: DeltaValue };
  return { title: k.title, display: ref.display, delta: ref.delta, points: k.data.map((d) => Number(d.value)) };
});
const answer = retail.answers[0];

/** A tiny line of the monthly values; shape only, so no axis. */
function Sparkline({ points }: { points: number[] }) {
  const w = 120;
  const h = 28;
  const min = Math.min(...points);
  const span = Math.max(...points) - min || 1;
  const xy = points.map((p, i) => [(i / (points.length - 1)) * w, h - 2 - ((p - min) / span) * (h - 4)] as const);
  const line = xy.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
  const [lx, ly] = xy[xy.length - 1];
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="mt-2 h-7 w-full" preserveAspectRatio="none" aria-hidden>
      <path d={`${line} L${w} ${h} L0 ${h} Z`} fill="var(--accent)" opacity="0.08" />
      <path d={line} fill="none" stroke="var(--accent)" strokeWidth="1.5" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
      <circle cx={lx} cy={ly} r="2.5" fill="var(--accent)" />
    </svg>
  );
}

/** What a finished briefing looks like, from the "Online store sales" sample. */
export function BriefingPreview() {
  return (
    <div className="relative">
      <div className="rounded-card border border-line bg-card p-5 text-left shadow-panel">
        <div className="flex items-center justify-between gap-3 text-xs text-ink-3">
          <span className="font-medium uppercase tracking-[0.08em]">Example briefing</span>
          <span>{retail.dataset.filename}</span>
        </div>
        <p className="mt-3 text-lg font-semibold leading-snug text-ink-1">{retail.analysis.briefing.headline}</p>

        <div className="mt-4 grid grid-cols-3 gap-2">
          {kpis.map((k) => (
            <div key={k.title} className="min-w-0 rounded-control bg-page px-2.5 py-2.5 sm:px-3">
              <p className="truncate text-xs text-ink-2">{k.title}</p>
              <p className="tabular mt-0.5 whitespace-nowrap text-base font-semibold text-ink-1 sm:text-lg">{k.display}</p>
              <Delta delta={k.delta} className="text-xs [&_svg]:size-3.5" />
              <Sparkline points={k.points} />
            </div>
          ))}
        </div>

        <div className="mt-4 rounded-control border border-line p-3">
          <p className="flex items-center gap-2 text-sm font-medium text-ink-1">
            <MessageSquareText aria-hidden className="size-4 shrink-0 text-accent" />
            {answer.question}
          </p>
          <p className="mt-1.5 text-sm text-ink-2">{answer.answer.split(". ")[0]}.</p>
        </div>
      </div>
      <span className="absolute -top-3 right-3 sm:-right-2 inline-flex items-center gap-1 rounded-full bg-accent px-2.5 py-1 text-xs font-medium text-white shadow-panel">
        <Sparkles aria-hidden className="size-3.5" />
        Ready in under a minute
      </span>
    </div>
  );
}
