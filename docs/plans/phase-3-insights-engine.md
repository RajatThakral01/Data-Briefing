# Phase 3 — Business insights engine

**Goal:** turn cleaned, labelled data into a short, ranked set of business findings, a dashboard and a plain-language briefing ("what happened, why, what to do"), where **every number in the text is computed by code and traceable**.
**PRD:** Feature spec → Pattern checks, Story building, Insights & dashboard.

## Principles

1. **Code finds, Claude explains.** All statistics come from pandas/scikit-learn. Claude only chooses words, order and actions, and never sees a row.
2. **Numbers can't be wrong.** Claude writes with placeholders (`{f3.gap}`) that code fills from a fact table. A verifier rejects any digit not coming from a placeholder → one retry with the error → template fallback.
3. **Privacy.** Identity columns (identifier, email, phone, person name, address, government ID) are never analysed. Other private columns (e.g. salary, sick leave) may be used only in aggregates over groups of ≥ 10 rows, and their values are banded ("salary under ₹40,000"), never listed. Columns the user hid in cleaning are skipped.
4. **Few, important findings.** Every candidate gets an impact score; the briefing shows the top 5–7, the rest go to "more patterns".

## Data model (`app/insights/models.py`)

```
Fact          id ("f3.gap"), value (float), display ("23.6%"), kind (money|percent|rate|count|number|ratio|date|text)
Finding       id, kind, title (code template), metric, dimension, segment, facts{name: Fact},
              impact (0–1), confidence (high|medium), chart: ChartSpec, evidence (rows, groups, test, p)
ChartSpec     type (kpi|line|bar|grouped_bar|stacked_bar|table), title, x, y, series,
              data[rows], reference {value, label}, highlight[keys], format {y: money|percent|...}
Dashboard     kpis[ChartSpec(kpi)], charts[ChartSpec]
Briefing      headline, summary, sections[{finding_id, headline, story, action}], generated_by (ai|template)
Analysis      dashboard, findings[], briefing, drivers, period {start, end, grain}, timings
```

## Metrics (`app/insights/metrics.py`)

- Base metrics from the profile: **sum** (money, quantity, count), **average** (score, percent, number), **rate** (yes/no: share equal to `positive_value`).
- Row count ("orders", using the row noun from Phase 2).
- **Derived metrics from domain playbooks** (`app/insights/playbooks.py`), matched on roles + label keywords, not on fixed column names:
  - retail/ecommerce: average order value (revenue ÷ rows), discount share (rows with discount > 0), return rate (already a rate).
  - marketing: return on spend (revenue ÷ spend), cost per conversion, click-through rate.
  - saas: churn rate, revenue at risk (MRR of churned).
  - hr: attrition rate; generic fallback for everything else.
  - Playbooks also list which detectors matter most per domain (boosts impact), and the KPI order.
- One `evaluate(df, metric, by=None)` function computes any metric overall or per group, so every detector uses the same arithmetic.

## Detectors (`app/insights/detectors.py`) — each returns candidate `Finding`s

| Detector | What it finds | Rule (all thresholds in one config) |
| --- | --- | --- |
| KPI summary | headline numbers | main metric + 3 playbook KPIs, latest period vs previous |
| Period change | last full month/week vs previous and vs same period last year | grain from date span; partial last period ignored; ≥ 10% change |
| Trend & seasonality | steady growth/decline; repeating peaks | slope over monthly series (≥ 6 points); peak month repeated across years; "peak weaker this year" |
| Segment gap | groups far from the rest ("Monthly contracts churn 23.6% vs 5.0%") | dimensions with 2–30 groups, each ≥ 10 rows; rates: two-proportion z-test; averages: Welch t-test; p < 0.01 and relative gap ≥ 20% |
| Concentration | "Top 3 cities bring 61% of revenue" | top-N share ≥ 50% with N ≤ 20% of groups |
| Mix shift | a group's share rising/falling ("discounted orders rose from 21% to 46%") | first vs second half of the period, ≥ 5 points |
| Anomaly | an unusual week/month, overall or per top group (Meta, week of 11 Aug 2025) | robust z (median/MAD) ≥ 3.5 on weekly or monthly series |
| Risk group | combinations that are much worse ("Fashion via Marketplace: 17% returned vs 6%") | for every yes/no outcome: pairs of dimensions, ≥ 30 rows, rate ≥ 1.5× overall, significant |
| Drivers | what most explains the main outcome | see below |

## Driver analysis (`app/insights/drivers.py`)

- Only for yes/no outcomes and average-type metrics (sum metrics use segment gaps instead — totals are dominated by volume and leak through their own components).
- Features: public/internal dimensions (top 15 groups, rest "Other"), numeric metrics, banded private numerics; drop columns that leak the target (|corr| ≥ 0.95, or derived from it by name/unit).
- `HistGradientBoostingClassifier/Regressor`, 5-fold CV score; report only if it beats the baseline (ROC AUC ≥ 0.65 / R² ≥ 0.10).
- Permutation importance on held-out folds → top 3–5 drivers; direction and size explained with group rates (bands for numerics), e.g. "Satisfaction 1–2: 31% left vs 8% for 4–5".
- Capped at 50k rows (sampled), < 5 s.

## Ranking and story

- `impact = effect size (relative, capped) × coverage (share of rows or of the main metric) × confidence × playbook weight`; findings about the main metric get a boost; near-duplicates (same dimension + metric) are merged.
- **Story** order: 1) the headline KPI and its change, 2) the biggest problem or opportunity, 3) why (drivers / segment gaps), 4) watch-outs (anomalies, concentration), 5) 2–3 recommended actions.

