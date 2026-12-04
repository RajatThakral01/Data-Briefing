# Phase 5 — Design system

**Goal:** a coded style guide with the tokens, the eight core components and one full mock report built
from a sample's real output, so the real page in Phase 6 is assembled from parts that are already right.

**Direction (from the PRD):** clean light editorial. The report should feel like a well-designed business
briefing: calm enough to read for ten minutes, trustworthy enough to forward to a boss.

## Decisions

- **Clear the old frontend now, not in Phase 6.** Every old page sits inside a dark layout with the old
  sidebar, so a style guide can't live next to it. The old app is kept in git under the `v1-college` tag.
  Removed: `app/dashboard/*`, `components/landing`, `components/Sidebar.tsx`, `components/ui` (shadcn
  base-nova), `lib/store.tsx`, `lib/api.ts`, `lib/types.ts`, and the Plotly, Recharts, shadcn, Base UI and
  axios dependencies. Kept: Next 14, Tailwind 3, ECharts, lucide icons, clsx and tailwind-merge.
- **Tokens as CSS variables**, mapped into Tailwind (`bg-surface`, `text-ink-2`, `text-accent`...), so
  components never use raw hex.
- **One typeface: Geist** (already in `app/fonts`, loaded with `next/font/local`). KPI numbers 44 px;
  body 16 px; prose column about 70 characters (760 px); tabular figures only where numbers line up
  (tables, axes).
- **Light only.** The PRD direction is a light editorial briefing; a dark theme is not in scope for v2.
- **Charts: ECharts** behind one `<Chart spec>` component that draws the backend's `ChartSpec`
  (line / bar / horizontal bar / KPI sparkline) with our theme. No pies, no dual axes, no 3D.

## Tokens

| Group | Values |
| --- | --- |
| Page | `#f7f5f0` warm off-white; cards `#ffffff`; subtle fill `#efece5` |
| Ink | primary `#1a1a1a`, secondary `#5c5a55`, muted `#6f6c64` (all AA on page and cards) |
| Lines | hairline `#e6e2d9`, strong `#cfcac0` |
| Accent | `#2b5fd9` (interactive and the main metric), hover `#234fb8`, wash `#e8eefc` |
| Good / bad change | text `#1d7a3a` / `#b42318`, washes `#e7f4ea` / `#fbeae8`; always with an arrow or sign |
| Warning | text `#8a5a00`, wash `#fdf3dc` (privacy and "check this" notes) |
| Chart series | `#2b5fd9`, `#d9662b`, `#16927f`, `#c28a12`, `#a64d9c`, `#6b8e23`; "everything else" `#b4b0a8` |
| Type scale | 12 / 14 / 16 / 18 / 22 / 28 / 36 / 44 px; weights 400, 500, 600 |
| Spacing | 4 px base: 4, 8, 12, 16, 24, 32, 48, 64, 96 |
| Radius | 6 px controls, 10 px cards, 999 px pills |
| Shadow | cards none (hairline instead); slide-over and popovers one soft shadow |

The chart series order was checked with the dataviz palette validator against the white card surface:
lightness band, chroma floor, colour-blind separation (worst adjacent ΔE 10.6, target ≥ 8), normal-vision
floor (worst 20.1, floor 15) and 3:1 contrast all pass.

## Components (the eight from the PRD, plus primitives)

1. **KPI card** — label, big value, change vs comparison period with arrow and sign, sparkline, the
   period it covers.
2. **Finding card** — kind tag, takeaway title, one-paragraph story, "What to do" line, chart, and
   "How we got this" (facts, method, confidence).
3. **Column card** — column name, plain meaning, type and role, privacy badge, sample values, edit
   affordance.
4. **Change-list row** — what was fixed in the cleaning step, how many rows, an example before → after,
   undo toggle.
5. **Chart frame** — takeaway title, subtitle with units and period, the chart, a text summary for screen
   readers, and a "Show as table" toggle.
6. **Ask AI bar and answer card** — input with suggestion chips; answer text, interpretation, table,
   chart, follow-up chips, "Show the query".
