# Data Briefing: project context

Everything needed to understand, run, change and deploy this project, in one place. Start here.
"Data Briefing" is a working name; it lives in `frontend/lib/brand.ts`.

---

## 1. What it is

A web app for **non-technical business people**. They upload a spreadsheet (CSV or Excel), or pick a sample,
and within about 20 seconds they get a **business briefing**: what happened, why it matters, what to do,
with charts, a filterable dashboard, and a box to **ask questions in plain English**.

It began as a college project ("AI Data Platform", tag `v1-college`) and was rebuilt from scratch on the
`v2` branch as a portfolio product for a creative technology company. The product requirements are in the
PRD (a private Claude doc: https://claude.ai/artifact/62UQFdnfBT6PrqREeWzXuy); the build was done in phases,
each with a plan and an outcome note in `docs/plans/`.

### Who it's for
A shop owner, a marketing lead, an HR manager: someone who has data in a spreadsheet and questions about
their business, and no time or training for pivot tables, SQL or BI tools.

### Product principles (these drive most design decisions)
1. **Numbers come from code, words come from AI.** Every number the user sees is computed by pandas or
   DuckDB. Claude writes the sentences around them using placeholders (`{f1.change}`), and a verifier
   rejects any digit Claude typed itself. No made-up numbers, by construction.
2. **Privacy first.** Columns are classified by sensitivity. Personal and highly sensitive values are never
   sent to Claude, never listed row by row, and are masked in everything shown or downloaded.
3. **Plain language.** No jargon in the UI ("linked to", never "causes"; "repeated orders", not
   "duplicate rows"). Error messages are written for the same reader.
4. **One page.** The report reads top to bottom like a briefing; nothing hides behind tabs.
5. **Ask, don't assume.** Safe fixes are made automatically; judgement calls (merge "Bombay" into
   "Mumbai"?) are asked, and every fix can be undone.
6. **Works without AI.** Every Claude step has a rules or template fallback, so the product still works
   when the API is down, the spend cap is hit, or `AI_ENABLED=false`.

---

## 2. How a file flows through the system

```
upload / sample
   │  core/files.py         read CSV/Excel safely (encoding, delimiter, sheet with the most data, limits)
   ▼
session on disk          core/sessions.py: data/sessions/<id>/raw.parquet + meta.json, 24 h lifetime
   │
   ▼  pipeline/profiler.py + privacy/detectors.py      code facts per column + personal-data detection
profile (Column Intelligence)   pipeline/column_intelligence.py   ← Claude call 1 (rules fallback)
   │  what each column means, its role (metric/dimension/time/id/ignore), unit, sensitivity
   ▼
cleaning plan            pipeline/cleaning.py                     ← Claude call 2: merge suggestions
   │  tidy text, numbers, dates, merges, duplicates, missing values, outliers, hide columns;
   │  each fix is "auto" (applied) or "proposed" (asked), reversible, replayed on the raw data
   ▼
cleaned data             clean.parquet
   │
   ▼  insights/engine.py
playbook (insights/playbooks.py): which metrics and checks fit this domain (sales, SaaS, marketing, HR…)
detectors (insights/detectors.py): seasonality, period change, trend, anomalies, segment gaps,
   concentration, mix shift, risk groups → candidate findings with facts and a chart
drivers (insights/drivers.py): a regularised gradient boosting and a linear model, scored on the same
   5 folds; the better one is kept only if its mean score on unseen data is good enough (AUC ≥ 0.65 /
   R² ≥ 0.10); permutation importance on each fold's unseen part; reported as "linked to"
ranking (insights/ranking.py): order by business impact, keep variety
dashboard (insights/dashboard.py): KPI tiles + charts
briefing (insights/briefing.py)                                   ← Claude call 3 (template fallback)
open fixes (insights/pending.py): what the unanswered proposed fixes would do to the main number
   ▼
analysis.json → the report page

Ask AI (ask/service.py): question → Claude writes one DuckDB query (ask/sql_writer.py, call 4)
   → validator (ask/validator.py) → sandbox (ask/sandbox.py) → small-group removal
   → Claude writes the answer with cell placeholders (ask/answer.py, call 5) → verifier
```

