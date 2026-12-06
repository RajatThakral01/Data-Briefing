# Deploying Data Briefing

The target is one small Linux server running Docker. Caddy sits in front and serves everything from one domain
with automatic HTTPS: `/api/*` goes to the backend and everything else to the frontend. Because the browser
only ever talks to one origin, no CORS setup is needed.

This works with any provider (Hetzner, DigitalOcean, Lightsail, a GCP/Azure VM...). Notes for platform hosts
are at the end.

## 1. Server

- **Size:** 2 vCPU and 2 GB RAM is enough for a demo. Large files are capped at 20 MB and 200,000 rows.
- **OS:** any recent Ubuntu or Debian with Docker Engine and the Compose plugin
  (`curl -fsSL https://get.docker.com | sh`).
- **Firewall:** open ports 22, 80 and 443 only.

## 2. Domain

Create an `A` record (and `AAAA` if you have IPv6) pointing the name you'll use, e.g.
`briefing.yourcompany.com`, at the server's IP. Caddy requests the certificate on first start, so the record
must already resolve.

## 3. Configuration

```bash
git clone <your repo> data-briefing && cd data-briefing
cp .env.example .env
```

Edit `.env`:

```bash
ANTHROPIC_API_KEY=...                 # a key used only by this deployment
DOMAIN=briefing.yourcompany.com
LIMITS_SALT=<any long random string>  # e.g. openssl rand -hex 16
DAILY_SPEND_CAP_USD=2.00              # about 400 full reports a day at Haiku prices
# LIMIT_FILES_PER_DAY=10  LIMIT_ANALYSES_PER_DAY=15  LIMIT_QUESTIONS_PER_DAY=40
```

Leave `TRUST_PROXY` and `ALLOWED_ORIGINS` out: `docker-compose.prod.yml` sets them.

## 4. Start

```bash
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml ps        # all three services "running", backend "healthy"
curl https://briefing.yourcompany.com/api/health    # {"status":"ok","model":"claude-haiku-5-5","ai_enabled":true}
```

Open the site, pick a sample and check that the briefing appears within about 30 seconds.

## Day-to-day

| Task | How |
| --- | --- |
| Update to a new version | `git pull && docker compose -f docker-compose.prod.yml up -d --build` |
| See logs | `docker compose -f docker-compose.prod.yml logs -f backend` |
| See today's AI spend | `curl https://<domain>/api/usage` (all time), or open **Settings** in any report |
| Switch the AI off in an emergency | set `AI_ENABLED=false` in `.env`, then `docker compose -f docker-compose.prod.yml up -d` |
| Change limits or the spend cap | edit `.env`, then the same `up -d` |
| Rotate the API key | create a new key in the Claude Console, put it in `.env`, `up -d`, then revoke the old key |
| Back up | not needed: sessions expire after 24 hours by design. The `app_data` volume holds sessions and the audit log |

Also set a monthly spend limit on the API key itself in the Claude Console, as a second line of defence
behind `DAILY_SPEND_CAP_USD`.

## Checking the limits

The limits are covered by unit tests (`backend/tests/test_limits.py`). To check them under load against a
running server:

```bash
cd backend
AI_ENABLED=false LIMIT_FILES_PER_DAY=7 TRUST_PROXY=true LIMITS_SALT=check-limits DATA_DIR=/tmp/limits-check \
  ./venv/bin/python -m uvicorn app.main:app --port 8101 --workers 2 &
./venv/bin/python scripts/check_limits.py http://localhost:8101 7   # PASS: each visitor gets exactly 7
```

## Platform hosts (Render, Railway, Fly.io...)

Deploy the two images as two services and skip Caddy:

- **Backend:** `backend/Dockerfile`, a persistent disk mounted at `/app/data`, env as above plus
  `TRUST_PROXY=true` (these platforms put a proxy in front) and `ALLOWED_ORIGINS=https://<frontend domain>`.
  Run a single instance: running analyses are tracked in memory.
- **Frontend:** `frontend/Dockerfile` with the build arguments
  `NEXT_PUBLIC_API_URL=https://<backend domain>` and `NEXT_PUBLIC_SITE_URL=https://<frontend domain>`. These
  are baked in at build time, so changing them needs a rebuild.

## Vercel (frontend) + a container host (backend)

Vercel can host the frontend only. The backend keeps each upload on disk for 24 hours and runs analyses in
the background, and its libraries (pandas, scikit-learn, DuckDB) are too big for a Vercel function. Put it on
Render, Railway or Fly.io as above.

1. **Backend first** (`backend/Dockerfile`, persistent disk at `/app/data`, one instance). Set:

   ```bash
   ANTHROPIC_API_KEY=...                      # a key used only by this deployment
   TRUST_PROXY=true
   LIMITS_SALT=<openssl rand -hex 16>         # required: the backend won't start without it
   ALLOWED_ORIGINS=https://<your Vercel domain>
   DAILY_SPEND_CAP_USD=2.00
   ```

   Don't copy your local `.env`: it may switch the daily limits off (`LIMIT_*_PER_DAY=0`). Leave those out
   to get the defaults. `/docs` and `/openapi.json` are off behind a proxy (`API_DOCS=true` turns them on).
   Check `https://<backend domain>/api/health`.

2. **Frontend on Vercel:** import the repository, set **Root Directory** to `frontend`, Node.js 22 or newer,
   and these environment variables (they are built into the page, so redeploy after changing them):

   ```bash
   NEXT_PUBLIC_API_URL=https://<backend domain>
   NEXT_PUBLIC_SITE_URL=https://<your Vercel domain>
   ```

   Never put the API key or any other secret in Vercel: the frontend doesn't need one, and anything named
   `NEXT_PUBLIC_*` is visible to every visitor.

3. **Vercel settings:** turn on Deployment Protection for preview deployments (they are public by default).
   Preview URLs are not in `ALLOWED_ORIGINS`, so they can't call the production API; that is intended.

The frontend sends its own security headers (`next.config.mjs`: Content-Security-Policy, HSTS, nosniff,
Referrer-Policy, X-Frame-Options, Permissions-Policy), so nothing is lost without Caddy. Check them with
`curl -sI https://<your Vercel domain>`.
