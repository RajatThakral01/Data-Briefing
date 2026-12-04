import type { ValueFormat } from "./types";

const CURRENCY = new Set(["$", "₹", "€", "£", "¥"]);

// Mirrors format_value in backend/app/insights/metrics.py so charts and text agree.
const trim = (n: number, digits: number) => String(Number(n.toFixed(digits)));
const grouped = (n: number) => Math.round(n).toLocaleString("en-US");

export function formatValue(value: number | null | undefined, fmt: ValueFormat | string, unit?: string | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "n/a";
  const v = Number(value);
  if (fmt === "rate") return `${(v * 100).toFixed(1)}%`;
  if (fmt === "percent") return `${v.toFixed(1)}%`;
  if (fmt === "ratio") return Math.abs(v) < 100 ? `${v.toFixed(1)}×` : `${grouped(v)}×`;
  if (fmt === "money") {
    const symbol = unit ?? "";
    const sign = v < 0 ? "-" : "";
    const a = Math.abs(v);
    if (symbol === "₹") {
      if (a >= 1e7) return `${sign}₹${trim(a / 1e7, 2)} Cr`;
      if (a >= 1e5) return `${sign}₹${trim(a / 1e5, 2)} L`;
    } else {
      // Compare the rounded value, so 999,960 reads $1M rather than $1000K.
      if (a >= 1e9 || trim(a / 1e6, 2) === "1000") return `${sign}${symbol}${trim(a / 1e9, 2)}B`;
      if (a >= 1e6 || trim(a / 1e3, 1) === "1000") return `${sign}${symbol}${trim(a / 1e6, 2)}M`;
      if (a >= 1e4) return `${sign}${symbol}${trim(a / 1e3, 1)}K`;
    }
    if (a >= 100 || Number.isInteger(a)) return `${sign}${symbol}${grouped(a)}`;
    return `${sign}${symbol}${a.toFixed(2)}`;
  }
  if (fmt === "count") return Math.abs(v) >= 1e6 ? `${trim(v / 1e6, 2)}M` : grouped(v);
  const text = Math.abs(v) >= 100 ? grouped(v) : trim(v, 1);
  if (unit && CURRENCY.has(unit)) return v < 0 ? `-${unit}${text.replace("-", "")}` : `${unit}${text}`;
  return unit && unit !== "%" ? `${text} ${unit}` : text;
}

/** Short axis labels: ₹2.5 Cr → ₹2.5Cr, 12,000 → 12K. */
export function formatAxis(value: number, fmt: ValueFormat | string, unit?: string | null): string {
  if (fmt === "rate") return `${Math.round(value * 1000) / 10}%`;
  if (fmt === "percent") return `${Math.round(value * 10) / 10}%`;
  const a = Math.abs(value);
  const symbol = fmt === "money" ? unit ?? "" : "";
  const sign = value < 0 ? "-" : "";
  if (symbol === "₹") {
    if (a >= 1e7) return `${sign}₹${trim(a / 1e7, 1)}Cr`;
    if (a >= 1e5) return `${sign}₹${trim(a / 1e5, 1)}L`;
    if (a >= 1e3) return `${sign}₹${trim(a / 1e3, 1)}K`;
  }
  if (a >= 1e9) return `${sign}${symbol}${trim(a / 1e9, 1)}B`;
  if (a >= 1e6) return `${sign}${symbol}${trim(a / 1e6, 1)}M`;
  if (a >= 1e3) return `${sign}${symbol}${trim(a / 1e3, 1)}K`;
  return `${sign}${symbol}${trim(a, 2)}`;
}

export const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2024-01-01", "2025-12-31" → "Jan 2024 – Dec 2025". */
export function formatPeriod(start: string, end: string): string {
  const month = (iso: string) => {
    const [y, m] = iso.split("-").map(Number);
    return Number.isFinite(m) ? `${MONTHS[m - 1]} ${y}` : iso;
  };
  const [a, b] = [month(start), month(end)];
  return a === b ? a : `${a} – ${b}`;
}
