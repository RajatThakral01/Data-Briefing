"use client";

import { useEffect, useMemo, useRef } from "react";
import * as echarts from "echarts/core";
import { BarChart, LineChart } from "echarts/charts";
import { GridComponent, LegendComponent, MarkLineComponent, MarkPointComponent, TooltipComponent } from "echarts/components";
import { SVGRenderer } from "echarts/renderers";
import type { EChartsCoreOption } from "echarts/core";
import { AXIS, chartFont, escapeHtml, GRID, INK, OTHER, SERIES, SURFACE } from "@/lib/chartTheme";
import { formatAxis, formatValue } from "@/lib/format";
import type { ChartSpec } from "@/lib/types";

echarts.use([BarChart, LineChart, GridComponent, LegendComponent, MarkLineComponent, MarkPointComponent, TooltipComponent, SVGRenderer]);

type Row = Record<string, unknown>;

const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);
const xLabel = (row: Row, spec: ChartSpec) => String(row.label ?? row[spec.x ?? "x"] ?? "");
const seriesKeys = (spec: ChartSpec) => (spec.series ? spec.series.split(",").map((s) => s.trim()) : [spec.y ?? "value"]);
const SERIES_NAMES: Record<string, string> = { before: "First half", after: "Second half", value: "" };
export const seriesName = (key: string, spec: ChartSpec) =>
  (SERIES_NAMES[key] ?? key.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())) || spec.y_label || "";

function tooltip(spec: ChartSpec) {
  return {
    trigger: spec.type === "line" ? "axis" : "item",
    axisPointer: { type: "line", lineStyle: { color: AXIS, width: 1 } },
    backgroundColor: SURFACE,
    borderColor: "#e6e2d9",
    borderWidth: 1,
    padding: [8, 12],
    extraCssText: "box-shadow: 0 6px 20px -6px rgba(26,26,26,.18); border-radius: 8px;",
    textStyle: { color: INK[1], fontFamily: chartFont(), fontSize: 13 },
    // Labels come from the user's file: escape them, never trust them as HTML.
    formatter: (raw: unknown) => {
      const items = (Array.isArray(raw) ? raw : [raw]) as { name: string; value: unknown; color: string; seriesName: string; data: unknown }[];
      const head = `<div style="color:${INK[2]};font-size:12px;margin-bottom:4px">${escapeHtml(items[0]?.name)}</div>`;
      const rows = items
        .map((it) => {
          const v = Array.isArray(it.value) ? it.value[it.value.length - 1] : (it.data as { value?: unknown })?.value ?? it.value;
          const extra = (it.data as { rows?: number })?.rows;
          const key = `<span style="display:inline-block;width:10px;height:2px;background:${it.color};margin-right:6px;vertical-align:middle"></span>`;
          const name = it.seriesName && !it.seriesName.startsWith("series") ? `<span style="color:${INK[2]};margin-left:6px">${escapeHtml(it.seriesName)}</span>` : "";
          const count = extra ? `<div style="color:${INK[3]};font-size:12px">${extra.toLocaleString("en-US")} rows</div>` : "";
          return `<div>${key}<b style="font-weight:600">${escapeHtml(formatValue(num(v), spec.y_format, spec.unit))}</b>${name}</div>${count}`;
        })
        .join("");
      return head + rows;
    },
  };
}

const axisText = () => ({ color: INK[3], fontFamily: chartFont(), fontSize: 12 });

function valueAxis(spec: ChartSpec) {
  return {
    type: "value",
    splitNumber: 4,
    axisLabel: { ...axisText(), formatter: (v: number) => formatAxis(v, spec.y_format, spec.unit) },
    splitLine: { lineStyle: { color: GRID, width: 1 } },
    axisLine: { show: false },
    axisTick: { show: false },
  };
}

function categoryAxis(labels: string[], horizontal: boolean) {
  return {
    type: "category",
    data: labels,
    inverse: horizontal, // biggest bar on top
    axisLabel: { ...axisText(), color: INK[2], hideOverlap: !horizontal, width: horizontal ? 150 : undefined, overflow: "truncate", margin: 10 },
    axisLine: { lineStyle: { color: AXIS } },
    axisTick: { show: false },
  };
}

