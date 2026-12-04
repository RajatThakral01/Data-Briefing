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
AI_ENABLED=false LIMIT_FILES_PER_DAY=7 TRUST_PROXY=true DATA_DIR=/tmp/limits-check \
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