## Briefing writer (`app/insights/briefing.py`)

- One structured Claude call: input = dataset title/row meaning, the ranked findings with their facts as `{id: display}` and plain titles (no raw values, no row data); output = `Briefing` with placeholders.
- `verify(briefing, facts)`: every placeholder must exist; after removing placeholders no digits may remain (allowing only ordinals like "Q4"/"top 3" listed in facts); claims stay within the given findings. Failure → one retry with the verifier's message → template briefing written by code.
- Templates exist for every finding kind, so the product works with Claude unavailable.

## Dashboard (`app/insights/dashboard.py`)

- Role-based chart choice: time → line; group comparison → horizontal bar sorted, highlight the gap; share over time → stacked bar; risk group → bar with an "overall" reference line; KPI → tile with a sparkline and change.
- Default dashboard: KPI row, main metric over time, main metric by the 2 most important dimensions, plus each top finding's chart. Max 8 charts. Specs are engine-agnostic JSON (rendered with ECharts in Phase 6).

## Analysis job and API (`app/api/analysis.py`, `app/pipeline/jobs.py`)

- `POST /api/datasets/{id}/analysis` starts (or returns) a background job: profile → cleaning → pattern checks → drivers → briefing. One job per session; thread pool of 4.
- Progress is stored in the session (`analysis_status.json`: steps, current, done, error) so a refresh or a second tab sees it.
- `GET …/analysis/events` — Server-Sent Events with step updates ("Understanding your columns", "Cleaning", "Looking for patterns", "Finding what drives Churn", "Writing your briefing"), ending with `done` or a plain error.
- `GET …/analysis` — the stored `Analysis`. Cleaning decisions and profile edits invalidate it; re-running re-uses profile and cleaning.

## Tests

- Metrics: sum/average/rate/derived on small frames; groups under 10 rows dropped.
- Each detector on synthetic frames with a known planted effect, and on noise (no finding).
- **Planted findings recovered** from the samples (rules profile, no Claude):
  - retail: November peak weaker in 2025; March 2025 dip; discount share rising; Fashion × Marketplace returns; Mumbai higher average order value.
  - saas: Monthly vs Annual churn (≈ 23.6% vs 5.0%) as a top finding; contract among top drivers.
  - marketing: return on spend Email highest, Influencer lowest; Meta anomaly week of 11 Aug 2025.
  - hr: overtime attrition (≈ 28.9% vs 6.8%); overtime and satisfaction among top drivers; no finding names a person or shows a salary value.
- Verifier: invented numbers rejected; unknown placeholders rejected; retry then template fallback.
- Leak test for the briefing prompt (HR sample): no personal values; private numerics only as bands.
- API: job lifecycle, SSE events, invalidation after a cleaning decision, works with Claude unavailable.

## Exit gate

- Every number in the briefing and dashboard is traceable to a fact computed by code (verifier + tests).
- All planted findings above are recovered; ≥ 4 of the top 5 findings are useful on each sample (manual review with real Claude via `scripts/eval_insights.py`).
- Full analysis (profile + cleaning + insights + briefing) under 45 s per sample with real Claude.
- Legacy `app/insights/business_questions.py` and `domain_mapper.py` are removed once the playbooks replace them.

## Outcome (done)

- `app/insights/`: `metrics` (one definition and formula for sum, average, rate, share, ratio; ₹ lakh/crore and $K/M formatting), `playbooks` (role-based metrics, derived metrics such as average order value, return on spend, cost per conversion, click-through rate and discount share; KPIs and weights per domain), `detectors` (KPIs, period change, trend, seasonality, anomalies, segment gaps and rankings, concentration, mix shift, risk groups), `drivers` (gradient boosting + permutation importance), `ranking`, `dashboard`, `charts`, `briefing`, `engine`.
- `app/api/analysis.py`: background job, status stored in the session, `POST …/analysis`, `GET …/analysis/status`, `GET …/analysis/events` (SSE), `GET …/analysis`. Edits during a run are detected and the run repeats.
- **Numbers can't be wrong:** Claude writes placeholders, code fills them in, and the verifier rejects any typed digit except copied dates, names and years inside the data's period. One retry, then a template briefing. Every number in the template is a fact too (tested on all samples).
- **Planted findings recovered (tested):** retail November peak weaker in 2025, March 2025 dip, discount share 19% → 45%, Fashion × Marketplace returns 17.4% vs 5.9%, Mumbai higher order value; SaaS Monthly 23.6% vs Annual 5.0% churn, contract among drivers (AUC 0.80); marketing return on spend Email 9.7× vs Influencer 0.7×, Meta Ads week of 11 Aug 2025 at 5.4× spend with $0 revenue; HR overtime 28.9% vs 6.8% attrition, overtime and satisfaction as drivers.
- Noise test: random data produces no gaps, anomalies, trends, risk groups or seasonality.
- **Real Claude:** 11–17 s per sample for the whole pipeline (profile, cleaning, insights, briefing), about $0.002 per file, briefing accepted on the first try. Manual review: retail 5/6, SaaS 3/3, marketing 4/5, HR 4/4 top findings useful.
- Lessons built in: signup/hire dates are not a timeline (no "churn fell last month" from cohorts); KPI tiles compare with the same period last year; yes/no columns such as Overtime split groups even when labelled a metric; spikes must stand apart from every other period (heavy-tailed weekly data otherwise produces false anomalies); a risk combination must add something beyond its stronger half.
- Legacy `business_questions.py` and `domain_mapper.py` removed. 168 tests passing.