Each stored step is built once and reused (`pipeline/store.py`). When an earlier step changes (a column
edit, a fix undone), everything after it is deleted and rebuilt (`pipeline/artefacts.py`); the user's own
fix decisions are carried over a column edit.

---

## 3. Repository map

```
.
├── backend/                FastAPI app (Python 3.12)
│   ├── app/
│   │   ├── main.py         app factory, CORS, error handlers, hourly session sweep, /api/health
│   │   ├── config.py       every setting, read once from the environment
│   │   ├── errors.py       AppError → {"error": {"code", "message"}} with plain-language messages
│   │   ├── api/            thin route handlers (one file per area, see §5)
│   │   ├── core/           files (safe loading), sessions (disk store + per-session lock),
│   │   │                   samples, limits (demo protection), jsonsafe
│   │   ├── pipeline/       profiler, column_intelligence, cleaning, parsing, models, artefacts, store
│   │   ├── privacy/        detectors (personal data), masking
│   │   ├── insights/       engine, playbooks, metrics, detectors, drivers, ranking, charts,
│   │   │                   dashboard, filtered (dashboard filters), briefing, models
│   │   ├── ask/            service, dataset (pseudonymised query table), sql_writer, validator,
│   │   │                   sandbox, answer
│   │   └── ai/             client (the only Claude gateway), audit (SQLite log), numbers (verifier),
│   │                       prompts (shared system prompt, <data> blocks)
│   ├── samples/            four generated demo datasets + generate.py (planted mess and patterns)
│   ├── scripts/            eval_profiles, eval_insights, eval_ask (real-Claude evals), check_limits
│   │                       (load check), export_fixtures (frontend fixtures)
│   ├── tests/              pytest suite (fake Claude, no network), golden files
│   └── Dockerfile
├── frontend/               Next.js 16 (App Router), React 19, Tailwind 3, ECharts 6
│   ├── app/                / (start), /report/[id], /styleguide (design system), icon, OG image,
│   │                       robots, error page
│   ├── components/
│   │   ├── ds/             design system: Button, Pill, KpiCard, Chart/ChartFrame, FindingCard,
│   │   │                   ColumnCard, ChangeRow, AnswerCard, AskBar, DataTable, SlideOver, …
│   │   ├── report/         ReportScreen (loading/progress/report state), ProgressView (workflow
│   │   │                   canvas), ReportView (sections 1-8), AskPanel, DashboardSection,
│   │   │                   ColumnEditor, ExportMenu, actions.ts
│   │   ├── shell/          AppShell (fixed header on every page: logo, page slots, Settings),
│   │   │                   SettingsPanel (one Settings for the whole app)
│   │   ├── start/          StartScreen (hero, drop zone, how it works, samples, privacy, AI-resting
│   │   │                   note), BriefingPreview (server-rendered example from the retail fixture)
│   │   └── brand/          Logo
│   ├── lib/                api.ts (fetch wrapper), types.ts, format.ts (mirrors backend formatting),
│   │                       chartTheme.ts, brand.ts, fixtures/ (saved real responses for /styleguide)
│   ├── e2e/                Playwright tests (backend run with AI off)
│   └── Dockerfile
├── deploy/Caddyfile        reverse proxy for production (HTTPS, /api → backend, rest → frontend)
├── docker-compose.yml      local: backend :8000 + frontend :3000
├── docker-compose.prod.yml production: + Caddy on 80/443, TRUST_PROXY, one origin
├── .github/workflows/ci.yml  backend lint+tests, frontend types+lint+build, e2e on Linux/Windows/macOS; Docker builds
├── start.sh                local dev: both servers with reload
└── docs/                   this file, deploy.md, case-study.md, demo-video-script.md, plans/, images/
```

---