function buildOption(spec: ChartSpec): EChartsCoreOption {
  const rows = spec.data as Row[];
  const labels = rows.map((r) => xLabel(r, spec));
  const highlight = new Set(spec.highlight);
  const isHighlighted = (r: Row) => highlight.has(String(r[spec.x ?? "x"])) || highlight.has(xLabel(r, spec));
  const base = {
    animationDuration: 400,
    textStyle: { fontFamily: chartFont() },
    tooltip: tooltip(spec),
    grid: { left: 12, right: 20, top: 16, bottom: 8, containLabel: true },
  };

  if (spec.type === "line") {
    const values = rows.map((r) => num(r[spec.y ?? "value"]));
    const marks = rows
      .map((r, i) => (isHighlighted(r) && values[i] !== null ? { coord: [i, values[i]], value: values[i] } : null))
      .filter(Boolean);
    return {
      ...base,
      xAxis: { ...categoryAxis(labels, false), boundaryGap: false },
      yAxis: valueAxis(spec),
      series: [
        {
          type: "line",
          name: spec.y_label ?? "",
          data: values,
          showSymbol: false,
          symbolSize: 8,
          lineStyle: { width: 2, color: SERIES[0], cap: "round", join: "round" },
          itemStyle: { color: SERIES[0] },
          areaStyle: { color: SERIES[0], opacity: 0.08 },
          markPoint: marks.length
            ? {
                symbol: "circle",
                symbolSize: 10,
                label: { show: false },
                itemStyle: { color: SERIES[1], borderColor: SURFACE, borderWidth: 2 },
                data: marks,
              }
            : undefined,
        },
      ],
    };
  }

  // Bars: one series (highlighted groups in accent, the rest in grey) or several (categorical order).
  // Vertical bars only while every label fits under its bar; otherwise lay them on their side.
  const longest = Math.max(0, ...labels.map((l) => l.length));
  const horizontal = spec.horizontal || labels.length > 5 || longest * labels.length > 60;
  const keys = seriesKeys(spec);
  const reference = num(spec.reference?.value);
  const multi = keys.length > 1;
  const series = keys.map((key, k) => ({
    type: "bar",
    name: seriesName(key, spec),
    stack: spec.type === "stacked_bar" ? "total" : undefined,
    barMaxWidth: 24,
    barGap: "12%",
    data: rows.map((r) => ({
      value: num(r[key]),
      rows: r.rows,
      itemStyle: {
        color: multi ? SERIES[k % SERIES.length] : highlight.size && !isHighlighted(r) ? OTHER : SERIES[0],
        borderRadius: horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0],
      },
    })),
    emphasis: { focus: "none", itemStyle: { opacity: 0.85 } },
    markLine:
      k === 0 && reference !== null
        ? {
            symbol: "none",
            silent: true,
            lineStyle: { color: INK[3], type: "solid", width: 1 },
            label: {
              // Drawn as chart text, not HTML: no escaping here (only the tooltip needs it).
              formatter: `${spec.reference?.label ?? "Overall"} ${formatValue(reference, spec.y_format, spec.unit)}`,
              color: INK[2],
              fontFamily: chartFont(),
              fontSize: 12,
              // On side-ways bars the line is vertical: put its label above it, level, not along it.
              position: horizontal ? "end" : "insideEndTop",
              rotate: horizontal ? 0 : undefined,
            },
            data: [horizontal ? { xAxis: reference } : { yAxis: reference }],
          }
        : undefined,
  }));
  return {
    ...base,
    legend: multi ? { top: 0, left: 0, icon: "rect", itemWidth: 10, itemHeight: 10, textStyle: { ...axisText(), color: INK[2] } } : undefined,
    grid: { ...base.grid, top: multi ? 36 : horizontal && reference !== null ? 28 : 16 },
    xAxis: horizontal ? valueAxis(spec) : categoryAxis(labels, false),
    yAxis: horizontal ? categoryAxis(labels, true) : valueAxis(spec),
    series,
  };
}

export function Chart({ spec, height = 260, className }: { spec: ChartSpec; height?: number; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const option = useMemo(() => buildOption(spec), [spec]);
  const horizontal = (option as { yAxis?: { type?: string } }).yAxis?.type === "category";
  const auto = horizontal ? Math.max(height, spec.data.length * 30 + 40) : height;

  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current, undefined, { renderer: "svg" });
    chart.setOption(option);
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(ref.current);
    return () => {
      observer.disconnect();
      chart.dispose();
    };
  }, [option]);

  // The chart itself is hidden from screen readers; ChartFrame gives them a text summary and a table.
  return <div ref={ref} aria-hidden className={className} style={{ height: auto, width: "100%" }} />;
}

/** Tiny trend line for KPI cards: de-emphasised history, the latest point in the accent. */
export function Sparkline({ values, height = 36 }: { values: (number | null)[]; height?: number }) {
  const pts = values.map((v, i) => [i, v] as const).filter((p): p is readonly [number, number] => p[1] !== null);
  if (pts.length < 2) return null;
  const ys = pts.map((p) => p[1]);
  const [min, max] = [Math.min(...ys), Math.max(...ys)];
  const w = 120;
  const x = (i: number) => (i / (values.length - 1)) * (w - 6) + 3;
  const y = (v: number) => (max === min ? height / 2 : height - 4 - ((v - min) / (max - min)) * (height - 8));
  const d = pts.map(([i, v], k) => `${k ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const [li, lv] = pts[pts.length - 1];
  return (
    <svg aria-hidden viewBox={`0 0 ${w} ${height}`} width={w} height={height} className="overflow-visible">
      <path d={d} fill="none" stroke={OTHER} strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={x(li)} cy={y(lv)} r={3.5} fill={SERIES[0]} stroke={SURFACE} strokeWidth={2} />
    </svg>
  );
}
