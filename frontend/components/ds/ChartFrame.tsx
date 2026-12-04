"use client";

import { useId, useState, type ReactNode } from "react";
import { BarChart3, Table2 } from "lucide-react";
import { formatValue } from "@/lib/format";
import type { ChartSpec } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Chart, seriesName } from "./Chart";
import { DataTable } from "./DataTable";

function keysOf(spec: ChartSpec) {
  return spec.series ? spec.series.split(",").map((s) => s.trim()) : [spec.y ?? "value"];
}

function asTable(spec: ChartSpec) {
  const keys = keysOf(spec);
  const columns = [
    { key: "x", label: spec.x_label ?? "" },
    ...keys.map((k) => ({ key: k, label: seriesName(k, spec) || spec.y_label || "Value", numeric: true })),
  ];
  const rows = spec.data.map((r) => [
    String(r.label ?? r[spec.x ?? "x"] ?? ""),
    ...keys.map((k) => formatValue(typeof r[k] === "number" ? (r[k] as number) : null, spec.y_format, spec.unit)),
  ]);
  return { columns, rows };
}

/** A text version of the chart for screen readers: what it shows, and its highest and lowest points. */
function describeChart(spec: ChartSpec): string {
  const key = keysOf(spec)[0];
  const pts = spec.data
    .map((r) => ({ x: String(r.label ?? r[spec.x ?? "x"]), v: r[key] as number }))
    .filter((p) => typeof p.v === "number");
  if (!pts.length) return spec.title;
  const hi = pts.reduce((a, b) => (b.v > a.v ? b : a));
  const lo = pts.reduce((a, b) => (b.v < a.v ? b : a));
  const kind = spec.type === "line" ? "Line chart" : "Bar chart";
  const f = (v: number) => formatValue(v, spec.y_format, spec.unit);
  return `${kind} of ${spec.y_label ?? "value"} by ${(spec.x_label ?? "group").toLowerCase()}, ${pts.length} points. Highest: ${hi.x}, ${f(hi.v)}. Lowest: ${lo.x}, ${f(lo.v)}.`;
}

/** Chart with a takeaway title, units, a text summary for screen readers and a table toggle. */
export function ChartFrame({
  title,
  subtitle,
  spec,
  footer,
  height,
  bare = false,
  className,
}: {
  title?: ReactNode;
  subtitle?: ReactNode;
  spec: ChartSpec;
  footer?: ReactNode;
  height?: number;
  bare?: boolean;
  className?: string;
}) {
  const [table, setTable] = useState(false);
  const id = useId();
  const t = asTable(spec);
  const unitNote = [spec.y_label, spec.unit && spec.y_format === "money" ? `in ${spec.unit}` : null].filter(Boolean).join(" ");
  return (
    <figure className={cn(!bare && "rounded-card border border-line bg-card p-5", className)} aria-labelledby={`${id}-t`}>
      <div className="mb-3 flex items-start justify-between gap-3">
        <figcaption>
          <p id={`${id}-t`} className="font-semibold leading-snug text-ink-1">
            {title ?? spec.title}
          </p>
          <p className="mt-0.5 text-sm text-ink-3">{subtitle ?? unitNote}</p>
        </figcaption>
        <button
          type="button"
          onClick={() => setTable((v) => !v)}
          aria-pressed={table}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-control px-2 py-1 text-xs font-medium text-ink-2 hover:bg-subtle hover:text-ink-1"
        >
          {table ? <BarChart3 className="size-3.5" aria-hidden /> : <Table2 className="size-3.5" aria-hidden />}
          {table ? "Show chart" : "Show as table"}
        </button>
      </div>
      <p className="sr-only">{describeChart(spec)}</p>
      {table ? (
        <DataTable columns={t.columns} rows={t.rows} caption={spec.title} maxRows={24} />
      ) : (
        <Chart spec={spec} height={height} />
      )}
      {footer && <div className="mt-3 text-sm text-ink-2">{footer}</div>}
    </figure>
  );
}