## 4. Claude usage

Model: **Claude Haiku 5.5** (`claude-haiku-5-5`) only, with adaptive thinking and structured outputs
(Pydantic schemas). All calls go through `app/ai/client.py::generate_structured`, which records tokens,
cost, latency and failures in the audit log (`data/audit.db`) and turns any failure into
`AIUnavailableError`, which every caller catches and falls back from.

| Step (audit name) | What Claude sees | What it returns | Fallback |
| --- | --- | --- | --- |
| `column_intelligence` | column names, types, code stats, a few **masked** sample values | meaning, role, unit, sensitivity of each column; domain; title | rule profile |
| `cleaning_merges` | value counts of public text columns | groups of spellings to merge | string-similarity rules |
| `briefing` (+ `_retry`) | findings as facts with placeholders | headline, summary, a story + action per finding | template briefing |
| `ask_sql` (+ `_retry`) | the schema (pseudonymised identity columns, private columns marked) and the question | one DuckDB SELECT + interpretation | "couldn't answer" message |
| `ask_answer` (+ `_retry`) | the result cells as placeholders | 1-3 sentences + follow-ups | template answer |

- Everything inside `<data>` tags is declared information, not instructions (prompt-injection defence,
  `ai/prompts.py`). Hostile-prompt eval: 10/10 handled safely.
- **Cost:** about $0.003-0.005 per full report; an Ask AI question about $0.0008.
- **Verifier** (`ai/numbers.py`): any digit in Claude's text that isn't a placeholder, a date, a name
  from the data, or a number from the user's question is rejected; one retry, then the template.
  Not covered: numbers in words ("doubled"), and the SQL step's one-line interpretation.

---

## 5. API

All under `/api`. Errors: `{"error": {"code": "...", "message": "plain words"}}`.

| Method & path | Purpose |
| --- | --- |
| `GET /health` | status, model, whether AI is enabled |
| `GET /samples` | the four sample datasets |
| `POST /datasets` | upload a file (multipart) → session · counts toward "files" |
| `POST /datasets/samples/{id}` | start a session from a sample · counts toward "files" |
| `GET /datasets/{sid}` | file name, rows, columns, expiry |
| `POST /datasets/{sid}/profile`, `GET …/profile` | build / read Column Intelligence |
| `PATCH /datasets/{sid}/columns/{name}` | correct a column (label, role, sensitivity, …) |
| `GET /datasets/{sid}/preview` | first rows, private values masked |
| `POST /datasets/{sid}/cleaning`, `GET …/cleaning` | build / read the cleaning plan |
| `PATCH /datasets/{sid}/cleaning/{fix_id}` | accept or undo a fix |
| `GET /datasets/{sid}/export/cleaned.csv` | cleaned data (masked unless `unmasked=true`) |
| `GET /datasets/{sid}/export/changes.txt` | the list of changes |
| `POST /datasets/{sid}/analysis` | start the analysis job · counts toward "analyses" (only if it starts) |
| `GET /datasets/{sid}/analysis/status`, `…/analysis/events` | progress (JSON, or Server-Sent Events) |
| `GET /datasets/{sid}/analysis` | the finished analysis |
| `GET /datasets/{sid}/dashboard/filters`, `POST …/dashboard` | filter options; dashboard for a slice |
| `POST /datasets/{sid}/ask`, `GET …/ask`, `DELETE …/ask` | ask; conversation; clear |
| `GET /datasets/{sid}/ask/suggestions` | starter questions |
| `GET /usage?session_id=`, `GET /audit?session_id=` | AI usage and the audit log **for one session** |
| `GET /limits` | what this visitor has left today; whether AI is available; the model name |

The session id (32 hex characters, random) is the only key to a visitor's data. Nothing lists session ids.

---

## 6. Settings (environment variables)

One `.env` at the repository root (`.env.example` lists them). `0` switches a limit off.

