"use client";

import { useState, type ReactNode } from "react";
import { Download, Settings } from "lucide-react";
import {
  AnswerCard,
  AnswerSkeleton,
  AskBar,
  Button,
  ChangeRow,
  ChartFrame,
  ColumnCard,
  Delta,
  FindingCard,
  KpiCard,
  Pill,
  SectionHeader,
  SlideOver,
} from "@/components/ds";
import { SERIES, OTHER } from "@/lib/chartTheme";
import { retail } from "@/lib/fixtures";
import type { AskResult } from "@/lib/types";

const SWATCHES: [string, string, string][] = [
  ["page", "#f7f5f0", "Page background"],
  ["card", "#ffffff", "Cards and charts"],
  ["subtle", "#efece5", "Quiet fills"],
  ["ink-1", "#1a1a1a", "Text"],
  ["ink-2", "#5c5a55", "Secondary text"],
  ["ink-3", "#6f6c64", "Muted text (AA)"],
  ["line", "#e6e2d9", "Hairlines"],
  ["accent", "#2b5fd9", "Actions, main metric"],
  ["good", "#1d7a3a", "Good change"],
  ["bad", "#b42318", "Bad change"],
  ["warn", "#8a5a00", "Privacy, check this"],
];

const TYPE: [string, string, string][] = [
  ["text-kpi font-semibold", "44 / semibold", "₹3.83 Cr"],
  ["text-3xl font-semibold", "36 / semibold", "Your sales briefing"],
  ["text-2xl font-semibold", "28 / semibold", "What changed"],
  ["text-xl font-semibold", "22 / semibold", "Electronics drive two thirds of revenue"],
  ["text-lg", "18 / regular", "Answers and lead paragraphs."],
  ["text-base", "16 / regular", "Body text. Short sentences, numbers with units, no jargon."],
  ["text-sm", "14 / regular", "Labels, table cells, secondary notes."],
  ["text-xs", "12 / regular", "Axis labels and fine print."],
];

function Block({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section className="border-t border-line py-14">
      <SectionHeader title={title} description={note} />
      {children}
    </section>
  );
}

