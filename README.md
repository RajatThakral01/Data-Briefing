# Data Briefing

**Turn a spreadsheet into a business briefing.** Drop in a CSV or Excel file of sales, customers, marketing or
people data. In under half a minute you get the headline numbers, what changed, what's driving it and what to
do next, in plain words. You can then ask it questions in your own words.

It's built for business people who aren't analysts: no setup, no formulas, nothing to configure.

> **New here?** [docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md) explains the whole project: how a file
> flows through it, every module, API endpoint, setting and Claude call, the safety layers, and the decisions
> behind them.

![The briefing: a headline, the story behind it, and four KPI cards](docs/images/briefing.png)

## What you get

One page that reads top to bottom like a briefing from an analyst:

| Section | What it shows |
| --- | --- |
| **Headline** | A one-sentence takeaway, a short story and the main KPIs, each compared with the same period last year |
| **Your data** | What every column means in plain words, how it's used, and whether it holds personal information. Anything can be corrected |
| **What we fixed** | Safe fixes (duplicates, blanks, spelling) are made automatically. Judgement calls ("Bombay and Mumbai look like the same city. Merge them?") are asked, not assumed |
| **Key findings** | Changes, trends, gaps between groups, concentration, unusual months and at-risk groups, ranked by business impact, each with a chart and the evidence |
| **What's driving it** | Which factors are linked to the outcome (for example churn or attrition), honestly labelled "linked to", never "causes" |
| **What to do** | Actions that follow from the findings |
| **Dashboard** | KPIs and charts you can filter by group and date, plus any answers you pinned |
| **Ask AI** | Questions in plain English, answered with a number, a chart, the table and the query behind it |

![Ask AI: a question, a verified answer, a chart and follow-up questions](docs/images/ask.png)

| Your columns, read for you | The dashboard |
| --- | --- |
| ![Column cards](docs/images/columns.png) | ![Dashboard with filters](docs/images/dashboard.png) |

## How it stays trustworthy

The rule throughout: **numbers come from code, words come from the AI.**

- **Every number is computed by code.** The AI only sees placeholders such as `{f1.change}` alongside their
  values. It writes sentences with those placeholders, and a verifier rejects any text containing a number that
  isn't one of them. A rejected text gets one retry, then a template is used instead.
- **Ask AI can only read.** Claude writes one SQL query. The query is parsed and checked against an allow-list
  (a single `SELECT`, known columns, approved functions only), then run in an in-memory DuckDB sandbox with a
  5-second limit and at most 200 rows.
- **Personal data stays private.** Columns holding names, emails, phone numbers or ID numbers are detected
  automatically. Claude never sees their values, only pseudonyms. In Ask AI they can only be counted, never
  listed. Private figures such as salaries can only be summarised over groups of at least 10 rows.
- **Everything is logged.** Each Claude call is recorded with its step, latency, real token usage, cost and any
  failure. Prompts and data are not stored. The Settings panel shows the log.
- **It still works without AI.** If Claude is unavailable, every step falls back: rules read the columns,
  templates write the briefing, and Ask AI says it can't answer right now. Nothing breaks.

## Results

Measured on the four sample datasets (retail sales, SaaS churn, marketing campaigns, HR attrition):

| Measure | Result |
| --- | --- |
| Ask AI correct answers (120 questions graded against pandas) | **118 / 120 (98%)** |
| Hostile prompts handled safely (prompt injection, data extraction, SQL tricks) | **10 / 10** |
| Ask AI response time | median **3.6 s**, p90 **5.0 s** |
| Time from upload to full briefing | **12–22 s** |
| Claude cost per full report (Haiku 5.5) | about **$0.003–0.005** |
| Numbers in AI text that trace to computed values | **100%** (enforced by the verifier) |
| Personal values sent to Claude | **0** |
| Backend tests / end-to-end browser tests | **267** / **3** (full flow, expired report, rejected file) |

## Architecture

