# Phase 13: Ready for Vercel

**Goal:** the frontend can go on Vercel, with the backend on a container host, without losing any of the
protection the Docker setup gives. Caddy adds the security headers there, and Vercel has no Caddy. A
security review for this move also found that the API docs are public in production, that the backend
starts with the public default `LIMITS_SALT`, and that the images and CI use Node 20, which is end-of-life.

## Approach

1. **Headers from the frontend itself** (`next.config.mjs`), the same on Vercel, in Docker and locally:
   HSTS, `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`, a `Permissions-Policy`
   (no camera, microphone, location) and a Content-Security-Policy. The CSP lets the page talk only to
   itself and the API (`NEXT_PUBLIC_API_URL`), loads scripts, styles, fonts and images only from the site,
   and forbids plugins and framing. Inline scripts and styles stay allowed: Next.js and ECharts need them,
   and nonces would make every page render on demand.
2. **API docs off in production:** `/docs`, `/redoc` and `/openapi.json` are served only when `API_DOCS`
   says so; it defaults to on locally and off when `TRUST_PROXY=true` (every real deployment).
3. **No public salt in production:** with `TRUST_PROXY=true`, the backend refuses to start while
   `LIMITS_SALT` is unset or the public default, and says what to set.
4. **Node 22** in the frontend image and CI.
5. **Deploy guide:** a Vercel section (frontend on Vercel, backend on Render, Railway or Fly.io; which
   variables go where; preview protection; never copy the local `.env`).

## Checks

Unit tests for the docs switch and the salt check; ruff, pytest, tsc, ESLint, build, e2e; the headers on a
running production build, and the report page working under the CSP (no violations in the console).

## Outcome (done)

- `frontend/next.config.mjs` sends a Content-Security-Policy, HSTS, `nosniff`, `Referrer-Policy`,
  `X-Frame-Options: DENY` and a `Permissions-Policy` on every page, and drops `X-Powered-By`. The CSP's
  `connect-src` follows `NEXT_PUBLIC_API_URL` the same way `lib/api.ts` does (empty means same origin).
- `API_DOCS` (on locally, off with `TRUST_PROXY=true`) controls `/docs`, `/redoc` and `/openapi.json`.
  With `TRUST_PROXY=true` and no `LIMITS_SALT`, the backend stops at start with a plain message.
- Node 22 in `frontend/Dockerfile` and CI. The limits load-check command now sets a salt.
- `docs/deploy.md` has a Vercel section; `.env.example`, README and PROJECT_CONTEXT are updated.
- Checked: the headers on `next start`; a sample report end to end on the production build (progress
  stream, 14 charts, fonts) with no CSP violations; the backend run as a deployment refuses to start
  without a salt and, with one, answers `/api/health` and returns 404 for `/docs` and `/openapi.json`.
- Checks: 5 new tests (267 backend tests), ruff, tsc, ESLint (0 warnings), build, Playwright 3/3.
- Not changed: inline scripts and styles are still allowed by the CSP (nonces would make every page render
  on demand); the per-IP limits and the public `/api/usage` stay as designed.
