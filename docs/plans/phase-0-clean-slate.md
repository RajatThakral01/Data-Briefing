# Phase 0 — Clean slate

**Goal:** a lean, honest, secure backend foundation that later phases build on.
**PRD:** https://claude.ai/artifact/62UQFdnfBT6PrqREeWzXuy (Implementation plan → Phase 0)

## Findings from reading v1

| Area | v1 state | Problem |
| --- | --- | --- |
| Layout | `routers/`, `llm/`, `utils/` with `sys.path` hacks | No clear pipeline; every router mixes HTTP, pandas and prompts |
| Data storage | Whole DataFrame stored as a list of dicts in the session (JSON in Redis) | Slow, loses dtypes, blows up memory |
| Upload | Extension check only, no size/row limit, raw exception text returned | Abuse risk, leaks internals |
| Query | `exec()` of model-written code; `type` exposed in builtins | Sandbox escape |
| CORS | `*` allowed | Any site can call the API |
| AI client | Text only, token counts estimated from word counts | No structured outputs, no real usage/cost |
| Tests | Root `tests/` import a `modules` package that no longer exists | Most tests silently skip; README claims 167 passing |
| Dead code | ChromaDB folder/volume, `utils/data_loader.py` stub, `utils/visualizations.py` stub | Noise |

## Target backend layout

```
backend/
  app/
    main.py            FastAPI app, CORS, error handlers, router mounting
    config.py          All settings from env (limits, origins, model, prices, paths)
    errors.py          AppError -> {"error": {"code", "message"}} in plain language
    api/
      health.py        GET  /api/health
      datasets.py      POST /api/datasets (upload), POST /api/datasets/samples/{id},
                       GET  /api/datasets/{session_id}, GET /api/samples
      usage.py         GET  /api/usage, GET /api/audit
    core/
      files.py         Safe CSV/Excel loading: size, rows, content sniffing, encodings, delimiters
      sessions.py      Session metadata (Redis or memory) + data as Parquet on disk, 24 h expiry
      samples.py       Sample dataset registry
    ai/
      client.py        Claude Haiku 5.5: generate_text / generate_structured (Pydantic), usage + cost
      audit.py         SQLite audit log: step, tokens, cost, latency, success, plain error
      prompts.py       Shared prompt helpers (data blocks that keep cell values as data)
    pipeline/          (Phase 1–3)
    insights/          playbooks moved here from v1 (business_questions, domain_mapper)
    privacy/           (Phase 1)
  samples/             4 generated sample CSVs (+ generator script)
  tests/               New pytest suite
  requirements.txt / requirements-dev.txt
```

## Tasks

1. Git: create `v2` branch; tag the v1 commit `v1-college` (local only).
2. Delete: `routers/`, `llm/`, `utils/` (except the two playbook files, moved), `session_store.py`, `main.py`, `chroma_db/`, old root `tests/`, ChromaDB volume, old Dockerfile system packages for chromadb.
3. Write `app/config.py`, `app/errors.py`, `app/main.py`.
4. `core/files.py`: 20 MB / 200,000 row limits; CSV vs Excel by magic bytes not extension; UTF-8 → UTF-8-SIG → Latin-1 fallback; delimiter sniffing; drop fully empty rows/columns; reject files with no data; de-duplicate column names; plain-language errors.
5. `core/sessions.py`: metadata store (Redis when `REDIS_URL` works, else memory); DataFrames saved as Parquet under `data/sessions/<id>/`; 24 h expiry with cleanup of files; object columns stored as pandas string dtype.
6. `ai/client.py`: one `anthropic.Anthropic` client; `generate_text` and `generate_structured` (via `messages.parse` with a Pydantic model); adaptive thinking at low effort; refusal and empty-response handling; real token usage and cost from `response.usage`; every call written to the audit log.
7. `ai/audit.py`: SQLite table `ai_calls` (ts, session_id, step, model, latency_ms, input_tokens, output_tokens, cost_usd, success, error). Query helpers for usage summary and log listing.
8. `api/usage.py`: usage summary (calls, tokens, cost, failures) and audit log (filter by session, failures only).
9. Sample datasets (deterministic generator, planted business patterns + realistic mess for cleaning to find):
   - `retail_sales.csv` (₹): orders across cities/categories/channels; November peak, March dip, Mumbai high basket size, discount share rising; duplicates, "₹1,200" strings, mixed date formats, "Delhi"/"delhi " variants, blanks.
   - `saas_churn.csv` ($): customers with plan, contract, tenure, MRR, support tickets, churned flag; monthly contracts churn ~4×; includes customer email (personal).
   - `marketing_campaigns.csv` ($): campaigns by channel/region/month with spend, clicks, leads, conversions, revenue; one channel with clearly best ROI, one anomaly week.
   - `hr_attrition.csv` (₹): employees with name, email, phone, salary, department, overtime, satisfaction, attrition; overtime drives attrition; deliberately rich in personal data to show the privacy layer.
10. Security: CORS from `ALLOWED_ORIGINS` env (default localhost:3000), no wildcard; errors never echo raw exceptions.
11. Tooling: `requirements.txt` (runtime) + `requirements-dev.txt` (pytest, ruff); `pyproject.toml` with ruff config; GitHub Actions CI running ruff + pytest.
12. Tests: file loading edge cases, session round-trip and expiry, upload API (good file, too big, wrong type, empty), samples API, AI client with a fake Anthropic client (usage/cost/audit, refusal, empty), usage API.
13. Docker/dev: update backend Dockerfile, docker-compose (remove ChromaDB volume, add data volume), fix `start.sh`.
14. README: replace with a short, honest "v2 in progress" README (final rewrite in Phase 7).

## Deferred on purpose

- Deleting old frontend pages and Plotly/Recharts moves to the start of **Phase 6**, when the new frontend replaces them in one step (the old UI stops working against the v2 API from this phase on).
- Per-visitor rate limits and spend cap: Phase 7.

## Exit gate

- Uploading a CSV/Excel file or loading a sample works end to end through the new API.
- `ruff check` and `pytest` pass; CI workflow present.
- No `exec`, no wildcard CORS, no raw exception text in responses.
- A real Claude Haiku call through `generate_structured` succeeds and appears in the audit log with real tokens and cost.

## Outcome (done)

- New `backend/app/` package; v1 routers, LLM clients, utils, ChromaDB and old tests removed (`v1-college` tag keeps them).
- Sessions moved from Redis/JSON rows to per-session folders (meta JSON + Parquet), 24 h expiry. Redis dropped: one less service, and DuckDB can read the Parquet files in Phase 4.
- Claude client with structured outputs; audit log with real tokens and cost.
- 4 synthetic sample datasets with planted patterns (verified: Mumbai baskets largest, Nov peak / Mar 2025 dip, monthly-contract churn 4.7×, overtime attrition 4.2×, Email ROI 9.6× vs Influencer 0.7×).
- 41 tests, ruff, GitHub Actions CI. Live check: sample load, CSV upload and a real Haiku call (241 in / 13 out tokens) all pass.
