# Phase 7 — Launch

**Goal:** everything needed to put the demo on a public URL safely, and to present it as a portfolio piece.
Actual deployment, domain, name and the demo video need the user's accounts and choices, so this phase makes
them a one-command job and leaves a checklist for the final review.

## 1. Abuse and cost protection (backend)

The PRD asks for per-visitor limits and a global daily spend cap with a friendly "demo limit reached"
message.

- **`app/core/limits.py`** — counters in a SQLite table next to the audit log
  (`usage_counters(day, visitor, kind, count)`), one row per visitor per UTC day per kind.
  - Visitor = SHA-256 of `LIMITS_SALT + client IP`, first 16 hex chars. The IP itself is never stored.
  - Client IP: the socket address, or the first `X-Forwarded-For` hop when `TRUST_PROXY=true` (set behind
    the reverse proxy only, otherwise anyone could fake it).
  - `check_and_count(request, kind)` raises `LimitReached` (HTTP 429, code `limit_reached`) with a
    plain message: "This demo allows 10 new files a day. Come back tomorrow, or get in touch for a full
    version."
  - Rows older than 2 days are deleted on write.
- **Kinds and defaults** (env overridable, `0` = unlimited):
  - `files` — uploads + samples: `LIMIT_FILES_PER_DAY=10`
  - `analyses` — runs that actually start (a cached result doesn't count): `LIMIT_ANALYSES_PER_DAY=15`
  - `questions` — Ask AI: `LIMIT_QUESTIONS_PER_DAY=40`
- **Global daily spend cap** — `DAILY_SPEND_CAP_USD` (default `2.00`; `0` = off). Checked in
  `ai.client._call` before every request: today's total `cost_usd` from the audit log (cached for 30 s).
  Once over it, calls are recorded as failures ("Daily demo budget reached.") and raise
  `AIUnavailableError("The demo has reached today's AI limit. ...")`. Every AI step already has a
  fallback (rules profile, template briefing, template answer / decline), so the product keeps working
  without AI; Ask AI shows the message.
- **`GET /api/limits`** — what this visitor has left today and whether AI is on (`ai_available`: enabled and
  under the cap). The start screen shows a quiet note when AI is off for the day.
- **Upload guard** — request body size is already capped at 20 MB in the handler; add
  `--limit-concurrency` and `--timeout-keep-alive` in the container command.
- **Tests** — `tests/test_limits.py`: per-kind counting, 429 message, IP hashing (no raw IP in the DB),
  `X-Forwarded-For` only when trusted, spend cap blocks the call and falls back, cached analysis doesn't
  count, `0` disables. Plus **`scripts/check_limits.py`**: fires concurrent requests at a running server
  (AI off, tiny limits) and checks the counts are exact under load (no lost updates).

## 2. Deployment (provider-agnostic)

The hosting provider is an open question in the PRD, so the target is **one small Linux VM with Docker**,
which works on any provider; notes for Render/Fly-style platforms go in the deploy doc.

- **Single origin:** Caddy in front: `/api/*` → backend, everything else → frontend. Automatic HTTPS from
  the domain. The frontend is built with `NEXT_PUBLIC_API_URL=""` so it calls `/api` on its own origin —
  no CORS needed in production.
- **`frontend/Dockerfile`** — `NEXT_PUBLIC_API_URL` as a build arg (it is baked in at build time; setting
  it at runtime, as the old compose file did, has no effect). Non-root user, healthcheck.
- **`backend/Dockerfile`** — keep; add healthcheck, uvicorn `--proxy-headers`, concurrency limits.
- **`docker-compose.yml`** — local: backend + frontend on 8000/3000 as today.
  **`docker-compose.prod.yml`** — adds Caddy (`deploy/Caddyfile`), `DOMAIN` env, `TRUST_PROXY=true`,
  limits and spend cap from `.env`, a named volume for sessions and the audit DB, no published ports
  except 80/443.
- **Session clean-up** — expired sessions are deleted on access today; add a sweep at startup and every
  hour so disk use stays bounded on a long-running server.
- **`docs/deploy.md`** — step by step: VM size (2 GB RAM), DNS record, `.env`, `docker compose -f
  docker-compose.prod.yml up -d`, how to check health, rotate the key, change limits, read the audit log,
  switch AI off in an emergency (`AI_ENABLED=false`).
- **CI** — add the frontend (`npm ci`, `tsc`, lint, build) and the Playwright run (backend with AI off) to
  `.github/workflows/ci.yml`; build both Docker images.

## 3. Name, logo, social preview

The product name is an open question for the user. The working name **"Data Briefing"** stays, defined in one
place (`frontend/lib/brand.ts`) so renaming is a one-line change.

- A simple SVG mark (a page with a rising line) in the accent colour: header, favicon (`app/icon.svg`).
- `app/opengraph-image.tsx` — 1200×630 preview rendered by Next (`next/og`): name, one-line promise, a small
  bar chart. Metadata: title template, description, `metadataBase` from `NEXT_PUBLIC_SITE_URL`.

## 4. README, case study, demo video

- **README rewrite** — what it is, screenshots, architecture diagram (Mermaid: browser → Caddy → Next /
  FastAPI → pipeline steps → Claude, with the privacy layer and verifier marked), how the "numbers come from
  code, words from AI" rule works, real measured numbers (Ask AI eval 118/120, hostile prompts 10/10,
  latency, cost per analysis, test counts), run locally, test, deploy, limits.
