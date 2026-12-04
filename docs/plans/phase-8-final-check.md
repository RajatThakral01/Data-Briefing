# Phase 8 — Final check before deploying

**Goal:** the code that goes live has no known bugs we can fix cheaply, no dead code, a clear structure, and
one document that holds the whole project's context. It must still run end to end afterwards.

Rule for this phase: **no behaviour changes without a test**, and no large refactors. Anything risky or
product-shaped goes into the "left for the user" list instead.

## Step 1 — Baseline

Record the state before touching anything, so every later step can be compared against it.

- Backend: `ruff check`, `ruff format --check`, `pytest` (expect 226 passing).
- Frontend: `tsc --noEmit`, `next lint`, `next build`, Playwright e2e (expect 3/3).
- Note the file count and lines of code per area (backend app, tests, scripts, frontend).

## Step 2 — Find bugs

1. **Independent code review**: two reviewers, one for the backend and one for the frontend. They read
   the code for correctness bugs (wrong results, crashes, races, leaks, broken edge cases, security holes),
   not style. Every finding is checked by hand before anything is changed.
2. **Known issues from earlier phases**, decided one by one:
   - Editing a column's profile resets every cleaning decision → keep the user's decisions for fixes
     that still exist after the rebuild.
   - "Cost per sales made" style wording → check how rate/ratio names are built and fix the phrasing.
   - Pinned answer charts ignore dashboard filters → say so in the UI rather than silently mismatch.
   - Proposed merges off until accepted → product decision; stays in the user's list.
3. **Security and dependencies**: `pip-audit` and `npm audit` for known vulnerabilities; re-read the upload
   path, SQL sandbox, CORS, rate limits and the proxy setting for anything a public visitor could abuse.
4. **Edge-case smoke run** against the running server: empty file, header-only file, one-column file,
   a file with no numbers, a file with no dates, Excel with several sheets, non-UTF-8 CSV, very wide file.
   Every one must give a plain-language message or a sensible report, never a 500.

Each real bug gets a regression test, then the fix.

## Step 3 — Remove dead code

- **Backend:** `vulture` (unused functions, classes, variables, imports), checked by hand, since FastAPI
  routes, Pydantic fields and pytest fixtures look unused to it. Unused packages in `requirements.txt`.
- **Frontend:** `knip` (unused files, exports and dependencies), checked by hand. Unused design-system
  components and props, unused CSS.
- **Leftover files:** `frontend/README.md` (create-next-app boilerplate), `PROJECT_DETAILS.md` (describes the
  old college version; its job moves to the new context document), `frontend/tsconfig.tsbuildinfo` (a
  build cache that is tracked in git even though `.gitignore` lists it), stray `test-results/`.
- The style guide pages (`/styleguide`) stay: they document the design system for the portfolio. They are
  kept out of search engines.

## Step 4 — Structure

Look for code in the wrong layer and fix only clear, low-risk cases:

- Business logic living in API route files (`app/api/*`) that other modules import (e.g. `ensure_profile`,
  `ensure_cleaning` used by the analysis job) → move into a small service module so routes stay thin.
- Helpers duplicated between modules.
- Consistent names (one spelling of "analyse"/"analyze" in code identifiers, file names).

Every move is a pure move (same behaviour), verified by the full test suite.

## Step 5 — Document all the context

- **`docs/PROJECT_CONTEXT.md`**, the single place to understand the project:
  - What it is, who it's for, the product principles ("numbers from code, words from AI", privacy first,
    plain language).
  - How a file flows through the system, step by step, with the modules that do each step.
  - Backend module map, every API endpoint, every setting and environment variable.
  - Every Claude call: what it's for, what it sees, its fallback, its cost.
  - Privacy model, number verifier, Ask AI safety layers, demo limits.
  - Frontend map: screens, components, data loading, design tokens.
  - Testing (unit, evals, e2e, load check), CI, deployment.
  - Decisions made and why; known limits and open questions; history (v1 → v2, phases).
- **`CLAUDE.md`** at the root: short working notes for AI coding assistants (commands, conventions, where
  things live, rules such as "never type a number in a prompt template").
- Root `README.md` links to it; `frontend/README.md` replaced by a short real one; plan index updated.

## Step 6 — Prove it runs

- Full checks again: ruff, pytest, tsc, lint, build, e2e. All green.
- `./start.sh` from a clean state: both servers come up.
- Real run with Claude on all four samples through the API: report done, briefing written by AI, a question
  answered. Note the cost.
- Look at the start page, progress canvas and report in the browser.
- The Docker image build stays blocked until Docker Desktop is repaired (see Phase 7).