export default function StyleGuide() {
  const a = retail.analysis;
  const [panel, setPanel] = useState(false);
  const [fixes, setFixes] = useState(retail.cleaning.fixes.slice(0, 4));
  const [asked, setAsked] = useState<string | null>(null);
  const findings = a.findings.filter((f) => f.kind !== "kpi");
  const sections = new Map(a.briefing.sections.map((s) => [s.finding_id, s]));
  const columns = retail.profile.columns;
  const pick = (pred: (c: (typeof columns)[number]) => boolean) => columns.find(pred) ?? columns[0];
  const declined: AskResult = {
    question: "What will revenue be next quarter?",
    answer: "This file records past orders only, so it can't forecast next quarter. It can show how revenue has moved month by month so far.",
    generated_by: "declined",
    interpretation: "",
    sql: "",
    table: null,
    chart: null,
    follow_ups: [],
    seconds: 1.8,
  };

  return (
    <main className="mx-auto max-w-report px-6 pb-24 pt-16 md:px-10">
      <header className="max-w-prose pb-12">
        <p className="text-xs font-medium uppercase tracking-[0.08em] text-ink-3">Design system · v2</p>
        <h1 className="mt-2 text-3xl font-semibold">Style guide</h1>
        <p className="mt-3 text-lg text-ink-2">
          Clean, light and editorial: a business briefing calm enough to read for ten minutes and trustworthy enough to forward to a boss. Everything below uses real
          output from the retail sample.
        </p>
      </header>

      <Block title="Colour" note="One accent for actions and the main number. Green and red only for good and bad change, always with an arrow or sign.">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {SWATCHES.map(([name, hex, use]) => (
            <div key={name} className="overflow-hidden rounded-card border border-line bg-card">
              <div className="h-16 border-b border-line" style={{ background: hex }} />
              <div className="p-3 text-sm">
                <p className="font-medium">{name}</p>
                <p className="font-mono text-xs text-ink-3">{hex}</p>
                <p className="mt-1 text-xs text-ink-2">{use}</p>
              </div>
            </div>
          ))}
        </div>
        <h3 className="mt-10 font-semibold">Chart series</h3>
        <p className="mt-1 max-w-prose text-sm text-ink-2">
          Always used in this order, never cycled. Checked for colour-blind separation on the white card (worst neighbouring pair ΔE 10.6). Grey is for “everything else”
          and for groups a chart isn’t pointing at.
        </p>
        <div className="mt-4 flex flex-wrap gap-2">
          {[...SERIES, OTHER].map((hex, i) => (
            <div key={hex} className="flex items-center gap-2 rounded-full border border-line bg-card py-1 pl-1 pr-3 text-xs">
              <span className="size-5 rounded-full" style={{ background: hex }} />
              <span className="font-mono text-ink-2">{i < SERIES.length ? `${i + 1} · ${hex}` : `other · ${hex}`}</span>
            </div>
          ))}
        </div>
      </Block>

      <Block title="Type" note="Geist throughout. Big numbers stay proportional; tables and axes use tabular figures so digits line up.">
        <div className="divide-y divide-line rounded-card border border-line bg-card">
          {TYPE.map(([cls, spec, sample]) => (
            <div key={spec} className="flex flex-wrap items-baseline gap-x-8 gap-y-1 px-5 py-4">
              <span className="w-32 shrink-0 font-mono text-xs text-ink-3">{spec}</span>
              <span className={cls}>{sample}</span>
            </div>
          ))}
        </div>
      </Block>

      <Block title="Spacing, radius and surfaces" note="A 4 px grid. Cards sit on hairlines, not shadows; only panels that float get a shadow.">
        <div className="flex flex-wrap items-end gap-4">
          {[4, 8, 12, 16, 24, 32, 48, 64, 96].map((s) => (
            <div key={s} className="text-center">
              <div className="bg-accent-wash" style={{ width: s, height: s }} />
              <p className="mt-1 font-mono text-xs text-ink-3">{s}</p>
            </div>
          ))}
        </div>
        <div className="mt-8 grid gap-4 sm:grid-cols-3">
          <div className="rounded-control border border-line bg-card p-4 text-sm">6 px · controls</div>
          <div className="rounded-card border border-line bg-card p-4 text-sm">10 px · cards</div>
          <div className="rounded-card bg-card p-4 text-sm shadow-panel">Panel shadow · slide-over only</div>
        </div>
      </Block>

      <Block title="Primitives">
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="primary">Analyse my file</Button>
          <Button>
            <Download className="size-4" aria-hidden /> Export
          </Button>
          <Button variant="ghost">
            <Settings className="size-4" aria-hidden /> Settings
          </Button>
          <Button variant="primary" disabled>
            Disabled
          </Button>
          <Button size="sm">Small</Button>
        </div>
        <div className="mt-6 flex flex-wrap items-center gap-2">
          <Pill>Grouping</Pill>
          <Pill tone="accent">Recent change</Pill>
          <Pill tone="good">Applied</Pill>
          <Pill tone="warn">Personal</Pill>
          <Pill tone="bad">Sensitive</Pill>
        </div>
        <div className="mt-6 flex flex-wrap items-center gap-6">
          <Delta delta={{ direction: "up", size: "12.4%", good: true }} suffix="vs Nov 2024" />
          <Delta delta={{ direction: "down", size: "3.1 pts", good: false }} suffix="vs Oct 2025" />
          <Delta delta={{ direction: "up", size: "1.2 pts", good: false }} suffix="returns: up is bad" />
          <Delta delta={{ direction: "flat", size: "", good: null }} />
        </div>
      </Block>

      <Block title="1 · KPI card" note="Label, the number, change against a named period, and the last 24 periods as a sparkline. The main number gets the accent rule.">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {a.dashboard.kpis.map((k, i) => (
            <KpiCard key={k.title} spec={k} main={i === 0} />
          ))}
        </div>
      </Block>

      <Block title="2 · Finding card" note="Kind, a takeaway headline, the story, what to do, the chart, and the evidence behind it.">
        <div className="grid gap-6 lg:grid-cols-2">
          {findings.slice(0, 2).map((f, i) => (
            <FindingCard key={f.id} finding={f} section={sections.get(f.id)} index={i + 1} />
          ))}
        </div>
      </Block>

      <Block title="3 · Column card" note="What a column means in plain words, how it’s used, and whether it’s private.">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <ColumnCard column={pick((c) => c.is_main_metric)} onEdit={() => undefined} />
          <ColumnCard column={pick((c) => c.role === "dimension")} onEdit={() => undefined} />
          <ColumnCard column={pick((c) => c.role === "time")} onEdit={() => undefined} />
          <ColumnCard column={pick((c) => c.sensitivity === "personal" || c.sensitivity === "highly_sensitive")} onEdit={() => undefined} />
        </div>
      </Block>

      <Block title="4 · Change-list row" note="Every cleaning change can be switched off; questions we weren’t sure about wait for a yes.">
        <div className="divide-y divide-line rounded-card border border-line bg-card px-5">
          {fixes.map((f) => (
            <ChangeRow key={f.id} fix={f} onToggle={(applied) => setFixes((all) => all.map((x) => (x.id === f.id ? { ...x, applied } : x)))} />
          ))}
        </div>
      </Block>

      <Block title="5 · Chart frame" note="A takeaway title, units in the subtitle, hover for exact values, a text summary for screen readers and a table toggle.">
        <div className="grid gap-6 lg:grid-cols-2">
          {a.dashboard.charts.slice(0, 4).map((c) => (
            <ChartFrame key={c.title} spec={c} />
          ))}
        </div>
      </Block>

      <Block title="6 · Ask AI bar and answer card" note="Starter questions as chips. Every number in an answer is taken from the query result and checked.">
        <AskBar suggestions={retail.suggestions} onAsk={(q) => setAsked(q)} busy={asked !== null} />
        {asked && (
          <button type="button" className="mt-2 text-sm text-accent" onClick={() => setAsked(null)}>
            Reset demo
          </button>
        )}
        <div className="mt-6 grid gap-6 lg:grid-cols-2">
          {asked ? <AnswerSkeleton question={asked} /> : null}
          {retail.answers.map((r) => (
            <AnswerCard key={r.question} result={r} onFollowUp={(q) => setAsked(q)} onPin={() => undefined} />
          ))}
          <AnswerCard result={declined} />
        </div>
      </Block>

      <Block title="7 · Slide-over panel" note="Settings and details open from the right. Focus stays inside; Escape closes it.">
        <Button onClick={() => setPanel(true)}>
          <Settings className="size-4" aria-hidden /> Open settings
        </Button>
        <SlideOver open={panel} onClose={() => setPanel(false)} title="Settings" description="Model, usage and privacy for this file.">
          <dl className="grid grid-cols-[1fr_auto] gap-y-3 text-sm">
            <dt className="text-ink-2">AI model</dt>
            <dd className="font-medium">{retail.usage.model}</dd>
            <dt className="text-ink-2">AI calls for this file</dt>
            <dd className="tabular font-medium">{retail.usage.calls}</dd>
            <dt className="text-ink-2">Cost</dt>
            <dd className="tabular font-medium">${retail.usage.cost_usd.toFixed(4)}</dd>
            <dt className="text-ink-2">Failures</dt>
            <dd className="tabular font-medium">{retail.usage.failures}</dd>
          </dl>
          <div className="mt-6 flex gap-2">
            <Button variant="primary" onClick={() => setPanel(false)}>
              Done
            </Button>
            <Button variant="ghost">View audit log</Button>
          </div>
        </SlideOver>
      </Block>

      <Block title="8 · “How we got this”" note="The same disclosure on every finding and answer: method, exact numbers and how sure we are. See the finding cards above.">
        <p className="text-sm text-ink-2">Used inside components 2 and 6.</p>
      </Block>
    </main>
  );
}
