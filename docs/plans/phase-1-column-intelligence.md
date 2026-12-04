# Phase 1 — Column Intelligence and privacy layer

**Goal:** before any analysis, every column has a business meaning, a type, a role, a sensitivity level and a totalling rule; personal data never reaches Claude.
**PRD:** Feature spec → Column Intelligence; Privacy, security and cost controls.

## Data model

```
DatasetProfile
  domain          retail | ecommerce | saas | marketing | sales | finance | hr | operations
                  | logistics | healthcare | education | generic
  title           "Online store orders"
  summary         one sentence on what the data is about
  row_meaning     "Each row is one order"
  main_metric     column name or null
  generated_by    "ai" | "rules"
  columns[]       ColumnProfile

ColumnProfile
  name, label, description
  semantic_type   money | percent | count | quantity | number | score | date | category | boolean
                  | location | identifier | text | email | phone | person_name | address | government_id
  role            metric | dimension | time | identifier | ignore
  sensitivity     public | internal | personal | highly_sensitive
  sensitivity_reason  plain words, e.g. "Contains email addresses"
  aggregation     sum | average | rate | count_distinct | none
  unit            "₹", "$", "%", "km", ... or null
  positive_value  for yes/no columns: the value that counts as "yes" (e.g. "Yes", "Churned")
  synonyms[]      words users may say for this column
  is_main_metric
  user_edited[]   fields the user changed (never overwritten by a rerun)
  stats           missing %, unique count, masked examples (for the UI)
```

## Build steps

1. **`app/pipeline/profiler.py` — code facts per column:** storage type, missing %, unique count/ratio, parse rates (numeric after stripping currency/commas/%, date, yes/no), numeric stats, top values, currency/percent symbols, average text length, pattern hit rates from the privacy detectors.
2. **`app/privacy/detectors.py`:** regexes and checks for email, phone, government IDs (PAN, Aadhaar, SSN), payment cards (Luhn), IP addresses, person-name-like values; column-name hints for personal and highly sensitive data (name, email, phone, address, DOB, salary, PAN, health, medical, religion…). Produces a code sensitivity floor with a reason.
3. **`app/privacy/masking.py`:** value masks by kind (`a***@example.com`, `+91 9**** ***12`, `A. S.`, `••••••4F`); `mask_frame()` for any data shown or exported; `prompt_safe_facts()` that strips values and stats from personal/highly sensitive columns.
4. **`app/pipeline/column_intelligence.py`:**
   - `rule_profile(facts)` — complete code-only profile (fallback and baseline).
   - One Claude call (structured output) with file name + prompt-safe facts → domain, title, summary, row meaning, main metric, per-column label/description/type/role/sensitivity/aggregation/unit/synonyms.
   - `validate()` merges AI output with code facts: unknown/missing columns fall back to rules; impossible combinations corrected (numeric types need ≥ 90% numeric parse, dates need ≥ 80% date parse, no sum on identifiers/text, rate only on yes/no); sensitivity can be raised by AI but never lowered below the code floor; main metric must be a metric.
   - `apply_edit()` for user corrections, recorded in `user_edited`, and invalidating downstream artefacts.
5. **API:** `POST /api/datasets/{id}/profile` (build or return cached), `GET …/profile`, `PATCH …/columns/{name}` (edit), `GET …/preview` (masked rows).
6. **Golden expectations** (`tests/golden/profiles.py`): expected type/role/sensitivity for every column of the 4 samples; `scripts/eval_profiles.py` runs real Claude and reports accuracy (not in CI: costs money).
7. **Tests:** detectors and masking units; rule profile on all samples; validation rules; edit + invalidation; API with fake Claude; **leak test** — capture every prompt sent while profiling the HR sample and assert no name, email, phone, PAN or salary value appears.

## Exit gate

- ≥ 90% of columns get the right type and role on the samples with real Claude (eval script).
- Leak test passes: zero personal values in prompts.
- Profiling all 4 samples works with Claude unavailable (rules fallback).

## Outcome (done)

- `profiler` (code facts), `privacy/detectors` + `masking` (+ `redact_text` for personal details embedded in free text), `column_intelligence` (rules → Claude → merge/validate → user edits), API (`POST/GET …/profile`, `PATCH …/columns/{name}`, `GET …/preview`).
- **Eval with real Claude (`python -m scripts.eval_profiles`): 61/61 columns correct (100%), 4/4 main metrics, 0 privacy misses.** About $0.0012 and 7–8 s per dataset.
- Rules alone also meet the ≥ 90% bar on every sample (unit-tested), so the product degrades gracefully without the AI.
- Leak test passes: no name, email, phone, PAN or salary value (or salary statistic) appears in the prompt.
- Note for Phase 3: Claude marks some non-identity columns (hire date, commute distance) as personal. Aggregate analysis must still be allowed on non-identity personal columns (groups of ≥ 10 rows); identity columns (names, emails, phones, IDs) are never analysed.
- 101 tests passing.
