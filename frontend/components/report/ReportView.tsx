"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronDown, FileSpreadsheet, Info, RefreshCw } from "lucide-react";
import { Button, ChangeRow, ColumnCard, DataTable, FindingCard, KpiCard, SectionHeader } from "@/components/ds";
import { HeaderSlot, useFileSettings, type FileSettings } from "@/components/shell/AppShell";
import { ApiError } from "@/lib/api";
import { formatPeriod, plural } from "@/lib/format";
import type { AskResult, ColumnProfile } from "@/lib/types";
import { cn } from "@/lib/utils";
import type { ReportActions, ReportData } from "./actions";
import { AskPanel } from "./AskPanel";
import { ColumnEditor } from "./ColumnEditor";
import { DashboardSection } from "./DashboardSection";
import { ExportMenu } from "./ExportMenu";
import { PendingFixNotice } from "./PendingFixNotice";

const NAV = [
  ["headline", "Headline"],
  ["columns", "Your data"],
  ["fixes", "What we fixed"],
  ["findings", "Key findings"],
  ["drivers", "What’s driving it"],
  ["actions", "What to do"],
  ["dashboard", "Dashboard"],
  ["profile", "Data profile"],
] as const;

function useActiveSection() {
  const [active, setActive] = useState<string>(NAV[0][0]);
  useEffect(() => {
    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible[0]) setActive(visible[0].target.id);
      },
      { rootMargin: "-120px 0px -60% 0px" },
    );
    NAV.forEach(([id]) => {
      const el = document.getElementById(id);
      if (el) observer.observe(el);
    });
    return () => observer.disconnect();
  }, []);
  return active;
}

/** Pinned answers saved in this browser. Anything unreadable (old format, edited by hand) is dropped. */
function readPins(key: string): AskResult[] {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(key) ?? "[]");
    if (!Array.isArray(raw)) return [];
    return raw.filter(
      (p): p is AskResult =>
        typeof p === "object" && p !== null && typeof p.question === "string" && Array.isArray(p.chart?.data) && typeof p.chart?.kind === "string",
    );
  } catch {
    return [];
  }
}

function usePins(key: string) {
  // The report only renders in the browser (after its data loads), so storage can be read up front.
  const [pins, setPins] = useState<AskResult[]>(() => readPins(key));
  const save = useCallback(
    (next: AskResult[]) => {
      setPins(next);
      try {
        localStorage.setItem(key, JSON.stringify(next));
      } catch {
        /* storage full or blocked: pins last for this visit only */
      }
    },
    [key],
  );
  return [pins, save] as const;
}

const section = "scroll-mt-32 border-t border-line pt-14 mt-16";

