# Data Briefing: frontend

Next.js 16 (App Router), React 19, Tailwind 3, ECharts 6. The whole project is described in
[../docs/PROJECT_CONTEXT.md](../docs/PROJECT_CONTEXT.md); this is the short version for this folder.

```bash
npm ci
npm run dev        # http://localhost:3000, talks to the backend at http://localhost:8000
npm run lint       # ESLint 9 (eslint.config.mjs)
npx tsc --noEmit
npm run build      # standalone server in .next/standalone (used by the Docker image)
npm run e2e        # Playwright: starts the backend with AI off and a dev server, runs e2e/
```

- `app/`: `/` start screen, `/report/[id]` the report, `/styleguide` the design system.
- `components/ds/`: design-system components. `components/report/`: the report page. `components/start/`.
- `lib/api.ts`: every backend call. `lib/format.ts` mirrors the backend's number formatting.
- `NEXT_PUBLIC_API_URL` and `NEXT_PUBLIC_SITE_URL` are read at **build** time. An empty API URL means
  "same origin" (`/api`), as in production behind Caddy.
- `npm run e2e` rewrites `.next`; run `npm run build` again before `npm start`.
