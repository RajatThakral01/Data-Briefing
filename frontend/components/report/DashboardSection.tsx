"use client";

import { useEffect, useMemo, useState } from "react";
import { Pin, X } from "lucide-react";
import { ChartFrame, KpiCard } from "@/components/ds";
import type { FilteredDashboard, FilterOptions } from "@/lib/api";
import type { Analysis, AskResult } from "@/lib/types";
import { plural } from "@/lib/format";
import type { ReportActions } from "./actions";

interface Filters {
  values: Record<string, string>;
  start: string;
  end: string;
}

const EMPTY: Filters = { values: {}, start: "", end: "" };

/** KPIs and charts, with filters for up to three groupings and the date range, plus pinned answers. */
export function DashboardSection({
  analysis,
  actions,
  pinned,
  onUnpin,
}: {
  analysis: Analysis;
  actions: ReportActions;
  pinned: AskResult[];
  onUnpin: (index: number) => void;
}) {
  const [options, setOptions] = useState<FilterOptions | null>(null);
  const [filters, setFilters] = useState<Filters>(EMPTY);
  // The latest answer from the server, tagged with the request it answers. "Loading" is derived from it, so it
  // can't get stuck when filters change (or are cleared) while a request is in flight.
  const [result, setResult] = useState<{ key: string; view: FilteredDashboard | null; error: string | null } | null>(null);

  useEffect(() => {
    actions.filterOptions().then(setOptions).catch(() => setOptions(null));
  }, [actions]);

  const active = useMemo(
    () => Object.values(filters.values).some(Boolean) || Boolean(filters.start) || Boolean(filters.end),
    [filters],
  );

  const body = useMemo(
    () => ({
      filters: Object.fromEntries(Object.entries(filters.values).filter(([, v]) => v).map(([k, v]) => [k, [v]])),
      start: filters.start || undefined,
      end: filters.end || undefined,
    }),
    [filters],
  );
  const key = JSON.stringify(body);

  useEffect(() => {
    if (!active) return;
    let cancelled = false;
    actions
      .dashboard(body)
      .then((view) => !cancelled && setResult({ key, view, error: null }))
      .catch(() => !cancelled && setResult({ key, view: null, error: "We couldn’t apply those filters. Please try again." }));
    return () => {
      cancelled = true;
    };
  }, [active, actions, body, key]);

  const current = active && result?.key === key ? result : null;
  const loading = active && !current;
  const error = current?.error ?? null;
  // While new numbers load, keep showing the last filtered view rather than flashing back to the full data.
  const view = active ? (current?.view ?? result?.view ?? null) : null;

  const kpis = view ? view.kpis : analysis.dashboard.kpis;
  const charts = view ? view.charts : analysis.dashboard.charts;
  const select = "h-9 max-w-[16rem] truncate rounded-control border border-line-strong bg-card px-2.5 text-sm text-ink-1";

  return (
    <div>
      {options && (options.columns.length > 0 || options.time) && (
        <div className="mb-6 flex flex-wrap items-end gap-3 print:hidden" role="group" aria-label="Dashboard filters">
          {options.columns.map((c) => (
            <label key={c.name} className="flex flex-col gap-1 text-xs font-medium text-ink-2">
              {c.label}
              <select
                className={select}
                value={filters.values[c.name] ?? ""}
                onChange={(e) => setFilters((f) => ({ ...f, values: { ...f.values, [c.name]: e.target.value } }))}
              >
                <option value="">All</option>
                {c.values.map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
          ))}
          {options.time && (
            <>
              <label className="flex flex-col gap-1 text-xs font-medium text-ink-2">
                From
                <input
                  type="date"
                  className={select}
                  min={options.time.start}
                  max={options.time.end}
                  value={filters.start}
                  onChange={(e) => setFilters((f) => ({ ...f, start: e.target.value }))}
                />
              </label>
              <label className="flex flex-col gap-1 text-xs font-medium text-ink-2">
                To
                <input
                  type="date"
                  className={select}
                  min={options.time.start}
                  max={options.time.end}
                  value={filters.end}
                  onChange={(e) => setFilters((f) => ({ ...f, end: e.target.value }))}
                />
              </label>
            </>
          )}
          {active && (
            <button type="button" onClick={() => setFilters(EMPTY)} className="inline-flex h-9 items-center gap-1 rounded-control px-2.5 text-sm text-ink-2 hover:bg-subtle">
              <X aria-hidden className="size-4" /> Clear filters
            </button>
          )}
        </div>
      )}

      <p className="mb-4 text-sm text-ink-3" aria-live="polite">
        {loading
          ? "Updating…"
          : view
            ? `Showing ${plural(view.rows, "row")} of ${view.total_rows.toLocaleString("en-US")}.`
            : "Showing the whole file."}
      </p>
      {error && <p className="mb-4 rounded-control bg-bad-wash px-4 py-3 text-sm text-bad">{error}</p>}
      {view?.message ? (
        <p className="rounded-card border border-line bg-card p-6 text-ink-2">{view.message}</p>
      ) : (
        <div className={loading ? "opacity-60 transition-opacity" : "transition-opacity"}>
          <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {kpis.map((k, i) => (
              <KpiCard key={k.title} spec={k} main={i === 0} note={view ? "Filtered rows" : "Whole file"} />
            ))}
          </div>
          <div className="grid gap-6 lg:grid-cols-2">
            {charts.map((c) => (
              <ChartFrame key={c.title} spec={c} />
            ))}
            {pinned.map((p, i) =>
              p.chart ? (
                <ChartFrame
                  key={`${p.question}-${i}`}
                  spec={p.chart}
                  subtitle={
                    <span className="inline-flex items-center gap-1">
                      <Pin aria-hidden className="size-3.5" /> Pinned from “{p.question}”{active ? " · whole file (filters don’t apply to pinned answers)" : ""}
                    </span>
                  }
                  footer={
                    <button type="button" onClick={() => onUnpin(i)} className="text-xs text-ink-3 hover:text-ink-1 print:hidden">
                      Unpin
                    </button>
                  }
                />
              ) : null,
            )}
          </div>
        </div>
      )}
    </div>
  );
}
