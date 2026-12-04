# Phase 2 — Smart cleaning

**Goal:** fix the mess in a file transparently. Safe fixes are applied automatically, risky ones are proposed, every change is explained in plain language and can be undone exactly.
**PRD:** Feature spec → Smart cleaning.

## Design

Cleaning is a **plan**: an ordered list of fixes replayed on the untouched raw upload. The cleaned data is always `replay(raw, fixes where applied)`, so undo is exact by construction.

```
Fix
  id            stable, e.g. "convert_numbers:Unit Price"
  kind          remove_duplicates | tidy_text | convert_numbers | standardise_dates | merge_values
                | label_missing | fill_missing | hide_column | drop_outliers
  column        affected column (null for whole-row fixes)
  safety        auto (applied by default) | proposed (needs the user's click)
  applied       current state
  done_text     "Removed 37 repeated orders"                     (shown when applied)
  question      "12 orders have no price. Fill them with ₹450?"  (shown when proposed and not applied)
  detail        why / what exactly
  affected      number of values or rows changed
  examples      up to 5 {before, after} pairs, masked for private columns
  params        what replay needs (mapping, fill value, bounds, date order...)
```

Replay order (each stage sees the output of the one before): tidy_text → convert_numbers → standardise_dates → merge_values → remove_duplicates → label_missing → fill_missing → drop_outliers → hide_column.

## Detection rules (driven by the Column Intelligence profile)

| Problem | Columns | Fix | Safety |
| --- | --- | --- | --- |
| Extra spaces / inconsistent capitals ("delhi ", "DELHI") | category, location, boolean | tidy to the most common spelling | auto |
| Numbers stored as text ("₹1,299", "$816.84") | money, percent, count, quantity, number, score | convert; unreadable values left blank and counted | auto |
| Dates in mixed formats | date | standardise; day/month order detected | auto |
| Same thing spelled differently ("Bombay"/"Mumbai", "New Delhi"/"Delhi") | category, location (≤ 60 values, not private) | merge into the canonical value — suggested by **one Claude call**, fuzzy-match fallback | proposed |
| Exact duplicate rows | all | remove | auto |
| Blank grouping values | category, location | label "Unknown" | auto |
| Blank numbers | money, quantity, count, number | fill with the typical (median) value | proposed |
| Mostly empty column (> 60% blank) | any non-identifier | leave out of the analysis | proposed |
| Extreme values (beyond Q3 + 3×IQR and ≥ 10× the median, ≤ 1% of rows) | money, quantity, count | leave those rows out of the analysis | proposed |

Identity and private columns are never rewritten (except whitespace trimming is skipped too — they are only used for counting).

## Build steps

1. `app/pipeline/cleaning.py`: `Fix`/`CleaningPlan` models; one detector + one replay function per kind; `build_plan(raw, profile)` that detects stage by stage on progressively cleaned data so counts are exact; `replay(raw, plan)`; `set_applied(plan, fix_id, applied)`.
2. Merge suggestions: structured Claude call (`MergeSuggestions`) with distinct values + counts of eligible public columns; validation (variants and canonical must exist; no self-merges; a value can't be in two groups); difflib/substring + small alias list fallback.
3. Plain-language text using profile labels and the row noun from `row_meaning` ("orders", "employees").
4. Typed output: numeric columns float, dates datetime64, text as string; hidden columns kept in data but listed in the plan.
5. API: `POST /api/datasets/{id}/cleaning` (build + apply, cached), `GET …/cleaning`, `PATCH …/cleaning/{fix_id}` `{applied}` (replay + invalidate analysis), `GET …/export/cleaned.csv` (masked by default) and `GET …/export/changes.txt`.
6. Tests: each detector on small frames; real samples produce the expected fixes (duplicates 37/12/9/6, ₹ prices, $ spend, 3 date formats, city/department/channel/industry variants); undo exactness (toggle off == never applied); proposals not applied by default; private columns untouched; masked export; API flow with fake Claude.

## Exit gate

- Every change is visible in the plan and undoable; undo restores data exactly (tested on all samples).
- Samples' planted mess is fully detected.
- Cleaning works when Claude is unavailable (fallback merges).

## Outcome (done)

- `app/pipeline/cleaning.py`: 9 fix kinds, stage-by-stage detection on progressively cleaned data, `replay`, `set_applied`, `change_log`; one Claude call for merge suggestions (validated: canonical/variants must exist, no reuse, no invented values) with an alias + fuzzy-match fallback.
- `app/api/cleaning.py`: `POST/GET …/cleaning`, `PATCH …/cleaning/{fix_id}` (replays and invalidates the analysis), `GET …/export/cleaned.csv` (masked unless `?unmasked=true`), `GET …/export/changes.txt`.
- Planted mess found on every sample: duplicates 37/12/9/6, ₹ prices, $ spend, 3 retail date formats, city/industry/channel/department variants, Bombay/Bangalore/New Delhi merges (with real Claude and with the fallback).
- Undo exactness tested on all samples (each fix off == never applied; raw upload never modified).
- **Bug found and fixed on the way:** ISO dates were read day-first (`2024-03-04` → 3 April). `parsing.to_datetime` now always reads ISO dates as year-month-day and only guesses day/month order for slash-style dates.
- Outlier proposals only flag values clearly apart from the rest (≥ 1.5× the next-largest value), so the natural long tail of campaign data is not called "mistakes".
- Real Claude: merge call ≈ 2 s, profile + cleaning ≈ $0.0017 per file. 130 tests passing.
- Known limit: editing a column's meaning rebuilds the cleaning plan, so earlier accept/undo decisions on proposals reset.
