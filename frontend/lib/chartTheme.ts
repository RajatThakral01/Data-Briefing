// Chart colours and type, read from the CSS tokens so charts and pages never drift apart.
export const SERIES = ["#2b5fd9", "#d9662b", "#16927f", "#c28a12", "#a64d9c", "#6b8e23"] as const;
export const OTHER = "#b4b0a8";
export const INK = { 1: "#1a1a1a", 2: "#5c5a55", 3: "#6f6c64" } as const;
export const GRID = "#eeebe4";
export const AXIS = "#cfcac0";
export const SURFACE = "#ffffff";
const FALLBACK_FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif';

/** ECharts measures labels on a canvas, which can't resolve CSS variables: hand it the real family name. */
export function chartFont(): string {
  if (typeof document === "undefined") return FALLBACK_FONT;
  return getComputedStyle(document.body).fontFamily || FALLBACK_FONT;
}

export function escapeHtml(text: unknown): string {
  return String(text ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}
