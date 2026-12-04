# Phase 6 — Frontend build

**Goal:** the real product: a start screen and one report page that reads top to bottom like a business
briefing, wired to the API, built from the Phase 5 components.

## Screens

1. **Start (`/`)** — one line promising what you get, a drop zone (CSV or Excel, 20 MB), and the four
   sample datasets as cards. Upload or pick → create the session → go to the report.
2. **Report (`/report/[id]`)** — while the analysis runs it shows live progress (Server-Sent Events from
   `/analysis/events`): "Reading your file → Understanding columns → Fixing problems → Finding patterns →
   Writing your briefing", each with a tick. Then the report, as in the mock: sticky Ask AI box, section
   nav, top-right Export and Settings, and sections 1–8.

## Wiring

- `lib/api.ts`: one `fetch` wrapper; base URL from `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`);
  errors arrive as `{error: {code, message}}` and are shown as written (they are already plain language).
- `lib/useReport.ts`: loads dataset, status, profile, cleaning and analysis; starts the analysis if it
  hasn't run; follows progress; reloads when done.
- **Editing a column** (`PATCH /columns/{name}`) and **switching a fix** (`PATCH /cleaning/{id}`) update
  that section at once. The rest of the report is marked out of date with a bar: "You made 2 changes.
  Update the report" → `POST /analysis` and the progress view again. Edits are batched so each update costs
  one briefing call, not one per click.
- **Ask AI**: `POST /ask`; the thread is restored from `GET /ask`; "Clear" calls `DELETE /ask`; follow-up
  chips ask again; "Pin to dashboard" keeps the answer's chart in the dashboard grid (stored in the
  browser for this file).
- **Dashboard filters** (new backend endpoints):
  - `GET /datasets/{id}/dashboard/filters` → up to 3 grouping columns with their values, and the date range.
  - `POST /datasets/{id}/dashboard` with `{filters: {column: [values]}, start, end}` → KPI tiles and charts
    recomputed on the filtered rows (main metric over time, and by each grouping not filtered to one value).
    Fewer than 10 matching rows → a plain message instead of charts.
  - With no filters the dashboard shows the analysis' own charts (including finding charts).
- **Export menu**: cleaned data as CSV (`/export/cleaned.csv`), list of changes (`/export/changes.txt`), and
  "Save report as PDF" (browser print with a print stylesheet that hides the nav, Ask box and buttons).
- **Settings slide-over**: AI usage for this file (`GET /usage?session_id=`), the audit log with a
  "failures only" switch (`GET /audit`), privacy summary (which columns are private and how they are
  protected), and limits (file size, rows, session lifetime).

## States

- Empty and error states written for the same reader: no date column ("This file has no date column, so
  we can't show trends; everything else works"), no drivers, AI unavailable (template briefing note),
  expired session (back to start), upload rejected (the server's message), analysis failed (retry).
- Tablet layout (≥ 768 px): nav collapses into a top select; grids drop to one or two columns.
- Accessibility: landmarks, skip link, visible focus, live regions for progress and answers, charts with
  text summaries and tables (from Phase 5).

## Tests

- **Playwright** (`frontend/e2e/`), against the real backend started **without** an API key, so every AI
  step takes its fallback and the run is free and repeatable: pick a sample → progress → report renders all
  sections → toggle a fix → update the report → filter the dashboard → ask a question (AI unavailable
  message) → open Settings → export links work.
- One manual run with the key on all four samples.

## Exit gate

The full flow works on all four samples. (The PRD's "3 non-technical testers each find a useful insight
within 5 minutes" happens in the user's final review.)

## Outcome (done)

**Built**
- Start screen (`/`): drop zone, four sample cards, privacy note. Report page (`/report/[id]`): live progress
  over SSE with a polling fallback, then sections 1–8, sticky Ask box, section nav (a select on tablets),
  Export menu and Settings slide-over.
- New backend endpoints for dashboard filters (`app/api/dashboard.py`, `app/insights/filtered.py`): up to
  3 grouping columns plus a date range; fewer than 10 rows gives a plain message.
- Stale-changes bar: column and fix edits update their section at once and batch into one "Update the
  report" re-run.
- Pinned answers are kept in the browser (localStorage) per file.
- `AI_ENABLED=false` switch in the backend: every AI step records the call and takes its fallback without a
  network request. Used by the e2e tests and usable as a spending kill switch.

**Fixed along the way**
- Labels: `Metric.title` ("Returned" → "Return rate", "Number of order lines" → "Order lines"), rate nouns
  from one-word columns ("Attrition rate"), currency symbols in front, "ratio" format for return on spend.
- Briefing: row count and period are placeholders; period only when there is a real timeline; doubled nouns
  collapsed.
- Charts: label widths measured with the real font; bars go horizontal with many or long labels; tooltips
  escape labels.
- Contrast: muted text darkened to `#6f6c64` (passes AA on the page colour).

**Checks**
- `tsc`, `next lint`, `next build`: clean. Backend: ~212 tests pass, ruff clean.
- Playwright (`npm run e2e`, backend with AI off): 3/3 — main flow, expired report, rejected file.
- Manual run with the key on all four samples: report in 12–22 s, answers correct, filters, updates,
  settings and exports work, no console errors.

**Left for the final review**
- Non-technical tester sessions (PRD gate: 3 testers each find a useful insight within 5 minutes).
- Editing a column's profile resets cleaning decisions (the cleaning plan is rebuilt).
- Pinned answer charts are not re-filtered by dashboard filters.
- Retail sample has no reliable drivers (model score 0.58), so that section shows the "no clear drivers" note.