- **`docs/case-study.md`** — portfolio write-up for non-technical readers: problem, who it's for, what it
  does, key design decisions (privacy, verified numbers, plain language, one page), results, what's next.
  Written so it can be pasted into the company site.
- **`docs/demo-video-script.md`** — a 60-second shot list and voice-over the user records.
- Screenshots (`docs/images/`) taken from the running app with Playwright.

## Exit gate

In this repo: limits and cap tested (unit tests + load check), production compose builds and serves the
full flow on one origin locally, CI green locally, README and case study written.
For the user's final review: buy/point the domain, run the deploy steps, record the video, choose the
name, publish the case study.

## Outcome (done, except the Docker image check)

**Built**
- Demo protection: per-visitor daily limits (10 files, 15 report runs, 40 questions; `0` switches one off),
  visitors kept apart by a salted hash of the IP (the address is never stored), `X-Forwarded-For` trusted only
  with `TRUST_PROXY=true`. Global daily AI spend cap (`DAILY_SPEND_CAP_USD=2.00`): over it, every AI step takes
  its fallback and the start screen shows a quiet note. `GET /api/limits`.
- Session sweep at startup and every hour.
- Deployment: `docker-compose.prod.yml` with Caddy (`deploy/Caddyfile`, automatic HTTPS, `/api/*` to the
  backend, security headers), frontend `NEXT_PUBLIC_*` values as build args, non-root frontend image,
  healthchecks, uvicorn concurrency limits. `docs/deploy.md` step by step.
- CI: backend (ruff, pytest), frontend (tsc, lint, build), Playwright e2e, and both Docker image builds.
- Brand in one place (`frontend/lib/brand.ts`), logo mark, `app/icon.svg`, 1200×630 social preview.
- README rewrite with screenshots and measured numbers, `docs/case-study.md`, `docs/demo-video-script.md`.

**Fixed along the way**
- A race in session clean-up: under concurrent uploads, one request could delete another's folder before its
  metadata was written (HTTP 500). Folders without metadata now get a 10-minute grace period. Found by
  `scripts/check_limits.py`; regression tests added.
- Briefing wording: doubled direction words ("are up up 27.9%", "fell down 7.3%") and "Returned rate" →
  "Return rate".

**Checks**
- Backend: 226 tests pass, ruff clean. Load check (100 concurrent requests, 5 visitors): exact counts, no
  errors, 3 out of 3 runs.
- Frontend: tsc, lint, build clean; Playwright 3/3.
- `docker compose config` passes for the local and production files.
- **Not checked:** building the Docker images. Docker Desktop's virtual disk was damaged when the Mac's
  disk filled up (EXT4 I/O errors) and its VM no longer starts. Needs Docker Desktop → Troubleshoot →
  "Clean / Purge data" (deletes all local Docker images and volumes), then
  `docker compose -f docker-compose.prod.yml build`. CI also builds both images on the first push.

**Left for the final review**
- Product name, domain, server; deploy with `docs/deploy.md`.
- Record the demo video; publish the case study.
- Non-technical tester sessions (PRD gate).