| Variable | Default | Meaning |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | — | Claude key |
| `AI_ENABLED` | `true` | `false`: no Claude calls; every AI step uses its fallback (tests, emergency switch) |
| `CLAUDE_EFFORT` | `low` | how hard Haiku thinks: `low`, `medium` or `high`; higher is slower and costs more |
| `DAILY_SPEND_CAP_USD` | `2.00` | over it, AI steps fall back until midnight UTC |
| `LIMIT_FILES_PER_DAY` | `10` | per visitor |
| `LIMIT_ANALYSES_PER_DAY` | `15` | per visitor; a finished report doesn't count again |
| `LIMIT_QUESTIONS_PER_DAY` | `40` | per visitor |
| `LIMITS_SALT` | `data-briefing` | salt for the visitor hash; required with `TRUST_PROXY=true` (the backend won't start on the default) |
| `TRUST_PROXY` | `false` | read the visitor address from `X-Forwarded-For` (last entry); only behind a proxy (Caddy or a platform host) |
| `API_DOCS` | on locally, off with `TRUST_PROXY=true` | serve `/docs`, `/redoc` and `/openapi.json` |
| `ALLOWED_ORIGINS` | localhost:3000 | CORS (not needed in production: one origin) |
| `MAX_UPLOAD_MB` / `MAX_ROWS` / `MAX_COLUMNS` | 20 / 200,000 / 150 | upload limits |
| `SESSION_TTL_HOURS` | `24` | files and reports are deleted after this |
| `DATA_DIR` | `backend/data` | sessions and the audit DB |
| `DOMAIN` | — | production domain (compose + Caddy) |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | frontend build arg; empty = same origin (production) |
| `NEXT_PUBLIC_SITE_URL` | `http://localhost:3000` | frontend build arg; for social preview links |

Fixed in code: model and prices (`config.py`), smallest reported group 10 rows (`insights/metrics.py`),
Ask AI sandbox 5 s and 200 rows, 3 AI merge calls per file (`pipeline/cleaning.py`).

---

## 7. Safety and privacy, in layers

**Privacy of the data**
- Sensitivity per column: public, internal, personal, highly sensitive (`pipeline/models.py`). Detected
  from names and values (`privacy/detectors.py`), confirmed by Claude, correctable by the user.
- Claude never sees personal or sensitive values; sample values it sees are masked.
- Everything shown or downloaded is masked (`privacy/masking.py`), unless the user asks for an unmasked
  export of their own file.
- Groups smaller than 10 rows are never reported.

**Ask AI** (Claude writes SQL, so it is checked like untrusted input)
1. Validator (`ask/validator.py`): one SELECT over the table `data`; known functions only; no table
   functions, files or settings; no functions that build huge values (series, repeat, padding);
   at most 200 rows. Private columns: only as the direct argument of AVG/SUM/COUNT/MEDIAN (no CASE or
   FILTER that could narrow it to one person) or in WHERE; never listed; no `SELECT *`, `data.*` or
   whole-row references; and the query must return COUNT(*) so small groups can be removed.
2. Sandbox (`ask/sandbox.py`): a fresh in-memory DuckDB per question holding only a pseudonymised copy
   (names and emails become "Customer 0001"), no file or network access, configuration locked, 1 thread,
   512 MB, 5 s timeout.
3. Result: groups under 10 rows removed when private columns were used; text cells cut to 200 characters.
4. Answer: the verifier as for the briefing.

Known limit: differencing (comparing a group with and without one person) is not prevented; the 10-row
minimum keeps it coarse.

**Public demo**
- Per-visitor daily limits (salted hash of the IP; the IP is never stored), a global daily spend cap,
  and a cap on uncounted AI calls per file (`core/limits.py`).
- Uploads: 20 MB, 200k rows, 150 columns, Excel unpacked size ≤ 250 MB (zip bombs).
- uvicorn runs with `--no-proxy-headers`; the app reads `X-Forwarded-For` itself, only when
  `TRUST_PROXY=true`, and takes the last entry (the one Caddy adds).
- Read-change-save steps run under a per-session lock (`sessions.lock`).
- The frontend sends its own security headers (`next.config.mjs`): a Content-Security-Policy (only this
  site and the API; inline scripts and styles allowed for Next.js and ECharts; no plugins or framing),
  HSTS, `nosniff`, `X-Frame-Options: DENY`, a referrer policy and a Permissions-Policy, so they also hold
  on Vercel. In Docker, Caddy sets the same ones again and adds a 25 MB body limit.
- `/report/*` and `/styleguide` are excluded from search engines.

---

## 8. Frontend

- **Shell** (`components/shell/AppShell.tsx`, wrapped around every page in `app/layout.tsx`): a header
  fixed to the top with the logo (home link) and Settings. Pages add their own items with
  `<HeaderSlot name="crumbs|actions|below">` (portals) and tell Settings about their open file with
  `useFileSettings()`. The header's height is published as the CSS variable `--header-h`, which the
  sticky Ask box and section nav use. **Settings** (`components/shell/SettingsPanel.tsx`) always shows the
  AI model and status, today's allowance and the privacy rules; with a file open it adds that file's AI
  usage, audit log and private columns.
- **Start** (`components/start/StartScreen.tsx`): hero with the drop zone and a preview of a real briefing
  (`BriefingPreview`, rendered on the server from the saved retail result, so the fixture isn't sent to
  the browser; clicking it opens that sample), three "how it works" steps, four sample cards, privacy
  points, and a quiet note when AI is resting (`GET /limits`).
- **Report** (`components/report/ReportScreen.tsx`) is a small state machine: loading → progress →
  report, or expired / failed. Progress follows Server-Sent Events, falling back to polling (one request
  at a time, five misses allowed). `ProgressView` draws the pipeline as a workflow canvas (nodes, edges,
  data flowing into the running step, a short fact per finished step).
- **ReportView**: file name in the header, jump menu and Export in the header actions, sticky Ask box, section nav; sections Headline, Your data, What we
  fixed, Key findings, What's driving it, What to do, Dashboard, Data profile. Column and fix edits
  update their section at once and mark the rest stale ("Update the report"), batched into one re-run.
  If the re-run can't start (e.g. the daily limit), the report stays up with the message.
- **Pins**: Ask AI answers can be pinned to the dashboard; kept in `localStorage` per file, validated on
  load. Pinned charts show the whole file (filters don't apply to them; the label says so).
- **Design system** (`components/ds`, shown at `/styleguide`): light editorial look, Geist font, tokens
  as CSS variables in `app/globals.css` (page, card, ink 1-3, line, accent, good/bad/warn, six chart
  series), Tailwind reads them through `color-mix` so opacity modifiers work. Charts are ECharts with a
  shared theme; every chart has a text summary and a table view.
- `lib/format.ts` mirrors the backend's `format_value`, so charts and text show the same numbers.
  (Known: JS rounds .5 up, Python rounds to even, so a value like 150.5 can differ by one.)

---

## 9. Running, testing, deploying

```bash
# Local
cp .env.example .env            # add ANTHROPIC_API_KEY; set LIMIT_*_PER_DAY=0 for development
cd backend && python3.12 -m venv venv && ./venv/bin/pip install -r requirements-dev.txt
cd ../frontend && npm ci
cd .. && ./start.sh             # backend :8000 (reload), frontend :3000 (dev)

# Checks (all run in CI)
cd backend && ./venv/bin/python -m ruff check . && ./venv/bin/python -m ruff format --check . \
  && ./venv/bin/python -m pytest
cd frontend && npx tsc --noEmit && npm run lint && npm run build && npm run e2e

# Evals with real Claude (cost cents; run on purpose)
cd backend && ./venv/bin/python -m scripts.eval_ask      # 120 questions graded against pandas
./venv/bin/python -m scripts.eval_insights; ./venv/bin/python -m scripts.eval_profiles
```

- **Tests:** 267 backend tests (fake Claude, no network), 3 Playwright tests (AI off), the load check
  `scripts/check_limits.py` (limits exact under concurrency).
- **Deploy:** one Linux VM with Docker, `docker compose -f docker-compose.prod.yml up -d --build`, step by
  step in `docs/deploy.md`.
- **Gotchas:** the frontend's `NEXT_PUBLIC_*` values are baked in at build time; uvicorn runs one worker
  (running analyses and the per-session locks live in that process); `npm run e2e` starts its own dev
  server and rewrites `.next`, so rebuild before `next start` afterwards; if the project folder moves,
  recreate `backend/venv` (its scripts hold absolute paths) or call `./venv/bin/python -m …`.

---

## 10. Measured results

| Measure | Result |
| --- | --- |
| Ask AI correct answers (120 questions graded against pandas) | 118 / 120 |
| Hostile prompts handled safely | 10 / 10 |
| Ask AI response time | median 3.6 s, p90 5.0 s |
| Upload to full briefing | 12-22 s |
| Claude cost per full report | about $0.003-0.005 |
| Personal values sent to Claude | 0 |

---

## 11. Decisions, and why

| Decision | Why |
| --- | --- |
| Fresh rebuild instead of refactoring v1 | v1 was a feature collection (EDA, ML tabs, several LLM vendors); the audience needed one clear briefing |
| Claude Haiku only | fast and cheap enough for a free public demo; quality is held up by structure (schemas, placeholders, verifier), not model size |
| Numbers via placeholders + verifier | the one failure business users never forgive is a wrong number |
| No ML tab; drivers only when the model is good | "linked to" findings must be trustworthy; weak models are hidden |
| Disk sessions (Parquet + JSON), no database | simple to run on one small VM; 24 h lifetime; nothing to administer |
| DuckDB sandbox for Ask AI | real SQL power on a throw-away, locked-down copy |
| One page, no tabs | the reader is not an analyst; a briefing reads top to bottom |
| Open demo with limits, no sign-up | lowest friction for a portfolio piece; abuse bounded by limits and the cap |
| Proposed merges off until accepted | never change the user's data on a guess (open question below) |

---

## 12. Known limits and open questions

- **Proposed fixes** (merges, leaving out extreme values, …) stay off until accepted, so a user who skips
  "What we fixed" gets numbers without them; Ask AI answers show "Bombay" and "Mumbai" separately. Since
  phase 11 the headline says so: when the open fixes would move the main number by 1% or more, a warning
  above the KPI cards gives the number with and without them ("revenue would be ₹9.52 Cr instead of
  ₹12.64 Cr") and links to the questions. Whether high-confidence fixes should be on by default is still a
  product decision.
- Pinned answers don't follow dashboard filters (labelled in the UI).
- Retail sample has no reliable drivers (cross-validated score about 0.58), so that section shows its "no clear
  drivers" note.
- Verifier doesn't check numbers in words or the SQL interpretation line.
- The spend cap is checked before each call with a 30 s cache, so it can be passed by a few cents under
  heavy concurrent load.
- Testing with non-technical people (PRD goal: 3 testers each find a useful insight within 5 minutes) is
  still to do.
- Docker images haven't been built locally since Docker Desktop's disk was damaged; CI builds them.

---

## 13. History

- **v1 (`v1-college`)**: college project, multi-tab data platform with several LLM providers.
- **v2 phases** (`docs/plans/`): 0 clean slate · 1 Column Intelligence and privacy · 2 smart cleaning ·
  3 insights engine · 4 Ask AI · 5 design system · 6 frontend · 7 launch (limits, deploy, brand, docs) ·
  8 final check (security review, dead code, structure, this document, Next.js 16 upgrade) · 9 start page ·
  10 CI on Windows, macOS and Linux · 11 warning when unanswered fixes would change the numbers · 12 steadier "What's driving it"
  (cross-validated, two models) · 13 ready for Vercel (security headers and CSP, API docs off and a
  required salt in production, Node 22).