## Exit gate

All checks green, four samples work with real Claude, no unexplained leftovers, `docs/PROJECT_CONTEXT.md`
written. Outcome note added here, with what was fixed and what is left for the user.

## Outcome (done)

**Security fixes** (found by an independent review of the backend, each with a regression test)
- `/api/audit` and `/api/usage` listed every visitor's session id when called without one, and a session id is
  the key to that visitor's data. Both now require a session and return only its calls.
- Ask AI could leak private columns row by row through whole-row references (`SELECT data FROM data`,
  `data.*`, a table alias). Rejected now.
- Ask AI could single out one person's private value with a narrowed aggregate
  (`SUM(CASE WHEN name='P3' THEN salary …)`, `AVG(salary) FILTER (…)`, `SUM(salary * (cond)::INT)`). A private
  column must now be the aggregate's direct argument.
- Ask AI could exhaust server memory (`range(1e9)`, `repeat`, `lpad`, `printf`): those functions are blocked,
  and text cells are cut to 200 characters.
- uvicorn trusted `X-Forwarded-For` from anyone (`--forwarded-allow-ips *`), so per-visitor limits could be
  reset per request. Now `--no-proxy-headers`; the app reads the header itself only with `TRUST_PROXY=true`,
  and takes the last entry (the one Caddy adds).
- Column edits could trigger unlimited uncounted Claude calls (merge suggestions): capped at 3 per file,
  then rules.
- Excel "zip bombs": unpacked size checked (250 MB) before opening.

**Bug fixes**
- Backend: concurrent fix decisions could overwrite each other (per-session lock); progress streams held a
  worker thread each (now async); multi-sheet Excel read only the first sheet (now the sheet with the most
  data); identical rows in a 1-2 column file were auto-removed as duplicates (now asked); column edits reset
  the user's fix decisions (now carried over); "Cost per sales made" wording; a shadowed duplicate
  `_RATE_NOUNS` map (lost "subscribed"/"delayed", and `rate_noun` returned capitalised text).
- Frontend (from an independent review): a stream error event without steps crashed the progress page;
  a failed "Update the report" replaced the report with an error page (now an inline message); dashboard
  could stick on "Updating…"; polling gave up on one failed request and overlapped itself; malformed pins in
  localStorage crashed the report; no error page; partial failure of a column edit left the UI out of step;
  follow-up questions could run twice at once; following could start after leaving the page; long values
  overflowed; chart reference labels showed HTML escapes; "$1000K" at unit boundaries.
- Tailwind opacity modifiers on theme colours (`bg-ink-1/20`, `bg-page/95`, `bg-subtle/60`) produced no CSS,
  so the settings backdrop and some tints were missing: colours now go through `color-mix`.
- `start.sh` wasn't executable.
- Next.js 14 → **16.5** (React 19, ESLint 9 flat config): clears every npm advisory (5 vulnerable packages; Next.js alone had 26, several applying to
  this App Router site); `npm audit` reports 0. `pip-audit`: 0.

**Dead code removed:** `generate_text` (unused by the product), `update_meta`, `DatasetProfile.by_role`,
`Setup.cohort_time`, the `REDIS_URL` setting, the `fpdf2` dependency, unused re-exports in the frontend,
`PROJECT_DETAILS.md` (described v1), the create-next-app README, a tracked build cache
(`tsconfig.tsbuildinfo`).

**Structure:** the stored pipeline steps (`ensure_profile`, `ensure_cleaning`, `ensure_clean_frame`, …) moved
from route files into `app/pipeline/store.py`, so routes no longer import each other. Report pages and the
style guide are kept out of search engines (`robots.ts`, `noindex`).

**Documentation:** `docs/PROJECT_CONTEXT.md` (the whole project in one place), `CLAUDE.md` (working notes for
AI assistants), a real `frontend/README.md`; README links to the context document.

**Checks**
- Backend: 245 tests pass (was 226), ruff clean. Frontend: tsc, ESLint, build clean; Playwright 3/3.
- Edge-case uploads (empty, header-only, binary, one column, no numbers, no dates, Latin-1, semicolons,
  140 columns, multi-sheet Excel): plain messages or sensible reports, no errors.
- `./start.sh` brings both servers up. Real Claude on all four samples: done in 11-19 s, briefing written by
  Claude, a question answered correctly on each, 0 failed calls, $0.0115 in total. No console errors.

**Left for the user**
- Repair Docker Desktop (Troubleshoot → Clean / Purge data) and build the images, or let CI build them.
- The proposed-merges product question, tester sessions, name, domain, deploy, video, case study.
- Commit: nothing is committed.