7. **Slide-over panel** — right-hand panel for Settings, focus-trapped, closes on Escape.
8. **"How we got this" toggle** — the disclosure used by finding and answer cards.

Primitives: Button (primary, secondary, ghost), Pill/Tag, Delta (arrow + sign + colour), Section header,
Stat row, Skeleton.

## Pages

- `/styleguide` — tokens (swatches, type scale, spacing), then every component in its states (loading,
  empty, normal, long text, privacy).
- `/styleguide/report` — a full mock report for the retail sample, using real backend output saved as
  fixtures: the briefing, the KPI row, findings, the dashboard charts, the column cards, the cleaning
  change list and one Ask AI answer.

Fixtures come from `backend/scripts/export_fixtures.py`, which runs the real pipeline (real Claude, about
$0.005) and writes `frontend/lib/fixtures/retail_sales.json`. Phase 6 replaces fixtures with API calls,
so the TypeScript types in `lib/types.ts` are written against the backend's models now.

## Checks

- `npm run build` and `tsc` clean; ESLint clean.
- Screenshots of both pages at 1440 px and 820 px (tablet), looked at for collisions and overflow.
- Keyboard: every control reachable, visible focus ring, slide-over traps focus and closes on Escape.
- Contrast: text tokens meet WCAG AA on their surfaces.

## Exit gate

The mock report is ready for review. The PRD asks for review by 2–3 non-technical people; that happens in
the user's final review, along with the other end-of-build tasks.

## Outcome (done)

- **Old frontend removed** (dashboard pages, landing components, sidebar, shadcn UI, store and API client) along with Plotly, Recharts, shadcn, Base UI, axios and echarts-for-react. Kept: Next 14, Tailwind 3, ECharts (tree-shaken, SVG renderer), lucide, react-dropzone for Phase 6.
- **Tokens** in `app/globals.css` and `tailwind.config.ts`; Geist loaded locally. Muted ink darkened to `#6f6c64` so every text token passes WCAG AA on the page and on cards.
- **Components** in `components/ds/`: the eight from the PRD (KPI card, finding card, column card, change-list row, chart frame, Ask AI bar and answer card, slide-over, "How we got this") plus Button, Pill, Delta, DataTable, SectionHeader, Skeleton, Chart and Sparkline. `lib/types.ts` mirrors the API models; `lib/format.ts` mirrors the backend's number formatting.
- **Charts** follow the dataviz rules: series colours in a fixed, validated order; bars ≤ 24 px with 4 px rounded ends; 2 px lines; hairline grid; one axis; hover tooltips whose labels are escaped (they come from the user's file); a text summary for screen readers and a "Show as table" toggle on every chart. Bars turn horizontal when labels wouldn't fit.
- **Pages:** `/styleguide` (tokens and every component) and `/styleguide/report` (the full report: sticky Ask AI box, section nav, headline and KPIs, columns, fixes with working toggles, findings, drivers, actions, dashboard, data profile, settings slide-over). Both use real API output saved by `backend/scripts/export_fixtures.py` (real Claude, about half a cent).
- **Backend changes found while designing with real output:**
  - KPI tiles carry a structured change (direction, size, periods, good or bad), so the page doesn't parse "up 12% vs …".
  - Chart and KPI titles use business nouns ("Return rate", "Order lines"), not raw column labels ("Returned", "Number of order lines").
  - The briefing now has `{f0.rows}` / `{f0.period}` placeholders, and a doubled noun after a placeholder is collapsed. With these, the retail briefing is accepted on the first try.
- **Checked:** `tsc`, ESLint and `next build` clean; screenshots at 1440 px and 820 px reviewed (fixed: clipped axis labels, a sticky bar covering section titles, KPI period text wrapping, a doubled full stop); the slide-over keeps focus inside and closes on Escape (Playwright check).
- **Still to do at review:** show the mock report to 2–3 non-technical people (PRD exit gate). The retail sample produced no reliable drivers (model AUC 0.58), so the drivers section shows its empty state there; SaaS and HR show it filled.