export function ReportView({ data, actions }: { data: ReportData; actions: ReportActions }) {
  const { analysis: a, dataset } = data;
  const [profile, setProfile] = useState(data.profile);
  const [cleaning, setCleaning] = useState(data.cleaning);
  const [changes, setChanges] = useState(0);
  const [busyFix, setBusyFix] = useState<string | null>(null);
  const [fixError, setFixError] = useState<string | null>(null);
  const [editing, setEditing] = useState<ColumnProfile | null>(null);
  const [showAllColumns, setShowAllColumns] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [updating, setUpdating] = useState(false);
  const [updateError, setUpdateError] = useState<string | null>(null);
  const [pins, setPins] = usePins(`pins:${dataset.session_id}`);
  const active = useActiveSection();

  // Settings (in the shared header) shows this file's AI use and private columns.
  const fileSettings = useMemo<FileSettings>(
    () => ({
      usage: actions.usage,
      audit: actions.audit,
      privateColumns: profile.columns.filter((c) => c.sensitivity === "personal" || c.sensitivity === "highly_sensitive").map((c) => c.label),
      expiresInHours: dataset.expires_in_hours,
    }),
    [actions, profile, dataset.expires_in_hours],
  );
  useFileSettings(fileSettings);

  const sections = useMemo(() => new Map(a.briefing.sections.map((s) => [s.finding_id, s])), [a]);
  const findings = a.findings.filter((f) => f.kind !== "kpi" && f.kind !== "driver");
  const briefed = a.briefing.sections.map((s) => findings.find((f) => f.id === s.finding_id)).filter((f) => f !== undefined);
  const rest = findings.filter((f) => !sections.has(f.id)).slice(0, 4);
  const actionsList = a.briefing.sections.filter((s) => s.action).slice(0, 3);
  const visibleColumns = profile.columns.filter((c) => c.role !== "ignore" || showAllColumns);
  const applied = cleaning.fixes.filter((f) => f.applied).length;
  const questions = cleaning.fixes.filter((f) => f.safety === "proposed" && !f.applied).length;
  const period = a.period ? formatPeriod(a.period.start, a.period.end) : null;

  const decideFix = async (fixId: string, on: boolean) => {
    setBusyFix(fixId);
    setFixError(null);
    try {
      setCleaning(await actions.decideFix(fixId, on));
      setChanges((n) => n + 1);
    } catch (e) {
      setFixError(e instanceof ApiError ? e.message : "We couldn’t change that. Please try again.");
    } finally {
      setBusyFix(null);
    }
  };

  const editColumn = async (changesToSave: Partial<ColumnProfile>) => {
    if (!editing) return;
    setProfile(await actions.editColumn(editing.name, changesToSave));
    // The edit is saved from here on, even if the fixes can't be rebuilt now: the update rebuilds them.
    setChanges((n) => n + 1);
    setCleaning(await actions.rebuildCleaning());
  };

  const update = async () => {
    setUpdating(true);
    setUpdateError(null);
    try {
      await actions.update();
    } catch (e) {
      setUpdateError(e instanceof ApiError ? e.message : "We couldn’t update the report. Please try again.");
      setUpdating(false);
    }
  };

  return (
    <div className="min-h-screen">
      <HeaderSlot name="crumbs">
        {/* Phones have no room for the file name next to the menu and buttons, so it starts at sm. min-w keeps
            the start of a long name visible ("wholesale_or…") instead of shrinking it to nothing. */}
        <span aria-hidden className="hidden text-ink-3 sm:inline">
          /
        </span>
        <FileSpreadsheet aria-hidden className="hidden size-4 shrink-0 text-ink-3 sm:block" />
        <span className="hidden min-w-16 truncate font-medium sm:block" title={dataset.filename}>
          {dataset.filename}
        </span>
        <span className="hidden whitespace-nowrap text-ink-3 md:inline">· {plural(a.row_count, "row")}</span>
      </HeaderSlot>
      <HeaderSlot name="actions">
        <label className="sr-only" htmlFor="jump">
          Jump to section
        </label>
        <select
          id="jump"
          value={active}
          onChange={(e) => document.getElementById(e.target.value)?.scrollIntoView({ behavior: "smooth" })}
          className="h-8 rounded-control border border-line-strong bg-card px-2 text-sm text-ink-1 lg:hidden"
        >
          {NAV.map(([id, label], i) => (
            <option key={id} value={id}>
              {i + 1}. {label}
            </option>
          ))}
        </select>
        <ExportMenu actions={actions} />
      </HeaderSlot>
      {changes > 0 && (
        <HeaderSlot name="below">
          <div className="border-t border-line bg-warn-wash print:hidden" role="status">
            <div className="mx-auto flex max-w-[1400px] flex-wrap items-center justify-between gap-3 px-6 py-2.5 text-sm text-warn">
              <span className="flex items-center gap-2">
                <Info aria-hidden className="size-4" />
                {updateError ?? `You made ${plural(changes, "change")}. The findings below are from before ${changes === 1 ? "it" : "them"}.`}
              </span>
              <Button variant="primary" size="sm" onClick={update} disabled={updating}>
                <RefreshCw aria-hidden className={cn("size-4", updating && "animate-spin")} /> Update the report
              </Button>
            </div>
          </div>
        </HeaderSlot>
      )}

      <div className="mx-auto flex max-w-[1400px] gap-10 px-6">
        <nav aria-label="Report sections" className="sticky top-[var(--header-h,3.5rem)] hidden h-[calc(100vh-var(--header-h,3.5rem))] w-44 shrink-0 py-10 lg:block print:hidden">
          <ol className="space-y-0.5 text-sm">
            {NAV.map(([id, label], i) => (
              <li key={id}>
                <a
                  href={`#${id}`}
                  aria-current={active === id ? "true" : undefined}
                  className={cn(
                    "flex items-center gap-2 rounded-control px-2 py-1.5 transition-colors",
                    active === id ? "bg-card font-medium text-ink-1 shadow-[inset_2px_0_0_var(--accent)]" : "text-ink-2 hover:text-ink-1",
                  )}
                >
                  <span className="tabular w-4 text-xs text-ink-3">{i + 1}</span>
                  {label}
                </a>
              </li>
            ))}
          </ol>
        </nav>

        <main id="main" className="min-w-0 flex-1 pb-32">
          <AskPanel actions={actions} onPin={(r) => setPins([...pins, r])} />

          {/* 1 Headline */}
          <section id="headline" aria-labelledby="headline-h" className="scroll-mt-32 pt-10">
            <p className="text-xs font-medium uppercase tracking-[0.08em] text-ink-3">
              {a.title}
              {period && ` · ${period}`}
            </p>
            <h1 id="headline-h" className="mt-3 max-w-[28ch] text-3xl font-semibold">
              {a.briefing.headline}
            </h1>
            <p className="mt-4 max-w-prose text-lg text-ink-2">{a.briefing.summary}</p>
            {a.briefing.generated_by === "template" && (
              <p className="mt-3 flex max-w-prose items-start gap-2 text-sm text-ink-3">
                <Info aria-hidden className="mt-0.5 size-4 shrink-0" />
                Our AI writer wasn’t available, so this briefing was written straight from the numbers. Everything else works as usual.
              </p>
            )}
            <PendingFixNotice pending={a.pending_fixes} fixes={cleaning.fixes} />
            <div className="mt-8 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              {a.dashboard.kpis.map((k, i) => (
                <KpiCard key={k.title} spec={k} main={i === 0} />
              ))}
            </div>
            {!a.period && (
              <p className="mt-4 text-sm text-ink-3">There’s no date showing when things happened (like an order date or a week), so we can’t show trends or changes over time. Everything else works.</p>
            )}
          </section>

          {/* 2 Columns */}
          <section id="columns" className={section}>
            <SectionHeader
              eyebrow="2 · Understanding your data"
              title={`Here’s how we read your ${profile.columns.length} columns`}
              description={`${profile.row_meaning.replace(/\.$/, "")}. Change anything we got wrong, then update the report.`}
            />
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              {visibleColumns.map((c) => (
                <ColumnCard key={c.name} column={c} onEdit={() => setEditing(c)} />
              ))}
            </div>
            {profile.columns.some((c) => c.role === "ignore") && (
              <button type="button" className="mt-4 text-sm font-medium text-accent hover:underline print:hidden" onClick={() => setShowAllColumns((v) => !v)}>
                {showAllColumns ? "Hide unused columns" : "Show unused columns"}
              </button>
            )}
          </section>

          {/* 3 Fixes */}
          <section id="fixes" className={section}>
            <SectionHeader
              eyebrow="3 · What we fixed"
              title={applied ? `We made ${plural(applied, "fix", "fixes")}` : "Your file was already tidy"}
              description={
                <>
                  {plural(cleaning.rows_before, "row")} in, {plural(cleaning.rows_after, "row")} analysed. Your original file is never changed.
                  {questions > 0 && ` ${questions === 1 ? "One suggestion needs" : `${questions} suggestions need`} your yes.`}
                </>
              }
            />
            {fixError && (
              <p role="alert" className="mb-3 rounded-control bg-bad-wash px-4 py-3 text-sm text-bad">
                {fixError}
              </p>
            )}
            {cleaning.fixes.length > 0 ? (
              <div className="divide-y divide-line rounded-card border border-line bg-card px-5">
                {cleaning.fixes.map((f) => (
                  <ChangeRow key={f.id} fix={f} pending={busyFix === f.id} onToggle={(on) => decideFix(f.id, on)} />
                ))}
              </div>
            ) : (
              <p className="rounded-card border border-line bg-card p-5 text-ink-2">We didn’t find anything that needed fixing.</p>
            )}
          </section>

          {/* 4 Findings */}
          <section id="findings" className={section}>
            <SectionHeader eyebrow="4 · Key findings" title="What stands out" description="Ranked by how much each one moves your main number." />
            {briefed.length ? (
              <div className="space-y-6">
                {briefed.map((f, i) => (
                  <FindingCard key={f.id} finding={f} section={sections.get(f.id)} index={i + 1} />
                ))}
              </div>
            ) : (
              <p className="rounded-card border border-line bg-card p-5 text-ink-2">
                Nothing stood out clearly enough to call a finding. That usually means results are steady across groups and over time.
              </p>
            )}
            {rest.length > 0 && (
              <div className="mt-8">
                <h3 className="font-semibold">Also worth a look</h3>
                <ul className="mt-3 divide-y divide-line rounded-card border border-line bg-card">
                  {rest.map((f) => (
                    <li key={f.id} className="px-5 py-3 text-ink-1">
                      {f.title}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </section>

          {/* 5 Drivers */}
          <section id="drivers" className={section}>
            <SectionHeader
              eyebrow="5 · What’s driving it"
              title={a.drivers ? `What goes with a higher ${a.drivers.target_label.toLowerCase()}` : "What’s driving it"}
              description={
                a.drivers
                  ? "Each bar shows how much a factor helps tell high results from low ones. These are patterns, not proof of cause."
                  : "We looked for factors that reliably explain your main number, but none were strong enough to report. The findings above are still sound."
              }
            />
            {a.drivers && (
              <ol className="max-w-prose space-y-5">
                {a.drivers.drivers.map((d) => (
                  <li key={d.feature}>
                    <div className="flex items-baseline justify-between gap-4">
                      <span className="font-medium">{d.label}</span>
                      <span className="tabular text-sm text-ink-3">{Math.round(d.importance * 100)}% of the signal</span>
                    </div>
                    <div className="mt-1.5 h-2 rounded-full bg-subtle" aria-hidden>
                      <div className="h-2 rounded-full bg-accent" style={{ width: `${Math.max(4, d.importance * 100)}%` }} />
                    </div>
                    <p className="mt-1.5 text-sm text-ink-2">{d.summary}</p>
                  </li>
                ))}
              </ol>
            )}
          </section>

          {/* 6 Actions */}
          <section id="actions" className={section}>
            <SectionHeader eyebrow="6 · Recommended actions" title="What to do next" />
            {actionsList.length ? (
              <ol className="grid gap-4 lg:grid-cols-3">
                {actionsList.map((s, i) => (
                  <li key={s.finding_id} className="flex flex-col rounded-card border border-line bg-card p-5">
                    <span className="tabular text-sm font-semibold text-accent">{String(i + 1).padStart(2, "0")}</span>
                    <p className="mt-2 font-medium text-ink-1">{s.action}</p>
                    <a href="#findings" className="mt-auto pt-4 text-sm text-ink-3 hover:text-ink-1">
                      Because: {s.headline}
                    </a>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="text-ink-2">No specific actions this time.</p>
            )}
          </section>

          {/* 7 Dashboard */}
          <section id="dashboard" className={section}>
            <SectionHeader eyebrow="7 · Dashboard" title="The numbers at a glance" description="Filter by group or date. Hover any chart for exact values, or switch it to a table." />
            <DashboardSection analysis={a} actions={actions} pinned={pins} onUnpin={(i) => setPins(pins.filter((_, j) => j !== i))} />
          </section>

          {/* 8 Data profile */}
          <section id="profile" className={section}>
            <SectionHeader eyebrow="8 · Data profile" title="Column statistics" description="For anyone who wants to check the raw shape of the file." />
            <button
              type="button"
              aria-expanded={profileOpen}
              onClick={() => setProfileOpen((v) => !v)}
              className="inline-flex items-center gap-1 text-sm font-medium text-accent print:hidden"
            >
              <ChevronDown aria-hidden className={cn("size-4 transition-transform", profileOpen && "rotate-180")} />
              {profileOpen ? "Hide" : "Show"} statistics for {profile.columns.length} columns
            </button>
            {profileOpen && (
              <DataTable
                className="mt-4 bg-card"
                caption="Column statistics"
                columns={[
                  { key: "c", label: "Column" },
                  { key: "t", label: "Type" },
                  { key: "u", label: "Different values", numeric: true },
                  { key: "m", label: "Empty", numeric: true },
                  { key: "e", label: "Examples" },
                ]}
                rows={profile.columns.map((c) => [
                  c.label,
                  c.semantic_type.replace(/_/g, " "),
                  c.stats.unique_count.toLocaleString("en-US"),
                  `${c.stats.missing_pct.toFixed(1)}%`,
                  c.stats.examples.slice(0, 3).join(", "),
                ])}
              />
            )}
          </section>
        </main>
      </div>

      <ColumnEditor key={editing?.name ?? ""} column={editing} onClose={() => setEditing(null)} onSave={editColumn} />
    </div>
  );
}