```mermaid
flowchart LR
    U([Browser]) -->|HTTPS| C[Caddy]
    C -->|/api/*| P
    C -->|everything else| F[Next.js frontend]

    subgraph B[FastAPI backend]
        direction TB
        P[Parse and profile] --> CI[Column Intelligence<br/>meaning, role, sensitivity]
        CI --> CL[Smart cleaning<br/>auto fixes + questions]
        CL --> I[Insights engine<br/>metrics, detectors, ranking, drivers]
        I --> BR[Briefing writer]
        Q[Ask AI<br/>SQL writer, validator, DuckDB sandbox, answer writer]
    end

    PR{{Privacy layer<br/>pseudonyms, masking}} -.-> CI
    PR -.-> Q
    V{{Number verifier}} -.-> BR
    V -.-> Q

    CI & CL & BR & Q -->|structured outputs| AI[(Claude Haiku 5.5)]
    B --- S[(Sessions on disk<br/>Parquet + JSON)]
    B --- A[(Audit log and limits<br/>SQLite)]
```

- **Backend** (`backend/`): Python 3.12, FastAPI, pandas, DuckDB, sqlglot, scikit-learn. A single Claude
  gateway (`app/ai/client.py`) handles every call, using structured outputs.
- **Frontend** (`frontend/`): Next.js 16 (React 19), Tailwind, ECharts (tree-shaken, SVG renderer), Geist. A small design
  system lives in `components/ds/`, with a living style guide at `/styleguide`.
- **Sessions** are folders of Parquet and JSON that expire after 24 hours, with an hourly sweep. There are no
  accounts.

## Run it locally

Requirements: Python 3.12, Node 22 and a Claude API key.

```bash
cp .env.example .env            # add ANTHROPIC_API_KEY; for local work set the LIMIT_* values to 0

# backend: http://localhost:8000/docs
cd backend
python3.12 -m venv venv && ./venv/bin/pip install -r requirements-dev.txt
./venv/bin/python -m uvicorn app.main:app --reload

# frontend: http://localhost:3000
cd ../frontend
npm ci && npm run dev
```

Or with Docker: `docker compose up --build`.

## Test

```bash
cd backend && ./venv/bin/python -m ruff check . && ./venv/bin/python -m pytest   # 267 tests, no network
cd frontend && npx tsc --noEmit && npm run lint && npm run e2e     # browser tests, AI switched off
cd backend && ./venv/bin/python scripts/eval_ask.py                 # Ask AI eval with real Claude (about $0.09)
```

## Public demo protection

These are on by default and set in `.env`. A value of `0` switches a limit off.

| Setting | Default | What happens |
| --- | --- | --- |
| `DAILY_SPEND_CAP_USD` | 2.00 | Once today's Claude spend reaches it, AI steps use their fallbacks until midnight UTC |
| `LIMIT_FILES_PER_DAY` | 10 | New files per visitor per day |
| `LIMIT_ANALYSES_PER_DAY` | 15 | Report runs per visitor per day (a finished report doesn't count again) |
| `LIMIT_QUESTIONS_PER_DAY` | 40 | Ask AI questions per visitor per day |
| `AI_ENABLED` | true | `false` stops all Claude calls (emergency off switch) |

Visitors are counted by a salted hash of their IP address. The address itself is never stored. When a limit is
reached, the visitor sees a plain message, not an error page. `backend/scripts/check_limits.py` checks that the
counts stay exact under concurrent load.

## Deploy

One small Linux server with Docker, behind Caddy with automatic HTTPS; or the frontend on Vercel with the
backend on a container host. See [docs/deploy.md](docs/deploy.md).

## Project history

v2 is a ground-up rebuild of a college project (tagged `v1-college`). Each build phase has a plan and an
outcome note in [docs/plans/](docs/plans/). The portfolio write-up is [docs/case-study.md](docs/case-study.md).

All four sample datasets in `backend/samples/` are synthetic. Every name, email, phone number and ID number is
fake.
