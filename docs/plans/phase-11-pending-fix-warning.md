# Phase 11: Warn when unanswered fixes would change the numbers

**Goal:** a reader who skips "What we fixed" is never misled by the briefing. Found with real Claude and a
realistic messy file: 4 orders with a typo'd quantity (9999 units) were only *proposed* for removal (ask,
don't assume), so the first report counted them: revenue ₹12.64 Cr instead of ₹9.52 Cr, a "revenue is
surging" headline and several fake anomalies. Everything was right once the fixes were accepted, but
nothing on the headline said so.

## Approach

Keep "ask, don't assume": proposed fixes stay off until the user turns them on. Instead, measure what the
open questions would change and say so where the reader looks first.

1. **Measure (code, not AI):** after the analysis, for each proposed fix that is still off, apply it on its
   own to the cleaned data and recompute the main number; then apply all of them together. Store this on
   the analysis as `pending_fixes`: the main number now and with all fixes, the change, the rows now and
   with, and per fix its question, kind and change (`insights/pending.py`). A fix that can't be measured
   (e.g. hiding a column the number uses) is listed without a number.
2. **Warn on the headline:** above the KPI cards, a warning when the open fixes would move the main number
   by 1% or more: "Answer 2 questions before relying on these numbers. With the suggested fixes, revenue
   would be ₹9.52 Cr instead of ₹12.64 Cr (−24.7%)." Each fix with its own effect, and a button to "Review
   the fixes". Smaller effects (merges that only regroup) get one quiet line. The list follows the live
   toggles: a fix turned on disappears (the report is then marked out of date as today).
3. **Old reports** saved without `pending_fixes` show no warning.

## Checks

Unit tests for the measuring (an outlier fix moves the total; a merge doesn't; applied fixes are ignored;
a fix that fails to apply is listed without a number); tsc, ESLint, build, e2e; and the realistic orders
file with real Claude: the warning shows the right figures and disappears once the fixes are applied.

## Outcome (done)

- `insights/pending.py` measures the open (proposed, switched-off) fixes after the analysis: each applied
  on its own to the cleaned data, then all together, with the main number recomputed in code
  (`cleaning.apply_fix`). Stored on the analysis as `pending_fixes`; a fix that can't be measured is listed
  without a number, and a failure never loses the report.
- `components/report/PendingFixNotice.tsx`, above the KPI cards: a warning when the open fixes move the
  main number by 1% or more (the total with and without them, each fix's own effect, merges summed up in
  one line, "Review the fixes"); otherwise one quiet line. It follows the live toggles.
- Realistic orders file with real Claude: the first report now says "Answer 6 questions … With the
  suggested fixes, revenue would be ₹9.52 Cr instead of ₹12.64 Cr (−24.7%), from 4,369 rows instead of
  4,373", naming the 4 typo'd orders. Turning that fix on swaps the warning for the quiet line; after
  "Update the report", revenue is ₹9.52 Cr and the headline is accurate.
- Checks: 5 new unit tests (259 backend tests), tsc, ESLint (0 warnings), build, Playwright 3/3.
