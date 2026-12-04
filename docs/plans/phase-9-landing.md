# Phase 9: A livelier start page

**Goal:** the start page shows what you get before you upload anything, and has more life, without losing
the calm editorial look or adding weight to the page.

## Steps

1. **Hero in two columns** (one column on phones): left, a small "what's inside" line, the headline with
   the key words in the accent colour, the intro and the drop zone; right, a **briefing preview**.
2. **Briefing preview**: a card built from the *real* saved result for the retail sample
   (`lib/fixtures/retail_sales.json`): the AI headline, three KPI tiles with their change and a revenue
   sparkline, and one Ask AI question with its answer. It's a server component, so the 100 KB fixture is
   read at build time and never sent to the browser. Labelled "Example: Online store sales sample", and
   clicking it opens that sample.
3. **Background**: a soft accent glow and a faint dotted grid behind the hero (CSS only, no images).
4. **How it works**: three steps (Drop a file → We clean and check it → Read the briefing, ask anything),
   numbered with icons.
5. **Samples**: one tint per kind of data on the icon, a lift on hover.
6. **Privacy line** becomes three small trust points (private columns never reach the AI, numbers come
   from your data rather than the AI, deleted after 24 hours).
7. Gentle fade-up on load; turned off when the visitor asks for reduced motion.

## Checks

tsc, lint, build, e2e (the start page tests still pass), screenshots on desktop and phone, no console
errors.

## Outcome (done)

- Two-column hero (one column on phones): a "what's inside" line, the headline with "business briefing."
  in the accent colour (the emphasised words live in `lib/brand.ts`), the intro and a lighter drop zone.
- `components/start/BriefingPreview.tsx`: a server component that shows the real saved result for the
  retail sample (the AI headline, three KPI tiles with change and sparkline, one Ask AI answer). The
  fixture stays on the server: the start page's scripts don't include it. Clicking it opens the sample.
- Soft accent glow and a fading dotted grid behind the hero (`hero-backdrop`, `hero-grid` in
  `globals.css`); a fade-up on load, off under reduced motion.
- "How it works" in three steps; sample cards tinted by kind of data (chart series colours) with a lift on
  hover; the privacy line became "Your data stays yours" with three points.
- Checks: tsc, ESLint, build, Playwright 3/3; screenshots at 1440 px and 390 px, no console errors.
